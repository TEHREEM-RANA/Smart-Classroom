"""Database layer (SQLite).

This file contains ALL the SQL of the project: creating tables, saving data,
reading data and building the laboratory usage report (with CSV export).
Other files never write SQL; they call the functions defined here.
"""
import csv
import io
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from config import DEFAULT_THRESHOLDS, DEFAULT_HEARTBEAT_INTERVAL_SECONDS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "smart_classroom.db")


# --------------------------------------------------------------------------
# Connection and table creation
# --------------------------------------------------------------------------
def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_db():
    """Open the database for one request.

    Use it as:  with database.get_db() as conn: ...
    The changes are saved (commit) when the block ends normally, undone
    (rollback) if an error happens, and the connection is always closed.
    """
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """Create every table (if missing) and the default alert thresholds."""
    with get_db() as conn:
        # WAL mode lets the dashboard read while an agent heartbeat is being saved.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS computers (
            computer_id TEXT PRIMARY KEY,
            computer_name TEXT NOT NULL,
            registered_at TEXT NOT NULL,
            last_heartbeat TEXT,
            current_status TEXT NOT NULL DEFAULT 'WAITING',
            last_ip TEXT
        );

        CREATE TABLE IF NOT EXISTS monitoring_history (
            record_id INTEGER PRIMARY KEY AUTOINCREMENT,
            computer_id TEXT NOT NULL,
            recorded_at TEXT NOT NULL,
            cpu_percent REAL NOT NULL,
            ram_percent REAL NOT NULL,
            disk_percent REAL NOT NULL,
            uptime_seconds INTEGER NOT NULL,
            FOREIGN KEY (computer_id) REFERENCES computers(computer_id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS alerts (
            alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
            computer_id TEXT NOT NULL,
            alert_type TEXT NOT NULL,
            metric_value REAL NOT NULL,
            threshold_value REAL NOT NULL,
            created_at TEXT NOT NULL,
            message TEXT NOT NULL,
            FOREIGN KEY (computer_id) REFERENCES computers(computer_id)
                ON DELETE CASCADE
        );

        -- Latest logged-in users of each computer (replaced on every heartbeat)
        CREATE TABLE IF NOT EXISTS user_sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            computer_id TEXT NOT NULL,
            username TEXT NOT NULL,
            terminal TEXT,
            host TEXT,
            started_at TEXT,
            FOREIGN KEY (computer_id) REFERENCES computers(computer_id)
                ON DELETE CASCADE
        );

        -- Latest top processes of each computer (replaced on every heartbeat)
        CREATE TABLE IF NOT EXISTS process_snapshot (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            computer_id TEXT NOT NULL,
            pid INTEGER NOT NULL,
            process_name TEXT NOT NULL,
            username TEXT,
            cpu_percent REAL NOT NULL,
            memory_percent REAL NOT NULL,
            status TEXT,
            FOREIGN KEY (computer_id) REFERENCES computers(computer_id)
                ON DELETE CASCADE
        );

        -- Latest OS details of each computer, read from /proc by the agent
        -- (replaced on every heartbeat)
        CREATE TABLE IF NOT EXISTS os_snapshot (
            computer_id TEXT PRIMARY KEY,
            kernel TEXT,
            load_1 REAL,
            load_5 REAL,
            load_15 REAL,
            procs_total INTEGER,
            procs_running INTEGER,
            procs_sleeping INTEGER,
            procs_zombie INTEGER,
            procs_other INTEGER,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (computer_id) REFERENCES computers(computer_id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS threshold_settings (
            alert_type TEXT PRIMARY KEY,
            threshold_value REAL NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_history_computer_time
        ON monitoring_history(computer_id, recorded_at);

        CREATE INDEX IF NOT EXISTS idx_alerts_created
        ON alerts(created_at);
        """)
        # Databases made by the older version have no "status" column yet.
        columns = [row["name"] for row in conn.execute("PRAGMA table_info(process_snapshot)")]
        if "status" not in columns:
            conn.execute("ALTER TABLE process_snapshot ADD COLUMN status TEXT")
        for metric, value in DEFAULT_THRESHOLDS.items():
            conn.execute(
                "INSERT OR IGNORE INTO threshold_settings(alert_type, threshold_value) "
                "VALUES (?, ?)",
                (metric, value),
            )


# --------------------------------------------------------------------------
# Saving data (used when a heartbeat arrives)
# --------------------------------------------------------------------------
def upsert_computer(conn, computer_id, computer_name, now, client_ip):
    """Register a new computer, or update an existing one, as ONLINE."""
    conn.execute("""
        INSERT INTO computers
        (computer_id, computer_name, registered_at, last_heartbeat, current_status, last_ip)
        VALUES (?, ?, ?, ?, 'ONLINE', ?)
        ON CONFLICT(computer_id) DO UPDATE SET
            computer_name=excluded.computer_name,
            last_heartbeat=excluded.last_heartbeat,
            current_status='ONLINE',
            last_ip=excluded.last_ip
    """, (computer_id, computer_name, now, now, client_ip))


def add_history(conn, computer_id, now, cpu, ram, disk, uptime):
    conn.execute("""
        INSERT INTO monitoring_history
        (computer_id, recorded_at, cpu_percent, ram_percent, disk_percent, uptime_seconds)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (computer_id, now, cpu, ram, disk, uptime))


def replace_sessions(conn, computer_id, rows):
    """rows = [(username, terminal, host, started_at), ...]"""
    conn.execute("DELETE FROM user_sessions WHERE computer_id=?", (computer_id,))
    conn.executemany("""
        INSERT INTO user_sessions
        (computer_id, username, terminal, host, started_at)
        VALUES (?, ?, ?, ?, ?)
    """, [(computer_id, *row) for row in rows])


def replace_processes(conn, computer_id, rows):
    """rows = [(pid, name, username, cpu_percent, memory_percent, status), ...]"""
    conn.execute("DELETE FROM process_snapshot WHERE computer_id=?", (computer_id,))
    conn.executemany("""
        INSERT INTO process_snapshot
        (computer_id, pid, process_name, username, cpu_percent, memory_percent, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, [(computer_id, *row) for row in rows])


def replace_os_info(conn, computer_id, info, now):
    """Save the latest OS details (load average, process states, kernel).

    info = dict with kernel, load_1, load_5, load_15, procs_total,
           procs_running, procs_sleeping, procs_zombie, procs_other
    """
    conn.execute("""
        INSERT INTO os_snapshot
        (computer_id, kernel, load_1, load_5, load_15, procs_total,
         procs_running, procs_sleeping, procs_zombie, procs_other, updated_at)
        VALUES (:computer_id, :kernel, :load_1, :load_5, :load_15, :procs_total,
                :procs_running, :procs_sleeping, :procs_zombie, :procs_other, :updated_at)
        ON CONFLICT(computer_id) DO UPDATE SET
            kernel=excluded.kernel, load_1=excluded.load_1,
            load_5=excluded.load_5, load_15=excluded.load_15,
            procs_total=excluded.procs_total, procs_running=excluded.procs_running,
            procs_sleeping=excluded.procs_sleeping, procs_zombie=excluded.procs_zombie,
            procs_other=excluded.procs_other, updated_at=excluded.updated_at
    """, {**info, "computer_id": computer_id, "updated_at": now})


def purge_old_history(conn, days):
    """Delete monitoring records older than `days` days. Returns how many were deleted."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    cursor = conn.execute("DELETE FROM monitoring_history WHERE recorded_at < ?", (cutoff,))
    return cursor.rowcount


# --------------------------------------------------------------------------
# Reading data (used by the dashboard API)
# --------------------------------------------------------------------------
def get_computers(conn):
    """Every computer with its latest reading and number of logged-in users."""
    rows = conn.execute("""
        SELECT c.computer_id, c.computer_name, c.registered_at,
               c.last_heartbeat, c.current_status, c.last_ip,
               h.cpu_percent, h.ram_percent, h.disk_percent, h.uptime_seconds,
               (SELECT COUNT(*) FROM user_sessions s
                WHERE s.computer_id = c.computer_id) AS session_count
        FROM computers c
        LEFT JOIN monitoring_history h
          ON h.record_id = (
            SELECT MAX(record_id) FROM monitoring_history
            WHERE computer_id = c.computer_id
          )
        ORDER BY c.computer_name COLLATE NOCASE
    """).fetchall()
    return [dict(row) for row in rows]


def get_history(conn, computer_id, limit):
    if computer_id:
        rows = conn.execute("""
            SELECT record_id, computer_id, recorded_at, cpu_percent,
                   ram_percent, disk_percent, uptime_seconds
            FROM monitoring_history
            WHERE computer_id=?
            ORDER BY record_id DESC LIMIT ?
        """, (computer_id, limit)).fetchall()
    else:
        rows = conn.execute("""
            SELECT record_id, computer_id, recorded_at, cpu_percent,
                   ram_percent, disk_percent, uptime_seconds
            FROM monitoring_history
            ORDER BY record_id DESC LIMIT ?
        """, (limit,)).fetchall()
    return [dict(row) for row in rows]


def get_alerts(conn):
    rows = conn.execute("""
        SELECT a.alert_id, a.computer_id, c.computer_name,
               a.alert_type, a.metric_value, a.threshold_value,
               a.created_at, a.message
        FROM alerts a
        JOIN computers c ON c.computer_id = a.computer_id
        ORDER BY a.alert_id DESC LIMIT 100
    """).fetchall()
    return [dict(row) for row in rows]


def get_sessions(conn):
    """Active user sessions on computers that are currently ONLINE."""
    rows = conn.execute("""
        SELECT c.computer_id, c.computer_name, s.username,
               s.terminal, s.host, s.started_at
        FROM user_sessions s
        JOIN computers c ON c.computer_id = s.computer_id
        WHERE c.current_status = 'ONLINE'
        ORDER BY c.computer_name COLLATE NOCASE, s.username
    """).fetchall()
    return [dict(row) for row in rows]


def get_processes(conn, computer_id):
    """Top CPU-using processes of one computer."""
    rows = conn.execute("""
        SELECT pid, process_name, username, cpu_percent, memory_percent, status
        FROM process_snapshot
        WHERE computer_id = ?
        ORDER BY cpu_percent DESC, memory_percent DESC
    """, (computer_id,)).fetchall()
    return [dict(row) for row in rows]


def get_os_info(conn, computer_id):
    """Latest OS details of one computer, or None if the agent sent none."""
    row = conn.execute(
        "SELECT * FROM os_snapshot WHERE computer_id = ?", (computer_id,)
    ).fetchone()
    return dict(row) if row else None


def get_summary(conn):
    """Counts shown in the cards at the top of the dashboard."""
    rows = conn.execute("""
        SELECT current_status, COUNT(*) AS total
        FROM computers GROUP BY current_status
    """).fetchall()
    counts = {row["current_status"]: row["total"] for row in rows}
    return {
        "total": conn.execute("SELECT COUNT(*) FROM computers").fetchone()[0],
        "online": counts.get("ONLINE", 0),
        "offline": counts.get("OFFLINE", 0),
        "waiting": counts.get("WAITING", 0),
        "alerts": conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0],
    }


# --------------------------------------------------------------------------
# Thresholds and alerts storage (the rules themselves live in monitoring.py)
# --------------------------------------------------------------------------
def get_threshold_map(conn):
    thresholds = DEFAULT_THRESHOLDS.copy()
    rows = conn.execute(
        "SELECT alert_type, threshold_value FROM threshold_settings"
    ).fetchall()
    for row in rows:
        thresholds[row["alert_type"]] = float(row["threshold_value"])
    return thresholds


def save_thresholds(conn, updates):
    for metric, value in updates.items():
        conn.execute("""
            INSERT INTO threshold_settings(alert_type, threshold_value)
            VALUES (?, ?)
            ON CONFLICT(alert_type) DO UPDATE SET threshold_value=excluded.threshold_value
        """, (metric, value))


def get_last_alert_time(conn, computer_id, metric):
    row = conn.execute("""
        SELECT created_at FROM alerts
        WHERE computer_id=? AND alert_type=?
        ORDER BY alert_id DESC LIMIT 1
    """, (computer_id, metric)).fetchone()
    return row["created_at"] if row else None


def insert_alert(conn, computer_id, metric, value, threshold, message):
    conn.execute("""
        INSERT INTO alerts
        (computer_id, alert_type, metric_value, threshold_value, created_at, message)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (computer_id, metric, value, threshold, utc_now(), message))


# --------------------------------------------------------------------------
# Computer status helpers (used by the OFFLINE detection in monitoring.py)
# --------------------------------------------------------------------------
def get_computers_not_offline(conn):
    rows = conn.execute("""
        SELECT computer_id, last_heartbeat FROM computers
        WHERE current_status != 'OFFLINE'
    """).fetchall()
    return [dict(row) for row in rows]


def mark_offline(conn, computer_id):
    conn.execute(
        "UPDATE computers SET current_status='OFFLINE' WHERE computer_id=?",
        (computer_id,),
    )


# --------------------------------------------------------------------------
# Laboratory usage report
# --------------------------------------------------------------------------
REPORT_CSV_COLUMNS = [
    "computer_name", "computer_id", "current_status", "samples",
    "approx_active_minutes", "avg_cpu", "max_cpu", "avg_ram", "max_ram",
    "avg_disk", "alert_count", "first_seen", "last_seen",
]


def build_usage_report(conn):
    """One summary row per computer, calculated from monitoring_history."""
    rows = conn.execute("""
        SELECT c.computer_id, c.computer_name, c.current_status,
               COUNT(h.record_id)              AS samples,
               ROUND(AVG(h.cpu_percent), 1)    AS avg_cpu,
               ROUND(MAX(h.cpu_percent), 1)    AS max_cpu,
               ROUND(AVG(h.ram_percent), 1)    AS avg_ram,
               ROUND(MAX(h.ram_percent), 1)    AS max_ram,
               ROUND(AVG(h.disk_percent), 1)   AS avg_disk,
               MIN(h.recorded_at)              AS first_seen,
               MAX(h.recorded_at)              AS last_seen,
               (SELECT COUNT(*) FROM alerts a
                WHERE a.computer_id = c.computer_id) AS alert_count
        FROM computers c
        LEFT JOIN monitoring_history h ON h.computer_id = c.computer_id
        GROUP BY c.computer_id
        ORDER BY c.computer_name COLLATE NOCASE
    """).fetchall()
    report = []
    for row in rows:
        item = dict(row)
        # Every heartbeat is roughly one interval of active time (an estimate).
        item["approx_active_minutes"] = round(
            item["samples"] * DEFAULT_HEARTBEAT_INTERVAL_SECONDS / 60, 1
        )
        report.append(item)
    return report


def report_to_csv(report):
    """Turn the usage report into CSV text for download."""
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=REPORT_CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(report)
    return output.getvalue()
