const PRESETS = [
  { doi: "10.1016/j.virol.2008.07.035", note: "Live DB: graph-only finds 1; context-aware finds 0" },
  { doi: "10.1038/nrc1840", note: "Sample mode: graph-only finds 1; context-aware finds 0" },
  { doi: "10.1002/jcp.24162", note: "11 retracted ancestors" },
  { doi: "10.1016/j.molcel.2009.08.017", note: "7 retracted ancestors" },
  { doi: "10.1038/oby.2006.71", note: "No retracted ancestors" },
];

const MODE_HELP = {
  graph: "Every retracted paper within two citation hops, regardless of how it is cited.",
  context: "The same paths, minus any path where a citation is labeled Critique.",
};

const state = { doi: null, mode: "context", paper: null, sampleDois: null };

const $ = (id) => document.getElementById(id);

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function intentLabel(intent) {
  return intent || "Insufficient context";
}

function intentClass(intent) {
  return intent ? `intent-${intent.toLowerCase()}` : "intent-none";
}

async function api(path, params) {
  const res = await fetch(`${path}?${new URLSearchParams(params)}`);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return body;
}

function showError(message) {
  const el = $("lookup-error");
  el.textContent = message;
  el.hidden = !message;
}

function renderPresets() {
  $("preset-list").innerHTML = PRESETS.map((p) => {
    const missing = state.sampleDois && !state.sampleDois.includes(p.doi);
    return `<li>
      <button type="button" class="preset" data-doi="${esc(p.doi)}" ${missing ? "disabled" : ""}>
        <span class="doi">${esc(p.doi)}</span>
        <span class="muted">${esc(missing ? "Needs the database" : p.note)}</span>
      </button>
    </li>`;
  }).join("");
}

function renderPaper(paper) {
  let status;
  if (paper.is_retracted === true) {
    status = `<span class="badge severity-${esc((paper.severity || "unknown").toLowerCase())}">Retracted · ${esc(paper.severity || "UNKNOWN")}</span>`;
  } else if (paper.is_retracted === false) {
    status = `<span class="badge badge-neutral">Not retracted</span>`;
  } else {
    status = `<span class="badge badge-neutral">Retraction status not recorded</span>`;
  }
  $("paper-card").innerHTML = `
    <h2>${esc(paper.title || "Untitled paper")}</h2>
    <p class="doi">${esc(paper.doi)}${paper.journal ? ` · ${esc(paper.journal)}` : ""}</p>
    <p>${status}</p>
    ${paper.is_retracted && paper.reason ? `<p class="muted">Reason: ${esc(paper.reason)}</p>` : ""}
  `;
}

function nodeHtml(kind, doi, title, extra = "") {
  return `<div class="node node-${kind}">
    <span class="node-kind">${esc({ source: "Queried paper", via: "Intermediate", retracted: "Retracted" }[kind])}</span>
    <span class="node-title">${esc(title || doi)}</span>
    ${title ? `<span class="doi">${esc(doi)}</span>` : ""}
    ${extra}
  </div>`;
}

function edgeHtml(source, cited, intent) {
  return `<button type="button" class="edge ${intentClass(intent)}" data-source="${esc(source)}" data-cited="${esc(cited)}"
      aria-label="Show citation evidence: ${esc(intentLabel(intent))}">
    <span class="edge-line" aria-hidden="true"></span>
    <span class="edge-label">${esc(intentLabel(intent))}</span>
  </button>`;
}

function pathHtml(path) {
  const r = path.retracted;
  const severity = r.severity || "UNKNOWN";
  const retractedExtra = `<span class="badge severity-${esc(severity.toLowerCase())}">${esc(severity)}</span>
    ${r.retracted_on ? `<span class="muted">Retracted ${esc(r.retracted_on)}</span>` : ""}`;
  const parts = [nodeHtml("source", state.doi, state.paper?.title)];
  if (path.via) {
    parts.push(edgeHtml(state.doi, path.via.doi, path.via_intent));
    parts.push(nodeHtml("via", path.via.doi, path.via.title));
    parts.push(edgeHtml(path.via.doi, r.doi, path.classified_intent));
  } else {
    parts.push(edgeHtml(state.doi, r.doi, path.classified_intent));
  }
  parts.push(nodeHtml("retracted", r.doi, r.title, retractedExtra));

  const meta = [`${path.hop === 1 ? "Direct" : "Two hops"}`];
  if (path.blocked) meta.push("Dropped in context-aware mode: a citation on this path is Critique");
  else meta.push(`Adds ${path.contribution.toFixed(4)} to the risk score`);
  return `<li class="path ${path.blocked ? "path-blocked" : ""}">
    <p class="path-meta muted">${esc(meta.join(" · "))}</p>
    <div class="chain">${parts.join("")}</div>
    ${r.reason ? `<p class="muted reason">Retraction reason: ${esc(r.reason)}</p>` : ""}
  </li>`;
}

