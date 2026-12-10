import { renderBarChart, renderLineChart } from "./charts.js";

const state = {
  view: "overview",
  range: "24h",
  targets: [],
  selectedTargetId: null,
  selectedAssessment: null,
  incidentFilter: "all",
  alertStatusFilter: "all",
  alertSeverityFilter: "all",
  chatHistory: [],
  search: "",
  statusFilter: "all",
  editingTargetId: null,
  submittingTarget: false,
  loading: false,
};

const activeToasts = new Map();

const $ = (id) => document.getElementById(id);

function esc(val) {
  return String(val ?? "—").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function fmt(val, suffix = "") {
  if (val === null || val === undefined || val === "") return "N/A";
  return `${val}${suffix}`;
}

function fmtDuration(sec) {
  if (sec === null || sec === undefined) return "—";
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}m ${s}s`;
}

function statusBadge(s) {
  if (s === "online" || s === "resolved") return `<span class="badge badge-up">${esc(s)}</span>`;
  if (s === "offline" || s === "open") return `<span class="badge badge-down">${esc(s)}</span>`;
  if (s === "acknowledged" || s === "warn") return `<span class="badge badge-warn">${esc(s)}</span>`;
  return `<span class="badge badge-muted">${esc(s || "pending")}</span>`;
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const text = await res.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function notify({ type = "info", message = "", dedupKey = null, persistent = false, durationMs = 5000 }) {
  const container = $("toastContainer");
  if (!container || !message) return;
  const key = dedupKey || `${type}:${message}`;
  if (activeToasts.has(key)) {
    const existing = activeToasts.get(key);
    if (existing.timer) clearTimeout(existing.timer);
    if (!persistent) {
      existing.timer = setTimeout(() => dismissToast(key), durationMs);
    }
    return;
  }

  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.setAttribute("role", type === "error" ? "alert" : "status");
  toast.innerHTML = `<div>${esc(message)}</div><button class="toast-close" type="button" aria-label="Dismiss notification">&times;</button>`;
  toast.querySelector(".toast-close").onclick = () => dismissToast(key);
  container.appendChild(toast);

  const entry = { el: toast, timer: null };
  if (!persistent) {
    entry.timer = setTimeout(() => dismissToast(key), durationMs);
  }
  activeToasts.set(key, entry);
}

function dismissToast(key) {
  const entry = activeToasts.get(key);
  if (!entry) return;
  if (entry.timer) clearTimeout(entry.timer);
  entry.el.remove();
  activeToasts.delete(key);
}

function clearNonPersistentToasts() {
  for (const [key, entry] of Array.from(activeToasts.entries())) {
    if (entry.timer !== null) dismissToast(key);
  }
}

function setBanner(msg = "", type = "error") {
  if (msg) notify({ type, message: msg });
}

function setActiveNav() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.view);
  });
}

async function loadTargetsList() {
  const data = await api("/api/v2/targets");
  state.targets = data.targets || [];
  if (!state.selectedTargetId && state.targets.length) {
    state.selectedTargetId = state.targets[0].id;
  }
}

async function renderOverview(root) {
  const [dash, incData] = await Promise.all([
    api(`/api/v2/dashboard?range=${encodeURIComponent(state.range)}`),
    api("/api/v2/dashboard/incidents"),
  ]);

  $("sweepStatus").textContent = dash.running ? "Sweep in progress…" : "Auto-monitoring active";

  const filtered = (dash.targets_summary || []).filter((t) => {
    const q = state.search.toLowerCase();
    const matchQ = !q || t.name.toLowerCase().includes(q) || t.url.toLowerCase().includes(q);
    const matchS = state.statusFilter === "all" || t.state === state.statusFilter;
    return matchQ && matchS;
  });

  root.innerHTML = `
    <div class="page-header">
      <h2>Overview Dashboard</h2>
      <div class="topbar-right">
        <input id="ovSearch" placeholder="Filter websites…" value="${esc(state.search)}">
        <select id="ovStatus">
          <option value="all"${state.statusFilter === "all" ? " selected" : ""}>All Status</option>
          <option value="online"${state.statusFilter === "online" ? " selected" : ""}>Online</option>
          <option value="offline"${state.statusFilter === "offline" ? " selected" : ""}>Offline</option>
          <option value="paused"${state.statusFilter === "paused" ? " selected" : ""}>Paused</option>
        </select>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="card kpi-card"><small>Total Websites</small><strong>${dash.total_websites}</strong></div>
      <div class="card kpi-card up"><small>Online</small><strong>${dash.online_websites}</strong></div>
      <div class="card kpi-card down"><small>Offline</small><strong>${dash.offline_websites}</strong></div>
      <div class="card kpi-card"><small>Paused</small><strong>${dash.paused_websites}</strong></div>
      <div class="card kpi-card"><small>Avg Uptime <span class="tooltip-icon" title="Mean observed uptime across monitored targets in selected range">i</span></small><strong>${fmt(dash.average_uptime, "%")}</strong></div>
      <div class="card kpi-card"><small>Avg Latency <span class="tooltip-icon" title="Mean response time across successful checks only">i</span></small><strong>${fmt(dash.average_response_time, " ms")}</strong></div>
      <div class="card kpi-card down"><small>Active Incidents</small><strong>${dash.active_incidents}</strong></div>
      <div class="card kpi-card warn"><small>SSL Warnings</small><strong>${dash.ssl_warnings.length}</strong></div>
    </div>

    <div class="grid-2">
      <div class="card"><h3>Uptime Trend (%)</h3><div id="ovUptimeChart" class="chart-box"></div></div>
      <div class="card"><h3>Response Time Trend (ms)</h3><div id="ovLatencyChart" class="chart-box"></div></div>
    </div>

    <div class="grid-2">
      <div class="card"><h3>Availability & HTTP Status Distribution</h3><div id="ovStatusChart"></div></div>
      <div class="card">
        <h3>Recent Incidents (${incData.active_incidents.length} Active)</h3>
        <div id="ovIncidents"></div>
      </div>
    </div>

    <div class="card">
      <h3>Website Reliability Summary</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Website</th><th>Status</th><th>Uptime</th><th>Avg ms</th><th>Latest ms</th><th>TLS Days</th><th>Action</th></tr></thead>
          <tbody>
            ${filtered.map((t) => `
              <tr>
                <td><b>${esc(t.name)}</b><br><small class="muted mono">${esc(t.url)}</small></td>
                <td>${statusBadge(t.state)}</td>
                <td class="mono">${fmt(t.uptime_pct, "%")}</td>
                <td class="mono">${fmt(t.avg_ms, " ms")}</td>
                <td class="mono">${fmt(t.latest_ms, " ms")}</td>
                <td class="mono">${fmt(t.tls_days_remaining, " d")}</td>
                <td><button class="btn btn-sm btn-secondary" data-open-target="${t.id}">Inspect</button></td>
              </tr>`).join("") || `<tr><td colspan="7" class="muted">No matching websites.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;

  renderLineChart(
    $("ovUptimeChart"),
    (dash.uptime_series || []).map((r) => ({ label: r.bucket, value: r.uptime_pct })),
    { color: "#53d9ae", unit: "%", minZero: true, emptyText: "Awaiting monitoring samples." }
  );
  renderLineChart(
    $("ovLatencyChart"),
    (dash.uptime_series || []).map((r) => ({ label: r.bucket, value: r.avg_ms })),
    { color: "#65e4ed", unit: " ms", emptyText: "No successful latency samples yet." }
  );

  const statusItems = [
    { label: "Online", value: dash.online_websites, color: "#53d9ae" },
    { label: "Offline", value: dash.offline_websites, color: "#ff7d85" },
    { label: "Paused", value: dash.paused_websites, color: "#92a8bd" },
    ...Object.entries(dash.status_distribution || {}).map(([code, cnt]) => ({
      label: `HTTP ${code}`,
      value: cnt,
      color: Number(code) >= 200 && Number(code) < 400 ? "#65e4ed" : "#f5b971",
    })),
  ];
  renderBarChart($("ovStatusChart"), statusItems);

  const incList = incData.active_incidents || [];
  $("ovIncidents").innerHTML = incList.length
    ? incList.map((i) => `<p>${statusBadge(i.status)} <b>${esc(i.target_name)}</b> — <small class="muted">${esc(i.summary)}</small></p>`).join("")
    : `<div class="empty-state">No active incidents.</div>`;

  $("ovSearch").oninput = (e) => { state.search = e.target.value; renderView(); };
  $("ovStatus").onchange = (e) => { state.statusFilter = e.target.value; renderView(); };
  root.querySelectorAll("[data-open-target]").forEach((btn) => {
    btn.onclick = () => {
      state.selectedTargetId = Number(btn.dataset.openTarget);
      navigate("details");
    };
  });
}

async function renderWebsites(root) {
  await loadTargetsList();
  const q = state.search.toLowerCase();
  const rows = state.targets.filter((t) => {
    const matchQ = !q || t.name.toLowerCase().includes(q) || t.url.toLowerCase().includes(q);
    const matchS = state.statusFilter === "all"
      || (state.statusFilter === "online" && t.enabled)
      || (state.statusFilter === "paused" && !t.enabled);
    return matchQ && matchS;
  });

  root.innerHTML = `
    <div class="page-header">
      <h2>Website Management</h2>
      <div class="topbar-right">
        <input id="wmSearch" placeholder="Search name or URL…" value="${esc(state.search)}">
        <select id="wmFilter">
          <option value="all"${state.statusFilter === "all" ? " selected" : ""}>All</option>
          <option value="online"${state.statusFilter === "online" ? " selected" : ""}>Enabled</option>
          <option value="paused"${state.statusFilter === "paused" ? " selected" : ""}>Paused</option>
        </select>
        <button class="btn" id="openAddBtn">+ Add Website</button>
      </div>
    </div>

    <div class="card table-wrap">
      <table>
        <thead><tr><th>Name</th><th>URL</th><th>Interval</th><th>Latency Warn</th><th>TLS Warn</th><th>State</th><th>Actions</th></tr></thead>
        <tbody>
          ${rows.map((t) => `
            <tr>
              <td><b>${esc(t.name)}</b></td>
              <td class="mono">${esc(t.url)}</td>
              <td class="mono">${t.interval_sec}s</td>
              <td class="mono">${t.latency_warn_ms} ms</td>
              <td class="mono">${t.tls_warn_days} d</td>
              <td>${t.enabled ? statusBadge("online") : statusBadge("paused")}</td>
              <td style="display:flex;gap:6px;flex-wrap:wrap">
                <button class="btn btn-sm btn-secondary" data-details="${t.id}">Details</button>
                <button class="btn btn-sm btn-secondary" data-assess="${t.id}">Assess</button>
                <button class="btn btn-sm btn-secondary" data-toggle="${t.id}" data-enabled="${t.enabled}">${t.enabled ? "Pause" : "Resume"}</button>
                <button class="btn btn-sm btn-secondary" data-edit="${t.id}">Edit</button>
                <button class="btn btn-sm btn-danger" data-del="${t.id}">Delete</button>
              </td>
            </tr>`).join("") || `<tr><td colspan="7" class="muted">No websites found.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;

  $("wmSearch").oninput = (e) => { state.search = e.target.value; renderView(); };
  $("wmFilter").onchange = (e) => { state.statusFilter = e.target.value; renderView(); };
  $("openAddBtn").onclick = () => openTargetModal(null);

  root.querySelectorAll("[data-details]").forEach((b) => {
    b.onclick = () => { state.selectedTargetId = Number(b.dataset.details); navigate("details"); };
  });
  root.querySelectorAll("[data-assess]").forEach((b) => {
    b.onclick = async () => {
      state.selectedTargetId = Number(b.dataset.assess);
      b.disabled = true;
      b.textContent = "Assessing…";
      try {
        const res = await api(`/api/v2/targets/${state.selectedTargetId}/assess`, { method: "POST" });
        state.selectedAssessment = res.assessment;
        navigate("assessment");
      } catch (err) {
        setBanner(err.message);
      }
    };
  });
  root.querySelectorAll("[data-toggle]").forEach((b) => {
    b.onclick = async () => {
      const tid = Number(b.dataset.toggle);
      const isEnabled = b.dataset.enabled === "1";
      await api(`/api/v2/targets/${tid}`, { method: "PATCH", body: JSON.stringify({ enabled: !isEnabled }) });
      notify({ type: "success", message: isEnabled ? "Monitoring paused." : "Monitoring resumed.", dedupKey: `toggle:${tid}` });
      renderView();
    };
  });
  root.querySelectorAll("[data-edit]").forEach((b) => {
    b.onclick = () => {
      const target = state.targets.find((x) => x.id === Number(b.dataset.edit));
      openTargetModal(target);
    };
  });
  root.querySelectorAll("[data-del]").forEach((b) => {
    b.onclick = async () => {
      const tid = Number(b.dataset.del);
      if (!confirm("Delete this website and all its historical telemetry?")) return;
      await api(`/api/v2/targets/${tid}`, { method: "DELETE" });
      if (state.selectedTargetId === tid) state.selectedTargetId = null;
      notify({ type: "info", message: "Website deleted.", dedupKey: `del:${tid}` });
      renderView();
    };
  });
}

async function renderAssessment(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId;
  let assess = state.selectedAssessment;
  if (!assess && tid) {
    try {
      const res = await api(`/api/v2/targets/${tid}/assessment`);
      assess = res.assessment;
    } catch {
      assess = null;
    }
  }

  root.innerHTML = `
    <div class="page-header">
      <h2>Initial Website Assessment</h2>
      <div class="topbar-right">
        <select id="asTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <button class="btn" id="runAssessBtn">Run New Assessment</button>
      </div>
    </div>
    ${!assess ? `<div class="empty-state">No assessment recorded yet for this website. Click <b>Run New Assessment</b>.</div>` : `
      <div class="grid-3">
        <div class="card">
          <h3>General & Availability</h3>
          <p><b>URL:</b> <span class="mono">${esc(assess.website.url)}</span></p>
          <p><b>Hostname:</b> <span class="mono">${esc(assess.website.hostname)}</span></p>
          <p><b>Resolved IP:</b> <span class="mono">${esc(assess.website.resolved_ip)}</span></p>
          <p><b>HTTP Status:</b> <span class="mono">${fmt(assess.website.status_code)}</span></p>
          <p><b>Redirects:</b> <span class="mono">${fmt(assess.website.redirect_count)}</span></p>
        </div>
        <div class="card">
          <h3>DNS & Network Timing</h3>
          <p><b>DNS A:</b> <span class="mono">${esc((assess.network.dns_a || []).join(", ") || "—")}</span></p>
          <p><b>DNS AAAA:</b> <span class="mono">${esc((assess.network.dns_aaaa || []).join(", ") || "—")}</span></p>
          <p><b>DNS MX:</b> <span class="mono">${esc((assess.network.dns_mx || []).join(", ") || "—")}</span></p>
          <p><b>DNS NS:</b> <span class="mono">${esc((assess.network.dns_ns || []).join(", ") || "—")}</span></p>
          <p><b>DNS / TCP / TLS:</b> <span class="mono">${fmt(assess.network.dns_ms, "ms")} / ${fmt(assess.network.tcp_ms, "ms")} / ${fmt(assess.network.tls_ms, "ms")}</span></p>
          <p><b>TTFB / Total:</b> <span class="mono">${fmt(assess.network.ttfb_ms, "ms")} / ${fmt(assess.network.total_ms, "ms")}</span></p>
        </div>
        <div class="card">
          <h3>SSL Certificate</h3>
          <p><b>Issuer:</b> ${esc(assess.ssl.issuer)}</p>
          <p><b>TLS Protocol:</b> <span class="mono">${esc(assess.ssl.tls_protocol)}</span></p>
          <p><b>Days Remaining:</b> <span class="mono">${fmt(assess.ssl.days_remaining, " days")}</span></p>
          <p><b>Expires:</b> <span class="mono">${esc(assess.ssl.expires_at)}</span></p>
        </div>
      </div>
      <div class="card">
        <h3>Security Header Observations (Score: ${fmt(assess.security.security_score, "/100")})</h3>
        <p class="muted">Note: Missing headers are configuration observations only, not confirmed vulnerabilities.</p>
        <ul>
          ${(assess.security.observations || []).map((o) => `<li><b>${esc(o.header)}</b>: ${statusBadge(o.status === "present" ? "online" : "warn")} ${esc(o.note)}</li>`).join("")}
        </ul>
      </div>
    `}
  `;

  if ($("asTarget")) {
    $("asTarget").onchange = (e) => {
      state.selectedTargetId = Number(e.target.value);
      state.selectedAssessment = null;
      renderView();
    };
  }
  $("runAssessBtn").onclick = async () => {
    if (!state.selectedTargetId) return;
    $("runAssessBtn").disabled = true;
    $("runAssessBtn").textContent = "Assessing…";
    try {
      const res = await api(`/api/v2/targets/${state.selectedTargetId}/assess`, { method: "POST" });
      state.selectedAssessment = res.assessment;
      renderView();
    } catch (err) {
      setBanner(err.message);
    }
  };
}

async function renderTargetDetails(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId;
  if (!tid) { root.innerHTML = `<div class="empty-state">No websites configured.</div>`; return; }

  const d = await api(`/api/v2/targets/${tid}/details?range=${encodeURIComponent(state.range)}`);
  const p = d.performance;
  const n = d.network;
  const s = d.security;

  root.innerHTML = `
    <div class="page-header">
      <div>
        <h2>${esc(d.target.name)} ${statusBadge(d.status)}</h2>
        <small class="muted mono">${esc(d.target.url)}</small>
      </div>
      <div class="topbar-right">
        <select id="dtTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <button class="btn" id="dtCheckNow">Check Now</button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="card kpi-card up"><small>Uptime</small><strong>${fmt(p.uptime_pct, "%")}</strong></div>
      <div class="card kpi-card"><small>Avg Latency</small><strong>${fmt(p.avg_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>P95 Latency</small><strong>${fmt(p.p95_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>P99 Latency</small><strong>${fmt(p.p99_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>SSL Expiry</small><strong>${fmt(s.days_remaining, " d")}</strong></div>
    </div>

    <div class="grid-2">
      <div class="card"><h3>Historical Response Time</h3><div id="dtHistChart" class="chart-box"></div></div>
      <div class="card"><h3>Decomposed Network Timings (Avg)</h3><div id="dtPhaseChart"></div></div>
    </div>

    <div class="card">
      <h3>Recent Checks</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Timestamp (UTC)</th><th>Status</th><th>DNS</th><th>TCP</th><th>TLS</th><th>TTFB</th><th>Total</th><th>Error</th></tr></thead>
          <tbody>
            ${(p.history || []).slice().reverse().slice(0, 20).map((c) => `
              <tr>
                <td class="mono">${esc(c.checked_at.slice(0, 19))}</td>
                <td class="mono">${c.status_code}</td>
                <td class="mono">${fmt(c.dns_ms, "ms")}</td>
                <td class="mono">${fmt(c.tcp_ms, "ms")}</td>
                <td class="mono">${fmt(c.tls_ms, "ms")}</td>
                <td class="mono">${fmt(c.ttfb_ms, "ms")}</td>
                <td class="mono">${fmt(c.total_ms, "ms")}</td>
                <td class="muted">${esc(c.error_message || "")}</td>
              </tr>`).join("") || `<tr><td colspan="8" class="muted">No checks recorded yet.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;

  renderLineChart(
    $("dtHistChart"),
    (p.history || []).map((c) => ({ label: c.checked_at.slice(0, 19), value: c.total_ms })),
    { unit: " ms", emptyText: "No successful checks in this range." }
  );
  renderBarChart($("dtPhaseChart"), [
    { label: "DNS", value: n.averages.dns_ms, color: "#65e4ed" },
    { label: "TCP", value: n.averages.tcp_ms, color: "#53d9ae" },
    { label: "TLS", value: n.averages.tls_ms, color: "#f5b971" },
    { label: "TTFB", value: n.averages.ttfb_ms, color: "#9b87f5" },
    { label: "Total", value: n.averages.total_ms, color: "#dceaf6" },
  ], { unit: " ms" });

  $("dtTarget").onchange = (e) => { state.selectedTargetId = Number(e.target.value); renderView(); };
  $("dtCheckNow").onclick = async () => {
    $("dtCheckNow").disabled = true;
    $("dtCheckNow").textContent = "Checking…";
    try { await api(`/api/v2/targets/${tid}/check`, { method: "POST" }); renderView(); }
    catch (err) { setBanner(err.message); }
  };
}

async function renderPerformance(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId;
  if (!tid) { root.innerHTML = `<div class="empty-state">No targets available.</div>`; return; }

  const p = await api(`/api/v2/targets/${tid}/performance?range=${encodeURIComponent(state.range)}`);
  const dash = await api(`/api/v2/dashboard?range=${encodeURIComponent(state.range)}`);

  root.innerHTML = `
    <div class="page-header">
      <h2>Performance Analytics</h2>
      <select id="pfTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
    </div>
    <div class="kpi-grid">
      <div class="card kpi-card"><small>Average</small><strong>${fmt(p.avg_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>Median (P50)</small><strong>${fmt(p.median_ms, " ms")}</strong></div>
      <div class="card kpi-card warn"><small>P95 Latency</small><strong>${fmt(p.p95_ms, " ms")}</strong></div>
      <div class="card kpi-card down"><small>P99 Latency</small><strong>${fmt(p.p99_ms, " ms")}</strong></div>
      <div class="card kpi-card up"><small>Uptime</small><strong>${fmt(p.uptime_pct, "%")}</strong></div>
      <div class="card kpi-card"><small>Failure Rate</small><strong>${fmt(p.failure_pct, "%")}</strong></div>
    </div>
    <div class="grid-2">
      <div class="card"><h3>Latency Trend (Successful Checks)</h3><div id="pfLatChart" class="chart-box"></div></div>
      <div class="card"><h3>Website Avg Latency Comparison</h3><div id="pfCompareChart"></div></div>
    </div>
    <div class="card"><h3>HTTP Status Distribution</h3><div id="pfStatusChart"></div></div>
  `;

  renderLineChart(
    $("pfLatChart"),
    (p.history || []).map((c) => ({ label: c.checked_at.slice(0, 19), value: c.total_ms })),
    { unit: " ms" }
  );
  renderBarChart(
    $("pfCompareChart"),
    (dash.targets_summary || []).map((t) => ({ label: t.name, value: t.avg_ms, color: "#65e4ed" })),
    { unit: " ms" }
  );
  renderBarChart(
    $("pfStatusChart"),
    Object.entries(p.status_distribution || {}).map(([code, cnt]) => ({
      label: `HTTP ${code}`,
      value: cnt,
      color: Number(code) >= 200 && Number(code) < 400 ? "#53d9ae" : "#ff7d85",
    }))
  );
  $("pfTarget").onchange = (e) => { state.selectedTargetId = Number(e.target.value); renderView(); };
}

async function renderNetwork(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId;
  if (!tid) { root.innerHTML = `<div class="empty-state">No targets available.</div>`; return; }
  const [n, ext] = await Promise.all([
    api(`/api/v2/targets/${tid}/network?range=${encodeURIComponent(state.range)}`),
    api(`/api/v2/external/${tid}`),
  ]);
  const lat = n.latest || {};

  root.innerHTML = `
    <div class="page-header">
      <h2>Network Intelligence</h2>
      <div class="topbar-right">
        <select id="nwTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <button class="btn btn-secondary" id="syncRipeBtn">Sync RIPE Atlas</button>
        <button class="btn btn-secondary" id="syncHarBtn">Sync HTTP Archive</button>
      </div>
    </div>
    <div class="kpi-grid">
      <div class="card kpi-card"><small>Resolved IP</small><strong style="font-size:18px" class="mono">${esc(lat.resolved_ip)}</strong></div>
      <div class="card kpi-card"><small>DNS Avg</small><strong>${fmt(n.averages.dns_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>TCP Avg</small><strong>${fmt(n.averages.tcp_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>TLS Avg</small><strong>${fmt(n.averages.tls_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>TTFB Avg</small><strong>${fmt(n.averages.ttfb_ms, " ms")}</strong></div>
      <div class="card kpi-card"><small>Redirects</small><strong>${fmt(lat.redirect_count)}</strong></div>
    </div>
    <div class="grid-2">
      <div class="card"><h3>TTFB Trend (Local Server, ms)</h3><div id="nwTtfbChart" class="chart-box"></div></div>
      <div class="card">
        <h3>Network Failure History</h3>
        ${(n.network_error_history || []).length
          ? `<ul>${n.network_error_history.slice(0, 12).map((e) => `<li><span class="mono">${esc(e.checked_at.slice(0, 19))}</span> — ${statusBadge("open")} ${esc(e.error_type)}: ${esc(e.error_message)}</li>`).join("")}</ul>`
          : `<div class="empty-state">No network failures recorded in this range.</div>`}
      </div>
    </div>
    <div class="card">
      <h3>External Vantage-Point Observations (RIPE Atlas & HTTP Archive)</h3>
      <p class="muted" style="margin-bottom:8px">${esc(ext.disclaimer)}</p>
      ${(() => {
        const ripeRows = ext.ripe_atlas || [];
        const harRows = ext.http_archive || [];
        const srcRipe = (ext.sources || {}).ripe_atlas || {};
        const srcHar = (ext.sources || {}).http_archive || {};
        if (!ripeRows.length && !harRows.length) {
          const reasons = [
            `RIPE Atlas: ${srcRipe.last_error || srcRipe.last_status || "not synced yet"}`,
            `HTTP Archive: ${srcHar.last_error || srcHar.last_status || "not configured"}`,
          ];
          return `<div class="empty-state" style="padding:12px">
            <div><b>No external observations available for this target.</b></div>
            <div class="muted" style="font-size:12px;margin-top:4px">${reasons.map(esc).join(" | ")}</div>
          </div>`;
        }
        return `
          ${ripeRows.length ? `<div class="table-wrap"><table><thead><tr><th>Source</th><th>Vantage</th><th>Country</th><th>ASN</th><th>RTT Avg</th><th>Measured</th></tr></thead><tbody>${ripeRows.map((r) => `<tr><td>${esc(r.source)}</td><td class="mono">${esc(r.vantage_point)}</td><td>${esc(r.country_code || "N/A")}</td><td class="mono">${fmt(r.asn)}</td><td class="mono">${fmt(r.rtt_avg_ms, " ms")}</td><td class="mono">${esc(r.measured_at.slice(0, 19))}</td></tr>`).join("")}</tbody></table></div>` : ""}
          ${harRows.length ? `<div class="table-wrap" style="margin-top:8px"><table><thead><tr><th>Source</th><th>Vantage</th><th>Baseline TTFB</th><th>Measured</th></tr></thead><tbody>${harRows.map((r) => `<tr><td>${esc(r.source)}</td><td class="mono">${esc(r.vantage_point)}</td><td class="mono">${fmt(r.baseline_ttfb_ms, " ms")}</td><td class="mono">${esc(r.measured_at.slice(0, 19))}</td></tr>`).join("")}</tbody></table></div>` : ""}
        `;
      })()}
    </div>
  `;
  renderLineChart(
    $("nwTtfbChart"),
    (n.history || []).map((c) => ({ label: c.checked_at.slice(0, 19), value: c.ttfb_ms })),
    { color: "#9b87f5", unit: " ms" }
  );
  $("nwTarget").onchange = (e) => { state.selectedTargetId = Number(e.target.value); renderView(); };
  $("syncRipeBtn").onclick = async () => {
    $("syncRipeBtn").disabled = true;
    const res = await api(`/api/v2/external/${tid}/ripe-atlas`, { method: "POST" });
    notify({ type: res.available && res.ingested > 0 ? "success" : "warning", message: res.note, dedupKey: "ripe_sync" });
    renderView();
  };
  $("syncHarBtn").onclick = async () => {
    $("syncHarBtn").disabled = true;
    const res = await api(`/api/v2/external/${tid}/http-archive`, { method: "POST" });
    notify({ type: res.available && res.ingested > 0 ? "success" : "warning", message: res.note, dedupKey: "har_sync" });
    renderView();
  };
}

async function renderIncidents(root) {
  const data = await api(`/api/v2/incidents?status=${encodeURIComponent(state.incidentFilter)}`);
  const m = data.metrics;
  root.innerHTML = `
    <div class="page-header">
      <h2>Incident Management</h2>
      <div class="tabs">
        ${["all", "open", "acknowledged", "resolved"].map((st) => `
          <button class="tab-btn${state.incidentFilter === st ? " active" : ""}" data-inc-tab="${st}">${st.toUpperCase()}</button>`).join("")}
      </div>
    </div>
    <div class="kpi-grid">
      <div class="card kpi-card down"><small>Active Incidents</small><strong>${m.active_incidents}</strong></div>
      <div class="card kpi-card up"><small>Resolved Incidents</small><strong>${m.resolved_incidents}</strong></div>
      <div class="card kpi-card"><small>MTTR <span class="tooltip-icon" title="Mean Time To Recovery computed from resolved incidents only">i</span></small><strong>${fmtDuration(m.mttr_sec)}</strong></div>
      <div class="card kpi-card"><small>MTBF <span class="tooltip-icon" title="Computed only when 2 or more incidents exist">i</span></small><strong>${fmtDuration(m.mtbf_sec)}</strong></div>
    </div>
    <div class="card table-wrap">
      <table>
        <thead><tr><th>ID</th><th>Website</th><th>Status</th><th>Started (UTC)</th><th>Duration</th><th>Summary</th><th>Actions</th></tr></thead>
        <tbody>
          ${(data.incidents || []).map((i) => `
            <tr>
              <td class="mono">#${i.id}</td>
              <td><b>${esc(i.target_name)}</b></td>
              <td>${statusBadge(i.status)}</td>
              <td class="mono">${esc(i.started_at.slice(0, 19))}</td>
              <td class="mono">${fmtDuration(i.duration_sec)}</td>
              <td class="muted">${esc(i.summary)}</td>
              <td style="display:flex;gap:6px">
                ${i.status === "open" ? `<button class="btn btn-sm btn-secondary" data-ack="${i.id}">Acknowledge</button>` : ""}
                ${i.status !== "resolved" ? `<button class="btn btn-sm" data-res="${i.id}">Resolve</button>` : "—"}
              </td>
            </tr>`).join("") || `<tr><td colspan="7" class="muted">No incidents match this filter.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;
  root.querySelectorAll("[data-inc-tab]").forEach((b) => {
    b.onclick = () => { state.incidentFilter = b.dataset.incTab; renderView(); };
  });
  root.querySelectorAll("[data-ack]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/v2/incidents/${b.dataset.ack}`, { method: "PATCH", body: JSON.stringify({ status: "acknowledged" }) });
      renderView();
    };
  });
  root.querySelectorAll("[data-res]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/v2/incidents/${b.dataset.res}`, { method: "PATCH", body: JSON.stringify({ status: "resolved" }) });
      renderView();
    };
  });
}

async function renderSecurity(root) {
  await loadTargetsList();
  const secList = await Promise.all(
    state.targets.map((t) => api(`/api/v2/targets/${t.id}/security`).then((s) => ({ ...s, name: t.name })))
  );
  const expiring = secList.filter((s) => s.expiring_soon).length;
  const valid = secList.filter((s) => s.certificate_valid).length;

  root.innerHTML = `
    <div class="page-header"><h2>Security Centre</h2></div>
    <p class="muted">Displays TLS posture and observed HTTP security headers. Header checks reflect configuration observations, not a penetration test.</p>
    <div class="kpi-grid">
      <div class="card kpi-card up"><small>Valid SSL Certs</small><strong>${valid}</strong></div>
      <div class="card kpi-card warn"><small>Expiring Soon</small><strong>${expiring}</strong></div>
      <div class="card kpi-card"><small>Targets Audited</small><strong>${secList.length}</strong></div>
    </div>
    <div class="card table-wrap">
      <table>
        <thead><tr><th>Website</th><th>HTTPS</th><th>TLS</th><th>Issuer</th><th>Days Left</th><th>Header Score</th><th>Warnings</th></tr></thead>
        <tbody>
          ${secList.map((s) => `
            <tr>
              <td><b>${esc(s.name)}</b></td>
              <td>${s.https_available ? statusBadge("online") : statusBadge("warn")}</td>
              <td class="mono">${esc(s.tls_protocol)}</td>
              <td>${esc(s.ssl_issuer)}</td>
              <td class="mono">${s.expiring_soon ? statusBadge("warn") : ""} ${fmt(s.days_remaining, " d")}</td>
              <td class="mono">${fmt(s.security_score, "/100")}</td>
              <td class="muted">${s.configuration_warnings.length ? esc(s.configuration_warnings[0]) : "None"}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
}

async function renderReports(root) {
  await loadTargetsList();
  const tid = $("repTarget")?.value || "";
  const start = $("repStart")?.value || "";
  const end = $("repEnd")?.value || "";

  const params = new URLSearchParams();
  if (tid) params.set("target_id", tid);
  if (start) params.set("start", start);
  if (end) params.set("end", end);

  const data = await api(`/api/v2/reports/summary?${params.toString()}`);
  const exportUrl = `/api/v2/reports/export.csv?${params.toString()}`;

  root.innerHTML = `
    <div class="page-header">
      <h2>Reports & CSV Exports</h2>
      <div class="topbar-right">
        <select id="repTarget">
          <option value="">All Websites</option>
          ${state.targets.map((t) => `<option value="${t.id}"${String(t.id) === String(tid) ? " selected" : ""}>${esc(t.name)}</option>`).join("")}
        </select>
        <input id="repStart" type="date" value="${esc(start)}">
        <input id="repEnd" type="date" value="${esc(end)}">
        <button class="btn btn-secondary" id="repApply">Apply</button>
        <a class="btn" href="${exportUrl}" download="websentinel-report.csv">Export CSV</a>
        <button class="btn btn-secondary" id="repPrintBtn">Print / Save PDF</button>
      </div>
    </div>
    <div class="card table-wrap">
      <table>
        <thead><tr><th>Website</th><th>Checks</th><th>Uptime %</th><th>Avg ms</th><th>P95 ms</th><th>Incidents</th><th>MTTR</th></tr></thead>
        <tbody>
          ${(data.summary || []).map((r) => `
            <tr>
              <td><b>${esc(r.name)}</b><br><small class="muted mono">${esc(r.url)}</small></td>
              <td class="mono">${r.total_checks}</td>
              <td class="mono">${fmt(r.uptime_pct, "%")}</td>
              <td class="mono">${fmt(r.avg_ms, " ms")}</td>
              <td class="mono">${fmt(r.p95_ms, " ms")}</td>
              <td class="mono">${r.incidents_count}</td>
              <td class="mono">${fmtDuration(r.mttr_sec)}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
  $("repApply").onclick = () => renderView();
  $("repPrintBtn").onclick = () => window.print();
}

async function renderLive(root) {
  const dash = await api(`/api/v2/dashboard?range=${encodeURIComponent(state.range)}`);
  const q = state.search.toLowerCase();
  const list = (dash.targets_summary || []).filter(
    (t) => !q || t.name.toLowerCase().includes(q) || t.url.toLowerCase().includes(q)
  );
  root.innerHTML = `
    <div class="page-header">
      <h2>Live Monitoring Grid</h2>
      <input id="lvSearch" placeholder="Filter hostname…" value="${esc(state.search)}">
    </div>
    <div class="grid-3">
      ${list.map((t) => `
        <div class="card" style="border-left:4px solid ${t.state === "online" ? "#53d9ae" : t.state === "offline" ? "#ff7d85" : "#8093a5"}">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <b>${esc(t.name)}</b>
            ${statusBadge(t.state)}
          </div>
          <p class="muted mono" style="margin:6px 0">${esc(t.url)}</p>
          <p class="mono">HTTP ${fmt(t.latest_status)} · ${fmt(t.latest_ms, " ms")}</p>
          <p class="mono">Uptime ${fmt(t.uptime_pct, "%")} · TLS ${fmt(t.tls_days_remaining, " d")}</p>
          <button class="btn btn-sm btn-secondary" data-lv-open="${t.id}">Inspect</button>
        </div>`).join("") || `<div class="empty-state">No websites configured.</div>`}
    </div>
  `;
  $("lvSearch").oninput = (e) => { state.search = e.target.value; renderView(); };
  root.querySelectorAll("[data-lv-open]").forEach((b) => {
    b.onclick = () => { state.selectedTargetId = Number(b.dataset.lvOpen); navigate("details"); };
  });
}

async function renderExternal(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId || (state.targets[0] && state.targets[0].id);
  const [srcData, trancoData, extData] = await Promise.all([
    api("/api/v2/external/sources"),
    api("/api/v2/external/tranco?limit=25"),
    tid ? api(`/api/v2/external/${tid}`) : Promise.resolve({ crux: [], http_archive: [], ripe_atlas: [] }),
  ]);

  root.innerHTML = `
    <div class="page-header">
      <h2>External Data Intelligence</h2>
      <div class="topbar-right">
        <select id="exTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <button class="btn btn-secondary" id="exCruxBtn">Fetch CrUX</button>
        <button class="btn btn-secondary" id="exRipeBtn">Fetch RIPE Atlas</button>
        <button class="btn btn-secondary" id="exHarBtn">Fetch HTTP Archive</button>
        <button class="btn" id="exTrancoBtn">Sync Tranco Top 100</button>
      </div>
    </div>
    <div id="exNote" class="muted" style="margin-bottom:12px">External datasets supplement local WebSentinel probes and are never mixed into local uptime metrics.</div>
    <div class="grid-2">
      ${(srcData.sources || []).map((s) => `
        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <h3 style="margin:0">${esc(s.source_name.toUpperCase())}</h3>
            <button class="btn btn-sm btn-secondary" data-src-toggle="${esc(s.source_name)}" data-enabled="${s.enabled}">${s.enabled ? "Enabled" : "Disabled"}</button>
          </div>
          <p>Status: ${statusBadge(s.last_status === "ok" ? "online" : s.last_status === "not_synced" ? "pending" : "warn")} <span class="mono">${esc(s.last_status)}</span></p>
          <p>Imported Records: <b class="mono">${s.imported_count}</b> | Last Sync: <span class="mono">${esc((s.last_sync_at || "—").slice(0, 19))}</span></p>
          <p class="muted"><small>Categories: ${esc((s.categories || []).join(", "))}</small></p>
          ${s.last_error ? `<p class="muted"><small>Note: ${esc(s.last_error)}</small></p>` : ""}
        </div>`).join("")}
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>CrUX Real-User Experience (28d)</h3>
        ${(extData.crux || []).length
          ? `<pre class="mono" style="white-space:pre-wrap">${esc(JSON.stringify(extData.crux[0].payload, null, 2))}</pre>`
          : `<div class="empty-state">No CrUX records imported for this target.</div>`}
      </div>
      <div class="card table-wrap">
        <h3>Tranco Top Domains Catalog (Select to Monitor)</h3>
        <table>
          <thead><tr><th>Rank</th><th>Domain</th><th>Action</th></tr></thead>
          <tbody>
            ${(trancoData.domains || []).map((d) => `
              <tr>
                <td class="mono">#${d.rank}</td>
                <td class="mono">${esc(d.domain)}</td>
                <td><button class="btn btn-sm btn-secondary" data-tranco-add="${esc(d.domain)}">Add Target</button></td>
              </tr>`).join("") || `<tr><td colspan="3" class="muted">Click "Sync Tranco Top 100" to load discovery catalog.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;
  $("exTarget").onchange = (e) => { state.selectedTargetId = Number(e.target.value); renderView(); };
  $("exCruxBtn").onclick = async () => { const r = await api(`/api/v2/external/${tid}/crux`, { method: "POST" }); $("exNote").textContent = r.note; renderView(); };
  $("exRipeBtn").onclick = async () => { const r = await api(`/api/v2/external/${tid}/ripe-atlas`, { method: "POST" }); $("exNote").textContent = r.note; renderView(); };
  $("exHarBtn").onclick = async () => { const r = await api(`/api/v2/external/${tid}/http-archive`, { method: "POST" }); $("exNote").textContent = r.note; renderView(); };
  $("exTrancoBtn").onclick = async () => { const r = await api("/api/v2/external/tranco/sync", { method: "POST" }); $("exNote").textContent = r.note; renderView(); };
  root.querySelectorAll("[data-src-toggle]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/v2/external/sources/${b.dataset.srcToggle}`, { method: "PATCH", body: JSON.stringify({ enabled: b.dataset.enabled !== "true" }) });
      renderView();
    };
  });
  root.querySelectorAll("[data-tranco-add]").forEach((b) => {
    b.onclick = async () => {
      try {
        await api("/api/v2/targets", { method: "POST", body: JSON.stringify({ url: `https://${b.dataset.trancoAdd}`, name: b.dataset.trancoAdd }) });
        $("exNote").textContent = `Added https://${b.dataset.trancoAdd} to monitoring list.`;
        loadTargetsList();
      } catch (err) {
        setBanner(err.message);
      }
    };
  });
}

async function renderSettings(root) {
  const data = await api("/api/v2/settings");
  const s = data.settings;
  const ol = data.ollama;
  const models = ol.models_available || [];

  root.innerHTML = `
    <div class="page-header"><h2>Application Settings</h2></div>
    <div class="grid-2">
      <div class="card">
        <h3>Local Ollama LLM Configuration</h3>
        <form id="settingsForm" class="form-grid">
          <div class="form-field full"><label>Ollama Base URL</label><input id="stOllamaUrl" value="${esc(s.ollama_url)}"></div>
          <div class="form-field full">
            <label>Installed Model (${models.length} discovered)</label>
            <select id="stOllamaModel">
              ${models.length
                ? models.map((m) => `<option value="${esc(m.name)}"${m.name === s.ollama_model ? " selected" : ""}>${esc(m.name)} (${m.parameter_size || "?"})</option>`).join("")
                : `<option value="">No models installed</option>`}
            </select>
          </div>
          <div class="form-field"><label>Inference Timeout (sec)</label><input id="stTimeout" type="number" min="10" max="300" value="${s.ollama_timeout_sec}"></div>
          <div class="form-field full" style="display:flex;flex-direction:row;gap:10px">
            <button class="btn" type="submit">Save Settings</button>
            <button class="btn btn-secondary" type="button" id="stTestAi">Test AI Connection</button>
          </div>
        </form>
        <div id="stTestOut" class="muted" style="margin-top:10px"></div>
      </div>
      <div class="card">
        <h3>External Keys & Data Retention</h3>
        <p>CrUX API Key: ${s.crux_api_configured ? statusBadge("online") : statusBadge("warn")} <small class="muted">(env: WEBSENTINEL_CRUX_API_KEY)</small></p>
        <p>HTTP Archive Endpoint: ${s.har_endpoint_configured ? statusBadge("online") : statusBadge("warn")} <small class="muted">(env: WEBSENTINEL_HAR_ENDPOINT)</small></p>
        <p>SMTP Password: ${s.smtp_password_configured ? statusBadge("online") : statusBadge("warn")} <small class="muted">(env: WEBSENTINEL_SMTP_PASSWORD)</small></p>
        <p>Webhook Secret: ${s.webhook_secret_configured ? statusBadge("online") : statusBadge("warn")} <small class="muted">(env: WEBSENTINEL_WEBHOOK_SECRET)</small></p>
        <hr style="border-color:var(--border)">
        <div style="display:flex;gap:8px;align-items:center">
          <input id="stRetDays" type="number" min="7" max="3650" value="90" style="width:100px">
          <button class="btn btn-secondary" id="stPruneBtn">Prune Old Checks</button>
        </div>
        <div id="stPruneOut" class="muted" style="margin-top:8px"></div>
      </div>
    </div>
  `;
  $("settingsForm").onsubmit = async (e) => {
    e.preventDefault();
    await api("/api/v2/settings", {
      method: "PATCH",
      body: JSON.stringify({
        ollama_url: $("stOllamaUrl").value.trim(),
        ollama_model: $("stOllamaModel").value || null,
        ollama_timeout_sec: Number($("stTimeout").value),
      }),
    });
    renderView();
  };
  $("stTestAi").onclick = async () => {
    $("stTestAi").disabled = true;
    $("stTestOut").textContent = "Running real /api/chat inference test (may take 30-90s on cold load)…";
    const res = await api("/api/v2/assistant/test", { method: "POST" });
    $("stTestOut").textContent = res.ok
      ? `Inference succeeded (${res.model}, ${res.latency_ms}ms): ${res.response}`
      : `Inference failed: ${res.error}`;
    $("stTestAi").disabled = false;
  };
  $("stPruneBtn").onclick = async () => {
    const days = Number($("stRetDays").value);
    const res = await api(`/api/v2/dataset/prune?retention_days=${days}`, { method: "POST" });
    $("stPruneOut").textContent = `Pruned ${res.deleted_checks} checks and ${res.deleted_predictions} predictions.`;
  };
}

async function renderAlerts(root) {
  const [alData, ruleData] = await Promise.all([
    api(`/api/v2/alerts?status=${encodeURIComponent(state.alertStatusFilter)}&severity=${encodeURIComponent(state.alertSeverityFilter)}`),
    api("/api/v2/alert-rules"),
  ]);
  const alerts = alData.alerts || [];
  const rules = ruleData.rules || [];

  root.innerHTML = `
    <div class="page-header">
      <h2>Alert Centre</h2>
      <div class="topbar-right">
        <select id="alStatus">
          ${["all", "open", "acknowledged", "resolved"].map((s) => `<option value="${s}"${state.alertStatusFilter === s ? " selected" : ""}>Status: ${s}</option>`).join("")}
        </select>
        <select id="alSev">
          ${["all", "critical", "high", "medium", "low", "informational"].map((s) => `<option value="${s}"${state.alertSeverityFilter === s ? " selected" : ""}>Severity: ${s}</option>`).join("")}
        </select>
      </div>
    </div>
    <div class="card table-wrap" style="margin-bottom:16px">
      <h3>Alert History</h3>
      <table>
        <thead><tr><th>ID</th><th>Website</th><th>Severity</th><th>Type</th><th>Status</th><th>Delivery</th><th>Message</th><th>Actions</th></tr></thead>
        <tbody>
          ${alerts.map((a) => `
            <tr>
              <td class="mono">#${a.id}</td>
              <td><b>${esc(a.target_name)}</b></td>
              <td>${statusBadge(a.severity === "critical" || a.severity === "high" ? "offline" : "warn")} <small>${esc(a.severity)}</small></td>
              <td class="mono">${esc(a.alert_type)}</td>
              <td>${statusBadge(a.status)}</td>
              <td class="mono">${esc(a.delivery_status)} (${a.attempts})</td>
              <td class="muted">${esc(a.message)}</td>
              <td style="display:flex;gap:6px">
                ${a.status === "open" ? `<button class="btn btn-sm btn-secondary" data-al-ack="${a.id}">Ack</button>` : ""}
                ${a.status !== "resolved" ? `<button class="btn btn-sm" data-al-res="${a.id}">Resolve</button>` : "—"}
              </td>
            </tr>`).join("") || `<tr><td colspan="8" class="muted">No alerts recorded.</td></tr>`}
        </tbody>
      </table>
    </div>
    <div class="card table-wrap">
      <h3>Alert Rules Configuration</h3>
      <table>
        <thead><tr><th>Rule</th><th>Type</th><th>Severity</th><th>Cooldown</th><th>Enabled</th></tr></thead>
        <tbody>
          ${rules.map((r) => `
            <tr>
              <td><b>${esc(r.name)}</b></td>
              <td class="mono">${esc(r.rule_type)}</td>
              <td>${esc(r.severity)}</td>
              <td class="mono">${r.cooldown_sec}s</td>
              <td><button class="btn btn-sm btn-secondary" data-rule-toggle="${r.id}" data-enabled="${r.enabled}">${r.enabled ? "Enabled" : "Disabled"}</button></td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
  $("alStatus").onchange = (e) => { state.alertStatusFilter = e.target.value; renderView(); };
  $("alSev").onchange = (e) => { state.alertSeverityFilter = e.target.value; renderView(); };
  root.querySelectorAll("[data-al-ack]").forEach((b) => {
    b.onclick = async () => { await api(`/api/v2/alerts/${b.dataset.alAck}`, { method: "PATCH", body: JSON.stringify({ status: "acknowledged" }) }); renderView(); };
  });
  root.querySelectorAll("[data-al-res]").forEach((b) => {
    b.onclick = async () => { await api(`/api/v2/alerts/${b.dataset.alRes}`, { method: "PATCH", body: JSON.stringify({ status: "resolved" }) }); renderView(); };
  });
  root.querySelectorAll("[data-rule-toggle]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/v2/alert-rules/${b.dataset.ruleToggle}`, { method: "PATCH", body: JSON.stringify({ enabled: b.dataset.enabled !== "1" }) });
      renderView();
    };
  });
}

async function renderNotifications(root) {
  const data = await api("/api/v2/notifications");
  const channels = data.channels || [];
  const smtp = data.smtp_status || {};
  const rules = data.rules || [];
  const history = data.history || [];

  root.innerHTML = `
    <div class="page-header">
      <h2>Notification Settings</h2>
      <div class="topbar-right">
        <button class="btn btn-secondary" id="testEmailBtn">Send Test Email</button>
        <button class="btn" id="testNotifBtn">Test Enabled Channels</button>
      </div>
    </div>
    <div id="notifResult" class="muted" style="margin-bottom:12px"></div>
    <div class="card" style="margin-bottom:16px">
      <h3>SMTP Environment Configuration ${smtp.configured ? statusBadge("online") : statusBadge("warn")}</h3>
      <p class="muted">${esc(smtp.note || "SMTP status unavailable.")}</p>
      <p class="mono"><small>Host: ${esc(smtp.smtp_host || "N/A")} | Port: ${esc(smtp.smtp_port || 587)} | From: ${esc(smtp.smtp_from || "N/A")} | To: ${esc(smtp.smtp_to || "N/A")} | Password Set: ${smtp.smtp_password_configured ? "Yes" : "No"}</small></p>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Configured Channels</h3>
        ${channels.length
          ? `<ul>${channels.map((c) => `<li><b>${esc(c.name)}</b> (${esc(c.channel_type)}) — <span class="mono">${esc(JSON.stringify(c.config))}</span></li>`).join("")}</ul>`
          : `<div class="empty-state" style="padding:12px">No custom channels registered. ${smtp.configured ? "Env-var SMTP will be used for alerts." : "Alerts remain UI-only until SMTP or a webhook channel is configured."}</div>`}
      </div>
      <div class="card">
        <h3>Add Webhook / Email Channel</h3>
        <p class="muted">Secrets (SMTP password, webhook HMAC secret) must be set via environment variables, never stored in code.</p>
        <form id="notifForm" class="form-grid">
          <div class="form-field"><label>Name</label><input id="nfName" required placeholder="Ops Webhook"></div>
          <div class="form-field"><label>Type</label><select id="nfType"><option value="webhook">Webhook</option><option value="email">Email</option></select></div>
          <div class="form-field full"><label>Webhook URL or Recipient Email</label><input id="nfTarget" required placeholder="https://hooks.example.com/alert or ops@example.com"></div>
          <div class="form-field full"><label>SMTP Host (Email only)</label><input id="nfSmtp" placeholder="smtp.example.com"></div>
          <div class="form-field full"><button class="btn" type="submit">Add Channel</button></div>
        </form>
      </div>
    </div>
    <div class="card table-wrap" style="margin-top:16px">
      <h3>Alert Notification Triggers</h3>
      <table>
        <thead><tr><th>Rule Type</th><th>Severity</th><th>Cooldown (s)</th><th>Enabled</th><th>Action</th></tr></thead>
        <tbody>
          ${rules.map((r) => `
            <tr>
              <td class="mono">${esc(r.rule_type)}</td>
              <td>${statusBadge(r.severity === "critical" || r.severity === "high" ? "open" : "warn")} ${esc(r.severity)}</td>
              <td class="mono">${r.cooldown_sec}</td>
              <td>${r.enabled ? statusBadge("online") : statusBadge("muted")}</td>
              <td><button class="btn btn-secondary btn-sm" data-toggle-rule="${r.id}" data-enabled="${r.enabled ? 0 : 1}">${r.enabled ? "Disable" : "Enable"}</button></td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
    <div class="card table-wrap" style="margin-top:16px">
      <h3>Notification Delivery History</h3>
      <table>
        <thead><tr><th>Time (UTC)</th><th>Website</th><th>Alert</th><th>Channel</th><th>Delivery Status</th><th>Attempts</th><th>Error</th></tr></thead>
        <tbody>
          ${history.map((h) => `
            <tr>
              <td class="mono">${esc((h.created_at || "").slice(0, 19))}</td>
              <td>${esc(h.target_name)}</td>
              <td class="mono">${esc(h.alert_type)}</td>
              <td class="mono">${esc(h.channel)}</td>
              <td>${statusBadge(h.delivery_status === "sent" ? "online" : h.delivery_status === "failed" ? "offline" : "warn")} ${esc(h.delivery_status)}</td>
              <td class="mono">${h.attempts ?? 0}</td>
              <td class="muted">${esc(h.last_error || "N/A")}</td>
            </tr>`).join("") || `<tr><td colspan="7" class="muted">No notification deliveries recorded yet.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;
  $("testEmailBtn").onclick = async () => {
    const res = await api("/api/v2/notifications/test", { method: "POST", body: JSON.stringify({ mode: "smtp" }) });
    const msg = `SMTP test: ${res.delivery_status}${res.last_error ? " — " + res.last_error : ""}`;
    $("notifResult").textContent = msg;
    notify({ type: res.delivery_status === "sent" ? "success" : "error", message: msg, dedupKey: "smtp_test" });
  };
  $("testNotifBtn").onclick = async () => {
    const res = await api("/api/v2/notifications/test", { method: "POST", body: JSON.stringify({ mode: "channels" }) });
    const msg = `Channel test: ${res.delivery_status} (attempts: ${res.attempts}${res.last_error ? ", error: " + res.last_error : ""})`;
    $("notifResult").textContent = msg;
    notify({ type: res.delivery_status === "sent" ? "success" : "warning", message: msg, dedupKey: "chan_test" });
  };
  root.querySelectorAll("[data-toggle-rule]").forEach((btn) => {
    btn.onclick = async () => {
      await api(`/api/v2/alert-rules/${btn.dataset.toggleRule}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: btn.dataset.enabled === "1" }),
      });
      renderView();
    };
  });
  $("notifForm").onsubmit = async (e) => {
    e.preventDefault();
    const type = $("nfType").value;
    const cfg = type === "webhook"
      ? { url: $("nfTarget").value.trim() }
      : { to_email: $("nfTarget").value.trim(), smtp_host: $("nfSmtp").value.trim() };
    await api("/api/v2/notifications", {
      method: "POST",
      body: JSON.stringify({ name: $("nfName").value.trim(), channel_type: type, config: cfg }),
    });
    renderView();
  };
}

async function renderDataset(root) {
  await loadTargetsList();
  const tid = $("dsTarget")?.value || "";
  const [q, recData] = await Promise.all([
    api("/api/v2/dataset/readiness"),
    api(`/api/v2/dataset/records?limit=50${tid ? `&target_id=${tid}` : ""}`),
  ]);
  const mr = q.model_readiness;

  root.innerHTML = `
    <div class="page-header">
      <h2>Dataset Explorer & Data Quality</h2>
      <select id="dsTarget">
        <option value="">All Websites</option>
        ${state.targets.map((t) => `<option value="${t.id}"${String(t.id) === String(tid) ? " selected" : ""}>${esc(t.name)}</option>`).join("")}
      </select>
    </div>
    <div class="kpi-grid">
      <div class="card kpi-card"><small>Total Records</small><strong>${q.total_records}</strong></div>
      <div class="card kpi-card"><small>Span Days</small><strong>${q.collection_period.span_days} d</strong></div>
      <div class="card kpi-card"><small>Failure Rate</small><strong>${q.failure_percentage}%</strong></div>
      <div class="card kpi-card"><small>Duplicate Groups</small><strong>${q.duplicate_records}</strong></div>
      <div class="card kpi-card"><small>Isolation Forest Gate</small><strong>${mr.isolation_forest.ready ? "READY" : "PENDING"}</strong></div>
      <div class="card kpi-card"><small>Forecasting Gate</small><strong>${mr.forecasting.ready ? "READY" : "PENDING"}</strong></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Missing Value Rates (%)</h3>
        <div id="dsMissingChart"></div>
      </div>
      <div class="card">
        <h3>Data Quality & ML Readiness Warnings</h3>
        <ul>${(q.data_quality_warnings || []).map((w) => `<li>${esc(w)}</li>`).join("") || "<li>No quality warnings.</li>"}</ul>
        <p class="muted">IF: ${esc(mr.isolation_forest.current)} (req: ${esc(mr.isolation_forest.requirement)})</p>
        <p class="muted">Forecast: ${esc(mr.forecasting.current)} (req: ${esc(mr.forecasting.requirement)})</p>
      </div>
    </div>
    <div class="card table-wrap">
      <h3>Primary Monitoring Dataset (Latest 50 Records)</h3>
      <table>
        <thead><tr><th>Timestamp</th><th>Website</th><th>Code</th><th>Up</th><th>DNS</th><th>TCP</th><th>TLS</th><th>TTFB</th><th>Total</th></tr></thead>
        <tbody>
          ${(recData.records || []).map((r) => `
            <tr>
              <td class="mono">${esc(r.checked_at.slice(0, 19))}</td>
              <td>${esc(r.website_name)}</td>
              <td class="mono">${r.status_code}</td>
              <td>${r.is_up ? statusBadge("online") : statusBadge("offline")}</td>
              <td class="mono">${fmt(r.dns_ms)}</td>
              <td class="mono">${fmt(r.tcp_ms)}</td>
              <td class="mono">${fmt(r.tls_ms)}</td>
              <td class="mono">${fmt(r.ttfb_ms)}</td>
              <td class="mono">${fmt(r.total_ms)}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
  renderBarChart(
    $("dsMissingChart"),
    Object.entries(q.missing_value_percentage || {}).map(([col, pct]) => ({ label: col, value: pct, color: "#f5b971" })),
    { unit: "%" }
  );
  $("dsTarget").onchange = () => renderView();
}

async function renderAiInsights(root) {
  await loadTargetsList();
  const tid = state.selectedTargetId || (state.targets[0] && state.targets[0].id);
  const [mlStatus, predData, fcData, bench] = await Promise.all([
    api("/api/v2/ml/status"),
    api("/api/v2/ml/predictions?limit=50"),
    tid ? api(`/api/v2/ml/forecast/${tid}`) : Promise.resolve({ status: "insufficient_data", forecast: [] }),
    api("/api/v2/ml/benchmark"),
  ]);

  const ifState = mlStatus.isolation_forest_state;
  const meta = mlStatus.model;
  const dsSum = mlStatus.dataset_summary || {};
  const bEval = bench.evaluation || {};
  const bCm = bEval.confusion_matrix || {};

  root.innerHTML = `
    <div class="page-header">
      <h2>ML Insights & Performance Forecasting</h2>
      <div class="topbar-right">
        <select id="aiTarget">${state.targets.map((t) => `<option value="${t.id}"${t.id === tid ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select>
        <button class="btn btn-secondary" id="trainIfBtn">Train WebSentinel Model</button>
        <button class="btn" id="predictIfBtn">Score WebSentinel Checks</button>
      </div>
    </div>
    <div id="aiActionMsg" class="muted" style="margin-bottom:12px"></div>

    <h3 style="margin:6px 0 10px;color:var(--accent)">SECTION A — WEBSENTINEL TELEMETRY MODELS (Source: Local sentinel.db)</h3>
    <div class="grid-2">
      <div class="card">
        <h3>Isolation Forest: ${statusBadge(ifState === "training_completed" ? "online" : "warn")} <span class="mono">${esc(ifState)}</span></h3>
        <p>${esc(mlStatus.message || "")}</p>
        <p class="mono">Observed: ${dsSum.total_records || 0} checks over ${dsSum.collection_period ? dsSum.collection_period.span_days : 0} days</p>
        <p class="mono">Readiness: ${esc(mlStatus.readiness.isolation_forest.current)} (req: ${esc(mlStatus.readiness.isolation_forest.requirement)})</p>
        <p>Predictions: <b>${mlStatus.total_predictions}</b> | Anomalies: <b>${mlStatus.anomaly_count}</b></p>
        ${meta ? `<p class="muted"><small>Version: ${esc(meta.model_version)} | Trained: ${esc(meta.trained_at)}</small></p>` : ""}
        <p class="muted"><small>${esc(mlStatus.limitations)}</small></p>
      </div>
      <div class="card">
        <h3>Latency Forecasting (${esc(fcData.status)})</h3>
        ${fcData.status === "ok"
          ? `<div id="aiFcChart" class="chart-box"></div><small class="muted">Holdout MAE: ${fcData.evaluation.mae_ms}ms vs Baseline MAE: ${fcData.evaluation.baseline_mae_ms}ms</small>`
          : `<div class="empty-state">${esc(fcData.message || "Insufficient historical telemetry for forecasting.")}</div>`}
      </div>
    </div>

    <h3 style="margin:18px 0 10px;color:var(--warn)">SECTION B — EXTERNAL BENCHMARK ANALYSIS (Source: Public NAB Dataset)</h3>
    <div class="card" style="border-left:4px solid var(--warn);margin-bottom:16px">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
        <div>
          <b>${esc(bench.model_id || "EXTERNAL_BENCHMARK_MODEL")}</b> ${statusBadge(bench.status === "trained" ? "online" : "warn")}
          <p class="muted" style="margin:4px 0">${esc(bench.label || "")}</p>
        </div>
        <button class="btn btn-secondary btn-sm" id="trainBenchBtn">Re-train NAB Benchmark</button>
      </div>
      ${bench.status === "trained" ? `
        <div class="kpi-grid" style="margin-top:12px">
          <div class="card kpi-card"><small>Dataset Records</small><strong>${bench.dataset.total_records}</strong></div>
          <div class="card kpi-card"><small>Train / Holdout</small><strong style="font-size:18px">${bench.split.train_samples} / ${bench.split.holdout_samples}</strong></div>
          <div class="card kpi-card"><small>Precision</small><strong>${bEval.precision}</strong></div>
          <div class="card kpi-card"><small>Recall</small><strong>${bEval.recall}</strong></div>
          <div class="card kpi-card"><small>F1 Score</small><strong>${bEval.f1}</strong></div>
          <div class="card kpi-card"><small>Holdout Anomalies</small><strong>${bEval.holdout_predicted_anomalies}</strong></div>
        </div>
        <p class="mono"><small>Provenance: ${esc(bench.dataset.official_source || "NAB")} | File: ${esc(bench.dataset.file)} (${esc(bench.dataset.metric_name)}) | Range: ${esc(bench.dataset.date_range.start)} to ${esc(bench.dataset.date_range.end)} | Version: ${esc(bench.model_version)}</small></p>
        <p class="mono"><small>Confusion Matrix (Holdout): TN=${bCm.tn}, FP=${bCm.fp}, FN=${bCm.fn}, TP=${bCm.tp}</small></p>
        <p class="muted"><small><b>Experimental Notice & Limitations:</b> ${esc(bench.limitations)}</small></p>
        <div style="margin-top:12px">
          <h4>NAB Time-Series Visualization (AWS ELB Request Count)</h4>
          <div id="benchSeriesChart" class="chart-box"></div>
        </div>
        <div class="table-wrap" style="margin-top:12px">
          <h4>External Benchmark Anomaly History (Reproducible NAB Holdout Predictions)</h4>
          <table>
            <thead><tr><th>NAB Timestamp (UTC)</th><th>Metric (elb_request_count)</th><th>Anomaly Score</th><th>Within NAB Label Window</th></tr></thead>
            <tbody>
              ${((bench.holdout_predictions && bench.holdout_predictions.length ? bench.holdout_predictions : bench.sample_detections) || []).slice(0, 20).map((d) => `
                <tr>
                  <td class="mono">${esc(d.timestamp)}</td>
                  <td class="mono">${d.value}</td>
                  <td class="mono">${d.anomaly_score}</td>
                  <td>${d.within_nab_window ? statusBadge("online") : statusBadge("warn")}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      ` : `<div class="empty-state">External benchmark model not trained yet. Click Re-train NAB Benchmark.</div>`}
    </div>

    <div class="card table-wrap">
      <h3>WebSentinel Anomaly History (Source: Local sentinel.db)</h3>
      <table>
        <thead><tr><th>Predicted At</th><th>Website</th><th>Model</th><th>Score</th><th>Anomalous</th><th>Explanation</th></tr></thead>
        <tbody>
          ${(predData.predictions || []).map((p) => `
            <tr>
              <td class="mono">${esc(p.predicted_at.slice(0, 19))}</td>
              <td>${esc(p.target_name)}</td>
              <td class="mono">${esc(p.model_version)}</td>
              <td class="mono">${fmt(p.anomaly_score)}</td>
              <td>${p.is_anomaly ? statusBadge("offline") : statusBadge("online")}</td>
              <td class="muted">${esc(p.explanation)}</td>
            </tr>`).join("") || `<tr><td colspan="6" class="muted">No WebSentinel telemetry predictions stored yet (awaiting 7-day data readiness).</td></tr>`}
        </tbody>
      </table>
    </div>
  `;
  if (fcData.status === "ok") {
    renderLineChart(
      $("aiFcChart"),
      (fcData.forecast || []).map((f) => ({ label: f.timestamp.slice(11, 16), value: f.predicted_ms })),
      { unit: " ms", color: "#53d9ae" }
    );
  }
  if (bench.status === "trained" && (bench.series_preview || []).length && $("benchSeriesChart")) {
    renderLineChart(
      $("benchSeriesChart"),
      bench.series_preview.map((pt) => ({ label: pt.timestamp.slice(5, 16), value: pt.value })),
      { unit: " req", color: "#f5b971" }
    );
  }
  $("aiTarget").onchange = (e) => { state.selectedTargetId = Number(e.target.value); renderView(); };
  $("trainIfBtn").onclick = async () => {
    const res = await api("/api/v2/ml/isolation-forest/train", { method: "POST" });
    notify({ type: res.status === "trained" ? "success" : "warning", message: res.message || `Trained ${res.model_version}`, dedupKey: "train_ws" });
    renderView();
  };
  $("predictIfBtn").onclick = async () => {
    const res = await api("/api/v2/ml/isolation-forest/predict", { method: "POST" });
    notify({ type: "info", message: `WebSentinel inference status: ${res.status}`, dedupKey: "pred_ws" });
    renderView();
  };
  $("trainBenchBtn").onclick = async () => {
    $("trainBenchBtn").disabled = true;
    await api("/api/v2/ml/benchmark/train", { method: "POST" });
    notify({ type: "success", message: "NAB External Benchmark model trained and evaluated.", dedupKey: "train_nab" });
    renderView();
  };
}

async function renderAssistant(root) {
  await loadTargetsList();
  const status = await api("/api/v2/assistant/status");
  const suggestions = [
    "Which website has the lowest latency?",
    "Which websites have SSL certificates expiring soon?",
    "Summarize the last seven days of monitoring.",
    "What performance problems should I investigate?",
  ];

  root.innerHTML = `
    <div class="page-header">
      <h2>Local AI Website Assistant</h2>
      <div class="topbar-right">
        <span>Server: ${status.server_reachable ? statusBadge("online") : statusBadge("offline")}</span>
        <span>Model: ${status.selected_model_installed ? statusBadge("online") : statusBadge("warn")} <span class="mono">${esc(status.selected_model || "None")}</span></span>
        <span>Last Inference: ${status.last_inference_ok === true ? statusBadge("online") : status.last_inference_ok === false ? statusBadge("offline") : statusBadge("pending")}</span>
        <button class="btn btn-secondary btn-sm" id="testAiConnBtn">Test AI Connection</button>
      </div>
    </div>
    ${status.setup_instruction ? `<div class="error-banner">${esc(status.setup_instruction)}</div>` : ""}
    ${status.last_inference_error ? `<div class="muted" style="margin-bottom:8px"><small>Last inference note: ${esc(status.last_inference_error)}</small></div>` : ""}
    <div id="aiTestBanner" class="muted" style="margin-bottom:8px"></div>
    <div class="card" style="margin-bottom:14px">
      <div class="tabs" style="margin-bottom:10px">
        ${suggestions.map((q) => `<button class="tab-btn" data-suggest="${esc(q)}">${esc(q)}</button>`).join("")}
      </div>
      <form id="chatForm" style="display:flex;gap:8px;flex-wrap:wrap">
        <select id="chatTarget"><option value="">All Websites</option>${state.targets.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join("")}</select>
        <input id="chatInput" style="flex:1;min-width:240px" placeholder="Ask about website latency, SSL, or incidents…" required>
        <button class="btn" type="submit" id="chatSendBtn">Ask Assistant</button>
      </form>
    </div>
    <div id="chatLog">
      ${state.chatHistory.map((item) => `
        <div class="card" style="margin-bottom:10px">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <b>You: ${esc(item.question)}</b>
            ${item.mode === "ollama" ? statusBadge("online") : statusBadge("warn")}
          </div>
          <p><b>Source:</b> ${item.mode === "ollama" ? `Ollama (${esc(item.model)}, ${item.inference_latency_ms}ms)` : "Deterministic telemetry fallback"}</p>
          <p><b>Observed Facts:</b> ${esc(item.observed_facts)}</p>
          ${item.ai_interpretation ? `<p><b>AI Analysis:</b> ${esc(item.ai_interpretation)}</p>` : ""}
          ${item.inference_error ? `<p class="muted"><small>Fallback reason: ${esc(item.inference_error)}</small></p>` : ""}
          <p class="muted"><small>${esc(item.limitations)}</small></p>
        </div>`).join("") || `<div class="empty-state">Ask a question above. Responses are strictly grounded in WebSentinel database queries.</div>`}
    </div>
  `;

  $("testAiConnBtn").onclick = async () => {
    $("testAiConnBtn").disabled = true;
    $("aiTestBanner").textContent = "Testing real Ollama /api/chat inference…";
    const res = await api("/api/v2/assistant/test", { method: "POST" });
    $("aiTestBanner").textContent = res.ok
      ? `Test passed (${res.model}, ${res.latency_ms}ms): ${res.response}`
      : `Test failed: ${res.error}`;
    renderView();
  };
  root.querySelectorAll("[data-suggest]").forEach((b) => {
    b.onclick = () => { $("chatInput").value = b.dataset.suggest; };
  });
  $("chatForm").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("chatInput").value.trim();
    const tid = $("chatTarget").value ? Number($("chatTarget").value) : null;
    $("chatSendBtn").disabled = true;
    $("chatSendBtn").textContent = "Querying…";
    try {
      const res = await api("/api/v2/assistant/query", { method: "POST", body: JSON.stringify({ question: q, target_id: tid }) });
      state.chatHistory.unshift(res);
      renderView();
    } catch (err) {
      setBanner(err.message);
    }
  };
}

function openTargetModal(target) {
  state.editingTargetId = target ? target.id : null;
  state.submittingTarget = false;
  $("modalTitle").textContent = target ? "Edit Website" : "Add Website";
  $("fUrl").value = target ? target.url : "";
  $("fName").value = target ? target.name : "";
  $("fInterval").value = target ? target.interval_sec : 300;
  $("fLatencyWarn").value = target ? target.latency_warn_ms : 1000;
  $("fTlsWarn").value = target ? target.tls_warn_days : 30;
  $("modalError").classList.add("hidden");
  $("modalVerifyBox").classList.add("hidden");
  $("fSubmit").disabled = false;
  $("fSubmit").textContent = target ? "Save Changes" : "Save & Assess";
  $("targetModal").classList.remove("hidden");
  $("fUrl").focus();
}

function closeTargetModal() {
  $("targetModal").classList.add("hidden");
  state.submittingTarget = false;
}

async function runModalUrlVerify() {
  const rawUrl = $("fUrl").value.trim();
  const box = $("modalVerifyBox");
  const errEl = $("modalError");
  errEl.classList.add("hidden");
  if (!rawUrl) {
    errEl.textContent = "Please enter a website URL or domain (e.g. example.com or https://example.com).";
    errEl.classList.remove("hidden");
    return null;
  }
  $("fVerifyBtn").disabled = true;
  $("fVerifyBtn").textContent = "Verifying…";
  box.classList.remove("hidden");
  box.innerHTML = `<span class="muted">Running syntax, SSRF, duplicate, DNS, and connectivity checks…</span>`;
  try {
    const v = await api("/api/v2/targets/verify", {
      method: "POST",
      body: JSON.stringify({ url: rawUrl, check_reachability: true }),
    });
    const badge = v.can_save ? statusBadge("online") : statusBadge("offline");
    box.innerHTML = `
      <div>${badge} <b>${esc(v.status_category)}</b> — ${esc(v.message)}</div>
      <div class="muted" style="margin-top:4px">
        Normalized: <span class="mono">${esc(v.normalized_url)}</span> ·
        DNS: ${v.dns_resolved ? "OK (" + esc((v.resolved_ips || [])[0]) + ")" : "Failed"} ·
        HTTP: ${v.http_status || "—"}
      </div>
    `;
    if (v.normalized_url && v.valid_syntax) {
      $("fUrl").value = v.normalized_url;
    }
    return v;
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
    box.classList.add("hidden");
    return null;
  } finally {
    $("fVerifyBtn").disabled = false;
    $("fVerifyBtn").textContent = "Verify URL";
  }
}

async function submitTargetForm(e) {
  e.preventDefault();
  if (state.submittingTarget) return;
  const errEl = $("modalError");
  errEl.classList.add("hidden");

  const payload = {
    url: $("fUrl").value.trim(),
    name: $("fName").value.trim() || null,
    interval_sec: Number($("fInterval").value),
    latency_warn_ms: Number($("fLatencyWarn").value),
    tls_warn_days: Number($("fTlsWarn").value),
  };

  try {
    if (!payload.url) {
      throw new Error("Website URL cannot be empty.");
    }
    state.submittingTarget = true;
    $("fSubmit").disabled = true;
    $("fSubmit").textContent = state.editingTargetId ? "Saving…" : "Validating & Saving…";

    if (state.editingTargetId) {
      await api(`/api/v2/targets/${state.editingTargetId}`, { method: "PATCH", body: JSON.stringify(payload) });
      closeTargetModal();
      notify({ type: "success", message: "Website updated successfully.", dedupKey: `edit:${state.editingTargetId}` });
      renderView();
    } else {
      const res = await api("/api/v2/targets", { method: "POST", body: JSON.stringify(payload) });
      const created = res.target;
      state.selectedTargetId = created.id;
      closeTargetModal();
      notify({ type: "success", message: `Added ${created.name} (${created.url}).`, dedupKey: `add:${created.id}` });
      try {
        const assessRes = await api(`/api/v2/targets/${created.id}/assess`, { method: "POST" });
        state.selectedAssessment = assessRes.assessment;
        navigate("assessment");
      } catch {
        navigate("websites");
      }
    }
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    state.submittingTarget = false;
    $("fSubmit").disabled = false;
    $("fSubmit").textContent = state.editingTargetId ? "Save Changes" : "Save & Assess";
  }
}

async function renderView() {
  setActiveNav();
  const root = $("viewRoot");
  try {
    if (state.view === "overview") await renderOverview(root);
    else if (state.view === "websites") await renderWebsites(root);
    else if (state.view === "live") await renderLive(root);
    else if (state.view === "assessment") await renderAssessment(root);
    else if (state.view === "details") await renderTargetDetails(root);
    else if (state.view === "performance") await renderPerformance(root);
    else if (state.view === "network") await renderNetwork(root);
    else if (state.view === "incidents") await renderIncidents(root);
    else if (state.view === "alerts") await renderAlerts(root);
    else if (state.view === "notifications") await renderNotifications(root);
    else if (state.view === "security") await renderSecurity(root);
    else if (state.view === "dataset") await renderDataset(root);
    else if (state.view === "external") await renderExternal(root);
    else if (state.view === "ai") await renderAiInsights(root);
    else if (state.view === "assistant") await renderAssistant(root);
    else if (state.view === "reports") await renderReports(root);
    else if (state.view === "settings") await renderSettings(root);
  } catch (err) {
    notify({ type: "error", message: `Failed to load ${state.view}: ${err.message}`, dedupKey: `view_err:${state.view}` });
  }
}

function toggleMobileSidebar(open) {
  const sidebar = $("sidebar");
  const backdrop = $("sidebarBackdrop");
  const toggle = $("menuToggle");
  const isOpen = open !== undefined ? open : !sidebar.classList.contains("open");
  sidebar.classList.toggle("open", isOpen);
  backdrop.classList.toggle("hidden", !isOpen);
  toggle.setAttribute("aria-expanded", String(isOpen));
}

function navigate(view) {
  state.view = view;
  clearNonPersistentToasts();
  toggleMobileSidebar(false);
  renderView();
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.onclick = () => navigate(btn.dataset.view);
  });
  $("menuToggle").onclick = () => toggleMobileSidebar();
  $("sidebarBackdrop").onclick = () => toggleMobileSidebar(false);
  $("globalRange").onchange = (e) => { state.range = e.target.value; renderView(); };
  $("runSweepBtn").onclick = async () => {
    await api("/check", { method: "POST" });
    notify({ type: "info", message: "Monitoring sweep triggered.", dedupKey: "manual_sweep" });
    setTimeout(renderView, 1200);
  };
  $("fVerifyBtn").onclick = runModalUrlVerify;
  $("modalCancel").onclick = closeTargetModal;
  $("targetForm").onsubmit = submitTargetForm;

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!$("targetModal").classList.contains("hidden")) closeTargetModal();
      toggleMobileSidebar(false);
    }
  });

  renderView();
  setInterval(() => {
    const modalOpen = !$("targetModal").classList.contains("hidden");
    const activeEl = document.activeElement;
    const userTyping = activeEl && $("viewRoot").contains(activeEl) && ["INPUT", "SELECT", "TEXTAREA"].includes(activeEl.tagName);
    if (!modalOpen && !userTyping && (state.view === "overview" || state.view === "incidents")) {
      renderView();
    }
  }, 15000);
});
