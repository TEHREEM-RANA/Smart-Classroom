# Smart Classroom Computer Manager

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL%20mode-003B57?logo=sqlite&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-Ubuntu%20%2F%20WSL-FCC624?logo=linux&logoColor=black)

## Repository Overview
This repository contains my **Operating Systems (Linux Lab)** course project: a lightweight monitoring system for university computer labs that run Linux.

A small Python **agent** runs on every lab computer. About every 10 seconds it reads the health of the computer from the Linux kernel (CPU, RAM, disk, uptime, logged-in users, top processes, and details from the `/proc` file system) and sends it to a central **Flask server**. The server checks the data, saves it in an **SQLite** database, and applies simple rules: a computer becomes **OFFLINE** if it stops reporting for 30 seconds, and an **alert** is created when CPU, RAM or disk use crosses a limit. The administrator watches everything on a **web dashboard** that refreshes by itself every 5 seconds.

## Purpose of This Project
* **Direct Kernel Reading:** Read the kernel version, load averages, memory use and process states straight from `/proc`, the same files used by `top`, `ps`, `free` and `uptime`.
* **Process & Session Monitoring:** Show the busiest processes with their state (running, sleeping, zombie) and the logged-in users, like the `top` and `who` commands, but for many computers on one page.
* **Client-Server Design:** Build a small HTTP + JSON telemetry system where many agents write and one dashboard reads at the same time.
* **Alerting & Reporting:** Detect offline computers, raise threshold alerts with a 5-minute cooldown, and export a laboratory usage report as CSV.
* **Secure Coding Practice:** Use a token for agents, strict checking of all incoming data, parameterised SQL and escaped output.

## Course Details
* **University:** University of Karachi – UBIT (Department of Computer Science)
* **Course Name:** Operating Systems (Linux Lab)
* **Course Code:** SE-458
* **Semester:** 4th Semester (BSSE), Session 2025 – 2028
* **Instructor:** Ms Nazish Imran

## Project Progress Tracker

| Module / Feature | Key Concepts & Operations Covered | Status |
| :--- | :--- | :--- |
| **Monitoring Agent** | Heartbeat loop every 10 s, CPU / RAM / disk / uptime with `psutil`, retry when the server is down | ✅ Completed |
| **Linux `/proc` Reader** | `/proc/loadavg`, `/proc/meminfo`, `/proc/version`, `/proc/<pid>/stat`, process state letters R, S, D, Z, T, I | ✅ Completed |
| **Process & Session Tracking** | Two-pass CPU sampling per process, top 5 processes, login sessions from `utmp` with a WSL fallback | ✅ Completed |
| **REST API Server** | Flask routes, `X-API-TOKEN` check with `hmac.compare_digest`, validation of every field, NaN and range checks | ✅ Completed |
| **Database Layer** | 7 SQLite tables, foreign keys with `ON DELETE CASCADE`, WAL mode, upsert, automatic cleanup of old history | ✅ Completed |
| **Rule Engine** | OFFLINE detection (30 s), threshold validation (1–100), alerts with a 5-minute cooldown | ✅ Completed |
| **Admin Dashboard** | HTML / CSS / JavaScript, auto-refresh every 5 s, state badges, red zombie card, XSS-safe output | ✅ Completed |
| **Usage Report** | Per-computer averages, peaks, alert counts, approximate active time, CSV download | ✅ Completed |
| **OS Demo Mode** | `python3 agent.py --demo` prints `/proc` values next to `psutil` values, no server needed | ✅ Completed |

## How It Works

```text
 Lab computer 1                       Administrator computer
+----------------+   heartbeat        +-----------------------------+
| agent.py       | -----------------> | server.py  (Flask, REST API)|
| os_info.py     |   every 10 sec     |   |-> monitoring.py (rules) |
| (reads /proc)  |   (HTTP + token)   |   |-> database.py (SQLite)  |
+----------------+                    +--------------+--------------+
 Lab computer 2 ...                                   |
                                                      v
                                          Browser dashboard (index.html)
```

1. The agent reads the health of its computer and sends it to the server as a **heartbeat**.
2. The server checks the secret token and every field of the data, then saves it in the database.
3. `monitoring.py` marks a computer OFFLINE if no heartbeat arrives for 30 seconds, and creates alerts.
4. The dashboard asks the API for the data every 5 seconds and shows it.

## Operating System Concepts Used

