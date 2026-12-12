"""Settings for the client agent. Edit these on every client computer.

You can also use environment variables instead of editing this file:
    export SCM_SERVER_URL="http://192.168.1.10:5000"
    export SCM_API_TOKEN="your-own-long-token"
"""
import os

SERVER_URL = os.getenv("SCM_SERVER_URL", "http://192.168.1.10:5000")  # administrator PC's LAN IP
API_TOKEN = os.getenv("SCM_API_TOKEN", "change-this-demo-token")      # must match the server token
HEARTBEAT_INTERVAL_SECONDS = 10
