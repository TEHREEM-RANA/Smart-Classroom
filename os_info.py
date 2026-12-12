"""Reads OS information straight from the Linux /proc file system.

/proc is a "virtual" file system. The files in it are not stored on the disk.
The Linux kernel creates them on the fly, so reading a file in /proc is a
simple way to ask the kernel a question. Tools such as `top`, `ps`, `free`
and `uptime` all read these same files.

    /proc/loadavg        -> load average (what `uptime` shows)
    /proc/meminfo        -> memory numbers (what `free` shows)
    /proc/<pid>/stat     -> state of one process (what `ps` shows)
    /proc/version        -> kernel version (what `uname -a` shows)

On systems without /proc (Windows, macOS) every function returns None, so
the agent still works there.
"""
import os

PROC = "/proc"

# Process state letters used by the Linux kernel.
STATE_NAMES = {
    "R": "running",
    "S": "sleeping",
    "D": "disk-wait",   # uninterruptible sleep, usually waiting for disk I/O
    "Z": "zombie",      # finished, but the parent has not collected it yet
    "T": "stopped",
    "t": "stopped",
    "I": "idle",        # idle kernel thread
}


def proc_available():
    """True when this computer has a Linux /proc file system."""
    return os.path.isfile(os.path.join(PROC, "loadavg"))


def read_loadavg():
    """Return the load average, e.g. {'load_1': 0.5, 'load_5': 0.4, 'load_15': 0.3}.

    Load average = average number of processes that want the CPU (or wait for
    disk) during the last 1, 5 and 15 minutes. A value higher than the number
    of CPU cores means the computer is overloaded.
    """
    try:
        with open(os.path.join(PROC, "loadavg")) as f:
            parts = f.read().split()
        return {
            "load_1": float(parts[0]),
            "load_5": float(parts[1]),
            "load_15": float(parts[2]),
        }
    except (OSError, IndexError, ValueError):
        return None


def read_meminfo_percent():
    """Return the used-memory percentage calculated from /proc/meminfo.

    used = MemTotal - MemAvailable. MemAvailable is the memory that programs
    can still get (free memory plus cache that the kernel can give back).
    """
    try:
        values = {}
        with open(os.path.join(PROC, "meminfo")) as f:
            for line in f:
                name, _, rest = line.partition(":")
                if name in ("MemTotal", "MemAvailable"):
                    values[name] = int(rest.split()[0])  # value is in kB
        total = values["MemTotal"]
        available = values["MemAvailable"]
        if total <= 0:
            return None
        return round((total - available) * 100.0 / total, 1)
    except (OSError, KeyError, ValueError, IndexError):
        return None


def read_kernel_version():
    """Return a short kernel version text, e.g. 'Linux 6.8.0-45-generic'."""
    try:
        with open(os.path.join(PROC, "version")) as f:
            parts = f.read().split()
        return f"{parts[0]} {parts[2]}"[:100]
    except (OSError, IndexError):
        return None


def read_process_state(pid):
    """Return the state letter (R, S, D, Z, T ...) of one process, or None.

    The line in /proc/<pid>/stat looks like:  1234 (name) S 1 ...
    The process name can contain spaces and ')' so we split after the LAST ')'.
    """
    try:
        with open(os.path.join(PROC, str(pid), "stat")) as f:
            data = f.read()
        return data[data.rindex(")") + 2:].split()[0]
    except (OSError, ValueError, IndexError):
        return None


def count_process_states():
    """Count how many processes are in each state.

    Returns {'total': 180, 'running': 2, 'sleeping': 170, 'zombie': 0, ...}
    """
    counts = {}
    try:
        names = os.listdir(PROC)
    except OSError:
        return None
    for name in names:
        if not name.isdigit():   # only the folders named by a PID
            continue
        state = read_process_state(name)
        if state is None:        # the process ended while we were reading
            continue
        label = STATE_NAMES.get(state, "other")
        counts[label] = counts.get(label, 0) + 1
    counts["total"] = sum(counts.values())
    return counts


def collect_os_info():
    """Everything above in one dictionary, or None if /proc is not available."""
    if not proc_available():
        return None
    return {
        "kernel": read_kernel_version(),
        "load": read_loadavg(),
        "ram_percent_proc": read_meminfo_percent(),
        "process_states": count_process_states(),
    }
