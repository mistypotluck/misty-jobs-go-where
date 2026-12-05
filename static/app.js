/* MistyJobsGoWhere — Frontend Controller */

const state = {
  activeTab: "feed",
  feedSource: "all",
  feedFilter: "active",
  feedQuery: "",
  appView: "board",
  appQuery: "",
  ownerAuthenticated: false,
  previewVisitor: false,
  jobs: [],
  applications: [],
  keywords: [],
  agencies: [],
  settings: {},
  overview: null,
};

const KANBAN_COLUMNS = [
  { title: "Saved", statuses: ["Saved"] },
  { title: "Applied", statuses: ["Applied"] },
  { title: "Recruiter Screen", statuses: ["Recruiter Screen"] },
  { title: "Interviewing", statuses: ["Interviewing", "Assessment"] },
  { title: "Offer", statuses: ["Offer"] },
  { title: "Closed / Archived", statuses: ["Rejected", "Withdrawn"] },
];

const ALL_STAGES = [
  "Saved",
  "Applied",
  "Recruiter Screen",
  "Interviewing",
  "Assessment",
  "Offer",
  "Rejected",
  "Withdrawn",
];

function isOwnerActive() {
  return state.ownerAuthenticated && !state.previewVisitor;
}

function esc(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtTime(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return iso;
    return d.toLocaleString("en-SG", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function toast(msg, isError = false) {
  const wrap = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), 4400);
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const opts = {
    ...options,
    method,
    cache: "no-store",
    headers: { ...(options.headers || {}) },
  };
  if (state.previewVisitor) {
    opts.headers["X-Preview-Visitor"] = "1";
  }
  if (opts.body && typeof opts.body !== "string") {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }

  let fetchUrl = path;
  if (method === "GET") {
    const sep = path.includes("?") ? "&" : "?";
    fetchUrl = `${path}${sep}_t=${Date.now()}`;
  }

  const resp = await fetch(fetchUrl, opts);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `HTTP ${resp.status}`);
  }
  return data;
}

/* ---- Mode UI Rendering ---- */
function applyModeUI() {
  const ownerActive = isOwnerActive();
  document.body.classList.toggle("mode-owner", ownerActive);
  document.body.classList.toggle("mode-visitor", !ownerActive);

  const pill = document.getElementById("mode-pill");
  const desc = document.getElementById("mode-desc");
  const actions = document.getElementById("mode-actions");
  const banner = document.getElementById("visitor-banner");
  const btnExitPreview = document.getElementById("btn-banner-exit-preview");
  const btnBannerUnlock = document.getElementById("btn-banner-unlock");
  const demoTag = document.getElementById("demo-tag");

  if (ownerActive) {
    pill.textContent = "Owner Mode";
    pill.className = "mode-pill owner";
    desc.textContent = "Full access to private tracker & rules";
    actions.innerHTML = `
      <button type="button" id="btn-preview-visitor" class="btn btn-secondary btn-sm" style="flex:1">Preview Visitor</button>
      <button type="button" id="btn-owner-logout" class="btn btn-ghost btn-sm" style="color:#cbd5e1;border-color:rgba(255,255,255,0.2)">Lock</button>
    `;
    banner.classList.add("hidden");
    demoTag.classList.add("hidden");
  } else {
    pill.textContent = "Visitor Mode";
    pill.className = "mode-pill visitor";
    desc.textContent = state.ownerAuthenticated
      ? "Previewing public portfolio view"
      : "Read-only portfolio showcase";
    if (state.ownerAuthenticated) {
      actions.innerHTML = `
        <button type="button" id="btn-exit-preview-side" class="btn btn-primary btn-sm btn-full">Back to Owner Mode</button>
      `;
      btnExitPreview.classList.remove("hidden");
      btnBannerUnlock.classList.add("hidden");
    } else {
      actions.innerHTML = `
        <button type="button" id="btn-unlock-owner-side" class="btn btn-primary btn-sm btn-full">Unlock Owner Mode</button>
      `;
      btnExitPreview.classList.add("hidden");
      btnBannerUnlock.classList.remove("hidden");
    }
    banner.classList.remove("hidden");
    demoTag.classList.remove("hidden");

    // If visitor was on owner-only filter ('untracked' or 'dismissed'), reset to 'active'
    if (state.feedFilter === "untracked" || state.feedFilter === "dismissed") {
      state.feedFilter = "active";
      document.querySelectorAll("#feed-filter-group .seg-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.filter === "active");
      });
    }
  }

  // Toggle read-only inputs in Rules tab
  ["chk-cgov-enabled", "chk-mcf-enabled", "input-min-salary"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.disabled = !ownerActive;
  });
}

async function refreshAllCurrentView() {
  applyModeUI();
  await loadOverview();
  if (state.activeTab === "feed") await loadJobs();
  else if (state.activeTab === "applications") await loadApplications();
  else if (state.activeTab === "rules") await loadRulesTab();
  else if (state.activeTab === "alerts") await loadAlertsTab();
}

async function checkAuthStatus() {
  try {
    const st = await api("/api/auth/status");
    state.ownerAuthenticated = Boolean(st.owner_authenticated);
  } catch {
    state.ownerAuthenticated = false;
  }
  applyModeUI();
}

function openOwnerLoginModal() {
  const modal = document.getElementById("owner-modal-backdrop");
  const inp = document.getElementById("input-owner-passcode");
  inp.value = "";
  modal.classList.remove("hidden");
  setTimeout(() => inp.focus(), 50);
}