| Feature in the project | Linux / OS idea | Where in the code |
| :--- | :--- | :--- |
| CPU, RAM, uptime | Kernel statistics in `/proc/stat`, `/proc/meminfo`, `/proc/uptime` | `agent.py`, `os_info.py` |
| Load average (1, 5, 15 min) | `/proc/loadavg`, the same numbers as the `uptime` command | `os_info.py` |
| Top processes | Process table, `/proc/<pid>/`, the `top` and `ps` commands | `agent.py` |
| Process states (R, S, D, Z, T) | `/proc/<pid>/stat`, life cycle of a process (running, sleeping, zombie) | `os_info.py` |
| Logged-in users | Login records (`utmp`), the `who` command | `agent.py` |
| Heartbeat and OFFLINE timeout | Failure detection in client-server systems | `monitoring.py` |
| Many agents at the same time | Concurrency: Flask handles requests in threads, SQLite WAL lets the dashboard read while an agent writes | `server.py`, `database.py` |
| Token check | Access control and authentication | `server.py` |

> **Important idea:** `/proc` is a *virtual* file system. Its files are not stored on the disk. The kernel creates them when you read them, so reading `/proc/loadavg` is like asking the kernel a question.

## Screenshots

**Dashboard overview**
![Dashboard overview](docs/screenshots/01-dashboard-overview.png)

**Alert limits and recent alerts**
![Alerts and thresholds](docs/screenshots/02-alerts-and-thresholds.png)

**Active user sessions and top processes with their state**
![Sessions and processes](docs/screenshots/03-sessions-and-processes.png)

**Operating system details read from `/proc` (a zombie process is shown in red)**
![OS details](docs/screenshots/04-os-details-zombie.png)

**Laboratory usage report**
![Usage report](docs/screenshots/05-usage-report.png)

**Agent console**
![Agent console](docs/screenshots/06-agent-console.png)

**OS demo mode (`python3 agent.py --demo`)**
![OS demo](docs/screenshots/07-os-demo.png)

## Repository Structure

```text
smart-classroom-computer-manager/
├── README.md
├── requirements.txt
├── .gitignore
├── server.py            # Flask server, API routes, token check, data validation
├── database.py          # All SQL: tables, saving, reading, usage report, CSV
├── monitoring.py        # OFFLINE detection, thresholds, alerts
├── config.py            # Server settings (environment variables)
├── agent.py             # Client agent: metrics, sessions, processes, heartbeat, --demo
├── agent_config.py      # Agent settings (server address, token)
├── os_info.py           # Reads Linux /proc: load average, process states, kernel
├── templates/
│   └── index.html       # Dashboard page
├── static/
│   ├── app.js           # Loads data every 5 seconds and fills the page
│   └── style.css        # Dashboard styles
└── docs/
    └── screenshots/     # Screenshots used in this README
```

## Getting Started

### Requirements
* Python 3.10 or newer
* Ubuntu / Linux (WSL on Windows also works). The agent also starts on Windows and macOS, but the `/proc` details are empty there.
* All computers on the same trusted local network

### 1. Get the code and install the libraries

```bash
git clone https://github.com/<your-username>/smart-classroom-computer-manager.git
cd smart-classroom-computer-manager
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> Without a virtual environment on a new Ubuntu, use `pip3 install --user --break-system-packages -r requirements.txt` and start the programs with `python3`.

### 2. Start the server (administrator computer)

```bash
export SCM_API_TOKEN="put-a-long-random-text-here"
python server.py
```

Open the dashboard at `http://127.0.0.1:5000`. If you do not set a token, the server uses a default one and prints a warning.

### 3. Start the agent (every lab computer)

Copy `agent.py`, `agent_config.py` and `os_info.py` to the lab computer, install `psutil` and `requests`, then run:

```bash
export SCM_SERVER_URL="http://192.168.1.10:5000"   # IP address of the server
export SCM_API_TOKEN="put-a-long-random-text-here" # same token as the server
python agent.py
```

The agent prints one line about every 10 seconds:

```text
Sent | CPU 0.0% | RAM 14.8% | Disk 0.2% | Load 0.12 | Users: tehreem_rana
```

To test on one computer, use two terminals, one for the server and one for the agent, with `SCM_SERVER_URL="http://127.0.0.1:5000"`.

### 4. Try the OS demo (no server needed)

```bash
python agent.py --demo
```

It prints the kernel version, the load average, memory from `/proc/meminfo` and from `psutil` (they match, because `psutil` reads the same file), the process states, the top 5 processes and the logged-in users. You can compare it with the Linux commands:

```bash
cat /proc/loadavg           # load average
uptime                      # shows the same load average
free -m                     # memory
ps -eo pid,stat,comm | head # process states
who                         # logged-in users
```

### 5. Quick feature tests

