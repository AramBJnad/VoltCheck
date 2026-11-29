/* VoltCheck: "Ask" side panel. Questions about the visit's results, typed or spoken (Gradium), answered by
   Gemini over the ClickHouse search index. Uses helpers from app.js (api, esc, fmtTime, V, showTranscript, ...). */
"use strict";

const CHAT = { open: false, visitId: null, busy: false, rec: null, chunks: [], recStart: 0, timer: null, voice: false,
  tts: false, autoRead: false, player: null };
try { CHAT.autoRead = localStorage.getItem("voltcheck.readAloud") === "1"; } catch { /* storage may be blocked */ }
const SOURCE_ICON = { item: "☑", flag: "⚑", photo: "📷", transcript: "🗨", request: "✉", visit: "🏠", segment: "▤" };

function chatPanel() {
  let el = $("#chat");
  if (el) return el;
  el = document.createElement("aside");
  el.id = "chat"; el.className = "chat"; el.hidden = true; el.setAttribute("aria-label", "Ask about this visit");
  el.innerHTML = `
    <div class="chat-head"><b class="grow"><span class="spark" aria-hidden="true">✦</span>Ask Volt Check</b>
      <label class="switch" id="chatReadAloud" hidden title="Read every new answer aloud (Gradium)">
        <input type="checkbox" role="switch" id="chatAutoRead"><span class="track" aria-hidden="true"></span><span>Read aloud</span></label>
      <button class="btn small" type="button" data-chat-clear title="Delete this visit's chat history">Clear</button>
      <button class="btn small" type="button" data-chat-close aria-label="Close the panel">✕</button></div>
    <div class="chat-log" id="chatLog" aria-live="polite"></div>
    <form class="chat-form" id="chatForm" autocomplete="off">
      <textarea id="chatInput" rows="2" placeholder="e.g. Why is the meter cabinet a conflict? Which photos are blurry?"></textarea>
      <div class="row">
        <span class="chat-voice" id="chatVoice" hidden>
          <select id="chatLang" aria-label="Spoken language"></select>
          <button class="btn small" type="button" id="chatMic" aria-pressed="false" title="Speak your question">🎤 Speak</button>
        </span>
        <span class="muted grow" id="chatNote"></span>
        <button class="btn primary" type="submit" id="chatSend">Ask</button>
      </div>
    </form>`;
  document.body.appendChild(el);
  $("#chatForm").addEventListener("submit", (e) => { e.preventDefault(); chatSend(); });
  $("#chatInput").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); chatSend(); } });
  $("#chatMic").addEventListener("click", () => (CHAT.rec ? chatStopRec() : chatStartRec()));
  $("#chatInput").addEventListener("input", (e) => {
    if ($("#chatNote").classList.contains("err")) chatNote("");
    e.target.style.height = "auto"; e.target.style.height = Math.min(e.target.scrollHeight + 2, 160) + "px";  // grow with the text
  });
  $("#chatAutoRead").checked = CHAT.autoRead;
  $("#chatAutoRead").addEventListener("change", (e) => {
    CHAT.autoRead = e.target.checked;
    try { localStorage.setItem("voltcheck.readAloud", CHAT.autoRead ? "1" : "0"); } catch { /* ignore */ }
    if (!CHAT.autoRead) chatStopSpeech();
  });
  return el;
}

function chatToggle(force) {
  const open = force ?? !CHAT.open;
  CHAT.open = open;
  chatPanel().hidden = !open;
  document.body.classList.toggle("chat-open", open);
  try { localStorage.setItem("voltcheck.chatOpen", open ? "1" : "0"); } catch { /* storage may be blocked */ }
  $$("[data-chat-toggle]").forEach((b) => b.setAttribute("aria-expanded", String(open)));
  if (open) { chatLoad(); setTimeout(() => $("#chatInput").focus(), 0); }
}

