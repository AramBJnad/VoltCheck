/* VoltCheck: engineer UI. Plain JavaScript, no build step. */
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const STATUS_LABEL = { filled: "Filled", missing: "Missing", conflict: "Conflict", needs_human: "Needs you", not_applicable: "Not applicable", hidden: "Hidden" };

let META = null;
let V = null;            // current visit payload
let REFS = null;         // flattened template
let TAB = "actions";
let pollTimer = null;
const openEditors = new Set();

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch { /* empty */ }
  if (!res.ok) {
    const detail = body && body.detail;
    const msgs = Array.isArray(detail) ? detail : [typeof detail === "string" ? detail : `Request failed (${res.status}).`];
    const err = new Error(msgs.join("\n")); err.messages = msgs; throw err;
  }
  return body;
}
const jsonOpts = (method, data) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

/* ---------- template helpers ---------- */
function flatten(template) {
  const items = [];
  template.blocks.forEach((b, bi) => b.segments.forEach((s, si) => s.items.forEach((it, ii) =>
    items.push({ ...it, bi, si, ii, blockName: b.name, segmentName: s.name }))));
  const byId = Object.fromEntries(items.map((i) => [i.id, i]));
  return { items, byId };
}
const isFillable = (it) => ["Radio", "Checkbox", "Freetext", "Image"].includes(it.type);
function optText(it, pid) { const p = (it.parts || []).find((x) => x.id === pid); return p ? (p.text || p.title) : pid; }
function photoName(id) { const u = (V.uploads || []).find((x) => x.id === id); return u ? u.filename : id; }
const thumb = (id, size = "thumb") => `/api/visits/${V.id}/photos/${id}?size=${size}`;

/* ---------- banner ---------- */
function banner() {
  const el = $("#banner");
  if (!META) { el.innerHTML = ""; return; }
  if (!META.geminiReady) el.innerHTML = `<div class="banner bad">GEMINI_API_KEY is missing. Add it to the <span class="mono">.env</span> file and restart.</div>`;
  else el.innerHTML = "";
}