| Test | How | Expected result |
| :--- | :--- | :--- |
| OFFLINE detection | Stop the agent with `Ctrl+C` and wait 30 seconds | The computer changes to **OFFLINE** |
| Alert and cooldown | Set the CPU limit to 5 in the dashboard and run `yes > /dev/null &` | An alert appears and is not repeated for 5 minutes. Stop it with `pkill yes` |
| Wrong token | `curl -i -X POST localhost:5000/api/heartbeat -H "Content-Type: application/json" -d '{}'` | `401 UNAUTHORIZED` |
| Zombie process | `python3 -c "import os,time; pid=os.fork(); os._exit(0) if pid==0 else time.sleep(90)" &` | The zombie card on the dashboard shows 1 in red |
| CSV report | Click **Download CSV** in the dashboard | `lab_usage_report.csv` is downloaded |

## Configuration

All settings can be changed with environment variables, so no code edit is needed.

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `SCM_API_TOKEN` | `change-this-demo-token` | Secret shared by the server and all agents |
| `SCM_SERVER_HOST` | `0.0.0.0` | Address the server listens on (`127.0.0.1` = this computer only) |
| `SCM_SERVER_PORT` | `5000` | Server port |
| `SCM_HEARTBEAT_TIMEOUT` | `30` | Seconds without a heartbeat before a computer is OFFLINE |
| `SCM_HEARTBEAT_INTERVAL` | `10` | Interval used for the approximate active time in the report |
| `SCM_HISTORY_DAYS` | `7` | Days to keep the monitoring history |
| `SCM_SERVER_URL` | `http://192.168.1.10:5000` | (agent) Address of the server |

## REST API

| Method | Route | Token | Purpose |
| :--- | :--- | :---: | :--- |
| POST | `/api/heartbeat` | Yes | Agent sends its data |
| GET | `/api/health` | No | Simple check that the server is running |
| GET | `/api/summary` | No | Counts for the cards: total, online, offline, alerts |
| GET | `/api/computers` | No | All computers with the latest reading |
| GET | `/api/history?computer_id=&limit=` | No | Saved readings (up to 500) |
| GET | `/api/alerts` | No | Recent alerts |
| GET | `/api/sessions` | No | Logged-in users on ONLINE computers |
| GET | `/api/processes?computer_id=` | No | Top processes with their state |
| GET | `/api/os_info?computer_id=` | No | Kernel, load average, process state counts |
| GET | `/api/report` and `/api/report.csv` | No | Usage report as JSON or CSV |
| GET / POST | `/api/thresholds` | No | Read or change the alert limits |

## Database

The SQLite file `smart_classroom.db` is created automatically. It has 7 tables: `computers`, `monitoring_history`, `alerts`, `user_sessions`, `process_snapshot`, `os_snapshot` and `threshold_settings`. The four tables that belong to a computer use `ON DELETE CASCADE`. Monitoring history older than 7 days is deleted automatically (at most once per hour).

## Security Notes
* Agents must send the correct token. The server compares it in constant time (`hmac.compare_digest`).
* All data from agents is checked: types, ranges, text length, and NaN or infinite numbers are rejected.
* All SQL values use `?` placeholders, so SQL injection is not possible.
* The dashboard escapes every value from the API before showing it, which prevents XSS.
* The server saves the real connection address and ignores the `X-Forwarded-For` header, because that header can be faked.
* The dashboard has **no login**, and the token is a shared secret over plain HTTP. Use the project only on a trusted network. Flask's built-in server is for demos and should not be placed on the internet.

## Limitations and Future Work
* Add a login page for the administrator and HTTPS between the agents and the server.
* Use a separate key for each computer. The computer ID is made from the MAC address, so on WSL it can change after a restart and the same laptop may appear more than once.
* Send e-mail or messenger alerts. The rules are in `monitoring.py` and the SQL is in `database.py`, so this change would not touch the database code.
* Add charts of the history and more checks, such as the number of zombie or disk-wait processes.

## License
This repository is for educational purposes only. The code is written for learning and academic documentation. Monitor only computers where you have permission from the lab administrator. The system collects health data only. It does not collect personal files, passwords, keystrokes, screenshots or webcam data.

## Maintainer
**Name:** Tehreem Rana  
**Program:** BS Software Engineering (BSSE) – Batch 2025  
**LinkedIn:** [https://www.linkedin.com/in/tehreem22/](https://www.linkedin.com/in/tehreem22/)

## Notes
* Built and tested on Ubuntu 26.04 LTS running in WSL2, with Python 3.14, Flask 3.1, psutil 7.2 and requests 2.32.
* Feel free to explore the code and give it a ⭐ if you like it!
