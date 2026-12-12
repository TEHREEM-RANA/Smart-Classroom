const $ = (id) => document.getElementById(id);

function formatUptime(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${days ? days + "d " : ""}${hours}h ${minutes}m`;
}

function formatTime(value) {
  if (!value) return "Never";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function metric(value) {
  return value === null || value === undefined ? "—" : `${Number(value).toFixed(1)}%`;
}

async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Request failed: ${response.status}`);
  return response.json();
}

async function loadDashboard() {
  try {
    const [summary, computers, alerts, sessions] = await Promise.all([
      getJSON("/api/summary"), getJSON("/api/computers"), getJSON("/api/alerts"),
      getJSON("/api/sessions")
    ]);

    $("totalCount").textContent = summary.total;
    $("onlineCount").textContent = summary.online;
    $("offlineCount").textContent = summary.offline;
    $("alertCount").textContent = summary.alerts;

    const body = $("computerRows");
    if (!computers.length) {
      body.innerHTML = '<tr><td colspan="8" class="empty">No computers registered yet. Start a client agent.</td></tr>';
    } else {
      body.innerHTML = computers.map(pc => `
        <tr>
          <td><strong>${escapeHTML(pc.computer_name)}</strong><br><small>${escapeHTML(pc.computer_id)}</small></td>
          <td><span class="status ${pc.current_status}">${pc.current_status}</span></td>
          <td>${pc.session_count ?? 0}</td>
          <td>${metric(pc.cpu_percent)}</td><td>${metric(pc.ram_percent)}</td>
          <td>${metric(pc.disk_percent)}</td><td>${formatUptime(pc.uptime_seconds)}</td>
          <td>${formatTime(pc.last_heartbeat)}</td>
        </tr>`).join("");
    }

    const select = $("historyComputer");
    const previous = select.value;
    select.innerHTML = '<option value="">All computers</option>' +
      computers.map(pc => `<option value="${escapeHTML(pc.computer_id)}">${escapeHTML(pc.computer_name)}</option>`).join("");
    if ([...select.options].some(o => o.value === previous)) select.value = previous;

    // Sessions table
    const sessionBody = $("sessionRows");
    sessionBody.innerHTML = sessions.length
      ? sessions.map(s => `
          <tr><td>${escapeHTML(s.computer_name)}</td><td><strong>${escapeHTML(s.username)}</strong></td>
          <td>${escapeHTML(s.terminal || "—")}</td><td>${formatTime(s.started_at)}</td></tr>`).join("")
      : '<tr><td colspan="4" class="empty">No active sessions.</td></tr>';

    // Process computer dropdown (keeps the current choice)
    const procSelect = $("processComputer");
    const prevProc = procSelect.value;
    procSelect.innerHTML = computers.map(pc =>
      `<option value="${escapeHTML(pc.computer_id)}">${escapeHTML(pc.computer_name)}</option>`).join("");
    if ([...procSelect.options].some(o => o.value === prevProc)) procSelect.value = prevProc;
    loadProcesses();
    loadOsInfo();
    loadReport();

    const alertBox = $("alertList");
    if (!alerts.length) {
      alertBox.innerHTML = '<p class="empty">No alerts yet.</p>';
    } else {
      alertBox.innerHTML = alerts.slice(0, 12).map(a => `
        <div class="alert-item">
          <strong>${escapeHTML(a.computer_name)} — ${escapeHTML(a.message)}</strong>
          <small>${formatTime(a.created_at)}</small>
        </div>`).join("");
    }
  } catch (error) {
    console.error(error);
  }
}

async function loadThresholds() {
  try {
    const t = await getJSON("/api/thresholds");
    $("cpuThreshold").value = t.cpu;
    $("ramThreshold").value = t.ram;
    $("diskThreshold").value = t.disk;
  } catch (error) { console.error(error); }
}