/* ---------- router ---------- */
async function route() {
  clearInterval(pollTimer); pollTimer = null;
  const h = location.hash || "#/";
  if (h.startsWith("#/new")) return viewNew();
  const m = h.match(/^#\/visit\/([a-z0-9]+)/);
  if (m) return viewVisit(m[1]);
  return viewList();
}
window.addEventListener("hashchange", route);

/* ---------- visits list ---------- */
async function viewList() {
  const visits = await api("/api/visits");
  $("#view").innerHTML = `
    <div class="row"><h1 class="grow">Site visits</h1><a class="btn primary" href="#/new">New visit</a></div>
    ${visits.length ? `<div class="visits">${visits.map((v) => `
      <a class="card visit" href="#/visit/${v.id}">
        <div class="row"><b class="grow">${esc(v.visitRef)}</b><span class="tag">${esc(v.checklistType)}</span></div>
        <span class="muted">${esc(v.visitDate)}${v.homeownerName ? " · " + esc(v.homeownerName) : ""}</span>
        <span class="muted">${v.run ? esc(v.run.state === "done" ? "Checklist ready" : v.run.state === "error" ? "Last run failed" : v.run.stage) : "Not started"}</span>
      </a>`).join("")}</div>`
      : `<div class="card"><p>No visits yet. Start with <a href="#/new">New visit</a>: pick the checklist type, add the meeting transcript or a voice memo, and the photos.</p></div>`}`;
}

/* ---------- new visit form ---------- */
function viewNew() {
  const types = META.checklistTypes;
  $("#view").innerHTML = `
    <h1>New site visit</h1>
    <form class="card grid" id="newForm" autocomplete="off">
      <label class="field"><span>Checklist type *</span>
        <select name="checklistType" id="ctype" required>${types.map((t) => `<option ${t === META.exampleType ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>
        <small>One of the 9 types in checklist.types.ts.</small></label>
      <div class="field full" id="templateBox"></div>
      <label class="field"><span>Visit reference *</span><input name="visitRef" required placeholder="e.g. Becker, Lindenweg 4"></label>
      <label class="field"><span>Visit date *</span><input name="visitDate" type="date" required value="${new Date().toISOString().slice(0, 10)}"></label>
      <label class="field"><span>Engineer name *</span><input name="engineerName" required></label>
      <label class="field"><span>Homeowner name</span><input name="homeownerName"></label>
      <label class="field"><span>Homeowner contact</span><input name="homeownerContact" placeholder="Phone or email, used for requests"></label>
      <div class="field full"><span><b>Scope</b> <small class="muted">Leave all unticked to detect it from the conversation.</small></span>
        <div class="checks">${["PV", "Heat pump", "Battery", "Wallbox"].map((s) => `<label><input type="checkbox" name="scope" value="${s}"> ${s}</label>`).join("")}</div></div>
      <div class="field full"><span><b>Conversation *</b> <small class="muted">Choose one.</small></span>
        <div class="checks">
          <label><input type="radio" name="convSource" value="transcript" checked> Transcript file (JSON)</label>
          <label><input type="radio" name="convSource" value="voice"> Voice memo (audio)</label></div>
        <div id="convTranscript"><input type="file" name="transcripts" accept=".json,application/json" multiple required>
          <small>Reonic transcript JSON: {"meetingName", "segments": [{"timeSeconds", "speaker", "text"}]}</small></div>
        <div id="convVoice" hidden><input type="file" name="voiceMemos" accept="${esc(META.voiceAccept || "audio/*")}" multiple disabled>
          <small>A recording of the conversation or your own spoken notes (m4a, mp3, wav, ogg, webm, …). It is turned into a transcript
            with speakers and times by ${esc((META.models && META.models.voice) || "Gemini")}. Up to 30 minutes per file; transcribing takes about a minute.</small></div></div>
      <label class="field full"><span>Photos *</span><input type="file" name="photos" accept="image/jpeg,image/png,image/webp" multiple required>
        <small>Any order and quality. JPEG, PNG or WebP. Location data is removed on upload.</small></label>
      <label class="field full"><span>Notes</span><textarea name="notes" rows="2" placeholder="Anything you noticed that is not in the transcript or photos"></textarea></label>
      <div id="formErrors" class="full"></div>
      <div class="full row"><button class="btn primary" type="submit" id="submitBtn">Create visit and fill the checklist</button><span class="muted" id="submitNote"></span></div>
    </form>`;
  const tBox = $("#templateBox");
  const renderTemplateBox = () => {
    const t = $("#ctype").value;
    const canUseExample = t === META.exampleType;
    tBox.innerHTML = `<span><b>Checklist template *</b></span>
      ${canUseExample ? `<label class="checks"><label><input type="checkbox" name="useExample" id="useExample" value="true" checked> Use the example template (checklist.example.en.json, ${esc(META.exampleType)})</label></label>` : ""}
      <input type="file" name="template" id="templateFile" accept=".json,application/json" ${canUseExample ? "hidden" : "required"}>
      <small class="muted">${canUseExample ? "Untick to upload your own template instead." : `There is no example for ${esc(t)}. Upload a template JSON whose "type" is ${esc(t)}.`}</small>`;
    const ue = $("#useExample");
    if (ue) ue.addEventListener("change", () => { $("#templateFile").hidden = ue.checked; $("#templateFile").required = !ue.checked; });
  };
  $("#ctype").addEventListener("change", renderTemplateBox);
  renderTemplateBox();
  // Transcript or voice memo: only the chosen input is enabled, so only it is submitted.
  const setSource = () => {
    const voice = $('input[name="convSource"]:checked').value === "voice";
    for (const [box, on] of [["#convTranscript", !voice], ["#convVoice", voice]]) {
      const inp = $(`${box} input[type=file]`);
      $(box).hidden = !on; inp.disabled = !on; inp.required = on;
      if (!on) inp.value = "";
    }
  };
  document.querySelectorAll('input[name="convSource"]').forEach((r) => r.addEventListener("change", setSource));
  $("#newForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    fd.delete("convSource");
    if (!$("#useExample") || !$("#useExample").checked) fd.set("useExample", "false");
    const voice = $('input[name="convSource"]:checked').value === "voice";
    $("#submitBtn").disabled = true; $("#formErrors").innerHTML = "";
    $("#submitNote").textContent = voice ? "Uploading and transcribing the voice memo… this can take a minute." : "Uploading…";
    try {
      const res = await api("/api/visits", { method: "POST", body: fd });
      location.hash = `#/visit/${res.id}`;
      if (res.warnings && res.warnings.length) alertModal("Created, with warnings", res.warnings);
    } catch (err) {
      $("#formErrors").innerHTML = `<div class="errors"><b>Could not create the visit</b><ul>${err.messages.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`;
      $("#submitBtn").disabled = false; $("#submitNote").textContent = "";
    }
  });
}

/* ---------- visit view ---------- */
async function loadVisit(id) {
  V = await api(`/api/visits/${id}`);
  REFS = flatten(V.template);
}

async function viewVisit(id) {
  await loadVisit(id);
  renderVisit();
  startPolling();
}

function startPolling() {
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if (!V) return;
    const st = await api(`/api/visits/${V.id}/status`).catch(() => null);
    if (!st) return;
    const was = V.status;
    V.status = st;
    if (st.state !== "running" && was && was.state === "running") { await loadVisit(V.id); renderVisit(); }
    else renderStatus();
  }, 1500);
}

function counts() {
  const out = V.output && V.output.final;
  if (!out) return null;
  const items = Object.values(out.items);
  const c = (s) => items.filter((i) => i.status === s).length;
  const segs = out.segments.filter((s) => s.visible);
  return {
    ready: segs.filter((s) => s.readyToSign).length, segs: segs.length,
    high: out.flags.filter((f) => f.level === "high").length, flags: out.flags.length,
    conflict: c("conflict"), human: c("needs_human"), missing: c("missing"),
    requests: (V.requests || []).filter((r) => ["draft", "approved", "answered"].includes(r.status)).length,
  };
}

function renderStatus() {
  const el = $("#runStatus");
  if (!el) return;
  const st = V.status || {};
  if (st.state === "running") {
    el.innerHTML = `<div class="card"><div class="row"><b>Working:</b> <span>${esc(st.stage)}</span></div><div class="progress"><i style="width:${Math.round((st.progress || 0) * 100)}%"></i></div></div>`;
  } else if (st.state === "error") {
    el.innerHTML = `<div class="banner bad" style="margin:0">The last run failed: ${esc(st.error)}. <button class="btn small" data-act="rerun">Try again</button></div>`;
  } else el.innerHTML = "";
}

function renderVisit() {
  const f = V.form, c = counts();
  const meta = V.output && V.output.meta;
  $("#view").innerHTML = `
    <div class="vhead">
      <div class="grow"><h1>${esc(f.visitRef)}</h1>
        <div class="muted">${esc(f.visitDate)} · ${esc(f.engineerName)}${f.homeownerName ? " · homeowner " + esc(f.homeownerName) : ""}</div>
        <div class="row" style="margin-top:4px"><span class="tag">${esc(V.checklistType)}</span>${f.templateName ? `<span class="tag">${esc(f.templateName)}</span>` : ""}
          ${meta && meta.mock ? `<span class="chip s-conflict">dry run</span>` : ""}</div></div>
      <div class="row">
        <label class="btn">Add photos<input type="file" id="addPhotos" accept="image/jpeg,image/png,image/webp" multiple hidden></label>
        <label class="btn">Add transcript<input type="file" id="addTranscripts" accept=".json,application/json" multiple hidden></label>
        <label class="btn">Add voice memo<input type="file" id="addVoice" accept="${esc(META.voiceAccept || "audio/*")}" multiple hidden></label>
        <button class="btn" data-act="rerun">Re-run</button>
        <a class="btn" href="/api/visits/${V.id}/export">Export JSON</a>
        <button class="btn primary" type="button" data-chat-toggle aria-expanded="false" aria-controls="chat">💬 Ask</button>
      </div>
    </div>
    <div id="runStatus"></div>
    ${meta && meta.errors && meta.errors.length ? `<div class="banner warn" style="margin:0">${meta.errors.length} problem(s) in the last run. See Run details.</div>` : ""}
    ${c ? `<div class="summary">
      <div class="stat"><b>${c.ready}/${c.segs}</b><span>segments ready to sign</span></div>
      <div class="stat"><b>${c.high}</b><span>high flags (${c.flags} total)</span></div>
      <div class="stat"><b>${c.conflict}</b><span>conflicts</span></div>
      <div class="stat"><b>${c.human}</b><span>need you</span></div>
      <div class="stat"><b>${c.missing}</b><span>missing</span></div>
      <div class="stat"><b>${c.requests}</b><span>homeowner requests open</span></div></div>` : ""}
    <div class="tabs" role="tablist">${[["actions", "Action list"], ["checklist", "Checklist"], ["photos", "Photos"], ["requests", "Homeowner requests"], ["details", "Run details"]]
      .map(([k, l]) => `<button role="tab" data-tab="${k}" aria-selected="${TAB === k}">${l}</button>`).join("")}</div>
    <div id="tabBody"></div>`;
  renderStatus();
  renderTab();
  $("#addPhotos").addEventListener("change", (e) => uploadMore("photos", e.target.files));
  $("#addTranscripts").addEventListener("change", (e) => uploadMore("transcripts", e.target.files));
  $("#addVoice").addEventListener("change", (e) => uploadMore("voiceMemos", e.target.files));
  if (typeof chatAfterVisitRender === "function") chatAfterVisitRender();
}

async function uploadMore(field, files) {
  if (!files.length) return;
  const fd = new FormData();
  [...files].forEach((f) => fd.append(field, f));
  if (field === "voiceMemos") {
    V.status = { state: "running", stage: "Transcribing the voice memo (about a minute)", progress: 0.02 };
    renderStatus();
  }
  try {
    const res = await api(`/api/visits/${V.id}/uploads`, { method: "POST", body: fd });
    if (res.warnings && res.warnings.length) alertModal("Upload notes", res.warnings);
    if (!res.started) { V.status = await api(`/api/visits/${V.id}/status`); renderStatus(); return; }
    V.status = { state: "running", stage: "Starting", progress: 0 };
    renderStatus();
  } catch (err) {
    alertModal("Upload failed", err.messages);
    V.status = await api(`/api/visits/${V.id}/status`).catch(() => V.status);
    renderStatus();
  }
}

function renderTab() {
  const body = $("#tabBody");
  if (!V.output) {
    body.innerHTML = `<div class="card muted">The checklist appears here when the first run finishes.</div>`;
    return;
  }
  if (TAB === "actions") body.innerHTML = tabActions();
  if (TAB === "checklist") body.innerHTML = tabChecklist();
  if (TAB === "photos") body.innerHTML = tabPhotos();
  if (TAB === "requests") body.innerHTML = tabRequests();
  if (TAB === "details") body.innerHTML = tabDetails();
  openEditors.forEach((id) => { const host = $(`[data-editor="${id}"]`); if (host) host.innerHTML = editorHtml(id); });
}

/* ---------- item card ---------- */
function valueHtml(it, res) {
  const v = res.value || {};
  if (it.type === "Radio") return v.partId ? `<span class="opt">● ${esc(optText(it, v.partId))}</span>` : `<span class="muted">No answer</span>`;
  if (it.type === "Checkbox") {
    const ticked = v.partIds || [];
    return it.parts.map((p) => `<span class="opt">${ticked.includes(p.id) ? "☑" : "☐"} ${esc(p.text)}</span>`).join("");
  }
  if (it.type === "Freetext") return v.text ? esc(v.text) : `<span class="muted">No answer</span>`;
  if (it.type === "Image") {
    const slots = v.slots || {};
    return `<div class="slots">${it.parts.map((p) => {
      const ids = slots[p.id] || [];
      const st = (res.slotStatus || {})[p.id];
      return `<div class="slot"><div class="row"><b class="grow">${esc(p.title)}</b>${st ? `<span class="chip s-${st}">${STATUS_LABEL[st] || st}</span>` : ""}</div>
        <div class="thumbs">${ids.map((id) => `<img src="${thumb(id)}" alt="${esc(photoName(id))}" title="${esc(photoName(id))}" data-photo="${id}">`).join("") || `<span class="muted">No photo</span>`}</div>
        <span class="muted">${ids.length}/${p.maxAttachments} · ${esc(p.allowedAttachmentType)}${p.required ? " · required" : ""}</span></div>`;
    }).join("")}</div>`;
  }
  return "";
}

function evidenceChips(evs) {
  return (evs || []).map((e, i) => {
    if (e.type === "transcript") return `<button class="ev" data-ev='${esc(JSON.stringify(e))}'>${fmtTime(e.timeSeconds)} ${esc(e.role || e.speaker)}: “${esc(e.quote)}”</button>`;
    if (e.type === "photo") return `<button class="ev" data-photo="${esc(e.photoId)}">📷 ${esc(e.file)}${e.observation && e.observation !== "assigned to this slot" ? ": " + esc(e.observation) : ""}</button>`;
    if (e.type === "engineer") return `<span class="ev">✎ ${esc(e.userName || "engineer")}${e.at ? " · " + esc(e.at) : ""}${e.note ? ": " + esc(e.note) : ""}</span>`;
    return "";
  }).join("");
}

function lockedSeg(it) {
  const seg = V.output.final.segments.find((s) => s.blockIndex === it.bi && s.segmentIndex === it.si);
  return seg && seg.locked;
}

function itemCard(it, res, withCrumb) {
  const st = res.status;
  const locked = lockedSeg(it);
  const pinned = res.source === "engineer" || res.source === "locked";
  const conf = st === "filled" || st === "conflict" ? `<span class="muted" title="confidence">${Math.round((res.confidence || 0) * 100)}%</span>` : "";
  return `<div class="item st-${st}" id="item-${it.id}">
    ${withCrumb ? `<div class="crumb">${esc(it.blockName)} › ${esc(it.segmentName)}</div>` : ""}
    <div class="ihead"><span class="ititle">${esc(it.title)}${it.required ? ' <span class="muted">*</span>' : ""}</span>
      <span class="tag">${it.type}</span><span class="chip s-${st}">${STATUS_LABEL[st] || st}</span>${conf}
      ${pinned ? `<span class="chip s-not_applicable" title="Set by the engineer; re-runs keep it">${res.source === "locked" ? "🔒 locked" : "✎ pinned"}</span>` : ""}</div>
    ${st !== "hidden" ? `<div class="value">${valueHtml(it, res)}</div>` : `<div class="note">Hidden by a condition in the template.</div>`}
    ${res.note ? `<div class="note">${esc(res.note)}</div>` : ""}
    ${res.notice ? `<div class="notice">⚠ ${esc(res.notice)}</div>` : ""}
    ${(res.alternatives || []).length ? `<div class="alt"><b>Other answer${res.alternatives.length > 1 ? "s" : ""} in the evidence</b>${res.alternatives.map((a, i) => `
      <div class="row"><span class="grow">${altText(it, a.value)}</span>${locked ? "" : `<button class="btn small" data-use-alt="${it.id}" data-alt="${i}">Use this</button>`}</div>
      <div class="evs">${evidenceChips(a.evidence)}</div>`).join("")}
      ${locked || st !== "conflict" ? "" : `<div class="row"><button class="btn small" data-keep="${it.id}">Keep the current answer</button></div>`}</div>` : ""}
    ${(res.evidence || []).length ? `<div class="evs">${evidenceChips(res.evidence)}</div>` : ""}
    ${st !== "hidden" && !locked ? `<div class="row">
      <button class="btn small" data-edit="${it.id}">Edit</button>
      ${st !== "not_applicable" ? `<button class="btn small" data-na="${it.id}">Not applicable</button>` : ""}
      ${pinned && res.source !== "locked" ? `<button class="btn small" data-unpin="${it.id}">Back to AI answer</button>` : ""}</div>` : ""}
    ${locked ? `<div class="note">🔒 Segment signed. Remove the signature to change it.</div>` : ""}
    <div data-editor="${it.id}"></div>
  </div>`;
}

function altText(it, v) {
  if (!v) return "";
  if ("partId" in v) return esc(optText(it, v.partId));
  if ("partIds" in v) return esc(v.partIds.map((p) => optText(it, p)).join(", ") || "none");
  if ("text" in v) return esc(v.text);
  return "";
}

/* ---------- editors ---------- */
function editorHtml(id) {
  const it = REFS.byId[id], res = V.output.final.items[id], v = res.value || {};
  let field = "";
  if (it.type === "Radio") field = `<select data-field>${[`<option value="">(no answer)</option>`].concat(it.parts.map((p) => `<option value="${p.id}" ${v.partId === p.id ? "selected" : ""}>${esc(p.text)}</option>`)).join("")}</select>`;
  if (it.type === "Checkbox") field = `<div class="checks">${it.parts.map((p) => `<label><input type="checkbox" value="${p.id}" ${(v.partIds || []).includes(p.id) ? "checked" : ""}> ${esc(p.text)}</label>`).join("")}</div>`;
  if (it.type === "Freetext") field = it.isSingleLine ? `<input data-field value="${esc(v.text || "")}">` : `<textarea data-field rows="${Math.max(2, it.rows || 3)}">${esc(v.text || "")}</textarea>`;
  if (it.type === "Image") {
    const photos = V.uploads.filter((u) => u.kind === "photo" || u.kind === "homeowner_photo");
    field = it.parts.map((p) => `<div class="slot"><b>${esc(p.title)}</b> <span class="muted">up to ${p.maxAttachments}</span>
      <div class="pick" data-slot="${p.id}" data-max="${p.maxAttachments}">${photos.map((u) => `<button type="button" aria-pressed="${((v.slots || {})[p.id] || []).includes(u.id)}" data-pid="${u.id}" title="${esc(u.filename)}"><img src="${thumb(u.id)}" alt="${esc(u.filename)}"></button>`).join("")}</div></div>`).join("");
  }
  return `<div class="editor" data-for="${id}">${field}
    <input data-note placeholder="Note (optional)">
    <div class="row"><button class="btn small primary" data-save="${id}">Save</button><button class="btn small" data-cancel="${id}">Cancel</button></div></div>`;
}

function readEditor(id) {
  const it = REFS.byId[id], host = $(`.editor[data-for="${id}"]`);
  if (it.type === "Radio") { const val = $("[data-field]", host).value; return { partId: val || null }; }
  if (it.type === "Checkbox") return { partIds: $$("input[type=checkbox]:checked", host).map((x) => x.value) };
  if (it.type === "Freetext") return { text: $("[data-field]", host).value };
  if (it.type === "Image") {
    const slots = {};
    $$(".pick", host).forEach((p) => { slots[p.dataset.slot] = $$("button[aria-pressed=true]", p).map((b) => b.dataset.pid); });
    return { slots };
  }
  return {};
}

async function saveEdit(id, value, status = "filled", note = "") {
  try {
    const res = await api(`/api/visits/${V.id}/items/${id}`, jsonOpts("PUT", { value, status, note, by: V.form.engineerName }));
    openEditors.delete(id);
    if (res.output) V.output = res.output;
    await refreshLight();
  } catch (err) { alertModal("Could not save", err.messages); }
}

async function refreshLight() {
  const fresh = await api(`/api/visits/${V.id}`);
  V = fresh; REFS = flatten(V.template);
  const y = window.scrollY;
  renderVisit();
  window.scrollTo(0, y);
}

/* ---------- tabs ---------- */
function tabActions() {
  const out = V.output.final;
  const items = REFS.items.filter(isFillable).map((it) => [it, out.items[it.id]]).filter(([, r]) => r);
  const requiredMissing = ([it, r]) => {
    if (r.status !== "missing") return false;
    if (it.type === "Checkbox") return it.parts.some((p) => p.required);
    if (it.type === "Image") return it.parts.some((p) => p.required && (r.slotStatus || {})[p.id] === "missing");
    return !!it.required;
  };
  const groups = [
    ["Conflicts", items.filter(([, r]) => r.status === "conflict"), "s-conflict"],
    ["Needs your decision", items.filter(([, r]) => r.status === "needs_human"), "s-needs_human"],
    ["Missing (required)", items.filter((x) => requiredMissing(x)), "s-missing"],
    ["Missing (optional)", items.filter((x) => x[1].status === "missing" && !requiredMissing(x)), "s-missing"],
    ["Filled with low confidence", items.filter(([, r]) => r.status === "filled" && r.source === "pipeline" && (r.confidence || 0) < 0.7), "s-filled"],
  ];
  const unassigned = V.output.raw.photos.filter((p) => !p.assignedTo.length);
  const flagHtml = out.flags.length ? `<div class="group"><h3>Flags for the planner <span class="chip l-high">${out.flags.filter((f) => f.level === "high").length} high</span></h3>
    ${out.flags.map((f) => `<div class="flag ${f.level}"><div class="row"><span class="chip l-${f.level}">${f.level}</span><b class="grow">${esc(f.text)}</b></div>
      ${f.evidence.length ? `<div class="evs">${evidenceChips(f.evidence)}</div>` : ""}</div>`).join("")}</div>` : `<div class="card muted">No flags.</div>`;
  return flagHtml + groups.filter(([, list]) => list.length).map(([title, list, cls]) => `
    <div class="group"><h3>${title} <span class="chip ${cls}">${list.length}</span></h3>
    ${list.map(([it, r]) => itemCard(it, r, true)).join("")}</div>`).join("")
    + (unassigned.length ? `<div class="group"><h3>Photos not placed in any slot <span class="chip s-conflict">${unassigned.length}</span></h3>
      <div class="photos">${unassigned.map(photoCard).join("")}</div></div>` : "")
    + (groups.every(([, l]) => !l.length) && !unassigned.length ? `<div class="card">Nothing needs your attention. Review the checklist and sign the segments.</div>` : "");
}

function tabChecklist() {
  const out = V.output.final;
  return V.template.blocks.map((b, bi) => `
    <section class="block"><div class="block-h" style="background:${esc(b.backgroundColor)};color:${esc(b.textColor)}">${esc(b.name)}</div>
    ${b.segments.map((s, si) => {
      const seg = out.segments.find((x) => x.blockIndex === bi && x.segmentIndex === si) || {};
      const badge = !seg.visible ? `<span class="chip s-hidden">hidden</span>` : seg.locked ? `<span class="chip s-not_applicable">🔒 signed</span>`
        : seg.complete ? `<span class="chip s-filled">complete</span>` : seg.readyToSign ? `<span class="chip s-filled">ready to sign</span>` : `<span class="chip s-missing">${seg.blockers.length} open</span>`;
      const optOpen = seg.visible && !seg.locked && (seg.optionalOpen || []).length
        ? `<span class="chip s-missing" title="Not required for signing">${seg.optionalOpen.length} optional open</span>` : "";
      return `<div class="segment"><div class="seg-h"><h3>${esc(s.name)}</h3><span class="muted">${seg.doneTasks ?? 0}/${seg.requiredTasks ?? 0} required tasks</span>${badge}${optOpen}</div>
        ${s.items.map((raw) => {
          const it = REFS.byId[raw.id];
          if (it.type === "Title") return `<div class="titleitem">${esc(it.title)}</div>`;
          if (it.type === "Description") return `<div class="descitem"><b>${esc(it.title)}</b><br>${esc(it.description)}</div>`;
          if (it.type === "Signature") return signatureHtml(it, out.signatures[it.id] || {}, seg);
          if (isFillable(it)) return itemCard(it, out.items[it.id], false);
          return `<div class="descitem">${esc(it.type)}: ${esc(it.title)} (shown by Reonic, nothing to fill)</div>`;
        }).join("")}</div>`;
    }).join("")}</section>`).join("");
}

function signatureHtml(it, sig, seg) {
  const who = { User: "Engineer", Customer: "Customer", Other: "Any person" }[it.signingPersonType] || it.signingPersonType;
  if (sig.signed) return `<div class="sig"><div class="row"><b class="grow">${esc(it.title)}</b><span class="chip s-filled">signed</span></div>
    <div>${esc(sig.name)} · ${esc(sig.at)}</div><div class="muted">${esc(it.description)}</div>
    <div><button class="btn small" data-unsign="${it.id}">Remove signature</button></div></div>`;
  return `<div class="sig"><div class="row"><b class="grow">${esc(it.title)}</b><span class="tag">${esc(who)}</span>${it.locksSegment ? `<span class="tag">locks segment</span>` : ""}</div>
    <div class="muted">${esc(it.description)}</div>
    ${seg.readyToSign ? "" : `<div class="note">Open items in this segment: ${seg.blockers.length}. You can still sign.</div>`}
    <div class="row"><input data-signame="${it.id}" placeholder="Full name of the person signing" style="max-width:320px"><button class="btn small primary" data-sign="${it.id}">Sign</button></div></div>`;
}

function photoCard(p) {
  const t = p.triage || {}, q = t.quality || {};
  const bad = ["blurry", "reflection", "tooDark", "obstruction"].filter((k) => q[k]);
  const slotNames = p.assignedTo.map((pid) => {
    const it = REFS.items.find((i) => i.type === "Image" && i.parts.some((x) => x.id === pid));
    return it ? `${it.title} › ${it.parts.find((x) => x.id === pid).title}` : pid;
  });
  return `<div class="photo ${p.assignedTo.length ? "" : "unassigned"}"><img src="${thumb(p.id)}" alt="${esc(p.filename)}" data-photo="${p.id}">
    <div class="body"><b>${esc(p.filename)}</b>${p.kind === "homeowner_photo" ? `<span class="chip s-needs_human">from homeowner</span>` : ""}
      <span class="muted">${esc(t.category || "")}${t.secondLook ? " · second look" : ""}</span>
      ${t.enhanced ? `<span class="chip ${t.enhanced.ai ? "s-conflict" : "s-needs_human"}" title="${esc(t.enhanced.method)}">read from ${t.enhanced.ai ? "AI-enhanced" : "sharpened"} copy</span>` : ""}
      ${t.error ? `<span class="chip s-missing">${esc(t.error.slice(0, 80))}</span>` : `<span>${esc(t.caption || "")}</span>`}
      ${bad.length ? `<span class="chip s-conflict">${bad.join(", ")}</span>` : ""}
      ${(t.riskCues || []).length ? `<span class="chip l-high">${esc(t.riskCues.join(", "))}</span>` : ""}
      <span class="muted">${slotNames.length ? "In: " + esc(slotNames.join("; ")) : "Not placed in any slot"}</span></div></div>`;
}

function tabPhotos() {
  const ps = V.output.raw.photos;
  return ps.length ? `<div class="photos">${ps.map(photoCard).join("")}</div>` : `<div class="card muted">No photos.</div>`;
}

function tabRequests() {
  const reqs = V.requests || [];
  const live = reqs.filter((r) => r.status !== "dismissed");
  const label = { draft: "Draft", approved: "Sent to portal", answered: "Answered", closed: "Done", dismissed: "Dismissed" };
  return `<div class="card"><div class="row"><b class="grow">Homeowner portal link</b>
      <input readonly value="${esc(V.portalUrl)}" id="portalUrl" style="max-width:460px"><button class="btn small" data-copy>Copy</button></div>
      <span class="muted">The homeowner sees only approved requests. ${V.form.homeownerContact ? "Contact: " + esc(V.form.homeownerContact) : "No contact saved."}</span>
      <div class="row"><button class="btn small primary" data-approve-all ${live.some((r) => r.status === "draft") ? "" : "disabled"}>Approve all drafts</button></div></div>
    ${live.length ? live.map((r) => {
      const it = REFS.byId[r.item_id];
      const slot = r.part_id && it ? it.parts.find((p) => p.id === r.part_id) : null;
      return `<div class="item"><div class="crumb">${it ? esc(it.blockName + " › " + it.segmentName) : ""}</div>
        <div class="ihead"><span class="ititle">${esc(it ? it.title : r.item_id)}${slot ? " › " + esc(slot.title) : ""}</span><span class="tag">${r.kind}</span>
          <span class="chip ${r.status === "closed" ? "s-filled" : r.status === "answered" ? "s-needs_human" : r.status === "approved" ? "s-conflict" : "s-not_applicable"}">${label[r.status]}</span></div>
        ${r.status === "draft" ? `<textarea rows="2" data-req-text="${r.id}">${esc(r.prompt)}</textarea>` : `<div>${esc(r.prompt)}</div>`}
        ${r.answer ? `<div class="note">Answer: ${r.answer.photoId ? `<img src="${thumb(r.answer.photoId)}" style="height:54px;vertical-align:middle;border-radius:5px" data-photo="${r.answer.photoId}">` : esc(r.answer.text || "")}</div>` : ""}
        <div class="row">${r.status === "draft" ? `<button class="btn small primary" data-req="${r.id}" data-to="approved">Approve</button><button class="btn small" data-req="${r.id}" data-to="dismissed">Dismiss</button>`
          : r.status === "approved" ? `<button class="btn small" data-req="${r.id}" data-to="draft">Withdraw</button>` : ""}</div></div>`;
    }).join("") : `<div class="card muted">No requests. Requests appear when photos or answers are missing that the homeowner can provide.</div>`}`;
}

function tabDetails() {
  const raw = V.output.raw, meta = V.output.meta;
  const facts = raw.transcripts.flatMap((t) => t.facts.map((f) => ({ ...f, src: t.meetingName })));
  return `<div class="card"><h3>Run</h3>
      <div>${meta.mock ? "Dry run (no Gemini calls)." : "Models: " + esc(Object.entries(meta.models).filter(([, m]) => m).map(([k, m]) => `${k} ${m}`).join(" · "))}</div>
      <div class="muted">Took ${meta.seconds}s.</div>
      ${meta.errors.length ? `<div class="errors"><b>Problems</b><ul>${meta.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>` : ""}</div>
    ${raw.transcripts.map((t) => `<div class="card"><h3>${esc(t.meetingName)} <span class="tag">${t.kind}</span></h3>
      <div>Speakers: ${Object.entries(t.roles).map(([s, r]) => `${esc(s)} = <b>${esc(r)}</b>`).join(", ") || "-"}</div>
      <div>Scope: ${t.scope.map((s) => `${esc(s.product)} ${esc(s.status)}`).join(", ") || "not stated"}</div>
      <div class="muted">${t.facts.length} facts, ${t.manifest.length} photos announced, ${t.risks.length} risk cues${t.dropped ? `, ${t.dropped} ungrounded facts dropped` : ""}.</div></div>`).join("")}
    <div class="card"><h3>Extracted facts</h3><div class="tablewrap"><table><thead><tr><th>Time</th><th>Who</th><th>Kind</th><th>Fact</th><th>Value</th><th>Quote</th></tr></thead>
      <tbody>${facts.map((f) => `<tr><td>${fmtTime(f.evidence.timeSeconds)}</td><td>${esc(f.evidence.role)}</td><td>${esc(f.kind)}</td>
        <td class="mono">${esc(f.factKey === "other" ? f.topic : f.factKey)}</td><td>${esc(f.value)}</td>
        <td><button class="ev" data-ev='${esc(JSON.stringify(f.evidence))}'>“${esc(f.evidence.quote)}”</button></td></tr>`).join("") || `<tr><td colspan="6" class="muted">No facts.</td></tr>`}</tbody></table></div></div>`;
}

/* ---------- modal ---------- */
function openModal(html) { $("#modal-body").innerHTML = html; $("#modal").hidden = false; }
function closeModal() { $("#modal").hidden = true; $("#modal-body").innerHTML = ""; }
function alertModal(title, lines) { openModal(`<h3>${esc(title)}</h3><ul>${(lines || []).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`); }

async function showTranscript(e) {
  const tr = await api(`/api/visits/${V.id}/transcripts/${e.sourceId}`);
  const from = Math.max(0, e.segment - 4), to = Math.min(tr.segments.length, e.segment + 5);
  openModal(`<h3>${esc(tr.meetingName)} · ${fmtTime(e.timeSeconds)}</h3>
    ${tr.segments.slice(from, to).map((s) => `<div class="tline ${s.index === e.segment ? "hl" : ""}"><span class="mono">${fmtTime(s.timeSeconds)}</span><span class="sp muted">${esc(s.speaker)}</span><span>${esc(s.text)}</span></div>`).join("")}`);
}

function showPhoto(id) {
  const p = (V.output && V.output.raw.photos.find((x) => x.id === id)) || { filename: photoName(id), triage: {} };
  const t = p.triage || {};
  const r = Object.entries(t.readings || {}).map(([k, v]) => `${k}: ${v}`).join(" · ");
  const enh = t.enhanced ? `<h4>Enhanced copy (${esc(t.enhanced.method)})</h4>
    <img src="${thumb(id, "enhanced")}" alt="Enhanced copy of ${esc(p.filename)}">
    ${t.enhanced.ai ? `<div class="notice">Made by an AI image model. Check numbers and labels against the original above.</div>` : ""}` : "";
  openModal(`<h3>${esc(p.filename)}</h3><img src="${thumb(id, "full")}" alt="${esc(p.filename)}">${enh}
    <div>${esc(t.caption || "")}</div>${r ? `<div class="mono">${esc(r)}</div>` : ""}
    ${(t.observations || []).length ? `<ul>${t.observations.map((o) => `<li>${esc(o.factKey)}: ${esc(o.value)} (${Math.round(o.confidence * 100)}%)</li>`).join("")}</ul>` : ""}`);
}

/* ---------- events ---------- */
document.addEventListener("click", async (e) => {
  const t = e.target.closest("button, img, [data-close]");
  if (!t) { if (e.target.id === "modal") closeModal(); return; }
  const d = t.dataset;
  if ("close" in d) return closeModal();
  if (d.tab) { TAB = d.tab; $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === TAB)); return renderTab(); }
  if (d.ev) return showTranscript(JSON.parse(d.ev));
  if (d.photo && !t.closest(".pick")) return showPhoto(d.photo);
  if (d.act === "rerun") { await api(`/api/visits/${V.id}/rerun`, { method: "POST" }); V.status = { state: "running", stage: "Starting", progress: 0 }; return renderStatus(); }
  if (d.edit) { openEditors.add(d.edit); $(`[data-editor="${d.edit}"]`).innerHTML = editorHtml(d.edit); return; }
  if (d.cancel) { openEditors.delete(d.cancel); $(`[data-editor="${d.cancel}"]`).innerHTML = ""; return; }
  if (d.save) { const note = $(`.editor[data-for="${d.save}"] [data-note]`).value; return saveEdit(d.save, readEditor(d.save), "filled", note); }
  if (d.na) { const it = REFS.byId[d.na]; return saveEdit(d.na, V.output.final.items[d.na].value, "not_applicable", "Marked not applicable"); }
  if (d.unpin) { try { const r = await api(`/api/visits/${V.id}/items/${d.unpin}`, { method: "DELETE" }); if (r.output) V.output = r.output; await refreshLight(); } catch (err) { alertModal("Could not change", err.messages); } return; }
  if (d.useAlt) { const res = V.output.final.items[d.useAlt]; return saveEdit(d.useAlt, res.alternatives[+d.alt].value, "filled", "Chosen from conflicting evidence"); }
  if (d.keep) { const res = V.output.final.items[d.keep]; return saveEdit(d.keep, res.value, "filled", "Kept after reviewing the conflict"); }
  if (d.pid && t.closest(".pick")) {
    const box = t.closest(".pick"); const on = t.getAttribute("aria-pressed") !== "true";
    if (on && $$("button[aria-pressed=true]", box).length >= +box.dataset.max) return alertModal("Slot is full", [`This slot takes at most ${box.dataset.max} files.`]);
    t.setAttribute("aria-pressed", String(on)); return;
  }
  if (d.sign) {
    const name = $(`[data-signame="${d.sign}"]`).value.trim();
    if (!name) return alertModal("Name needed", ["Type the full name of the person signing."]);
    try { await api(`/api/visits/${V.id}/signatures/${d.sign}`, jsonOpts("POST", { name })); await refreshLight(); } catch (err) { alertModal("Could not sign", err.messages); }
    return;
  }
  if (d.unsign) { await api(`/api/visits/${V.id}/signatures/${d.unsign}`, { method: "DELETE" }); return refreshLight(); }
  if ("copy" in d) {
    const inp = $("#portalUrl");
    try { await navigator.clipboard.writeText(inp.value); t.textContent = "Copied"; } catch { inp.select(); }
    return;
  }
  if ("approveAll" in d) { await api(`/api/visits/${V.id}/requests/approve-all`, { method: "POST" }); return refreshLight(); }
  if (d.req) {
    const ta = $(`[data-req-text="${d.req}"]`);
    const body = { status: d.to }; if (ta) body.prompt = ta.value;
    await api(`/api/visits/${V.id}/requests/${d.req}`, jsonOpts("PUT", body));
    return refreshLight();
  }
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#modal").hidden) closeModal(); });

/* ---------- start ---------- */
(async function init() {
  try { META = await api("/api/meta"); } catch { META = null; }
  banner();
  route();
})();