function closeOwnerLoginModal() {
  document.getElementById("owner-modal-backdrop").classList.add("hidden");
}

/* ---- Navigation ---- */
function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });

  if (tabName === "feed") {
    loadOverview();
    loadJobs();
  } else if (tabName === "applications") {
    loadOverview();
    loadApplications();
  } else if (tabName === "rules") {
    loadRulesTab();
  } else if (tabName === "alerts") {
    loadAlertsTab();
  }
}

/* ---- Overview & KPIs ---- */
async function loadOverview() {
  try {
    const ov = await api("/api/overview");
    state.overview = ov;

    const unread = ov.monitor.unread_new || 0;
    const badgeUnread = document.getElementById("badge-unread");
    badgeUnread.textContent = unread;
    badgeUnread.classList.toggle("hidden", unread === 0);

    const badgeApps = document.getElementById("badge-apps");
    badgeApps.textContent = ov.applications.active_pipeline || 0;

    document.getElementById("kpi-unread").textContent = unread;
    document.getElementById("kpi-cgov").textContent = ov.monitor.cgov_count || 0;
    document.getElementById("kpi-mcf").textContent = ov.monitor.mcf_count || 0;
    document.getElementById("kpi-total-matches").textContent = ov.monitor.total_active || 0;

    const kwCount = ov.monitor.active_keywords || 0;
    document.getElementById("kpi-keywords-foot").textContent =
      `${kwCount} active keyword${kwCount === 1 ? "" : "s"}`;

    const agCount = ov.monitor.active_agencies || 0;
    document.getElementById("kpi-agencies-foot").textContent =
      `${agCount} tracked agenc${agCount === 1 ? "y" : "ies"}`;

    if (ov.monitor.last_run) {
      const lr = ov.monitor.last_run;
      document.getElementById("last-scan-text").textContent =
        `${fmtTime(lr.finished_at || lr.started_at)} (${lr.matched_count} matches)`;
    }

    // Applications KPIs
    document.getElementById("app-kpi-total").textContent = ov.applications.total || 0;
    document.getElementById("app-kpi-active").textContent = ov.applications.active_pipeline || 0;
    document.getElementById("app-kpi-interviews").textContent =
      (ov.applications.by_stage["Interviewing"] || 0) +
      (ov.applications.by_stage["Assessment"] || 0);
    document.getElementById("app-kpi-offers").textContent =
      ov.applications.by_stage["Offer"] || 0;

    // Upcoming follow-ups
    const upBox = document.getElementById("upcoming-banner");
    const upList = document.getElementById("upcoming-list");
    const items = ov.applications.upcoming_actions || [];
    if (items.length > 0) {
      upBox.classList.remove("hidden");
      upList.innerHTML = items
        .map(
          (a) => `
          <div class="upcoming-pill" data-open-app="${a.id}">
            <strong>${esc(a.next_action_date)}</strong> &middot;
            ${esc(a.job_title)} (${esc(a.company_or_agency)})
            ${a.next_action_note ? ` — <em>${esc(a.next_action_note)}</em>` : ""}
          </div>
        `
        )
        .join("");
    } else {
      upBox.classList.add("hidden");
    }
  } catch (err) {
    console.error("Overview error:", err);
  }
}

/* ---- Daily Job Monitor Feed ---- */
async function loadJobs() {
  const params = new URLSearchParams({
    source: state.feedSource,
    filter: state.feedFilter,
    q: state.feedQuery,
    limit: "300",
  });
  try {
    state.jobs = await api(`/api/jobs?${params.toString()}`);
    renderJobs();
  } catch (err) {
    toast("Failed to load jobs: " + err.message, true);
  }
}