async function loadHistory() {
  const id = $("historyComputer").value;
  const url = "/api/history?limit=100" + (id ? "&computer_id=" + encodeURIComponent(id) : "");
  try {
    const rows = await getJSON(url);
    const body = $("historyRows");
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="6" class="empty">No history records found.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(r => `
      <tr><td>${formatTime(r.recorded_at)}</td><td>${escapeHTML(r.computer_id)}</td>
      <td>${metric(r.cpu_percent)}</td><td>${metric(r.ram_percent)}</td>
      <td>${metric(r.disk_percent)}</td><td>${formatUptime(r.uptime_seconds)}</td></tr>`).join("");
  } catch (error) { console.error(error); }
}

async function loadProcesses() {
  const id = $("processComputer").value;
  const body = $("processRows");
  if (!id) {
    body.innerHTML = '<tr><td colspan="6" class="empty">Select a computer.</td></tr>';
    return;
  }
  try {
    const rows = await getJSON("/api/processes?computer_id=" + encodeURIComponent(id));
    body.innerHTML = rows.length
      ? rows.map(p => `
          <tr><td>${p.pid}</td><td><strong>${escapeHTML(p.process_name)}</strong></td>
          <td>${escapeHTML(p.username)}</td>
          <td><span class="pstate ${escapeHTML(p.status || "unknown")}">${escapeHTML(p.status || "unknown")}</span></td>
          <td>${metric(p.cpu_percent)}</td><td>${metric(p.memory_percent)}</td></tr>`).join("")
      : '<tr><td colspan="6" class="empty">No process data yet.</td></tr>';
  } catch (error) { console.error(error); }
}

// OS details (load average, process states, kernel) read from /proc by the agent.
async function loadOsInfo() {
  const select = $("processComputer");
  const id = select.value;
  const box = $("osInfo");
  $("osComputerName").textContent = id ? select.options[select.selectedIndex].text : "none";
  if (!id) {
    box.innerHTML = '<p class="empty">Select a computer. Details appear only for Linux computers.</p>';
    return;
  }
  try {
    const o = await getJSON("/api/os_info?computer_id=" + encodeURIComponent(id));
    if (!o.computer_id) {
      box.innerHTML = '<p class="empty">No /proc data yet (the computer may not run Linux).</p>';
      return;
    }
    const card = (label, value, extra = "") =>
      `<div class="os-card ${extra}"><span>${label}</span><strong>${escapeHTML(value ?? "—")}</strong></div>`;
    box.innerHTML = [
      card("Kernel", o.kernel),
      card("Load average (1 min)", o.load_1),
      card("Load average (5 min)", o.load_5),
      card("Load average (15 min)", o.load_15),
      card("Total processes", o.procs_total),
      card("Running", o.procs_running),
      card("Sleeping", o.procs_sleeping),
      card("Zombie", o.procs_zombie, o.procs_zombie > 0 ? "warn" : ""),
      card("Other (idle / disk-wait / stopped)", o.procs_other),
    ].join("");
  } catch (error) { console.error(error); }
}

async function loadReport() {
  try {
    const rows = await getJSON("/api/report");
    $("reportRows").innerHTML = rows.length
      ? rows.map(r => `
          <tr><td><strong>${escapeHTML(r.computer_name)}</strong></td>
          <td><span class="status ${r.current_status}">${r.current_status}</span></td>
          <td>${r.samples}</td><td>${r.approx_active_minutes} min</td>
          <td>${metric(r.avg_cpu)}</td><td>${metric(r.max_cpu)}</td>
          <td>${metric(r.avg_ram)}</td><td>${metric(r.max_ram)}</td>
          <td>${r.alert_count}</td></tr>`).join("")
      : '<tr><td colspan="9" class="empty">No report data yet.</td></tr>';
  } catch (error) { console.error(error); }
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}

$("processComputer").addEventListener("change", () => { loadProcesses(); loadOsInfo(); });

$("thresholdForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = {
    cpu: Number($("cpuThreshold").value),
    ram: Number($("ramThreshold").value),
    disk: Number($("diskThreshold").value)
  };
  try {
    const response = await fetch("/api/thresholds", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not save thresholds");
    $("thresholdMessage").textContent = "Thresholds saved successfully.";
  } catch (error) {
    $("thresholdMessage").textContent = error.message;
  }
});

loadDashboard();
loadThresholds();
loadHistory();
setInterval(loadDashboard, 5000);
