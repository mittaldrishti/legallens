/* LegalLens AI front-end — vanilla JS, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const S = {
  docs: [], scope: new Set(), analysis: {}, view: "assistant", rvDoc: null, rvTab: "overview", rvFilter: "all",
  persp: localStorage.getItem("ll_persp") || "neutral", chats: [], chat: null, busy: false, status: {}, lastTrace: null, lastCmp: null,
  opts: { top_k: 5, mode: "hybrid", expand: true, rerank: true, mmr: true, use_llm: true },
};
try { Object.assign(S.opts, JSON.parse(localStorage.getItem("ll_opts") || "{}")); } catch {}

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let data = null;
  try { data = await r.json(); } catch { data = null; }
  if (r.status === 401 && data && data.auth) { showLogin(); throw new Error("Please sign in."); }
  if (!r.ok) throw new Error((data && data.error) || `Request failed (${r.status})`);
  return data;
}
function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3200);
}
const pg = x => `p.${x.page_estimated ? "≈" : ""}${x.page}`;
const pct = x => Math.round(x * 100) + "%";
const sevTag = s => `<span class="sev ${s}">${s}</span>`;

/* ---------------------------------------------------------------- documents */
async function refreshDocs(keepScope = true) {
  S.docs = await api("/api/documents");
  const ids = new Set(S.docs.map(d => d.id));
  S.scope = new Set([...S.scope].filter(i => ids.has(i)));
  if (!keepScope) S.docs.forEach(d => S.scope.add(d.id));
  if (!S.rvDoc || !ids.has(S.rvDoc)) S.rvDoc = (S.docs[0] || {}).id || null;
  renderDocs(); renderAll();
}
function renderDocs() {
  const box = $("#docs");
  if (!S.docs.length) { box.innerHTML = `<div class="note" style="padding:8px 6px;color:#b09a88">No documents yet. Upload a contract or load the samples.</div>`; return; }
  box.innerHTML = S.docs.map(d => `
    <div class="doc ${S.scope.has(d.id) ? "" : "off"}" data-id="${d.id}">
      <input type="checkbox" ${S.scope.has(d.id) ? "checked" : ""} title="Include in questions">
      <div><div class="n">${esc(d.name)}</div>
        ${d.legal && d.legal.level !== "ok" ? `<div class="m warnrow" title="${esc(d.legal.note)}">⚠ ${d.legal.level === "not" ? "Doesn't seem to be a legal document" : "May not be a legal document"}</div>` : ""}<div class="m">${esc(d.type)} · ${d.pages} ${d.page_estimated ? "est. " : ""}pg · ${d.sections} sections${d.ocr_pages ? " · OCR " + d.ocr_pages : ""}</div></div>
      <button class="x" title="Remove">✕</button>
    </div>`).join("");
  $$(".doc", box).forEach(el => {
    const id = el.dataset.id;
    $("input", el).onchange = e => { e.target.checked ? S.scope.add(id) : S.scope.delete(id); renderDocs(); renderScopeBits(); };
    $(".x", el).onclick = async () => { await api("/api/documents/" + id, { method: "DELETE" }); delete S.analysis[id]; S.scope.delete(id); toast("Document removed"); refreshDocs(); };
    $(".n", el).onclick = () => { S.rvDoc = id; go("review"); };
  });
}
async function uploadFiles(files) {
  if (!files.length) return;
  const fd = new FormData();
  [...files].forEach(f => fd.append("files", f));
  toast(`Reading ${files.length} file(s)…`);
  try {
    const r = await api("/api/documents", { method: "POST", body: fd });
    r.added.forEach(d => S.scope.add(d.id));
    r.errors.forEach(e => toast(`${e.name}: ${e.error}`, true));
    r.added.filter(d => d.legal && d.legal.level === "not" && !d.duplicate).forEach(d => toast(`${d.name}: ${d.legal.note}`, true));
    if (r.added.length) { toast(`Added ${r.added.filter(d => !d.duplicate).length} document(s)` + (r.added.some(d => d.duplicate) ? " (duplicates skipped)" : "")); S.rvDoc = r.added[0].id; }
    await refreshDocs();
  } catch (e) { toast(e.message, true); }
}
async function loadSamples() {
  toast("Loading sample contracts…");
  let r;
  try { r = await api("/api/samples", { method: "POST" }); } catch (e) { toast("Could not load samples: " + e.message, true); return; }
  r.added.forEach(d => S.scope.add(d.id));
  (r.errors || []).forEach(e => toast(`${e.name}: ${e.error}`, true));
  await refreshDocs();
  if (r.added.length) toast(`${r.added.length} sample contract(s) ready` + (r.errors && r.errors.length ? `, ${r.errors.length} failed` : ""));
}
$("#file").onchange = e => { uploadFiles(e.target.files); e.target.value = ""; };
const drop = $("#drop");
["dragover", "dragenter"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => uploadFiles(e.dataTransfer.files));
$("#btn-sample").onclick = loadSamples;
$("#btn-clear").onclick = async () => { if (!confirm("Delete all uploaded documents from this server?")) return; await api("/api/documents", { method: "DELETE" }); S.analysis = {}; S.scope.clear(); toast("All documents deleted"); refreshDocs(); };
$("#btn-all").onclick = () => { S.scope.size === S.docs.length ? S.scope.clear() : S.docs.forEach(d => S.scope.add(d.id)); renderDocs(); renderScopeBits(); };

/* ---------------------------------------------------------------- navigation */
const TITLES = { assistant: "Ask your documents", review: "Document review", compare: "Compare versions", portfolio: "Portfolio view", eval: "Evaluation lab", study: "User study", audit: "Audit log", how: "How LegalLens works" };
function go(v) {
  S.view = v;
  $$("#nav button").forEach(b => b.classList.toggle("on", b.dataset.view === v));
  $$(".view").forEach(el => el.classList.toggle("on", el.id === "view-" + v));
  $("#crumb").textContent = TITLES[v];
  closeViewer();
  if (v === "review") renderReview();
  if (v === "compare") renderCompareSelects();
  if (v === "portfolio") renderPortfolio();
  if (v === "eval") renderEval();
  if (v === "study") renderStudy();
  if (v === "audit") renderAudit();
  if (v === "how") renderHow();
  if (v === "assistant") renderChat();
  location.hash = v;
}
$$("#nav button").forEach(b => b.onclick = () => go(b.dataset.view));
function renderAll() { renderScopeBits(); if (S.view === "review") renderReview(); if (S.view === "compare") renderCompareSelects(); if (S.view === "portfolio") renderPortfolio(); if (S.view === "assistant") renderChat(); if (S.view === "how") renderHow(); }
function renderScopeBits() {
  const n = S.scope.size;
  $("#scope-pill").textContent = n ? `${n} document${n > 1 ? "s" : ""} in scope` : "No documents in scope";
  renderChips();
}