async function chatLoad() {
  if (!V) return;
  if (CHAT.visitId === V.id && $("#chatLog").childElementCount) return;
  CHAT.visitId = V.id;
  $("#chatLog").innerHTML = `<p class="muted">Loading…</p>`;
  try {
    const h = await api(`/api/visits/${V.id}/chat`);
    CHAT.tts = !!h.voice;                                   // Gradium key present: answers can be read aloud
    CHAT.voice = CHAT.tts && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    $("#chatVoice").hidden = !CHAT.voice;
    $("#chatReadAloud").hidden = !CHAT.tts;
    $("#chatLang").innerHTML = h.languages.map((l) => `<option ${l === h.language ? "selected" : ""}>${l}</option>`).join("");
    $("#chatLog").innerHTML = h.messages.length ? "" : chatIntro();
    h.messages.forEach(chatAppend);
    chatScroll();
  } catch (err) { $("#chatLog").innerHTML = `<div class="errors">${esc(err.message)}</div>`; }
}

const CHAT_SUGGESTIONS = ["What still needs my attention?", "Why is there a conflict?", "Which photos have quality problems?",
  "Which visits have an asbestos flag?"];

function chatIntro() {
  return `<div class="chat-intro"><p class="muted">Ask anything about this visit's checklist, photos, transcript, flags and homeowner requests,
    or about other visits. Answers come only from the stored results and link to their sources.</p>
    <div class="chat-suggest">${CHAT_SUGGESTIONS.map((q) => `<button type="button" data-chat-suggest="${esc(q)}">${esc(q)}</button>`).join("")}</div></div>`;
}

/* --- rendering ------------------------------------------------------------------------------- */
function chatInline(s, sources) {
  // escape first, then a small, safe subset of markdown, then citation chips
  let h = esc(s);
  h = h.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>");
  return h.replace(/\[((?:item|flag|photo|t|request|visit|seg):[^\]\s]+)\]/g, (m, key) => {
    const i = sources.findIndex((x) => x.marker === key);
    if (i < 0) return "";
    const src = sources[i];
    return `<button class="ev cite" type="button" data-chat-src="${i}" title="${esc(src.label || key)}">${SOURCE_ICON[src.type] || "•"} ${esc(chatLabel(src))}</button>`;
  });
}

function chatLabel(src) {
  if (src.type === "transcript") return `${fmtTime(src.timeSeconds || 0)}`;
  if (src.type === "visit") return src.label || "visit";
  const l = (src.label || "").split(" > ").pop();
  return l.length > 34 ? l.slice(0, 32) + "…" : l;
}