function renderAncestry(data) {
  $("mode-help").textContent = MODE_HELP[data.mode];
  const n = data.paths.length;
  const untraceable = state.paper?.has_references === false;
  $("summary").hidden = untraceable;
  $("summary").innerHTML = untraceable ? "" : `
    <div class="stat"><span class="stat-value">${n}</span><span class="stat-label">${n === 1 ? "Retracted ancestor" : "Retracted ancestors"}</span></div>
    <div class="stat"><span class="stat-value">${data.risk.score.toFixed(4)}</span>
      <span class="stat-label">Context-aware risk score (${data.risk.ancestors} ${data.risk.ancestors === 1 ? "ancestor" : "ancestors"}; unchanged by mode toggle)</span></div>
  `;

  const removed = $("removed");
  const removedPaths = $("removed-paths");
  if (data.removed.length) {
    removed.hidden = false;
    removed.innerHTML = `
      <p><strong>${data.removed.length} ${data.removed.length === 1 ? "path was" : "paths were"} removed</strong>
      because a citation along the path is labeled Critique. Switch to graph-only to see ${data.removed.length === 1 ? "it" : "them"}.</p>`;
    removedPaths.hidden = false;
    removedPaths.innerHTML = `
      <details>
        <summary>Show removed paths</summary>
        <ol class="path-list">${data.removed.map(pathHtml).join("")}</ol>
      </details>`;
  } else {
    removed.hidden = true;
    removed.innerHTML = "";
    removedPaths.hidden = true;
    removedPaths.innerHTML = "";
  }

  let empty;
  if (untraceable) {
    empty = "This paper's references are not in the dataset, so its citation ancestry cannot be traced. This is not the same as having no retracted ancestors.";
  } else if (data.mode === "context" && data.removed.length) {
    empty = "No retracted papers remain within two citation hops after Critique filtering.";
  } else {
    empty = "No retracted papers were found within two citation hops.";
  }
  $("path-list").innerHTML = n ? data.paths.map(pathHtml).join("") : `<li class="empty">${esc(empty)}</li>`;
}

async function showEvidence(source, cited) {
  const panel = $("evidence");
  const body = $("evidence-body");
  panel.hidden = false;
  body.innerHTML = `<p class="muted">Loading…</p>`;
  try {
    const data = await api("/api/contexts", { source, cited });
    const sentences = data.sentences.length
      ? `<ul class="sentences">${data.sentences.map((s) => `<li><blockquote>${esc(s)}</blockquote></li>`).join("")}</ul>`
      : `<p class="muted">No citation sentences are stored for this edge.</p>`;
    body.innerHTML = `
      <p class="doi">${esc(source)} → ${esc(cited)}</p>
      <p>Citation relation: <span class="badge ${intentClass(data.intent)}">${esc(intentLabel(data.intent))}</span></p>
      ${sentences}`;
  } catch (err) {
    body.innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function syncUrl() {
  const params = new URLSearchParams({ doi: state.doi, mode: state.mode });
  history.replaceState(null, "", `?${params}`);
}

async function loadAncestry() {
  const data = await api("/api/ancestry", { doi: state.doi, mode: state.mode });
  renderAncestry(data);
  syncUrl();
}

async function downloadPdf() {
  if (!state.doi || $("results").hidden) return;

  const btn = $("export-pdf");
  const status = $("export-status");
  const label = btn.querySelector(".export-label");
  btn.disabled = true;
  btn.setAttribute("aria-busy", "true");
  btn.classList.add("is-loading");
  if (label) label.textContent = "Preparing PDF…";
  status.hidden = false;
  status.textContent = "Preparing formal report…";

  try {
    const params = new URLSearchParams({ doi: state.doi, mode: state.mode });
    const res = await fetch(`/api/export.pdf?${params}`);
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
      throw new Error(detail || `Export failed (${res.status})`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safe = state.doi.replaceAll("/", "_");
    a.href = url;
    a.download = `retractgraph_${safe}_${state.mode}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    status.textContent = "Download started.";
  } catch (err) {
    status.textContent = err.message || "PDF export failed";
    throw err;
  } finally {
    btn.disabled = false;
    btn.removeAttribute("aria-busy");
    btn.classList.remove("is-loading");
    if (label) label.textContent = "Download PDF";
  }
}

async function trace(doi) {
  showError("");
  $("evidence").hidden = true;
  try {
    const paper = await api("/api/paper", { doi });
    state.doi = paper.doi;
    state.paper = paper;
    $("doi-input").value = paper.doi;
    renderPaper(paper);
    await loadAncestry();
    $("results").hidden = false;
  } catch (err) {
    $("results").hidden = true;
    showError(err.message);
  }
}

async function init() {
  try {
    const status = await api("/api/status", {});
    if (status.source === "sample") {
      state.sampleDois = status.sample_dois;
      const banner = $("source-banner");
      banner.textContent = status.note;
      banner.hidden = false;
    }
  } catch (err) {
    showError(err.message);
  }
  renderPresets();

  $("lookup-form").addEventListener("submit", (e) => {
    e.preventDefault();
    trace($("doi-input").value);
  });
  $("export-pdf").addEventListener("click", () => {
    downloadPdf().catch((err) => showError(err.message));
  });
  $("toggle-presets").addEventListener("click", () => {
    const list = $("preset-list");
    const toggle = $("toggle-presets");
    const hide = !list.hidden;
    list.hidden = hide;
    toggle.setAttribute("aria-expanded", String(!hide));
    toggle.textContent = hide ? "Show" : "Hide";
  });
  $("preset-list").addEventListener("click", (e) => {
    const btn = e.target.closest(".preset");
    if (btn) trace(btn.dataset.doi);
  });
  document.querySelectorAll('input[name="mode"]').forEach((input) => {
    input.addEventListener("change", () => {
      state.mode = input.value;
      if (state.doi) loadAncestry().catch((err) => showError(err.message));
    });
  });
  $("results").addEventListener("click", (e) => {
    const edge = e.target.closest(".edge");
    if (edge) showEvidence(edge.dataset.source, edge.dataset.cited);
  });

  const params = new URLSearchParams(location.search);
  if (params.get("mode") in MODE_HELP) {
    state.mode = params.get("mode");
    document.querySelector(`input[name="mode"][value="${state.mode}"]`).checked = true;
  }
  if (params.get("doi")) trace(params.get("doi"));
}

init();
