"""Monitoring agent. It runs on every lab computer.

Every few seconds it reads the health of this computer (CPU, RAM, disk,
uptime, logged-in users, top processes and Linux /proc details) and sends it
to the server as a "heartbeat".

Run normally:        python agent.py
Run the OS demo:     python agent.py --demo     (prints values once, no server needed)
"""
import getpass
import platform
import socket
import sys
import time
import uuid

import psutil
import requests

import os_info
from agent_config import SERVER_URL, API_TOKEN, HEARTBEAT_INTERVAL_SECONDS

# A stable ID is derived from the machine's MAC address.
# For an academic LAN demo this is sufficient; a production system should
# provision unique IDs and credentials securely.
COMPUTER_ID = str(uuid.getnode())
COMPUTER_NAME = socket.gethostname()
ENDPOINT = SERVER_URL.rstrip("/") + "/api/heartbeat"

AGENT_STARTED_AT = int(time.time())
CPU_COUNT = psutil.cpu_count() or 1
TOP_PROCESS_LIMIT = 5


def prime_process_cpu():
    """OS concept: process monitoring.

    psutil can only measure a process's CPU usage *between two calls*.
    This first call just starts the measurement for every running process.
    """
    for proc in psutil.process_iter():
        try:
            proc.cpu_percent(None)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass


def collect_top_processes():
    """Return the processes using the most CPU right now (like `top` / `ps`)."""
    rows = []
    for proc in psutil.process_iter(["pid", "name", "username", "memory_percent", "status"]):
        try:
            cpu = proc.cpu_percent(None) / CPU_COUNT  # normalise to 0-100 %
            info = proc.info
            rows.append({
                "pid": info["pid"],
                "name": info["name"] or "unknown",
                "username": info["username"] or "unknown",
                "cpu_percent": round(min(max(cpu, 0.0), 100.0), 1),
                "memory_percent": round(min(max(info["memory_percent"] or 0.0, 0.0), 100.0), 1),
                # Process state: running, sleeping, disk-sleep, zombie, stopped ...
                "status": info["status"] or "unknown",
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    rows.sort(key=lambda r: (r["cpu_percent"], r["memory_percent"]), reverse=True)
    return rows[:TOP_PROCESS_LIMIT]


def collect_sessions():
    """OS concept: user management / active login sessions (like `who`)."""
    sessions = []
    try:
        for user in psutil.users():
            sessions.append({
                "username": user.name,
                "terminal": user.terminal or "",
                "host": user.host or "",
                "started": int(user.started),
            })
    except Exception:
        pass

    # Some systems (for example WSL) keep no login records, so `who` is empty.
    # In that case report the user that is running this agent.
    if not sessions:
        sessions.append({
            "username": getpass.getuser(),
            "terminal": "agent-user",
            "host": "",
            "started": AGENT_STARTED_AT,
        })
    return sessions


def collect_metrics():
    prime_process_cpu()
    # psutil.cpu_percent(interval=1) samples CPU over one second.
    # That same second is also used to measure per-process CPU.
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory().percent
    disk = psutil.disk_usage("/").percent
    uptime = int(time.time() - psutil.boot_time())

    return {
        "computer_id": COMPUTER_ID,
        "computer_name": COMPUTER_NAME,
        "platform": platform.platform(),
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(ram, 1),
        "disk_percent": round(disk, 1),
        "uptime_seconds": uptime,
        "sessions": collect_sessions(),
        "processes": collect_top_processes(),
        # Details read directly from /proc (None on Windows / macOS).
        "os_info": os_info.collect_os_info(),
    }


def main():
    print(f"Monitoring agent started for {COMPUTER_NAME} ({COMPUTER_ID})")
    print(f"Sending heartbeats to {ENDPOINT}")
    headers = {"X-API-TOKEN": API_TOKEN}

    while True:
        try:
            payload = collect_metrics()
            response = requests.post(
                ENDPOINT,
                json=payload,
                headers=headers,
                timeout=5,
            )
            response.raise_for_status()
            users = ", ".join(s["username"] for s in payload["sessions"])
            load = (payload["os_info"] or {}).get("load") or {}
            load_text = f" | Load {load['load_1']}" if load else ""
            print(
                f"Sent | CPU {payload['cpu_percent']}% | "
                f"RAM {payload['ram_percent']}% | "
                f"Disk {payload['disk_percent']}%{load_text} | "
                f"Users: {users}"
            )
        except requests.RequestException as exc:
            print(f"Server connection failed: {exc}")
        except Exception as exc:
            print(f"Agent error: {exc}")

        time.sleep(max(3, HEARTBEAT_INTERVAL_SECONDS))


def demo():
    """OS demo for the viva: show the same numbers from /proc and from psutil."""
    print("=== OS DEMO: reading the Linux /proc file system ===\n")
    if not os_info.proc_available():
        print("This computer has no /proc (it is not Linux). Run this on Ubuntu.")
        return
    print("Kernel version        :", os_info.read_kernel_version())
    print("Load average (/proc/loadavg):", os_info.read_loadavg())
    print("RAM used % from /proc/meminfo:", os_info.read_meminfo_percent())
    print("RAM used % from psutil        :", psutil.virtual_memory().percent)
    print("  (psutil reads the same /proc/meminfo file, so the numbers are close)")
    print("Process states (/proc/<pid>/stat):", os_info.count_process_states())
    print("\nTop 5 processes by CPU:")
    prime_process_cpu()
    time.sleep(1)
    for p in collect_top_processes():
        print(f"  PID {p['pid']:>6}  {p['name']:<20} state={p['status']:<10} "
              f"CPU {p['cpu_percent']}%  RAM {p['memory_percent']}%")
    print("\nLogged-in users (like `who`):")
    for s in collect_sessions():
        print(f"  {s['username']} on {s['terminal'] or '-'}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        main()