function renderJobs() {
  const wrap = document.getElementById("jobs-list");
  const ownerActive = isOwnerActive();

  if (!state.jobs.length) {
    wrap.innerHTML = `
      <div class="empty-state">
        <h3>No matching roles in this view</h3>
        <p>${
          ownerActive
            ? "Click <strong>Scan Portals Now</strong> in the left sidebar or adjust your keywords/filters."
            : "Try switching the filter tab above (e.g. All Sources / Active) or clearing the search box."
        }</p>
      </div>
    `;
    return;
  }

  wrap.innerHTML = state.jobs
    .map((j) => {
      const isCgov = j.source === "careers_gov";
      const srcBadge = isCgov
        ? `<span class="badge badge-cgov">&#x1F3DB; Careers@Gov</span>`
        : `<span class="badge badge-mcf">&#x1F3E2; MCF Agency</span>`;
      const newBadge = j.is_new ? `<span class="badge badge-new">NEW</span>` : "";
      const trackedBadge =
        ownerActive && j.application_id
          ? `<span class="badge badge-tracked">&#x2713; Tracked (${esc(j.application_status || "Saved")})</span>`
          : "";

      const kwBadges = (j.matched_keywords || [])
        .slice(0, 4)
        .map((k) => `<span class="badge badge-kw">${esc(k)}</span>`)
        .join("");

      const clientStr = j.hiring_client
        ? ` &middot; <span style="color:var(--primary)">Hiring Client: ${esc(j.hiring_client)}</span>`
        : "";

      const metaParts = [];
      if (j.salary_text) metaParts.push(`<span class="job-salary">${esc(j.salary_text)}</span>`);
      if (j.employment_type) metaParts.push(`<span>${esc(j.employment_type)}</span>`);
      if (j.experience_level) metaParts.push(`<span>${esc(j.experience_level)}</span>`);
      if (j.department) metaParts.push(`<span>${esc(j.department)}</span>`);
      if (j.posted_at) metaParts.push(`<span>Posted: ${esc(j.posted_at)}</span>`);
      if (j.closing_at) metaParts.push(`<span>Closes: ${esc(j.closing_at)}</span>`);

      let actionHtml = "";
      const geminiBtn = `<button class="btn btn-gemini btn-sm" data-gemini-job="${j.id}">&#x2728; Gemini Fit</button>`;
      if (ownerActive) {
        const trackBtns = j.application_id
          ? `<button class="btn btn-secondary btn-sm" data-open-app="${j.application_id}">Open Tracker</button>`
          : `
            <button class="btn btn-primary btn-sm" data-track-job="${j.id}" data-track-status="Applied">Mark Applied</button>
            <button class="btn btn-secondary btn-sm" data-track-job="${j.id}" data-track-status="Saved">Save Role</button>
          `;
        actionHtml = `
          <div class="job-actions">
            ${geminiBtn}
            ${trackBtns}
            <button class="btn btn-ghost btn-sm" title="${j.is_dismissed ? "Restore" : "Dismiss"}" data-dismiss-job="${j.id}" data-dismissed="${j.is_dismissed ? 1 : 0}">
              ${j.is_dismissed ? "Restore" : "Dismiss"}
            </button>
          </div>
        `;
      } else {
        actionHtml = `
          <div class="job-actions">
            ${geminiBtn}
            <a class="btn btn-secondary btn-sm" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer">View Posting &#x2197;</a>
          </div>
        `;
      }

      return `
        <article class="job-card ${j.is_new ? "unread" : ""}" data-job-id="${j.id}">
          <div class="job-main">
            <div class="job-badges">
              ${srcBadge}
              ${newBadge}
              ${trackedBadge}
              ${kwBadges}
            </div>
            <a class="job-title-link" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer" data-read-job="${j.id}">
              ${esc(j.title)} &#x2197;
            </a>
            <div class="job-org">
              ${esc(j.company_or_agency)}${clientStr}
            </div>
            <div class="job-meta-row">${metaParts.join("")}</div>
            ${j.raw_snippet ? `<div class="job-snippet">${esc(j.raw_snippet)}</div>` : ""}
          </div>
          ${actionHtml}
        </article>
      `;
    })
    .join("");
}

async function savePendingRulesBeforeScan() {
  // If user typed into any rule inputs or tweaked filter toggles before clicking "Save & Scan Now", persist them first
  const incInput = document.getElementById("input-include-kw");
  if (incInput && incInput.value.trim()) {
    await api("/api/keywords", {
      method: "POST",
      body: {
        phrase: incInput.value.trim(),
        kind: "include",
        source_scope: document.getElementById("select-include-scope").value,
      },
    });
    incInput.value = "";
  }

  const excInput = document.getElementById("input-exclude-kw");
  if (excInput && excInput.value.trim()) {
    await api("/api/keywords", {
      method: "POST",
      body: { phrase: excInput.value.trim(), kind: "exclude", source_scope: "both" },
    });
    excInput.value = "";
  }

  const cgovInput = document.getElementById("input-cgov-agency");
  if (cgovInput && cgovInput.value.trim()) {
    await api("/api/keywords", {
      method: "POST",
      body: { phrase: cgovInput.value.trim(), kind: "cgov_agency", source_scope: "careers_gov" },
    });
    cgovInput.value = "";
  }

  const agInput = document.getElementById("input-agency");
  if (agInput && agInput.value.trim()) {
    await api("/api/agencies", { method: "POST", body: { input: agInput.value.trim() } });
    agInput.value = "";
  }

  const chkCgov = document.getElementById("chk-cgov-enabled");
  const chkMcf = document.getElementById("chk-mcf-enabled");
  const minSal = document.getElementById("input-min-salary");
  if (chkCgov && chkMcf && minSal) {
    await api("/api/settings", {
      method: "PUT",
      body: {
        cgov_enabled: chkCgov.checked,
        mcf_enabled: chkMcf.checked,
        min_salary_sgd: minSal.value || "0",
      },
    });
  }
}

async function triggerScan({ fromRulesTab = false } = {}) {
  if (!isOwnerActive()) {
    openOwnerLoginModal();
    return;
  }

  const btn = document.getElementById("btn-scan-now");
  const icon = document.getElementById("scan-btn-icon");
  const label = document.getElementById("scan-btn-label");
  const btnRules = document.getElementById("btn-rescan-after-rules");

  btn.disabled = true;
  if (btnRules) btnRules.disabled = true;
  icon.classList.add("spin");
  label.textContent = "Scanning Portals...";

  try {
    if (fromRulesTab) {
      await savePendingRulesBeforeScan();
    }

    const res = await api("/api/monitor/run", { method: "POST", body: {} });
    toast(
      `Scan complete! ${res.matched_count} active matches (${res.new_count} newly added) from ${res.cgov_scanned + res.mcf_scanned} listings.`
    );

    // Ensure feed shows active results and refresh immediately
    if (state.feedFilter === "dismissed") {
      state.feedFilter = "active";
      document.querySelectorAll("#feed-filter-group .seg-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.filter === "active");
      });
    }

    if (fromRulesTab || state.activeTab === "feed") {
      switchTab("feed");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } else {
      await loadOverview();
      if (state.activeTab === "alerts") await loadAlertsTab();
    }
  } catch (err) {
    toast("Scan error: " + err.message, true);
  } finally {
    btn.disabled = false;
    if (btnRules) btnRules.disabled = false;
    icon.classList.remove("spin");
    label.textContent = "Scan Portals Now";
  }
}

