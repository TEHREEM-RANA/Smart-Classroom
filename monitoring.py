"""Monitoring and alert engine.

This file contains the RULES of the project:
  1. OFFLINE detection  - a computer with no heartbeat for
                          HEARTBEAT_TIMEOUT_SECONDS (30 s) becomes OFFLINE.
  2. Thresholds         - the CPU / RAM / disk limits set by the administrator.
  3. Alerts             - an alert is created when a limit is crossed, and the
                          same alert is not repeated for 5 minutes.

It decides WHAT should happen; the SQL itself is in database.py.
"""
from datetime import datetime, timezone

import database
from config import HEARTBEAT_TIMEOUT_SECONDS, DEFAULT_THRESHOLDS

METRICS = ("cpu", "ram", "disk")
ALERT_COOLDOWN_SECONDS = 300  # do not repeat the same alert for 5 minutes


# --------------------------------------------------------------------------
# 1. OFFLINE detection
# --------------------------------------------------------------------------
def refresh_offline_statuses(conn):
    """Mark every computer OFFLINE whose last heartbeat is too old."""
    now = datetime.now(timezone.utc)
    for computer in database.get_computers_not_offline(conn):
        if not computer["last_heartbeat"]:
            continue
        try:
            last_seen = datetime.fromisoformat(computer["last_heartbeat"])
            age = (now - last_seen).total_seconds()
        except Exception:
            age = HEARTBEAT_TIMEOUT_SECONDS + 1
        if age > HEARTBEAT_TIMEOUT_SECONDS:
            database.mark_offline(conn, computer["computer_id"])


# --------------------------------------------------------------------------
# 2. Thresholds
# --------------------------------------------------------------------------
def get_thresholds(conn):
    return database.get_threshold_map(conn)


def parse_threshold_updates(data):
    """Validate the thresholds sent from the dashboard.

    Returns (updates, error). If error is not None, the input was invalid.
    """
    updates = {}
    for metric in METRICS:
        if metric in data:
            try:
                value = float(data[metric])
            except (TypeError, ValueError):
                return None, f"Invalid {metric} threshold"
            if value < 1 or value > 100:
                return None, f"{metric} threshold must be between 1 and 100"
            updates[metric] = value
    if not updates:
        return None, "No threshold values supplied"
    return updates, None


def update_thresholds(conn, updates):
    database.save_thresholds(conn, updates)
    return get_thresholds(conn)


# --------------------------------------------------------------------------
# 3. Alerts
# --------------------------------------------------------------------------
def _cooldown_finished(conn, computer_id, metric):
    """True if no alert of this type was created in the last 5 minutes."""
    last = database.get_last_alert_time(conn, computer_id, metric)
    if not last:
        return True
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds()
        return age >= ALERT_COOLDOWN_SECONDS
    except Exception:
        return True


def evaluate_alerts(conn, computer_id, metrics):
    """Compare a new reading with the thresholds and create alerts.

    metrics = {"cpu_percent": .., "ram_percent": .., "disk_percent": ..}
    """
    thresholds = database.get_threshold_map(conn)
    for metric in METRICS:
        value = float(metrics[f"{metric}_percent"])
        threshold = thresholds.get(metric, DEFAULT_THRESHOLDS[metric])
        if value >= threshold and _cooldown_finished(conn, computer_id, metric):
            database.insert_alert(
                conn, computer_id, metric, value, threshold,
                f"{metric.upper()} usage is {value:.1f}% (threshold: {threshold:.1f}%).",
            )