function chatMarkdown(text, sources) {
  const out = []; let list = null;
  const close = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    let m;
    if ((m = line.match(/^\s*[-*•]\s+(.*)$/))) { if (list !== "ul") { close(); out.push("<ul>"); list = "ul"; } out.push(`<li>${chatInline(m[1], sources)}</li>`); continue; }
    if ((m = line.match(/^\s*\d+[.)]\s+(.*)$/))) { if (list !== "ol") { close(); out.push("<ol>"); list = "ol"; } out.push(`<li>${chatInline(m[1], sources)}</li>`); continue; }
    close();
    if (!line.trim() || /^\s*([-*_])\1{2,}\s*$/.test(line)) continue;  // blank lines and horizontal rules
    if ((m = line.match(/^#{1,4}\s+(.*)$/))) out.push(`<h4>${chatInline(m[1], sources)}</h4>`);
    else if ((m = line.match(/^>\s?(.*)$/))) out.push(`<blockquote>${chatInline(m[1], sources)}</blockquote>`);
    else out.push(`<p>${chatInline(line, sources)}</p>`);
  }
  close();
  return out.join("");
}

function chatAppend(msg) {
  const log = $("#chatLog");
  const intro = $(".chat-intro", log); if (intro) intro.remove();
  const div = document.createElement("div");
  div.className = `msg ${msg.role === "user" ? "me" : "bot"}`;
  div._sources = msg.sources || [];
  div.innerHTML = msg.role === "user" ? `<p>${esc(msg.text)}</p>` : chatMarkdown(msg.text || "", div._sources);
  if (msg.role !== "user" && msg.id && CHAT.tts) {
    div.insertAdjacentHTML("beforeend", `<div class="msg-tools"><button class="speak" type="button" data-chat-speak="${esc(msg.id)}"
      aria-label="Read this answer aloud" title="Read aloud">🔊</button></div>`);
  }
  log.appendChild(div);
  return div;
}

/* --- reading answers aloud (Gradium text-to-speech) -------------------------------------------
   The server splits an answer into sentence-sized parts; part 1 plays while part 2 is fetched. */
function chatSpeakButton(id) { return $(`[data-chat-speak="${CSS.escape(id)}"]`); }

function chatSpeakUi(id, state) {  // state: idle | loading | playing
  const b = chatSpeakButton(id);
  if (!b) return;
  b.textContent = { idle: "🔊", loading: "⏳", playing: "⏹" }[state];
  b.setAttribute("aria-label", state === "idle" ? "Read this answer aloud" : "Stop reading");
  b.title = state === "idle" ? "Read aloud" : "Stop";
  b.classList.toggle("on", state !== "idle");
}

function chatStopSpeech() {
  const p = CHAT.player;
  if (!p) return;
  p.stopped = true;
  if (p.audio) { p.audio.pause(); p.audio.src = ""; }
  p.urls.forEach((u) => URL.revokeObjectURL(u));
  chatSpeakUi(p.id, "idle");
  CHAT.player = null;
}

async function chatSpeak(id) {
  const same = CHAT.player && CHAT.player.id === id;
  chatStopSpeech();
  if (same || !V) return;                         // second click on the same answer = stop
  const p = { id, stopped: false, audio: null, urls: [] };
  CHAT.player = p;
  chatSpeakUi(id, "loading");
  const lang = ($("#chatLang") && $("#chatLang").value) || "en";
  const base = `/api/visits/${V.id}/chat/${encodeURIComponent(id)}/speech`;
  const fetchPart = async (i) => {
    const r = await fetch(`${base}/${i}?lang=${encodeURIComponent(lang)}`);
    if (!r.ok) { let m = `Read-aloud failed (${r.status}).`; try { m = (await r.json()).detail[0]; } catch { /* keep */ } throw new Error(m); }
    const url = URL.createObjectURL(await r.blob()); p.urls.push(url); return url;
  };
  try {
    const { parts } = await api(base);
    let next = fetchPart(0);
    for (let i = 0; i < parts && !p.stopped; i++) {
      const url = await next;
      if (p.stopped) break;
      next = i + 1 < parts ? fetchPart(i + 1) : null;   // fetch the next part while this one plays
      if (next) next.catch(() => {});                  // a failure surfaces when it is awaited
      p.audio = new Audio(url);
      chatSpeakUi(id, "playing");
      await new Promise((resolve, reject) => {
        p.audio.onended = resolve; p.audio.onerror = () => reject(new Error("The browser could not play the audio."));
        p.audio.play().catch(reject);
        const check = setInterval(() => { if (p.stopped) { clearInterval(check); resolve(); } }, 200);
        p.audio.addEventListener("ended", () => clearInterval(check), { once: true });
      });
    }
  } catch (err) {
    if (!p.stopped) chatNote(err.name === "NotAllowedError" ? "The browser blocked playback. Click 🔊 to listen." : err.message, true);
  } finally {
    if (CHAT.player === p) chatStopSpeech();
  }
}
const chatScroll = () => { const l = $("#chatLog"); l.scrollTop = l.scrollHeight; };

/* --- asking ---------------------------------------------------------------------------------- */
async function chatSend() {
  if (CHAT.rec) return chatStopRec();  // Ask while recording: stop, transcribe and send in one go
  const input = $("#chatInput");
  const q = input.value.trim();
  if (!q) { chatNote("Type a question or press 🎤 Speak.", true); return; }
  if (CHAT.busy || !V) return;
  CHAT.busy = true; $("#chatSend").disabled = true; input.value = "";
  chatAppend({ role: "user", text: q });
  const wait = document.createElement("div");
  wait.className = "msg bot pending"; wait.innerHTML = `<p class="muted">Thinking…</p>`;
  $("#chatLog").appendChild(wait); chatScroll();
  try {
    const res = await fetch(`/api/visits/${V.id}/chat`, jsonOpts("POST", { question: q }));
    if (!res.ok || !res.body) throw new Error(`Request failed (${res.status}).`);
    const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.type === "status") { wait.innerHTML = `<p class="muted">${esc(ev.text)}…</p>`; chatScroll(); }
        else {
          wait.remove();
          chatAppend(ev.type === "answer" ? ev : { role: "assistant", text: ev.message || "Something went wrong." });
          chatScroll();
          if (ev.type === "answer" && CHAT.autoRead && CHAT.tts && ev.id) chatSpeak(ev.id);  // "Read aloud" switch
        }
      }
    }
  } catch (err) {
    wait.remove(); chatAppend({ role: "assistant", text: `Sorry, the question could not be sent (${err.message}).` });
  } finally {
    if (wait.isConnected) wait.remove();
    CHAT.busy = false; $("#chatSend").disabled = false; chatScroll(); input.focus();
  }
}