/* ---- Applications Tracker ---- */
async function loadApplications() {
  const params = new URLSearchParams({ q: state.appQuery });
  try {
    state.applications = await api(`/api/applications?${params.toString()}`);
    renderApplications();
  } catch (err) {
    toast("Failed to load applications: " + err.message, true);
  }
}

function renderApplications() {
  const boardEl = document.getElementById("apps-board-view");
  const tableEl = document.getElementById("apps-table-view");
  const ownerActive = isOwnerActive();

  if (state.appView === "board") {
    boardEl.classList.remove("hidden");
    tableEl.classList.add("hidden");

    boardEl.innerHTML = KANBAN_COLUMNS.map((col) => {
      const cards = state.applications.filter((a) => col.statuses.includes(a.status));
      return `
        <div class="kanban-col">
          <div class="kanban-col-header">
            <span>${esc(col.title)}</span>
            <span class="kanban-count">${cards.length}</span>
          </div>
          ${
            cards.length
              ? cards
                  .map(
                    (a) => `
                  <div class="app-card" data-open-app="${a.id}">
                    <div class="app-card-title">${esc(a.job_title)}</div>
                    <div class="app-card-org">${esc(a.company_or_agency)}</div>
                    ${a.end_client ? `<div class="app-card-client">&rarr; ${esc(a.end_client)}</div>` : ""}
                    ${a.recruiter_name ? `<div class="app-card-org">Recruiter: ${esc(a.recruiter_name)}</div>` : ""}
                    <div class="app-card-foot">
                      <span class="prio-${esc(a.priority)}">${esc(a.priority)}</span>
                      <span>${esc(a.next_action_date ? "Next: " + a.next_action_date : a.applied_date || a.status)}</span>
                    </div>
                  </div>
                `
                  )
                  .join("")
              : `<div style="font-size:12px;color:var(--text-light);padding:8px 4px;">No roles</div>`
          }
        </div>
      `;
    }).join("");
  } else {
    boardEl.classList.add("hidden");
    tableEl.classList.remove("hidden");

    if (!state.applications.length) {
      tableEl.innerHTML = `<div class="empty-state">No applications recorded yet.</div>`;
      return;
    }

    tableEl.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Role Title</th>
            <th>Agency / Organization</th>
            <th>End Client</th>
            <th>Stage</th>
            <th>Recruiter</th>
            <th>Applied</th>
            <th>Next Action</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          ${state.applications
            .map(
              (a) => `
            <tr>
              <td>
                <strong>${esc(a.job_title)}</strong>
                ${a.job_url ? ` <a href="${esc(a.job_url)}" target="_blank" rel="noopener">&#x2197;</a>` : ""}
              </td>
              <td>${esc(a.company_or_agency)}</td>
              <td>${esc(a.end_client || "—")}</td>
              <td>
                ${
                  ownerActive
                    ? `<select class="quick-stage-select" data-app-stage="${a.id}" style="width:auto;padding:4px 8px;font-size:12px;">
                        ${ALL_STAGES.map(
                          (st) => `<option value="${esc(st)}" ${a.status === st ? "selected" : ""}>${esc(st)}</option>`
                        ).join("")}
                      </select>`
                    : `<span class="badge badge-kw">${esc(a.status)}</span>`
                }
              </td>
              <td>${esc(a.recruiter_name || "—")}</td>
              <td>${esc(a.applied_date || "—")}</td>
              <td>${esc(a.next_action_date ? `${a.next_action_date} ${a.next_action_note ? "(" + a.next_action_note + ")" : ""}` : "—")}</td>
              <td><button class="btn btn-secondary btn-sm" data-open-app="${a.id}">${ownerActive ? "Edit / Log" : "Preview"}</button></td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    `;
  }
}

/* ---- Application Modal Drawer ---- */
async function openApplicationModal(appId = null) {
  const ownerActive = isOwnerActive();
  if (!appId && !ownerActive) {
    openOwnerLoginModal();
    return;
  }

  const backdrop = document.getElementById("app-modal-backdrop");
  const titleEl = document.getElementById("modal-app-title");
  const delBtn = document.getElementById("btn-delete-app");
  const timelineSec = document.getElementById("app-timeline-section");
  const form = document.getElementById("form-application");

  form.reset();
  document.getElementById("app-id").value = appId || "";

  const setFormReadOnly = (ro) => {
    form.querySelectorAll("input, select, textarea").forEach((el) => {
      if (el.type !== "hidden") el.disabled = ro;
    });
  };

  if (!appId) {
    setFormReadOnly(false);
    titleEl.textContent = "New Job Application";
    document.getElementById("app-status").value = "Applied";
    document.getElementById("app-priority").value = "Medium";
    document.getElementById("app-applied-date").value = new Date().toISOString().slice(0, 10);
    delBtn.classList.add("hidden");
    timelineSec.classList.add("hidden");
    backdrop.classList.remove("hidden");
    return;
  }

  try {
    const app = await api(`/api/applications/${appId}`);
    setFormReadOnly(!ownerActive);
    titleEl.textContent = ownerActive
      ? "Edit Application & Activity Log"
      : "Sample Application Preview (Read-Only)";
    document.getElementById("app-job-title").value = app.job_title || "";
    document.getElementById("app-status").value = app.status || "Saved";
    document.getElementById("app-company").value = app.company_or_agency || "";
    document.getElementById("app-end-client").value = app.end_client || "";
    document.getElementById("app-source").value = app.source || "MyCareersFuture";
    document.getElementById("app-priority").value = app.priority || "Medium";
    document.getElementById("app-salary").value = app.salary_expectation || "";
    document.getElementById("app-recruiter-name").value = app.recruiter_name || "";
    document.getElementById("app-recruiter-contact").value = app.recruiter_contact || "";
    document.getElementById("app-applied-date").value = app.applied_date || "";
    document.getElementById("app-next-date").value = app.next_action_date || "";
    document.getElementById("app-resume").value = app.resume_version || "";
    document.getElementById("app-next-note").value = app.next_action_note || "";
    document.getElementById("app-url").value = app.job_url || "";
    document.getElementById("app-notes").value = app.notes || "";

    delBtn.classList.toggle("hidden", !ownerActive);
    timelineSec.classList.remove("hidden");
    renderEvents(app.events || []);
    backdrop.classList.remove("hidden");
  } catch (err) {
    toast("Could not load application: " + err.message, true);
  }
}

function renderEvents(events) {
  const el = document.getElementById("app-events-list");
  if (!events.length) {
    el.innerHTML = `<div style="font-size:12px;color:var(--text-light)">No activity logged yet.</div>`;
    return;
  }
  el.innerHTML = events
    .map(
      (e) => `
      <div class="event-item">
        <div>${esc(e.detail)}</div>
        <div class="event-time">${fmtTime(e.created_at)}</div>
      </div>
    `
    )
    .join("");
}

function closeApplicationModal() {
  document.getElementById("app-modal-backdrop").classList.add("hidden");
}

/* ---- Rules & Agencies Tab ---- */
async function loadRulesTab() {
  try {
    const [kws, ags, settings] = await Promise.all([
      api("/api/keywords"),
      api("/api/agencies"),
      api("/api/settings"),
    ]);
    state.keywords = kws;
    state.agencies = ags;
    state.settings = settings;

    renderKeywords();
    renderAgencies();

    document.getElementById("chk-cgov-enabled").checked = settings.cgov_enabled !== "false";
    document.getElementById("chk-mcf-enabled").checked = settings.mcf_enabled !== "false";
    document.getElementById("input-min-salary").value = settings.min_salary_sgd || "0";
    applyModeUI();
  } catch (err) {
    toast("Error loading rules: " + err.message, true);
  }
}

function renderKeywords() {
  const ownerActive = isOwnerActive();
  const renderBucket = (kind, containerId, emptyMsg) => {
    const list = state.keywords.filter((k) => k.kind === kind);
    const el = document.getElementById(containerId);
    if (!list.length) {
      el.innerHTML = `<span style="font-size:12px;color:var(--text-light)">${emptyMsg}</span>`;
      return;
    }
    el.innerHTML = list
      .map((k) => {
        const scopeLabel =
          k.source_scope === "careers_gov"
            ? "C@G"
            : k.source_scope === "mcf"
            ? "MCF"
            : "";
        return `
          <span class="chip ${k.enabled ? "" : "disabled"}">
            ${
              ownerActive
                ? `<input type="checkbox" ${k.enabled ? "checked" : ""} data-toggle-kw="${k.id}" title="Enable/disable" />`
                : ""
            }
            <span>${esc(k.phrase)}</span>
            ${scopeLabel ? `<span class="chip-scope">(${scopeLabel})</span>` : ""}
            ${
              ownerActive
                ? `<button class="chip-del" data-del-kw="${k.id}" title="Delete">&times;</button>`
                : ""
            }
          </span>
        `;
      })
      .join("");
  };

  renderBucket("include", "list-include-kw", "No include keywords — all roles from tracked agencies will be shown.");
  renderBucket("exclude", "list-exclude-kw", "No excluded title words.");
  renderBucket("cgov_agency", "list-cgov-agency", "Monitoring all Singapore government ministries & stat boards.");
}

function renderAgencies() {
  const ownerActive = isOwnerActive();
  const el = document.getElementById("agencies-list");
  if (!state.agencies.length) {
    el.innerHTML = `<div style="font-size:12.5px;color:var(--text-light)">No MyCareersFuture agencies added yet.</div>`;
    return;
  }
  el.innerHTML = state.agencies
    .map(
      (ag) => `
      <div class="agency-item">
        <div>
          <div class="agency-name">
            <a href="${esc(ag.profile_url)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;">
              ${esc(ag.name)} &#x2197;
            </a>
          </div>
          <div class="agency-meta">
            UEN: <code>${esc(ag.uen)}</code> &middot;
            Active MCF jobs: <strong>${ag.active_job_count || 0}</strong> &middot;
            Checked: ${fmtTime(ag.last_checked_at)}
          </div>
        </div>
        ${
          ownerActive
            ? `<div style="display:flex;align-items:center;gap:8px;">
                <label class="toggle-row" style="font-size:12px;">
                  <input type="checkbox" ${ag.enabled ? "checked" : ""} data-toggle-agency="${ag.id}" />
                  <span>Active</span>
                </label>
                <button class="btn btn-danger btn-sm" data-del-agency="${ag.id}">Remove</button>
              </div>`
            : `<span class="badge badge-kw">${ag.enabled ? "Active" : "Paused"}</span>`
        }
      </div>
    `
    )
    .join("");
}

/* ---- Alerts & Access Tab ---- */
async function loadAlertsTab() {
  try {
    const [settings, runs] = await Promise.all([
      api("/api/settings"),
      api("/api/monitor/runs"),
    ]);
    state.settings = settings;

    if (isOwnerActive()) {
      document.getElementById("chk-tg-enabled").checked = settings.telegram_enabled === "true";
      document.getElementById("input-tg-token").value = settings.telegram_bot_token || "";
      document.getElementById("input-tg-chat").value = settings.telegram_chat_id || "";
      const gemInp = document.getElementById("input-gemini-key");
      if (gemInp) gemInp.value = settings.gemini_api_key || "";
    }

    const runsEl = document.getElementById("runs-history");
    if (!runs.length) {
      runsEl.innerHTML = `<div style="font-size:12.5px;color:var(--text-light)">No scans run yet.</div>`;
    } else {
      runsEl.innerHTML = runs
        .map(
          (r) => `
          <div class="run-row">
            <div>
              <strong>${fmtTime(r.started_at)}</strong>
              <span style="color:var(--text-light)">(${esc(r.trigger_type)})</span>
              <div>${esc(r.message || r.status)}</div>
            </div>
            <div style="text-align:right;white-space:nowrap;">
              <div><strong>${r.new_count}</strong> new / ${r.matched_count} matched</div>
              ${r.telegram_sent ? `<div style="color:var(--primary)">&#x2708; ${r.telegram_sent} alerted</div>` : ""}
            </div>
          </div>
        `
        )
        .join("");
    }
  } catch (err) {
    toast("Failed to load alert settings: " + err.message, true);
  }
}

/* ---- Event Listeners ---- */
document.addEventListener("DOMContentLoaded", async () => {
  // Sidebar tabs
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.querySelectorAll("[data-goto-tab]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.gotoTab));
  });

  // Scan & Refresh buttons
  document.getElementById("btn-scan-now").addEventListener("click", () => triggerScan({ fromRulesTab: false }));
  document.getElementById("btn-rescan-after-rules").addEventListener("click", () => triggerScan({ fromRulesTab: true }));
  document.getElementById("btn-refresh-feed").addEventListener("click", async () => {
    await loadOverview();
    await loadJobs();
    toast("Refreshed job feed.");
  });

  // Owner login modal controls
  document.getElementById("btn-banner-unlock").addEventListener("click", openOwnerLoginModal);
  document.getElementById("btn-close-owner-modal").addEventListener("click", closeOwnerLoginModal);
  document.getElementById("btn-cancel-owner-modal").addEventListener("click", closeOwnerLoginModal);
  document.getElementById("owner-modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "owner-modal-backdrop") closeOwnerLoginModal();
  });

  document.getElementById("btn-banner-exit-preview").addEventListener("click", async () => {
    state.previewVisitor = false;
    toast("Switched back to Owner Mode.");
    await refreshAllCurrentView();
  });

  document.getElementById("form-owner-login").addEventListener("submit", async (e) => {
    e.preventDefault();
    const pw = document.getElementById("input-owner-passcode").value;
    try {
      await api("/api/auth/login", { method: "POST", body: { passcode: pw } });
      state.ownerAuthenticated = true;
      state.previewVisitor = false;
      closeOwnerLoginModal();
      toast("Owner Mode unlocked!");
      await refreshAllCurrentView();
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Mark all read
  document.getElementById("btn-mark-all-read").addEventListener("click", async () => {
    await api("/api/jobs/mark-all-read", { method: "POST", body: {} });
    toast("Marked all current jobs as read.");
    loadOverview();
    loadJobs();
  });

  // Feed filters
  document.getElementById("feed-source-group").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    document.querySelectorAll("#feed-source-group .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.feedSource = btn.dataset.source;
    loadJobs();
  });

  document.getElementById("feed-filter-group").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    document.querySelectorAll("#feed-filter-group .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.feedFilter = btn.dataset.filter;
    loadJobs();
  });

  let feedTimer = null;
  document.getElementById("feed-search").addEventListener("input", (e) => {
    clearTimeout(feedTimer);
    feedTimer = setTimeout(() => {
      state.feedQuery = e.target.value;
      loadJobs();
    }, 220);
  });

  // Delegated clicks
  document.body.addEventListener("click", async (e) => {
    if (e.target.closest("#btn-unlock-owner-side") || e.target.closest("#btn-unlock-owner")) {
      openOwnerLoginModal();
      return;
    }
    if (e.target.closest("#btn-preview-visitor")) {
      state.previewVisitor = true;
      toast("Previewing Portfolio Visitor Mode (your private data is hidden).");
      await refreshAllCurrentView();
      return;
    }
    if (e.target.closest("#btn-exit-preview-side")) {
      state.previewVisitor = false;
      toast("Returned to Owner Mode.");
      await refreshAllCurrentView();
      return;
    }
    if (e.target.closest("#btn-owner-logout")) {
      await api("/api/auth/logout", { method: "POST", body: {} });
      state.ownerAuthenticated = false;
      state.previewVisitor = false;
      toast("Locked Owner Mode — now in Visitor Mode.");
      await refreshAllCurrentView();
      return;
    }

    // Open job link -> mark read (only in Owner Mode)
    const readLink = e.target.closest("[data-read-job]");
    if (readLink && isOwnerActive()) {
      const jid = readLink.dataset.readJob;
      api(`/api/jobs/${jid}`, { method: "PATCH", body: { is_new: false } }).then(() => {
        const card = readLink.closest(".job-card");
        if (card) card.classList.remove("unread");
        loadOverview();
      }).catch(() => {});
      return;
    }

    // Gemini Fit Coach
    const gemBtn = e.target.closest("[data-gemini-job]");
    if (gemBtn) {
      const jid = gemBtn.dataset.geminiJob;
      const modal = document.getElementById("gemini-modal-backdrop");
      const sub = document.getElementById("gemini-job-subtitle");
      const box = document.getElementById("gemini-result-box");
      const tag = document.getElementById("gemini-model-tag");
      const jobObj = state.jobs.find((x) => String(x.id) === String(jid));
      sub.textContent = jobObj ? `${jobObj.title} — ${jobObj.company_or_agency}` : "Selected Role";
      box.textContent = "✨ Asking Google Gemini to analyze mid-career transferable fit...";
      tag.textContent = "Powered by Google Gemini API";
      modal.classList.remove("hidden");
      try {
        const res = await api(`/api/jobs/${jid}/gemini-fit`, { method: "POST", body: {} });
        box.textContent = res.analysis;
        tag.textContent = `Generated by ${res.model}`;
      } catch (err) {
        box.textContent = "⚠️ " + err.message;
      }
      return;
    }

    // Track job -> Applications
    const trackBtn = e.target.closest("[data-track-job]");
    if (trackBtn) {
      const jid = trackBtn.dataset.trackJob;
      const st = trackBtn.dataset.trackStatus;
      trackBtn.disabled = true;
      try {
        await api(`/api/jobs/${jid}/track`, { method: "POST", body: { status: st } });
        toast(`Added to Application Tracker (${st})!`);
        loadOverview();
        loadJobs();
      } catch (err) {
        toast(err.message, true);
        trackBtn.disabled = false;
      }
      return;
    }

    // Dismiss / Restore job
    const disBtn = e.target.closest("[data-dismiss-job]");
    if (disBtn) {
      const jid = disBtn.dataset.dismissJob;
      const nextVal = disBtn.dataset.dismissed !== "1";
      await api(`/api/jobs/${jid}`, { method: "PATCH", body: { is_dismissed: nextVal, is_new: false } });
      loadOverview();
      loadJobs();
      return;
    }

    // Open Application Modal
    const openApp = e.target.closest("[data-open-app]");
    if (openApp && !e.target.closest("select") && !e.target.closest("a")) {
      openApplicationModal(openApp.dataset.openApp);
      return;
    }

    // Delete keyword
    const delKw = e.target.closest("[data-del-kw]");
    if (delKw) {
      await api(`/api/keywords/${delKw.dataset.delKw}`, { method: "DELETE" });
      loadRulesTab();
      return;
    }

    // Delete agency
    const delAg = e.target.closest("[data-del-agency]");
    if (delAg) {
      await api(`/api/agencies/${delAg.dataset.delAgency}`, { method: "DELETE" });
      toast("Removed agency.");
      loadRulesTab();
      loadOverview();
      return;
    }

    // Preset agency pill
    const preset = e.target.closest(".preset-pill");
    if (preset) {
      const name = preset.dataset.agency;
      preset.disabled = true;
      try {
        const added = await api("/api/agencies", { method: "POST", body: { input: name } });
        toast(`Added ${added.name} (${added.uen})!`);
        loadRulesTab();
        loadOverview();
      } catch (err) {
        toast(err.message, true);
      } finally {
        preset.disabled = false;
      }
    }
  });

  // Delegated checkbox / select changes
  document.body.addEventListener("change", async (e) => {
    if (!isOwnerActive()) return;

    if (e.target.dataset.toggleKw) {
      await api(`/api/keywords/${e.target.dataset.toggleKw}`, {
        method: "PATCH",
        body: { enabled: e.target.checked },
      });
      loadRulesTab();
      return;
    }

    if (e.target.dataset.toggleAgency) {
      await api(`/api/agencies/${e.target.dataset.toggleAgency}`, {
        method: "PATCH",
        body: { enabled: e.target.checked },
      });
      loadRulesTab();
      loadOverview();
      return;
    }

    if (e.target.dataset.appStage) {
      const appId = e.target.dataset.appStage;
      const newStage = e.target.value;
      await api(`/api/applications/${appId}`, {
        method: "PATCH",
        body: { status: newStage },
      });
      toast(`Updated status to '${newStage}'.`);
      loadOverview();
      loadApplications();
    }
  });

  // Application View Toggle & Search
  document.getElementById("app-view-toggle").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    document.querySelectorAll("#app-view-toggle .seg-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.appView = btn.dataset.view;
    renderApplications();
  });

  let appTimer = null;
  document.getElementById("app-search").addEventListener("input", (e) => {
    clearTimeout(appTimer);
    appTimer = setTimeout(() => {
      state.appQuery = e.target.value;
      loadApplications();
    }, 220);
  });

  // Application Modal Controls
  document.getElementById("btn-new-app").addEventListener("click", () => openApplicationModal(null));
  document.getElementById("btn-close-modal").addEventListener("click", closeApplicationModal);
  document.getElementById("btn-cancel-modal").addEventListener("click", closeApplicationModal);
  document.getElementById("app-modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "app-modal-backdrop") closeApplicationModal();
  });

  document.getElementById("form-application").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!isOwnerActive()) return;

    const id = document.getElementById("app-id").value;
    const payload = {
      job_title: document.getElementById("app-job-title").value,
      status: document.getElementById("app-status").value,
      company_or_agency: document.getElementById("app-company").value,
      end_client: document.getElementById("app-end-client").value,
      source: document.getElementById("app-source").value,
      priority: document.getElementById("app-priority").value,
      salary_expectation: document.getElementById("app-salary").value,
      recruiter_name: document.getElementById("app-recruiter-name").value,
      recruiter_contact: document.getElementById("app-recruiter-contact").value,
      applied_date: document.getElementById("app-applied-date").value,
      next_action_date: document.getElementById("app-next-date").value,
      resume_version: document.getElementById("app-resume").value,
      next_action_note: document.getElementById("app-next-note").value,
      job_url: document.getElementById("app-url").value,
      notes: document.getElementById("app-notes").value,
    };

    try {
      if (id) {
        await api(`/api/applications/${id}`, { method: "PATCH", body: payload });
        toast("Application updated.");
      } else {
        await api("/api/applications", { method: "POST", body: payload });
        toast("Application created.");
      }
      closeApplicationModal();
      loadOverview();
      if (state.activeTab === "applications") loadApplications();
      if (state.activeTab === "feed") loadJobs();
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("btn-delete-app").addEventListener("click", async () => {
    const id = document.getElementById("app-id").value;
    if (!id || !confirm("Delete this tracked application?")) return;
    await api(`/api/applications/${id}`, { method: "DELETE" });
    toast("Application deleted.");
    closeApplicationModal();
    loadOverview();
    loadApplications();
    if (state.activeTab === "feed") loadJobs();
  });

  document.getElementById("form-add-event").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("app-id").value;
    const input = document.getElementById("input-event-note");
    if (!id || !input.value.trim()) return;
    const events = await api(`/api/applications/${id}/events`, {
      method: "POST",
      body: { detail: input.value.trim() },
    });
    input.value = "";
    renderEvents(events);
    toast("Added note to log.");
  });

  // Rules Forms
  document.getElementById("form-add-include").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("input-include-kw");
    if (!inp.value.trim()) return;
    const scope = document.getElementById("select-include-scope").value;
    await api("/api/keywords", {
      method: "POST",
      body: { phrase: inp.value.trim(), kind: "include", source_scope: scope },
    });
    inp.value = "";
    toast("Keyword added — click 'Save & Scan Now' to update results.");
    loadRulesTab();
  });

  document.getElementById("form-add-exclude").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("input-exclude-kw");
    if (!inp.value.trim()) return;
    await api("/api/keywords", {
      method: "POST",
      body: { phrase: inp.value.trim(), kind: "exclude", source_scope: "both" },
    });
    inp.value = "";
    toast("Exclusion added — click 'Save & Scan Now' to update results.");
    loadRulesTab();
  });

  document.getElementById("form-add-cgov-agency").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("input-cgov-agency");
    if (!inp.value.trim()) return;
    await api("/api/keywords", {
      method: "POST",
      body: { phrase: inp.value.trim(), kind: "cgov_agency", source_scope: "careers_gov" },
    });
    inp.value = "";
    toast("Ministry filter added — click 'Save & Scan Now' to update results.");
    loadRulesTab();
  });

  document.getElementById("btn-save-filter-prefs").addEventListener("click", async () => {
    await api("/api/settings", {
      method: "PUT",
      body: {
        cgov_enabled: document.getElementById("chk-cgov-enabled").checked,
        mcf_enabled: document.getElementById("chk-mcf-enabled").checked,
        min_salary_sgd: document.getElementById("input-min-salary").value || "0",
      },
    });
    toast("Saved filter preferences.");
  });

  document.getElementById("form-add-agency").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("input-agency");
    if (!inp.value.trim()) return;
    const btn = document.getElementById("btn-add-agency");
    btn.disabled = true;
    try {
      const added = await api("/api/agencies", { method: "POST", body: { input: inp.value.trim() } });
      inp.value = "";
      toast(`Added ${added.name} (${added.uen})!`);
      loadRulesTab();
      loadOverview();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  // Telegram Settings
  document.getElementById("form-telegram").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/settings", {
      method: "PUT",
      body: {
        telegram_enabled: document.getElementById("chk-tg-enabled").checked,
        telegram_bot_token: document.getElementById("input-tg-token").value.trim(),
        telegram_chat_id: document.getElementById("input-tg-chat").value.trim(),
      },
    });
    toast("Telegram settings saved!");
  });

  document.getElementById("btn-test-tg").addEventListener("click", async () => {
    const btn = document.getElementById("btn-test-tg");
    btn.disabled = true;
    try {
      const res = await api("/api/settings/test-telegram", {
        method: "POST",
        body: {
          telegram_bot_token: document.getElementById("input-tg-token").value.trim(),
          telegram_chat_id: document.getElementById("input-tg-chat").value.trim(),
        },
      });
      toast(res.message || "Test message sent!");
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  const closeGem = () => document.getElementById("gemini-modal-backdrop").classList.add("hidden");
  document.getElementById("btn-close-gemini-modal").addEventListener("click", closeGem);
  document.getElementById("btn-done-gemini-modal").addEventListener("click", closeGem);
  document.getElementById("gemini-modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "gemini-modal-backdrop") closeGem();
  });

  document.getElementById("form-gemini-key").addEventListener("submit", async (e) => {
    e.preventDefault();
    const val = document.getElementById("input-gemini-key").value.trim();
    await api("/api/settings", { method: "PUT", body: { gemini_api_key: val } });
    toast("Saved Gemini API key!");
  });

  document.getElementById("form-passcode").addEventListener("submit", async (e) => {
    e.preventDefault();
    const inp = document.getElementById("input-new-passcode");
    try {
      await api("/api/settings", {
        method: "PUT",
        body: { new_owner_passcode: inp.value.trim() },
      });
      inp.value = "";
      toast("Owner passcode updated!");
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Initial load
  await checkAuthStatus();
  await loadOverview();
  await loadJobs();
});