/* ---------------------------------------------------------------- chat store */
function loadChats() {
  try { S.chats = JSON.parse(localStorage.getItem("ll_chats") || "[]"); } catch { S.chats = []; }
  if (!S.chats.length) newChat(false);
  S.chat = S.chats[0].id;
}
function saveChats() { try { localStorage.setItem("ll_chats", JSON.stringify(S.chats.slice(0, 40))); } catch {} }
const curChat = () => S.chats.find(c => c.id === S.chat);
function newChat(select = true) {
  const c = { id: "c" + Date.now(), title: "New chat", messages: [], created: Date.now() };
  S.chats.unshift(c);
  if (select) { S.chat = c.id; renderChat(); }
  saveChats();
}
function renderChatPicker() {
  $("#chat-pick").innerHTML = S.chats.map(c => `<option value="${c.id}" ${c.id === S.chat ? "selected" : ""}>${esc(c.title.slice(0, 60))}</option>`).join("");
}
$("#chat-pick").onchange = e => { S.chat = e.target.value; renderChat(); };
$("#chat-new").onclick = () => newChat();
$("#chat-del").onclick = () => { S.chats = S.chats.filter(c => c.id !== S.chat); if (!S.chats.length) newChat(false); S.chat = S.chats[0].id; saveChats(); renderChat(); };
$("#chat-export").onclick = () => {
  const c = curChat();
  const txt = c.messages.map(m => m.role === "user" ? `Q: ${m.content}` : `A: ${m.content}\n` + (m.sources || []).map((s, i) => `  [${i + 1}] ${s.document}, ${s.section}, ${pg(s)}`).join("\n")).join("\n\n");
  download(`legallens_chat.txt`, txt, "text/plain");
};
function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* ---------------------------------------------------------------- chat render */
function md(text, sources) {
  const lines = esc(text).split(/\n/);
  let html = "", inList = false;
  const inline = s => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[(\d+)\]/g, (m, n) => sources && sources[n - 1] ? `<button class="cite" data-i="${n - 1}" title="${esc(sources[n - 1].document)} — ${esc(sources[n - 1].section)}">${n}</button>` : m);
  for (const ln of lines) {
    const li = ln.match(/^\s*[-•]\s+(.*)/);
    if (li) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${inline(li[1])}</li>`; }
    else { if (inList) { html += "</ul>"; inList = false; } if (ln.trim()) html += `<p>${inline(ln)}</p>`; }
  }
  return html + (inList ? "</ul>" : "");
}
function meter(label, v, good = true) {
  const col = v >= .7 ? "var(--lo)" : v >= .4 ? "var(--md)" : "var(--hi)";
  return `<span class="meter">${label} <i><b style="width:${pct(v)};background:${col}"></b></i> <b>${pct(v)}</b></span>`;
}
function msgHTML(m, idx) {
  if (m.role === "user") return `<div class="m-user">${esc(m.content)}</div>`;
  const g = m.groundedness;
  const abst = m.mode === "abstained";
  const srcs = (m.sources || []);
  return `<div class="m-ai" data-idx="${idx}">
    <div class="ans">${md(m.content, srcs)}</div>
    <div class="meta">
      ${meter("Confidence", m.confidence || 0)}
      ${g && g.claims ? `<span class="tag ${g.ratio < .8 ? "warn" : ""}" title="Share of cited claims whose wording is supported by the cited source text">✓ ${g.supported}/${g.claims} claims verified</span>` : ""}
      <span class="tag">${esc(m.mode === "extractive" ? "extractive mode" : abst ? "abstained" : m.mode)}</span>
      <span class="tag">${m.trace ? m.trace.total_ms : "?"} ms</span>
    </div>
    ${g && g.unsupported && g.unsupported.length ? `<div class="note" style="margin-top:6px">⚠ Could not verify: ${g.unsupported.map(esc).join(" · ")}</div>` : ""}
    ${srcs.length ? `<details class="trace" ${abst ? "open" : ""}><summary>${abst ? "Closest passages" : "Evidence"} (${srcs.length})</summary><div class="srcs">${srcs.map((s, i) => `
      <div class="src" data-i="${i}"><h5><span class="num">${i + 1}</span>${esc(s.document)} · ${esc(s.section)} · ${pg(s)}<span class="tag" style="margin-left:auto">${pct(Math.min(1, s.score))} match</span></h5>
      <p>${highlight(esc(s.text), s.matched_terms)}</p></div>`).join("")}</div></details>` : ""}
    ${m.trace ? `<details class="trace"><summary>How this answer was produced</summary><ol class="steps">${m.trace.steps.map(s => `<li><div><b>${esc(s.name)}</b><span>${esc(s.detail)}</span></div></li>`).join("")}</ol></details>` : ""}
    <div class="acts">
      <button class="ghost" data-act="copy">Copy</button>
      ${(m.followups || []).map(f => `<button class="chip" data-fu="${esc(f)}">${esc(f)}</button>`).join("")}
    </div>
  </div>`;
}
function highlight(html, terms) {
  if (!terms || !terms.length) return html;
  const stems = terms.filter(t => t.length > 3).map(t => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!stems.length) return html;
  return html.replace(new RegExp("\\b(" + stems.join("|") + ")\\w*", "gi"), "<mark>$&</mark>");
}
function renderChat() {
  renderChatPicker(); renderScopeBits();
  const c = curChat(), box = $("#msgs");
  if (!S.docs.length) {
    box.innerHTML = `<div class="empty"><div class="big">⚖️</div><h2>Read contracts the way a lawyer would</h2>
      <p>Upload a contract, NDA, lease or policy and ask questions in plain English. Every answer is grounded in your document with clickable citations, confidence and a verification check.</p>
      <div class="cta"><button class="primary" id="e-sample">Try with sample contracts</button><button class="ghost" id="e-up">Upload your own</button></div></div>`;
    $("#e-sample").onclick = loadSamples; $("#e-up").onclick = () => $("#file").click();
    return;
  }
  if (!c.messages.length) {
    box.innerHTML = `<div class="empty"><div class="big">💬</div><h2>Ask about your documents</h2>
      <p>${S.scope.size} document(s) selected. Try a suggestion below, or ask your own question — for example “What happens if the provider terminates early?”</p></div>`;
    return;
  }
  box.innerHTML = c.messages.map(msgHTML).join("");
  bindMessages(); box.scrollTop = box.scrollHeight;
}
function bindMessages() {
  $$(".m-ai").forEach(el => {
    const m = curChat().messages[+el.dataset.idx];
    $$(".cite", el).forEach(b => b.onclick = e => { e.stopPropagation(); openSource(m.sources[+b.dataset.i].chunk_id); });
    $$(".src", el).forEach(s => s.onclick = () => openSource(m.sources[+s.dataset.i].chunk_id));
    $$("[data-fu]", el).forEach(b => b.onclick = () => ask(b.dataset.fu));
    const cp = $("[data-act=copy]", el); if (cp) cp.onclick = () => { navigator.clipboard.writeText(m.content.replace(/\*\*/g, "")); toast("Copied"); };
  });
}
const SUGGEST = {
  default: ["Summarise this document in plain English", "What are the termination conditions and notice periods?", "What are the biggest risks for me?", "What law governs this agreement and how are disputes resolved?"],
  "Non-Disclosure Agreement": ["How long do the confidentiality obligations last?", "What information is excluded from confidentiality?", "What happens if confidential information is leaked?"],
  "Service / Master Agreement": ["How much do I pay and when?", "Can the provider terminate without notice?", "Who is liable if something goes wrong and is there a cap?", "Does the contract renew automatically?"],
  "Employment Agreement": ["What is the notice period and probation?", "Is there a non-compete and how long does it last?", "Who owns the work I create?"],
  "Lease / Rental Agreement": ["What is the rent and deposit?", "Under what conditions can the landlord end the lease?"],
};
function renderChips() {
  const types = [...new Set(S.docs.filter(d => S.scope.has(d.id)).map(d => d.type))];
  let list = [...(types.length === 1 ? SUGGEST[types[0]] || [] : []), ...SUGGEST.default];
  if (S.scope.size > 1) list.unshift("Which of these documents is riskiest and why?");
  const c = curChat();
  $("#chips").innerHTML = S.docs.length ? [...new Set(list)].slice(0, c && c.messages.length ? 3 : 5).map(q => `<button class="chip">${esc(q)}</button>`).join("") : "";
  $$("#chips .chip").forEach(b => b.onclick = () => ask(b.textContent));
}
async function ask(q) {
  q = (q || "").trim();
  if (!q || S.busy) return;
  if (!S.docs.length) return toast("Upload a document first", true);
  if (!S.scope.size) return toast("Select at least one document in the sidebar", true);
  const c = curChat();
  const history = c.messages.filter(m => m.role === "user" || m.role === "assistant").slice(-6).map(m => ({ role: m.role, content: m.content }));
  c.messages.push({ role: "user", content: q });
  if (c.title === "New chat") c.title = q;
  S.busy = true; $("#send").disabled = true; $("#q").value = ""; autosize();
  renderChat();
  $("#msgs").insertAdjacentHTML("beforeend", `<div class="m-ai" id="typing"><span class="typing"><i></i><i></i><i></i></span> <span class="note">Searching ${S.scope.size} document(s)…</span></div>`);
  $("#msgs").scrollTop = 1e9;
  try {
    const r = await api("/api/chat", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question: q, doc_ids: [...S.scope], history, options: S.opts }) });
    c.messages.push({ role: "assistant", content: r.answer, sources: r.sources, trace: r.trace, confidence: r.confidence, groundedness: r.groundedness, mode: r.mode, followups: r.followups });
    S.lastTrace = { q, trace: r.trace, mode: r.mode };
  } catch (e) { c.messages.push({ role: "assistant", content: "**Something went wrong:** " + e.message, mode: "error", sources: [] }); }
  S.busy = false; $("#send").disabled = false; saveChats(); renderChat(); renderChips();
}
const qEl = $("#q");
function autosize() { qEl.style.height = "auto"; qEl.style.height = Math.min(140, qEl.scrollHeight) + "px"; }
qEl.addEventListener("input", autosize);
qEl.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(qEl.value); } });
$("#send").onclick = () => ask(qEl.value);

/* ---------------------------------------------------------------- source viewer */
async function openSource(chunkId, radius = 2) {
  try {
    const r = await api(`/api/context?chunk_id=${encodeURIComponent(chunkId)}&radius=${radius}`);
    $("#v-title").textContent = r.document;
    $("#v-body").innerHTML = r.chunks.map(c => `<div class="vc ${c.chunk_id === r.target ? "target" : ""}" id="vc-${c.idx}"><small>${esc(c.section)} · ${pg(c)}</small>${esc(c.text)}</div>`).join("") +
      `<div style="text-align:center;margin-top:12px"><button class="ghost" id="v-more">Show more context</button></div>`;
    $("#v-more").onclick = () => openSource(chunkId, radius + 3);
    $("#viewer").classList.add("open");
    const t = $(".vc.target"); if (t) t.scrollIntoView({ block: "center" });
  } catch (e) { toast(e.message, true); }
}
function closeViewer() { $("#viewer").classList.remove("open"); }
$("#v-close").onclick = closeViewer;
document.addEventListener("keydown", e => { if (e.key === "Escape") closeViewer(); });

/* ---------------------------------------------------------------- review */
async function getAnalysis(id) {
  const k = id + "|" + S.persp;
  if (!S.analysis[k]) S.analysis[k] = await api(`/api/documents/${id}/analysis?perspective=${S.persp}`);
  return S.analysis[k];
}
$("#rv-persp").value = S.persp;
$("#rv-persp").onchange = e => { S.persp = e.target.value; try { localStorage.setItem("ll_persp", S.persp); } catch {} renderReview(); };
const PERSP_NAME = { neutral: "neutral view", client: "client-side view", provider: "provider-side view" };
$$("#rv-tabs button").forEach(b => b.onclick = () => { S.rvTab = b.dataset.t; renderReview(); });
$("#rv-doc").onchange = e => { S.rvDoc = e.target.value; renderReview(); };
$("#rv-md").onclick = () => S.rvDoc && (location.href = `/api/report?doc_ids=${S.rvDoc}&format=md&perspective=${S.persp}`);
$("#rv-html").onclick = () => S.rvDoc && (location.href = `/api/report?doc_ids=${S.rvDoc}&format=html&perspective=${S.persp}`);
async function renderReview() {
  const sel = $("#rv-doc");
  sel.innerHTML = S.docs.map(d => `<option value="${d.id}" ${d.id === S.rvDoc ? "selected" : ""}>${esc(d.name)}</option>`).join("");
  $$("#rv-tabs button").forEach(b => b.classList.toggle("on", b.dataset.t === S.rvTab));
  $("#rv-persp").value = S.persp;
  const body = $("#rv-body");
  if (!S.rvDoc) { body.innerHTML = emptyHint("Upload a document to see its summary, risks, obligations and key dates."); return; }
  body.innerHTML = `<p class="note">Analysing…</p>`;
  let a;
  try { a = await getAnalysis(S.rvDoc); } catch (e) { body.innerHTML = `<p>${esc(e.message)}</p>`; return; }
  if (S.rvDoc !== a.doc.id) return;
  ({ overview: tabOverview, risks: tabRisks, playbook: tabPlaybook, obligations: tabObligations, dates: tabDates, qa: tabQA, privacy: tabPrivacy, glossary: tabGlossary, india: tabIndia, graph: tabGraph, draft: tabDraft })[S.rvTab](a, body);
}
const emptyHint = t => `<div class="empty" style="margin-top:60px"><div class="big">📄</div><p>${esc(t)}</p><div class="cta"><button class="primary" onclick="loadSamples()">Load sample contracts</button></div></div>`;
function gauge(score, grade) {
  const col = score < 20 ? "#6b5aa6" : score < 45 ? "#d99a1f" : score < 70 ? "#d9731a" : "#b42318";
  const L = 251.3, off = L * (1 - score / 100);
  return `<div class="gauge"><svg viewBox="0 0 200 110"><path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="#f1e6da" stroke-width="16" stroke-linecap="round"/>
  <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="${col}" stroke-width="16" stroke-linecap="round" stroke-dasharray="${L}" stroke-dashoffset="${off}"/></svg>
  <div class="g-n" style="color:${col}">${score}</div><div class="g-l">${grade} overall risk · out of 100</div></div>`;
}
function tabOverview(a, body) {
  const r = a.review, c = r.counts;
  const lg = a.doc.legal;
  body.innerHTML = (lg && lg.level !== "ok" ? `<div class="legalwarn"><b>⚠ ${lg.level === "not" ? "This doesn't seem to be a legal document." : "This may not be a legal document."}</b> ${esc(lg.note)}</div>` : "") + `
  <div class="card hero">${gauge(r.risk_score, r.risk_grade)}
    <div><h3>At a glance</h3><ul class="glance">${a.summary.glance.map(g => `<li>${esc(g).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")}</li>`).join("")}</ul>
    <p class="note" style="margin-top:8px">Showing the <b>${PERSP_NAME[S.persp]}</b>. Risk score is a transparent sum of flagged clause signals and missing standard clauses, not a legal opinion.</p></div></div>
  <div class="grid g4" style="margin:14px 0">
    <div class="card stat"><h4>High risk</h4><b style="color:var(--hi)">${c.high}</b></div>
    <div class="card stat"><h4>Medium risk</h4><b style="color:var(--md)">${c.medium}</b></div>
    <div class="card stat"><h4>Low / info</h4><b style="color:var(--lo)">${c.low}</b></div>
    <div class="card stat"><h4>Missing clauses</h4><b>${c.missing}</b></div>
    <div class="card stat"><h4>Playbook</h4><b>${a.playbook.summary.compliance == null ? "—" : a.playbook.summary.compliance + "%"}</b></div>
    <div class="card stat"><h4>Drafting score</h4><b>${a.qa.score}</b></div>
    <div class="card stat"><h4>PII items</h4><b>${a.pii.length}</b></div></div>
  <div class="grid g2" style="margin-bottom:14px">${balanceCard(a.balance)}${mlCard(a.ml)}</div>
  <div class="card" style="margin-bottom:14px"><h3>Key facts</h3><div class="facts">${a.facts.map((f, i) => `
    <div class="fact" data-chunk="${f.chunk_id}"><h4>${esc(f.label)}</h4><p>${esc(f.value)}</p><small>${pg(f)} · click to view source</small></div>`).join("") || "<p class='note'>No key facts detected.</p>"}</div></div>
  <div class="card"><h3>Key passages</h3>${a.summary.key_sentences.map(s => `<div class="quote" data-chunk="${s.chunk_id}">${esc(s.text)}<br><small class="note">${esc(s.section)} · ${pg(s)}</small></div>`).join("")}</div>`;
  bindChunks(body);
}
function balanceCard(b) {
  if (b.index == null) return `<div class="card"><h3>Obligation Balance Index</h3><p class="note">${esc(b.label)}. The index needs several party-specific duties and rights to measure.</p></div>`;
  const pos = 50 + (b.tilt || 0) * 50;
  return `<div class="card bal"><h3>Obligation Balance Index <span class="note">· ${b.index}/100</span></h3>
  <div class="track"><i style="left:${pos}%"></i></div><div class="ends"><span>favours client side</span><span>balanced</span><span>favours provider side</span></div>
  <div><b>${esc(b.label)}</b></div>
  <div class="note">Duties on provider side ${b.burden.provider}, on client side ${b.burden.client} · Rights &amp; protections for provider side ${b.benefit.provider}, for client side ${b.benefit.client}.</div></div>`;
}
function mlCard(ml) {
  return `<div class="card"><h3>Trained-classifier second opinion</h3>${ml.length ? `<p class="note">Clause types the ML model sees in sentences where the rule engine found nothing:</p>` + ml.slice(0, 5).map(m => `<div class="quote" data-chunk="${m.chunk_id}"><b>${esc(m.clause)}</b> <span class="tag">${pct(m.prob)}</span><br>${esc(m.text)}</div>`).join("") : `<p class="note">The ML classifier agrees with the rules: no extra clause types found.</p>`}</div>`;
}
function bindChunks(root) { $$("[data-chunk]", root).forEach(el => el.onclick = () => openSource(el.dataset.chunk)); }
function tabRisks(a, body) {
  const r = a.review, f = S.rvFilter;
  const list = r.findings.filter(x => f === "all" || x.severity === f);
  body.innerHTML = `<div class="filters">${["all", "high", "medium", "low"].map(k => `<button data-f="${k}" class="${f === k ? "on" : ""}">${k === "all" ? "All findings (" + r.findings.length + ")" : k[0].toUpperCase() + k.slice(1) + " (" + r.counts[k] + ")"}</button>`).join("")}</div>
  <div class="grid">${list.map(x => `
    <div class="card risk ${x.severity}"><header>${sevTag(x.severity)}<b>${esc(x.clause)}</b>${x.durations.length ? x.durations.map(d => `<span class="dur">${esc(d)}</span>`).join("") : ""}${favBadge(x)}<small>${esc(x.section)} · ${pg(x)}</small></header>
      <div class="quote" data-chunk="${x.chunk_id}">${esc(x.excerpt)}</div>
      <ul class="why">${x.reasons.map(t => `<li>${esc(t)}</li>`).join("")}</ul>
      ${x.suggestions.length ? `<div class="fix"><b>Suggested negotiation point:</b> ${x.suggestions.map(esc).join(" ")}</div>` : ""}
      ${x.suggestion ? `<details class="sugg"><summary>Suggested replacement wording + redline</summary><div class="in"><div class="lbl">Fairer standard clause</div>${esc(x.suggestion.text)}<div class="lbl">Your clause → suggestion (<del>removed</del> / <ins>added</ins>)</div><div class="redl">${x.suggestion.redline}</div><p style="margin:8px 0 0"><button class="ghost copy-sugg" data-t="${esc(x.suggestion.text)}">Copy suggested wording</button></p></div></details>` : ""}</div>`).join("") || "<p class='note'>Nothing in this category.</p>"}</div>
  ${f === "all" && r.missing.length ? `<h3 style="font:600 18px var(--serif);margin:22px 0 10px">Missing or unclear standard clauses</h3><div class="grid g2">${r.missing.map(m => `<div class="card risk ${m.severity}"><header><span class="sev missing">missing</span><b>${esc(m.clause)}</b>${sevTag(m.severity)}</header><p style="margin:4px 0 0;color:var(--ink2);font-size:14px">${esc(m.reason)}</p></div>`).join("")}</div>` : ""}`;
  $$(".filters button", body).forEach(b => b.onclick = () => { S.rvFilter = b.dataset.f; renderReview(); });
  $$(".copy-sugg", body).forEach(b => b.onclick = () => { navigator.clipboard.writeText(b.dataset.t); toast("Copied"); });
  bindChunks(body);
}
function favBadge(x) {
  const f = (x.favours || {}).side;
  const txt = f === "provider" ? "favours provider side" : f === "client" ? "favours client side" : f === "mutual" ? "mutual" : "";
  const eff = x.effect === "for_you" ? " · good for you" : x.effect === "against_you" ? " · against you" : "";
  return txt ? `<span class="badge ${x.effect || ""}" title="${esc((x.favours || {}).why || "")}">${txt}${eff}</span>` : "";
}
function tabObligations(a, body) {
  const by = {};
  a.obligations.forEach(o => (by[o.party] = by[o.party] || []).push(o));
  const parties = Object.entries(by).sort((x, y) => y[1].length - x[1].length);
  body.innerHTML = parties.length ? `<p class="note">Sentences that impose a duty (“shall / must / agrees to”) or a restriction (“shall not”), grouped by the party named as the subject.</p>` +
    parties.map(([p, list]) => `<div class="card" style="margin-bottom:14px"><h3>${esc(p)} <span class="note">· ${list.length}</span></h3>
    <table><tbody>${list.map(o => `<tr class="click" data-chunk="${o.chunk_id}"><td style="width:92px"><span class="sev ${o.type === "prohibition" ? "high" : "low"}">${o.type === "prohibition" ? "must not" : "must"}</span></td><td>${esc(o.text)}${o.deadline ? ` <span class="dur">${esc(o.deadline)}</span>` : ""}</td><td class="note" style="white-space:nowrap">${esc(o.section.slice(0, 26))}<br>${pg(o)}</td></tr>`).join("")}</tbody></table></div>`).join("")
    : "<p class='note'>No obligations detected.</p>";
  bindChunks(body);
}
function tabDates(a, body) {
  const d = a.dates;
  const kd = a.keydates;
  body.innerHTML = `<div class="card" style="margin-bottom:14px"><div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0">Key-date calculator</h3><span class="grow"></span>${kd.events.length ? `<a href="/api/documents/${a.doc.id}/calendar.ics"><button class="primary">Add to calendar (.ics)</button></a>` : ""}</div>
    <p class="note">Dates the contract implies but doesn't spell out, calculated from the effective date, term and notice period.</p>
    ${kd.events.map(e => `<div class="kd ${e.kind}" ${e.chunk_id ? `data-chunk="${e.chunk_id}" style="cursor:pointer"` : ""}><div class="d">${esc(e.date)}</div><div><b>${esc(e.title)}</b><div class="note">${esc(e.basis)}</div></div></div>`).join("") || "<p class='note'>No dates could be calculated.</p>"}
    ${kd.notes.map(n => `<p class="note">ℹ ${esc(n)}</p>`).join("")}</div>
  <div class="grid g2">
    <div class="card"><h3>Calendar dates</h3>${d.absolute.length ? `<div class="timeline">${d.absolute.map(x => `<div class="tl" data-chunk="${x.chunk_id}" style="cursor:pointer"><b>${esc(x.date)}</b><p>${esc(x.context)}</p><small class="note">${esc(x.section)} · ${pg(x)}</small></div>`).join("")}</div>` : "<p class='note'>No calendar dates found.</p>"}</div>
    <div class="card"><h3>Deadlines &amp; periods</h3>${d.relative.length ? `<div class="timeline">${d.relative.map(x => `<div class="tl" data-chunk="${x.chunk_id}" style="cursor:pointer"><b><span class="dur">${esc(x.duration)}</span> ${esc(x.kind)}</b><p>${esc(x.context)}</p><small class="note">${esc(x.section)} · ${pg(x)}</small></div>`).join("")}</div>` : "<p class='note'>No relative deadlines found.</p>"}</div></div>`;
  bindChunks(body);
}
async function tabPlaybook(a, body) {
  let rules = null;
  try { rules = JSON.parse(localStorage.getItem("ll_playbook") || "null"); } catch {}
  let pbk = a.playbook;
  if (rules) { try { pbk = await api(`/api/documents/${a.doc.id}/playbook`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ rules }) }); } catch (e) { toast(e.message, true); } }
  const sm = pbk.summary;
  body.innerHTML = `<div class="grid g2" style="grid-template-columns:1fr 1fr;margin-bottom:14px">
    <div class="card"><h3>Policy compliance ${sm.compliance == null ? "" : `<span class="note">· ${sm.compliance}%</span>`}</h3><p style="margin:0"><span class="sev low">${sm.pass} pass</span> <span class="sev high">${sm.fail} fail</span> <span class="sev missing">${sm.na} n/a</span></p>
    <p class="note">${rules ? "Using your custom playbook." : "Using the default playbook."} A playbook is your organisation's negotiating policy; each rule is checked against this document with the evidence shown.</p></div>
    <div class="card"><h3>Edit the playbook</h3><p class="note">Rule types: require_regex, forbid_regex, min_duration, max_duration, allowed_law.</p><button class="ghost" id="pb-edit">Edit rules (JSON)</button> <button class="ghost" id="pb-reset">Reset to default</button></div></div>
  <div id="pb-editor"></div>
  ${pbk.results.map(r => `<div class="pb ${r.status}"><div class="ic">${r.status === "pass" ? "✓" : r.status === "fail" ? "✗" : "–"}</div>
    <div><b>${esc(r.name)}</b><p>${esc(r.message)}</p>${r.evidence ? `<div class="ev" ${r.chunk_id ? `data-chunk="${r.chunk_id}"` : ""}>${esc(r.evidence)}</div>` : ""}${r.status === "fail" && r.fix ? `<div class="fix">${esc(r.fix)}</div>` : ""}</div>${sevTag(r.severity)}</div>`).join("")}`;
  bindChunks(body);
  $("#pb-reset").onclick = () => { localStorage.removeItem("ll_playbook"); renderReview(); };
  $("#pb-edit").onclick = async () => {
    const cur = rules || await api("/api/playbook/default");
    $("#pb-editor").innerHTML = `<div class="card" style="margin-bottom:14px"><textarea class="code" id="pb-json">${esc(JSON.stringify(cur, null, 2))}</textarea><p><button class="primary" id="pb-save">Save &amp; re-check</button></p></div>`;
    $("#pb-save").onclick = () => { try { const r = JSON.parse($("#pb-json").value); if (!Array.isArray(r)) throw new Error("must be a list"); localStorage.setItem("ll_playbook", JSON.stringify(r)); renderReview(); } catch (e) { toast("Invalid JSON: " + e.message, true); } };
  };
}
function tabQA(a, body) {
  const q = a.qa, r = q.readability;
  body.innerHTML = `<div class="grid g4" style="margin-bottom:14px">
    <div class="card stat"><h4>Drafting score</h4><b>${q.score}</b></div>
    <div class="card stat"><h4>Readability (Flesch)</h4><b>${r.flesch}</b><span class="note">${esc(r.label)}</span></div>
    <div class="card stat"><h4>Avg sentence</h4><b>${r.avg_sentence_words}</b><span class="note">words</span></div>
    <div class="card stat"><h4>Issues found</h4><b>${q.issues.length}</b></div></div>
  <div class="card" style="margin-bottom:14px"><h3>Errors &amp; inconsistencies</h3>${q.issues.length ? q.issues.map(i => `<div class="risk card ${i.severity}" style="margin-bottom:8px;cursor:pointer" ${i.chunk_id ? `data-chunk="${i.chunk_id}"` : ""}><header>${sevTag(i.severity)}<b>${esc(i.kind)}</b><small>${esc(i.section)}${i.page ? " · " + pg(i) : ""}</small></header><div class="quote">${esc(i.text)}</div><p class="note" style="margin:0">${esc(i.detail)}</p></div>`).join("") : "<p>✅ No broken cross-references, number mismatches or undefined-term candidates found.</p>"}
    <p class="note">Checks: figures that disagree with their words (“thirty (20)”), references to sections that don't exist, and capitalised terms that are never defined.</p></div>
  <div class="grid g2"><div class="card"><h3>Vague language</h3>${q.vague.length ? q.vague.map(v => `<div class="fact" data-chunk="${v.chunk_id}" style="margin-bottom:8px"><h4>“${esc(v.term)}” × ${v.count}</h4><p>${esc(v.example)}</p></div>`).join("") : "<p class='note'>None.</p>"}<p class="note">Vague words invite disputes. Consider defining them (e.g. “promptly” = within 5 business days).</p></div>
  <div class="card"><h3>Very long sentences</h3>${q.long_sentences.length ? q.long_sentences.map(l => `<div class="fact" data-chunk="${l.chunk_id}" style="margin-bottom:8px"><h4>${l.words} words · ${esc(l.section)}</h4><p>${esc(l.text)}</p></div>`).join("") : "<p class='note'>No sentences over 60 words.</p>"}</div></div>`;
  bindChunks(body);
}
function tabPrivacy(a, body) {
  body.innerHTML = `<div class="card"><h3>Personal data found</h3>
  <p class="note">Detects emails, phone numbers, PAN, Aadhaar, GSTIN, IFSC, IBAN, SSN and Luhn-valid card numbers. Names and addresses are not detected, so review before sharing.</p>
  ${a.pii.length ? `<table><thead><tr><th>Type</th><th>Value (masked)</th><th>Where</th></tr></thead><tbody>${a.pii.map(p => `<tr class="click" data-chunk="${p.chunk_id}"><td>${esc(p.type)}</td><td><code>${esc(p.masked)}</code></td><td>${esc(p.section.slice(0, 30))} · ${pg(p)}</td></tr>`).join("")}</tbody></table>
  <p style="margin-top:14px"><a href="/api/documents/${a.doc.id}/redacted"><button class="primary">Download redacted text</button></a></p>` : "<p>✅ No personal identifiers detected.</p>"}</div>`;
  bindChunks(body);
}
function tabGlossary(a, body) {
  body.innerHTML = `<div class="card"><h3>Legal terms used in this document</h3>${a.glossary.length ? `<dl class="gl">${a.glossary.map(g => `<dt>${esc(g.term)}<span class="cnt">× ${g.count}</span></dt><dd>${esc(g.definition)}</dd>`).join("")}</dl>` : "<p class='note'>No common legal terms matched.</p>"}</div>`;
}

/* ---------------------------------------------------------------- compare */
function renderCompareSelects() {
  const opts = (sel) => S.docs.map(d => `<option value="${d.id}" ${d.id === sel ? "selected" : ""}>${esc(d.name)}</option>`).join("");
  const a = $("#cmp-a").value || (S.docs[0] || {}).id, b = $("#cmp-b").value || (S.docs[1] || S.docs[0] || {}).id;
  $("#cmp-a").innerHTML = opts(a); $("#cmp-b").innerHTML = opts(b);
  if (!S.docs.length) $("#cmp-body").innerHTML = emptyHint("Upload two versions of a contract to see what changed.");
  else if (!S.lastCmp) $("#cmp-body").innerHTML = `<div class="empty" style="margin-top:50px"><div class="big">⚖️</div><h2>What changed between two versions?</h2><p>Pick an original and a revised document. LegalLens aligns clauses, shows a word-level redline, and tells you whether the revision is riskier.</p></div>`;
}
$("#cmp-swap").onclick = () => { const a = $("#cmp-a").value; $("#cmp-a").value = $("#cmp-b").value; $("#cmp-b").value = a; };
$("#cmp-go").onclick = async () => {
  const body = $("#cmp-body"); body.innerHTML = `<p class="note">Comparing…</p>`;
  try {
    const r = await api("/api/compare", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ a: $("#cmp-a").value, b: $("#cmp-b").value }) });
    S.lastCmp = r; renderCompareResult(r);
  } catch (e) { body.innerHTML = `<p style="color:var(--hi)">${esc(e.message)}</p>`; }
};
function renderCompareResult(r) {
  const c = r.counts;
  $("#cmp-body").innerHTML = `
  <div class="card" style="margin-bottom:14px"><div class="bar2"><div><h4>Verdict</h4><div style="font:600 20px var(--serif)">${esc(r.verdict)}</div></div>
    <div class="stat"><h4>Risk A → B</h4><b>${r.risk.a} → ${r.risk.b}</b></div>
    <div class="stat"><h4>Modified</h4><b style="color:var(--md)">${c.modified}</b></div><div class="stat"><h4>Added</h4><b style="color:var(--lo)">${c.added}</b></div>
    <div class="stat"><h4>Removed</h4><b style="color:var(--hi)">${c.removed}</b></div><div class="stat"><h4>Unchanged</h4><b>${c.identical}</b></div></div></div>
  <div class="grid g2" style="margin-bottom:14px">
    <div class="card"><h3>Clause risk shift</h3><table><thead><tr><th>Clause</th><th>Original</th><th>Revised</th><th></th></tr></thead><tbody>${r.clause_delta.map(x => `<tr><td>${esc(x.clause)}</td><td>${x.a === "absent" ? "—" : sevTag(x.a)}</td><td>${x.b === "absent" ? "—" : sevTag(x.b)}</td><td class="trend ${x.trend}">${x.trend === "riskier" ? "▲ riskier" : x.trend === "safer" ? "▼ safer" : ""}</td></tr>`).join("")}</tbody></table></div>
    <div class="card"><h3>Key terms</h3><table><thead><tr><th>Term</th><th>Original</th><th>Revised</th></tr></thead><tbody>${r.facts.filter(f => f.changed).map(f => `<tr><td>${esc(f.label)}</td><td>${esc((f.a || "—").slice(0, 80))}</td><td><b>${esc((f.b || "—").slice(0, 80))}</b></td></tr>`).join("") || "<tr><td colspan=3 class='note'>No key terms changed.</td></tr>"}</tbody></table></div></div>
  <h3 style="font:600 20px var(--serif);margin:6px 0 10px">Clause-by-clause redline <span class="note">(<del>removed</del> / <ins>added</ins>)</span></h3>
  ${r.rows.map((x, i) => `<details class="cmp-row" ${x.status !== "identical" && i < 3 ? "open" : ""}><summary><span class="st ${x.status}">${x.status}</span><b>${esc(x.title_b || x.title_a)}</b>${x.status === "modified" ? `<span class="note">${pct(x.similarity)} similar</span>` : ""}</summary>
    <div class="redline">${x.redline || esc(x.text_a || "")}</div></details>`).join("")}`;
}

/* ---------------------------------------------------------------- how it works */
async function renderHow() {
  try { S.status = await api("/api/status"); } catch {}
  const st = S.status, o = S.opts;
  const llmTxt = st.llm ? `${st.llm.name} · ${st.llm.model}` : "none (extractive mode)";
  $("#how-body").innerHTML = `<div class="how">
  <h2>How LegalLens works</h2><p class="lead">A retrieval-augmented pipeline where every claim has to point back to the text of your document.</p>
  <div class="pipe">
    <div data-n="1"><b>Parse</b><span>PDF / DOCX / TXT text extraction with OCR fallback for scanned pages.</span></div>
    <div data-n="2"><b>Chunk</b><span>Split by clause and heading, keeping section title and page for each passage.</span></div>
    <div data-n="3"><b>Index</b><span>Build a BM25 keyword index and a semantic vector index.</span></div>
    <div data-n="4"><b>Retrieve</b><span>Expand legal synonyms, search both indexes, fuse with reciprocal-rank fusion.</span></div>
    <div data-n="5"><b>Rerank</b><span>Re-score on term coverage, phrases and section titles; remove near-duplicates (MMR).</span></div>
    <div data-n="6"><b>Answer</b><span>LLM or extractive answer using only the numbered sources. Abstains if evidence is weak.</span></div>
    <div data-n="7"><b>Verify</b><span>Check each cited claim against its source text; report a confidence score.</span></div>
  </div>
  <div class="grid g2">
    <div class="card"><h3>Retrieval settings</h3><div class="set">
      <label>Passages per answer <input type="range" id="o-k" min="2" max="10" value="${o.top_k}"> <b id="o-kv">${o.top_k}</b></label>
      <label>Retrieval mode <select id="o-mode"><option value="hybrid">Hybrid (BM25 + semantic)</option><option value="bm25">BM25 only</option><option value="dense">Semantic only</option></select></label>
      <label><input type="checkbox" id="o-expand" ${o.expand ? "checked" : ""}> Legal query expansion</label>
      <label><input type="checkbox" id="o-rerank" ${o.rerank ? "checked" : ""}> Rerank candidates</label>
      <label><input type="checkbox" id="o-mmr" ${o.mmr ? "checked" : ""}> Diversity (MMR)</label>
      <label><input type="checkbox" id="o-llm" ${o.use_llm ? "checked" : ""} ${st.llm ? "" : "disabled"}> Use LLM for answers ${st.llm ? "" : "(no API key set)"}</label>
      <p class="note">Switching modes is how you run the ablation in your report: compare BM25-only vs semantic-only vs hybrid on the same questions.</p></div></div>
    <div class="card"><h3>Engine status</h3><table><tbody>
      <tr><td>Semantic index</td><td>${esc(st.embeddings || "")}</td></tr><tr><td>LLM</td><td>${esc(llmTxt)}</td></tr>
      <tr><td>OCR for scanned PDFs</td><td>${st.ocr ? "available" : "not installed"}</td></tr><tr><td>Documents loaded</td><td>${st.documents ?? 0}</td></tr><tr><td>Max upload</td><td>${st.max_mb} MB</td></tr><tr><td>Accounts</td><td>${st.auth ? "on (per-user workspaces)" : "off (single local user)"}</td></tr><tr><td>Cross-encoder reranker</td><td>${st.neural && st.neural.reranker ? "on" : "off (set LEGALRAG_RERANKER)"}</td></tr><tr><td>NLI citation check</td><td>${st.neural && st.neural.nli ? "on" : "off (set LEGALRAG_NLI)"}</td></tr><tr><td>Clause classifier</td><td>${esc(st.clause_backend || "")}</td></tr></tbody></table>
      <p class="note" style="margin-top:10px">Set <code>OPENAI_API_KEY</code> or <code>ANTHROPIC_API_KEY</code> in <code>.env</code> to enable generated answers. Everything else works offline.</p></div></div>
  ${S.lastTrace ? `<div class="card" style="margin-top:14px"><h3>Last question: “${esc(S.lastTrace.q)}”</h3><ol class="steps">${S.lastTrace.trace.steps.map(s => `<li><div><b>${esc(s.name)}</b><span>${esc(s.detail)}</span></div></li>`).join("")}</ol></div>` : `<p class="note" style="margin-top:14px">Ask a question in the Ask tab and its exact pipeline trace will appear here.</p>`}
  <div class="card" style="margin-top:14px"><h3>Limitations</h3><ul class="glance"><li>Clause flags are explainable pattern rules, not legal judgement; they can miss context, negation and jurisdiction-specific meaning.</li><li>Extractive mode quotes your document; it does not reason across clauses. Use an LLM key for synthesis, and still check the citations.</li><li>DOCX and TXT have no fixed pages, so page numbers are estimates (shown as ≈).</li><li>Verify everything with a qualified lawyer. Avoid uploading confidential data to third-party LLM providers.</li></ul></div></div>`;
  $("#o-mode").value = o.mode;
  const save = () => { try { localStorage.setItem("ll_opts", JSON.stringify(S.opts)); } catch {} };
  $("#o-k").oninput = e => { S.opts.top_k = +e.target.value; $("#o-kv").textContent = e.target.value; save(); };
  $("#o-mode").onchange = e => { S.opts.mode = e.target.value; save(); };
  [["expand", "o-expand"], ["rerank", "o-rerank"], ["mmr", "o-mmr"], ["use_llm", "o-llm"]].forEach(([k, id]) => $("#" + id).onchange = e => { S.opts[k] = e.target.checked; save(); });
}

/* ---------------------------------------------------------------- boot */
async function renderStatus() {
  try {
    S.status = await api("/api/status");
    const s = S.status;
    const nn = s.neural || {}, extras = [nn.reranker && "cross-encoder", nn.nli && "NLI check", nn.clause_model && "fine-tuned tagger"].filter(Boolean);
    $("#status").innerHTML = `<b>Engine</b> ${s.llm ? esc(s.llm.name) + " LLM" : "extractive (no key)"}<br>${esc(s.embeddings)}${s.ocr ? " · OCR" : ""}${extras.length ? "<br>+ " + extras.join(", ") : ""}`;
    $("#depwarn").style.display = (s.missing && s.missing.length) ? "block" : "none";
    if (s.missing && s.missing.length) $("#depwarn").innerHTML = `<b>Setup incomplete.</b> Missing: ${esc(s.missing.join(", "))}. In the project folder run:<br><code>pip install --no-cache-dir ${esc(s.missing.join(" "))}</code><br>then restart the server.`;
    $("#userbox").style.display = s.auth && s.user ? "flex" : "none";
    if (s.auth && s.user) { $("#who").textContent = "👤 " + s.user.username; $("#au-all-wrap").style.display = s.user.admin ? "" : "none"; }
  } catch {}
}
(async function boot() {
  loadChats();
  try { const st = await (await fetch("/api/status")).json(); if (st.auth && !st.user) { showLogin(); return; } } catch {}
  await refreshDocs(false);
  renderStatus();
  const v = (location.hash || "").slice(1);
  go(TITLES[v] ? v : "assistant");
})();

/* ---------------------------------------------------------------- portfolio */
async function renderPortfolio() {
  const body = $("#pf-body");
  if (!S.docs.length) { body.innerHTML = emptyHint("Upload several contracts to compare them side by side."); return; }
  const ids = [...S.scope].join(",");
  if (!S.scope.size) { body.innerHTML = `<p class="note">Select documents in the sidebar.</p>`; return; }
  body.innerHTML = `<p class="note">Loading…</p>`;
  try {
    const r = await api(`/api/portfolio?doc_ids=${ids}&perspective=${S.persp}`);
    const names = r.docs.map(d => `<th>${esc(d.name.replace(/\.[^.]+$/, "").slice(0, 28))}</th>`).join("");
    $("#pf-clause").innerHTML = r.heatmap.map(h => `<option>${esc(h.clause)}</option>`).join("");
    body.innerHTML = `<div class="card" style="margin-bottom:14px;overflow:auto"><h3>Key terms matrix <span class="note">· ${PERSP_NAME[S.persp]}</span></h3>
      <table><thead><tr><th>Term</th>${r.docs.map(d => `<th>${esc(d.name.slice(0, 30))}</th>`).join("")}</tr></thead><tbody>${r.matrix.map(m => `<tr><td><b>${esc(m.label)}</b></td>${m.values.map(v => v == null ? `<td class="v note">—</td>` : typeof v === "string" ? `<td class="v">${esc(v)}</td>` : `<td class="v click" ${v.chunk_id ? `data-chunk="${v.chunk_id}" style="cursor:pointer"` : ""}>${esc(v.value)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="card" style="overflow:auto"><h3>Clause risk heatmap</h3>
      <table class="heat"><thead><tr><th></th>${names}</tr></thead><tbody>${r.heatmap.map(h => `<tr><td class="cl">${esc(h.clause)}</td>${h.cells.map(c => `<td><div class="cell ${c}">${c === "absent" ? "" : c}</div></td>`).join("")}</tr>`).join("")}</tbody></table>
      <p class="note">Red dashed = a clause this type of contract normally has but the document lacks. Grey = not present.</p></div><div id="pf-results"></div>`;
    bindChunks(body);
  } catch (e) { body.innerHTML = `<p style="color:var(--hi)">${esc(e.message)}</p>`; }
}
$("#pf-search").onclick = async () => {
  const name = $("#pf-clause").value; if (!name) return;
  const r = await api(`/api/clauses?name=${encodeURIComponent(name)}&doc_ids=${[...S.scope].join(",")}&perspective=${S.persp}`);
  $("#pf-results").innerHTML = `<div class="card" style="margin-top:14px"><h3>${esc(name)} across ${new Set(r.map(x => x.doc_id)).size} document(s)</h3>${r.map(x => `<div class="risk card ${x.severity}" style="margin-bottom:8px"><header>${sevTag(x.severity)}<b>${esc(x.document)}</b>${favBadge(x)}<small>${esc(x.section)} · ${pg(x)}</small></header><div class="quote" data-chunk="${x.chunk_id}">${esc(x.excerpt)}</div><ul class="why">${x.reasons.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>`).join("") || "<p class='note'>Not found in the selected documents.</p>"}</div>`;
  bindChunks($("#pf-results"));
};

/* ---------------------------------------------------------------- eval lab */
function bars(rows, key, label) {
  return rows.map(r => `<div class="barrow"><span>${esc(r[label])}</span><div class="bar"><b style="width:${Math.round(r[key] * 100)}%"></b></div><b>${r[key].toFixed(2)}</b></div>`).join("");
}
function renderEval() {
  if (!$("#ev-body").innerHTML.trim()) $("#ev-body").innerHTML = `<div class="empty" style="margin-top:40px"><div class="big">📊</div><h2>Does hybrid retrieval really help?</h2><p>Runs a retrieval ablation (BM25 vs semantic vs hybrid vs reranked) over a labelled question set, and compares the rule engine with a trained clause classifier. These are the tables and charts for your report.</p><div class="cta"><button class="primary" onclick="$('#ev-run').click()">Run evaluation</button></div></div>`;
}
$("#ev-run").onclick = async () => {
  const body = $("#ev-body"); $("#ev-run").disabled = true; body.innerHTML = `<p class="note">Running… (trains the classifier with 5-fold cross-validation)</p>`;
  try {
    const r = await api("/api/eval"), rt = r.retrieval, c = r.clauses;
    body.innerHTML = `<div class="grid g2">
      <div class="card"><h3>Retrieval ablation <span class="note">· ${rt.questions} questions, ${rt.chunks} chunks, ${esc(rt.backend)}</span></h3>
        <h4 style="margin-top:6px">MRR (mean reciprocal rank)</h4>${bars(rt.rows, "mrr", "name")}
        <h4 style="margin-top:12px">Recall@1</h4>${bars(rt.rows, "r1", "name")}
        <h4 style="margin-top:12px">Recall@${rt.k}</h4>${bars(rt.rows, "rk", "name")}</div>
      <div class="card"><h3>Table</h3><table><thead><tr><th>Configuration</th><th>R@1</th><th>R@3</th><th>R@${rt.k}</th><th>MRR</th><th>ms/q</th></tr></thead><tbody>${rt.rows.map(x => `<tr><td>${esc(x.name)}</td><td>${x.r1.toFixed(2)}</td><td>${x.r3.toFixed(2)}</td><td>${x.rk.toFixed(2)}</td><td><b>${x.mrr.toFixed(2)}</b></td><td>${x.ms}</td></tr>`).join("")}</tbody></table>
        <p class="note" style="margin-top:10px">Questions come from <code>eval/questions.json</code> (synthetic, fictional contracts). Replace with real labelled data before reporting results.</p></div></div>
    <div class="card" style="margin-top:14px"><h3>Clause detection: rules vs trained classifier</h3>
      <p class="note">${c.ml.n} labelled sentences (<code>ml/seed_clauses.json</code>). ML = TF-IDF word+char n-grams + logistic regression, ${c.ml.folds}-fold cross-validation. Rules = the regex engine, no training.</p>
      <div class="grid g4" style="margin:10px 0"><div class="card stat"><h4>ML macro-F1</h4><b>${c.ml.macro.f1}</b></div><div class="card stat"><h4>Rules macro-F1</h4><b>${c.rules.macro.f1}</b></div><div class="card stat"><h4>ML precision / recall</h4><b style="font-size:20px">${c.ml.macro.precision} / ${c.ml.macro.recall}</b></div><div class="card stat"><h4>Rules precision / recall</h4><b style="font-size:20px">${c.rules.macro.precision} / ${c.rules.macro.recall}</b></div></div>
      <table><thead><tr><th>Clause</th><th>n</th><th>ML P</th><th>ML R</th><th>ML F1</th><th>Rules P</th><th>Rules R</th><th>Rules F1</th></tr></thead><tbody>${c.ml.per_class.map((m, i) => { const q = c.rules.per_class[i]; return `<tr><td>${esc(m.label)}</td><td>${m.support}</td><td>${m.precision}</td><td>${m.recall}</td><td><b>${m.f1}</b></td><td>${q.precision}</td><td>${q.recall}</td><td><b>${q.f1}</b></td></tr>`; }).join("")}</tbody></table>
      <p class="note" style="margin-top:10px">Reading it: rules are precise but miss unusual wording; the learned model generalises across wording but needs more labelled data (8 sentences per class here). This is why both run side by side.</p></div>`;
  } catch (e) { body.innerHTML = `<p style="color:var(--hi)">${esc(e.message)}</p>`; }
  $("#ev-run").disabled = false;
};


/* ---------------------------------------------------------------- login */
function showLogin() { $("#login").style.display = "grid"; setTimeout(() => $("#lg-user").focus(), 50); }
async function authCall(kind) {
  $("#lg-err").textContent = "";
  try {
    await api("/api/auth/" + kind, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: $("#lg-user").value, password: $("#lg-pass").value }) });
    location.reload();
  } catch (e) { $("#lg-err").textContent = e.message; }
}
$("#login-form").onsubmit = e => { e.preventDefault(); authCall("login"); };
$("#lg-reg").onclick = () => authCall("register");
$("#btn-logout").onclick = async () => { await fetch("/api/auth/logout", { method: "POST" }); location.reload(); };

/* ---------------------------------------------------------------- India law, graph, negotiation */
async function tabIndia(a, body) {
  body.innerHTML = `<p class="note">Checking…</p>`;
  const r = await api(`/api/documents/${a.doc.id}/india`);
  body.innerHTML = `<div class="card" style="margin-bottom:14px"><h3>Indian-law checks</h3><p class="note">${esc(r.disclaimer)}</p>
    ${r.ok.length ? `<p class="note">✓ ${r.ok.map(esc).join(" · ✓ ")}</p>` : ""}</div>
    ${r.flags.length ? r.flags.map(f => `<div class="flag ${f.severity}" ${f.chunk_id ? `data-chunk="${f.chunk_id}" style="cursor:pointer"` : ""}>
      <div style="display:flex;justify-content:space-between;gap:8px"><h4>${esc(f.title)}</h4>${sevTag(f.severity)}</div><div class="act">${esc(f.act)}</div>
      ${f.evidence ? `<div class="ev">${esc(f.evidence)}${f.page ? ` <small>· p.${f.page}</small>` : ""}</div>` : ""}
      <p><b>Why it matters:</b> ${esc(f.why)}</p><p><b>What to check:</b> ${esc(f.hint)}</p>
      ${f.cases.map(c => `<div class="case">⚖ <b>${esc(c.name)}</b> (${esc(c.court)}, ${c.year}) — ${esc(c.point)} <i>Verify before citing.</i></div>`).join("")}</div>`).join("") : `<p class="note">No India-specific issues flagged.</p>`}
    <p class="note">${esc(r.case_note)}</p>`;
  bindChunks(body);
}
async function tabGraph(a, body) {
  body.innerHTML = `<p class="note">Building graph…</p>`;
  const r = await api(`/api/documents/${a.doc.id}/graph`);
  const kinds = [["party", "#2f5bea"], ["obligation", "#b45309"], ["prohibition", "#b91c1c"], ["date", "#6d28d9"], ["period", "#7c3aed"], ["amount", "#be185d"]];
  body.innerHTML = `<div class="card" style="margin-bottom:12px"><h3>Contract knowledge graph</h3><p class="note">Parties, what each must (or must not) do, and the dates, periods and amounts attached to the agreement. Extracted by rules from the text, so check items against the source.</p>
    <p>${kinds.map(([k, c]) => `<span class="sev" style="background:${c};color:#fff">${k}</span>`).join(" ")} · ${r.graph.nodes.length} nodes · ${r.graph.edges.length} links</p></div>
    <div class="graphbox">${r.svg}</div>`;
}
async function tabDraft(a, body) {
  body.innerHTML = `<div class="card" style="margin-bottom:14px"><h3>Negotiation pack</h3><p class="note">Turns failed playbook rules and high/medium risks into a counter-proposal and an email draft. Review before sending.</p>
    <div class="stform"><label>Your name<input id="dr-me" placeholder="[Your name]"></label><label>Counterparty<input id="dr-other" placeholder="(from contract)"></label><button class="primary" id="dr-go">Generate draft</button></div></div><div id="dr-out"></div>`;
  $("#dr-go").onclick = async () => {
    const r = await api(`/api/documents/${a.doc.id}/draft?perspective=${S.persp}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sender: $("#dr-me").value, counterparty: $("#dr-other").value }) });
    $("#dr-out").innerHTML = `<div class="grid" style="grid-template-columns:1fr 1fr;gap:14px"><div class="card"><h3>${r.count} point(s) to raise</h3>${r.items.map(i => `<div class="pb fail" style="grid-template-columns:1fr auto"><div><b>${esc(i.title)}</b><p>${esc(i.problem)}</p>${i.proposed ? `<div class="fix">${esc(i.proposed)}</div>` : ""}</div>${sevTag(i.severity)}</div>`).join("") || "<p class='note'>Nothing to raise.</p>"}</div>
      <div class="card"><h3>Email draft</h3><textarea class="mail" id="dr-mail">${esc(r.email)}</textarea><p><button class="ghost" id="dr-copy">Copy</button> <button class="ghost" id="dr-dl">Download .txt</button></p><p class="note">${esc(r.note)}</p></div></div>`;
    $("#dr-copy").onclick = () => { navigator.clipboard.writeText($("#dr-mail").value); toast("Copied"); };
    $("#dr-dl").onclick = () => download("negotiation_email.txt", $("#dr-mail").value, "text/plain");
  };
}