/* --- sources: open the evidence -------------------------------------------------------------- */
async function chatOpenSource(src) {
  if (src.visitId && src.visitId !== V.id) { location.hash = `#/visit/${src.visitId}`; return; }
  if (src.type === "transcript") return showTranscript({ sourceId: src.sourceId, segment: src.segment, timeSeconds: src.timeSeconds || 0 });
  if (src.type === "photo") return showPhoto(src.refId);
  const tab = { item: "checklist", segment: "checklist", flag: "actions", request: "requests" }[src.type];
  if (!tab) return;
  TAB = tab; $$(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === TAB)); renderTab();
  if (src.type === "item") {
    const el = document.getElementById(`item-${src.refId}`);
    if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1600); }
  }
}

/* --- voice: capture raw audio, make a 16 kHz mono WAV, transcribe with Gradium, then ask ---------
   Raw samples are captured directly (no MediaRecorder), so no browser audio format has to be decoded.
   Stop (or Ask while recording) transcribes and sends the question in one step. */
function chatNote(text, isError = false) {
  const n = $("#chatNote"); n.textContent = text || ""; n.classList.toggle("err", !!isError);
}

function chatRecUi(on) {
  $("#chatMic").setAttribute("aria-pressed", String(on));
  $("#chatMic").textContent = on ? "■ Stop" : "🎤 Speak";
  $("#chatSend").textContent = on ? "■ Stop & ask" : "Ask";
}

function micError(err) {
  if (!window.isSecureContext) return "The microphone only works on https:// or localhost addresses.";
  if (err && err.name === "NotAllowedError") return "Microphone access is blocked. Allow it (icon in the address bar), then try again.";
  if (err && err.name === "NotFoundError") return "No microphone was found.";
  return "Microphone not available: " + ((err && (err.message || err.name)) || "unknown error");
}

async function chatStartRec() {
  if (CHAT.busy || CHAT.rec) return;
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return chatNote(micError(null), true);
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") await ctx.resume();
    const source = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    proc.onaudioprocess = (e) => chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    source.connect(proc); proc.connect(ctx.destination);
    CHAT.rec = { stream, ctx, source, proc, chunks };
    CHAT.recStart = Date.now();
    chatRecUi(true);
    chatNote("Recording 0 s. Press Stop or Stop & ask when you are done.");
    CHAT.timer = setInterval(() => chatNote(`Recording ${Math.round((Date.now() - CHAT.recStart) / 1000)} s. Press Stop or Stop & ask when you are done.`), 500);
  } catch (err) {
    CHAT.rec = null; chatRecUi(false); chatNote(micError(err), true);
  }
}

async function chatStopRec() {
  const r = CHAT.rec;
  if (!r) return;
  CHAT.rec = null; clearInterval(CHAT.timer); chatRecUi(false);
  try { r.proc.disconnect(); r.source.disconnect(); } catch { /* already disconnected */ }
  r.stream.getTracks().forEach((t) => t.stop());
  const rate = r.ctx.sampleRate;
  r.ctx.close();
  const length = r.chunks.reduce((n, c) => n + c.length, 0);
  if (length < rate * 0.4) return chatNote("The recording was too short. Hold Speak a little longer.", true);
  const pcm = new Float32Array(length);
  let o = 0, peak = 0;
  for (const c of r.chunks) { pcm.set(c, o); o += c.length; for (let i = 0; i < c.length; i += 8) peak = Math.max(peak, Math.abs(c[i])); }
  if (peak < 0.003) return chatNote("No sound was recorded. Check that the right microphone is selected and not muted.", true);
  await chatTranscribeAndAsk(await pcmToWav16k(pcm, rate));
}

