"""Flask web server and REST API.

This file receives data from the agents (heartbeat), checks the API token,
validates the data, and sends data to the dashboard. It does not contain
SQL (see database.py) or the OFFLINE/alert rules (see monitoring.py).
"""
import hmac
import math
import time
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, Response, jsonify, render_template, request

import database
import monitoring
from config import (
    API_TOKEN,
    DEFAULT_API_TOKEN,
    HEARTBEAT_TIMEOUT_SECONDS,
    HISTORY_RETENTION_DAYS,
    SERVER_HOST,
    SERVER_PORT,
)

app = Flask(__name__)
app.json.sort_keys = False   # keep JSON keys in the order we wrote them

PURGE_EVERY_SECONDS = 3600   # delete old history at most once per hour
_last_purge = 0.0


# --------------------------------------------------------------------------
# Security and data validation
# --------------------------------------------------------------------------
def require_agent_token(func):
    """Only agents that send the correct X-API-TOKEN header are accepted."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        supplied = request.headers.get("X-API-TOKEN", "")
        # compare_digest takes the same time for a right or wrong token, so an
        # attacker cannot guess the token letter by letter from the timing.
        if not API_TOKEN or not hmac.compare_digest(
            supplied.encode("utf-8"), API_TOKEN.encode("utf-8")
        ):
            return jsonify({"error": "Unauthorized agent"}), 401
        return func(*args, **kwargs)
    return wrapper


def clean_identifier(value):
    value = str(value or "").strip()
    if not value or len(value) > 100:
        return None
    return value


def clean_sessions(raw):
    """Validate the list of logged-in users sent by an agent."""
    rows = []
    if not isinstance(raw, list):
        return rows
    for item in raw[:20]:
        if not isinstance(item, dict):
            continue
        username = clean_identifier(item.get("username"))
        if not username:
            continue
        try:
            started = datetime.fromtimestamp(
                int(item.get("started")), timezone.utc
            ).isoformat(timespec="seconds")
        except (TypeError, ValueError, OverflowError, OSError):
            started = None
        rows.append((
            username,
            str(item.get("terminal") or "")[:50],
            str(item.get("host") or "")[:100],
            started,
        ))
    return rows


def clean_processes(raw):
    """Validate the list of top processes sent by an agent."""
    rows = []
    if not isinstance(raw, list):
        return rows
    for item in raw[:10]:
        if not isinstance(item, dict):
            continue
        try:
            pid = int(item["pid"])
            cpu = min(max(float(item["cpu_percent"]), 0.0), 100.0)
            mem = min(max(float(item["memory_percent"]), 0.0), 100.0)
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(cpu) and math.isfinite(mem)):
            continue
        rows.append((
            pid,
            str(item.get("name") or "unknown")[:100],
            str(item.get("username") or "unknown")[:50],
            cpu,
            mem,
            str(item.get("status") or "unknown")[:20],
        ))
    return rows


def clean_os_info(raw):
    """Validate the /proc details sent by an agent. Returns a dict or None."""
    if not isinstance(raw, dict):
        return None
    load = raw.get("load") if isinstance(raw.get("load"), dict) else {}
    states = raw.get("process_states") if isinstance(raw.get("process_states"), dict) else {}

    def number(value, as_int=False):
        try:
            number_value = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number_value) or number_value < 0 or number_value > 1_000_000:
            return None
        return int(number_value) if as_int else round(number_value, 2)

    total = number(states.get("total"), True) or 0
    running = number(states.get("running"), True) or 0
    sleeping = number(states.get("sleeping"), True) or 0
    zombie = number(states.get("zombie"), True) or 0
    return {
        "kernel": str(raw.get("kernel") or "")[:100] or None,
        "load_1": number(load.get("load_1")),
        "load_5": number(load.get("load_5")),
        "load_15": number(load.get("load_15")),
        "procs_total": total,
        "procs_running": running,
        "procs_sleeping": sleeping,
        "procs_zombie": zombie,
        "procs_other": max(0, total - running - sleeping - zombie),
    }


def purge_history_if_due(conn):
    """Delete old monitoring records, but only once per hour."""
    global _last_purge
    if time.time() - _last_purge < PURGE_EVERY_SECONDS:
        return
    _last_purge = time.time()
    database.purge_old_history(conn, HISTORY_RETENTION_DAYS)


# --------------------------------------------------------------------------
# Pages and heartbeat
# --------------------------------------------------------------------------
@app.get("/")
def dashboard():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "time": database.utc_now()})


@app.post("/api/heartbeat")
@require_agent_token
def heartbeat():
    data = request.get_json(silent=True) or {}

    computer_id = clean_identifier(data.get("computer_id"))
    computer_name = clean_identifier(data.get("computer_name"))
    if not computer_id or not computer_name:
        return jsonify({"error": "computer_id and computer_name are required"}), 400

    try:
        cpu = float(data["cpu_percent"])
        ram = float(data["ram_percent"])
        disk = float(data["disk_percent"])
        uptime = int(data["uptime_seconds"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Invalid or missing monitoring metrics"}), 400

    # math.isfinite also rejects NaN and infinity, which pass normal < > checks.
    if not all(math.isfinite(value) for value in (cpu, ram, disk)):
        return jsonify({"error": "Metrics must be real numbers"}), 400
    if any(value < 0 or value > 100 for value in (cpu, ram, disk)) or uptime < 0:
        return jsonify({"error": "Metrics are outside valid ranges"}), 400

    now = database.utc_now()
    # Use the real connection address. The X-Forwarded-For header can be faked by the sender.
    client_ip = request.remote_addr

    with database.get_db() as conn:
        database.upsert_computer(conn, computer_id, computer_name, now, client_ip)
        database.add_history(conn, computer_id, now, cpu, ram, disk, uptime)

        monitoring.evaluate_alerts(conn, computer_id, {
            "cpu_percent": cpu,
            "ram_percent": ram,
            "disk_percent": disk,
        })

        # Older agents do not send these fields, so only replace when present.
        if "sessions" in data:
            database.replace_sessions(conn, computer_id, clean_sessions(data["sessions"]))
        if "processes" in data:
            database.replace_processes(conn, computer_id, clean_processes(data["processes"]))
        os_details = clean_os_info(data.get("os_info"))
        if os_details:
            database.replace_os_info(conn, computer_id, os_details, now)

        purge_history_if_due(conn)

    return jsonify({"message": "Heartbeat received", "computer_id": computer_id}), 200


# --------------------------------------------------------------------------
# API used by the dashboard
# --------------------------------------------------------------------------
@app.get("/api/computers")
def computers():
    with database.get_db() as conn:
        monitoring.refresh_offline_statuses(conn)
        return jsonify(database.get_computers(conn))


@app.get("/api/history")
def history():
    computer_id = request.args.get("computer_id", "").strip()
    limit = request.args.get("limit", "100")
    try:
        limit = max(1, min(int(limit), 500))
    except ValueError:
        limit = 100
    with database.get_db() as conn:
        return jsonify(database.get_history(conn, computer_id, limit))


@app.get("/api/alerts")
def alerts():
    with database.get_db() as conn:
        return jsonify(database.get_alerts(conn))


@app.get("/api/sessions")
def sessions():
    with database.get_db() as conn:
        monitoring.refresh_offline_statuses(conn)
        return jsonify(database.get_sessions(conn))


@app.get("/api/processes")
def processes():
    computer_id = request.args.get("computer_id", "").strip()
    if not computer_id:
        return jsonify([])
    with database.get_db() as conn:
        return jsonify(database.get_processes(conn, computer_id))


@app.get("/api/os_info")
def os_info_route():
    computer_id = request.args.get("computer_id", "").strip()
    if not computer_id:
        return jsonify({})
    with database.get_db() as conn:
        return jsonify(database.get_os_info(conn, computer_id) or {})


@app.get("/api/report")
def report():
    with database.get_db() as conn:
        monitoring.refresh_offline_statuses(conn)
        return jsonify(database.build_usage_report(conn))


@app.get("/api/report.csv")
def report_csv():
    with database.get_db() as conn:
        monitoring.refresh_offline_statuses(conn)
        data = database.build_usage_report(conn)
    return Response(
        database.report_to_csv(data),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=lab_usage_report.csv"},
    )


@app.get("/api/thresholds")
def thresholds():
    with database.get_db() as conn:
        return jsonify(monitoring.get_thresholds(conn))


@app.post("/api/thresholds")
def update_thresholds():
    data = request.get_json(silent=True) or {}
    updates, error = monitoring.parse_threshold_updates(data)
    if error:
        return jsonify({"error": error}), 400
    with database.get_db() as conn:
        new_values = monitoring.update_thresholds(conn, updates)
    return jsonify({"message": "Thresholds updated", "thresholds": new_values})


@app.get("/api/summary")
def summary():
    with database.get_db() as conn:
        monitoring.refresh_offline_statuses(conn)
        return jsonify(database.get_summary(conn))


if __name__ == "__main__":
    database.init_db()
    if not API_TOKEN:
        raise SystemExit("SCM_API_TOKEN is empty. Set a token before starting the server.")
    if API_TOKEN == DEFAULT_API_TOKEN:
        print("WARNING: you are using the default API token. Anyone on the network can")
        print('         send fake data. Set your own:  export SCM_API_TOKEN="long-random-text"')
    print(f"Smart Classroom server starting on http://{SERVER_HOST}:{SERVER_PORT}")
    print(f"Heartbeat timeout: {HEARTBEAT_TIMEOUT_SECONDS} seconds | "
          f"History kept for {HISTORY_RETENTION_DAYS} days")
    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=False)
