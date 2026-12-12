"""Shared project configuration (used by the server).

Every value can be changed with an environment variable, so no code edit is needed.
"""
import os

# Server address. 0.0.0.0 means "accept connections from other computers on the LAN".
# Use 127.0.0.1 if you only want to test on one computer.
SERVER_HOST = os.getenv("SCM_SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("SCM_SERVER_PORT", "5000"))

# Shared secret between the server and every agent.
# Set your own value:  export SCM_API_TOKEN="a-long-random-text"
DEFAULT_API_TOKEN = "change-this-demo-token"
API_TOKEN = os.getenv("SCM_API_TOKEN", DEFAULT_API_TOKEN)

HEARTBEAT_TIMEOUT_SECONDS = int(os.getenv("SCM_HEARTBEAT_TIMEOUT", "30"))
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = int(os.getenv("SCM_HEARTBEAT_INTERVAL", "10"))

# Old monitoring records are deleted after this many days, so the database
# does not grow forever (one record is saved every 10 seconds per computer).
HISTORY_RETENTION_DAYS = int(os.getenv("SCM_HISTORY_DAYS", "7"))

# Demo-friendly thresholds. Adjust them from the dashboard.
DEFAULT_THRESHOLDS = {
    "cpu": 80.0,
    "ram": 85.0,
    "disk": 90.0,
}