/* ---------------------------------------------------------------- audit */
async function renderAudit() {
  const all = $("#au-all").checked ? "?all=1" : "";
  const rows = await api("/api/audit" + all);
  $("#au-body").innerHTML = rows.length ? `<table class="t"><tr><th>Time</th><th>User</th><th>Action</th><th>Detail</th></tr>${rows.map(r => `<tr><td>${new Date(r.ts * 1000).toLocaleString()}</td><td>${esc(r.user)}</td><td>${esc(r.action)}</td><td>${esc(r.detail)}</td></tr>`).join("")}</table>` : `<p class="note">No events yet.</p>`;
}
$("#au-refresh").onclick = renderAudit; $("#au-all").onchange = renderAudit;

/* ---------------------------------------------------------------- user study */
const ST = { t0: null, tick: null, tasks: null };
async function renderStudy() {
  if (!ST.tasks) ST.tasks = (await api("/api/study/tasks"));
  const res = await api("/api/study/results");
  const an = res.analysis;
  $("#st-body").innerHTML = `<div class="grid" style="grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px">
   <div class="card"><h3>Run a session</h3><p class="note">${esc(ST.tasks.design)}</p>
    <div class="stform"><label>Participant ID<input id="st-p" placeholder="P01"></label>
     <label>Condition<select id="st-c"><option value="tool">With LegalLens</option><option value="manual">Manual (no tool)</option></select></label>
     <label>Task<select id="st-t">${ST.tasks.tasks.map(t => `<option value="${t.id}">${t.id} — ${esc(t.title)}</option>`).join("")}</select></label></div>
    <p id="st-prompt" class="note"></p><div class="timer" id="st-time">00:00</div>
    <p><button class="primary" id="st-start">Start timer</button> <button class="ghost" id="st-stop" disabled>Stop</button></p>
    <div id="st-key"></div><label class="note">Notes <input id="st-n" style="width:100%"></label>
    <p><button class="primary" id="st-save" disabled>Save result</button></p></div>
   <div class="card"><h3>Results (${res.rows.length} rows)</h3>${analysisHTML(an)}
    <p><button class="ghost" id="st-clear">Delete all study data</button></p></div></div>
   ${res.rows.length ? `<div class="card"><table class="t"><tr><th>Participant</th><th>Condition</th><th>Task</th><th>Seconds</th><th>Found</th></tr>${res.rows.map(r => `<tr><td>${esc(r.participant)}</td><td>${r.condition}</td><td>${esc(r.task)}</td><td>${Math.round(r.seconds)}</td><td>${r.found}/${r.total}</td></tr>`).join("")}</table></div>` : ""}`;
  const task = () => ST.tasks.tasks.find(t => t.id === $("#st-t").value);
  const showTask = () => { $("#st-prompt").textContent = task().prompt; $("#st-key").innerHTML = `<p class="note"><b>Facilitator key — tick what the participant got right:</b></p>` + task().key.map((k, i) => `<label style="display:block"><input type="checkbox" class="st-k"> ${esc(k)}</label>`).join(""); };
  showTask(); $("#st-t").onchange = showTask;
  const fmt = ms => { const s = Math.floor(ms / 1000); return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); };
  let elapsed = 0;
  $("#st-start").onclick = () => { ST.t0 = Date.now(); clearInterval(ST.tick); ST.tick = setInterval(() => $("#st-time").textContent = fmt(Date.now() - ST.t0), 500); $("#st-stop").disabled = false; $("#st-save").disabled = true; };
  $("#st-stop").onclick = () => { clearInterval(ST.tick); elapsed = (Date.now() - ST.t0) / 1000; $("#st-time").textContent = fmt(elapsed * 1000); $("#st-stop").disabled = true; $("#st-save").disabled = false; };
  $("#st-save").onclick = async () => {
    try {
      await api("/api/study/record", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ participant: $("#st-p").value, condition: $("#st-c").value, task: $("#st-t").value, seconds: Math.max(1, elapsed), found: $$(".st-k").filter(c => c.checked).length, total: task().key.length, notes: $("#st-n").value }) });
      toast("Saved"); renderStudy();
    } catch (e) { toast(e.message, true); }
  };
  $("#st-clear").onclick = async () => { if (confirm("Delete ALL study data?")) { await api("/api/study/clear", { method: "POST" }); renderStudy(); } };
}
function analysisHTML(an) {
  if (!an.metrics.length) return `<p class="note">${an.notes.map(esc).join(" ")} Participants so far: ${an.participants}.</p>`;
  return `<p class="note">${an.paired} paired participant(s)${an.incomplete.length ? `; incomplete: ${an.incomplete.map(esc).join(", ")}` : ""}.</p><table class="t"><tr><th>Metric</th><th>Tool</th><th>Manual</th><th>Diff</th><th>95% CI</th><th>p (t)</th><th>p (Wilcoxon)</th><th>dz</th></tr>${an.metrics.map(m => `<tr><td>${esc(m.metric)}</td><td>${m.tool_mean}</td><td>${m.manual_mean}</td><td>${m.mean_diff}</td><td>${m.ci95_diff ? `[${m.ci95_diff[0]}, ${m.ci95_diff[1]}]` : "–"}</td><td>${m.p_ttest ?? "–"}</td><td>${m.p_wilcoxon ?? "–"}</td><td>${m.cohens_dz ?? "–"}</td></tr>`).join("")}</table>${an.notes.map(n => `<p class="note">${esc(n)}</p>`).join("")}`;
}