async function chatTranscribeAndAsk(wav) {
  chatNote("Transcribing…"); $("#chatMic").disabled = true; $("#chatSend").disabled = true;
  try {
    const fd = new FormData();
    fd.append("audio", wav, "question.wav"); fd.append("language", $("#chatLang").value);
    const r = await api("/api/chat/transcribe", { method: "POST", body: fd });
    const input = $("#chatInput");
    input.value = (input.value.trim() ? input.value.trim() + " " : "") + r.text;
    chatNote("");
    $("#chatMic").disabled = false; $("#chatSend").disabled = false;
    await chatSend();
  } catch (err) {
    chatNote("Voice question not sent: " + ((err.messages && err.messages[0]) || err.message || "transcription failed."), true);
  } finally { $("#chatMic").disabled = false; if (!CHAT.busy) $("#chatSend").disabled = false; }
}

async function pcmToWav16k(pcm, rate) {
  const target = 16000;
  const input = new AudioBuffer({ length: pcm.length, numberOfChannels: 1, sampleRate: rate });
  input.copyToChannel(pcm, 0);
  const off = new OfflineAudioContext(1, Math.max(1, Math.ceil(pcm.length * target / rate)), target);
  const src = off.createBufferSource(); src.buffer = input; src.connect(off.destination); src.start();
  return wavFromPcm((await off.startRendering()).getChannelData(0), target);
}

function wavFromPcm(pcm, rate) {
  const buf = new ArrayBuffer(44 + pcm.length * 2), dv = new DataView(buf);
  const str = (o, s) => [...s].forEach((c, i) => dv.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); dv.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
  dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, rate, true);
  dv.setUint32(28, rate * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); str(36, "data"); dv.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) dv.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true);
  return new Blob([buf], { type: "audio/wav" });
}

/* --- wiring ---------------------------------------------------------------------------------- */
document.addEventListener("click", async (e) => {
  const t = e.target.closest("[data-chat-toggle], [data-chat-close], [data-chat-clear], [data-chat-src], [data-chat-speak], [data-chat-suggest]");
  if (!t) return;
  const d = t.dataset;
  if ("chatSuggest" in d) { $("#chatInput").value = d.chatSuggest; return chatSend(); }
  if ("chatSpeak" in d) return chatSpeak(d.chatSpeak);
  if ("chatToggle" in d) { if (CHAT.open) chatStopSpeech(); return chatToggle(); }
  if ("chatClose" in d) { chatStopSpeech(); return chatToggle(false); }
  if ("chatClear" in d) {
    if (!V || !confirm("Delete this visit's chat history?")) return;
    chatStopSpeech();
    await api(`/api/visits/${V.id}/chat`, { method: "DELETE" });
    $("#chatLog").innerHTML = chatIntro(); return;
  }
  if ("chatSrc" in d) { const msg = t.closest(".msg"); const src = msg && msg._sources[+d.chatSrc]; if (src) chatOpenSource(src); }
});

// The panel belongs to a visit: follow the route.
window.addEventListener("hashchange", () => {
  chatStopSpeech();
  if (!/^#\/visit\//.test(location.hash)) { if (CHAT.open) { chatPanel().hidden = true; document.body.classList.remove("chat-open"); } return; }
  CHAT.visitId = null;
  if (CHAT.open) setTimeout(() => { chatPanel().hidden = false; document.body.classList.add("chat-open"); chatLoad(); }, 300);
});

function chatAfterVisitRender() {
  let want = false;
  try { want = localStorage.getItem("voltcheck.chatOpen") === "1"; } catch { /* ignore */ }
  if (want && !CHAT.open) chatToggle(true);
  else if (CHAT.open) { chatPanel().hidden = false; document.body.classList.add("chat-open"); chatLoad(); }
  $$("[data-chat-toggle]").forEach((b) => b.setAttribute("aria-expanded", String(CHAT.open)));
}
