/* ═══════════════════════════════════════
   CampusConnect v17 — Popup Logic
   Multi-turn sessions, better formatting
   ═══════════════════════════════════════ */

const DEFAULT_SERVER = "https://campusconnectbackend-8h3x.onrender.com";
let sessionId = null;

const $ = s => document.getElementById(s);
const chat = $("chat"), input = $("input"), sendBtn = $("send"), sendIcon = $("sendIcon"), sendSpinner = $("sendSpinner");
const serverUrlEl = $("serverUrl"), tempEl = $("temp"), tempValEl = $("tempVal"), maxTokEl = $("maxTok"), saveBtn = $("save");
const statusDot = $("statusDot"), welcome = $("welcome"), settingsEl = $("settings"), toggleBtn = $("toggleSettings");
const errorBanner = $("errorBanner"), errorText = $("errorText"), dismissBtn = $("dismissError");

function autoGrow(el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 80) + "px"; }
input.addEventListener("input", () => autoGrow(input));
function setStatus(ok) { statusDot.className = `status-dot ${ok ? "status-dot--ok" : "status-dot--off"}`; }
function showError(msg) { errorText.textContent = msg; errorBanner.classList.remove("hidden"); }
function hideError() { errorBanner.classList.add("hidden"); }
function setLoading(on) { sendBtn.disabled = on; input.disabled = on; sendIcon.classList.toggle("hidden", on); sendSpinner.classList.toggle("hidden", !on); }
function scrollEnd() { chat.scrollTop = chat.scrollHeight; }

const SMALL_TALK = [/^hei+!?$/,/^hallo+!?$/,/^heisann!?$/,/^yo!?$/,/^hey!?$/,/^hello!?$/,/^sup!?$/,/^hva skjer\??$/,/^test!?$/,/^er du der\??$/,/^kan du svare meg\??$/];
function isSmallTalk(t) { return SMALL_TALK.some(rx => rx.test((t||"").trim().toLowerCase())); }
function smallTalkReply(t) {
  const s = (t||"").trim().toLowerCase();
  if (s.includes("kan du svare")) return "Ja! Spør meg om campus, studier, kantine, parkering — hva du vil.";
  return "Hei! 👋 Spør meg om noe konkret, f.eks. «Når åpner kantina?» — så svarer jeg med en gang.";
}
function isEmpty(t) { const s = (t||"").trim(); return !s || s.toLowerCase().startsWith("error:"); }

function formatReply(text) {
  let s = (text || "").trim();
  s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener" style="color:#30D158;">$1</a>');
  s = s.replace(/\n/g, '<br>');
  return s;
}

function addMsg(text, who) {
  const row = document.createElement("div");
  row.className = `msg ${who === "user" ? "msg--user" : "msg--ai"}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";

  if (who === "ai") {
    bubble.innerHTML = formatReply(text);
    const actions = document.createElement("div");
    actions.className = "bubble__actions";
    const copy = document.createElement("button");
    copy.className = "btn-copy"; copy.textContent = "Kopier";
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText((text||"").trim()); copy.textContent = "Kopiert!"; setTimeout(() => copy.textContent = "Kopier", 1200); }
      catch { copy.textContent = "Feilet"; setTimeout(() => copy.textContent = "Kopier", 1200); }
    });
    actions.appendChild(copy); bubble.appendChild(actions);
  } else {
    bubble.textContent = (text||"").trim() || "(tomt svar)";
  }

  row.appendChild(bubble); chat.appendChild(row);
  if (welcome) welcome.style.display = "none";
  scrollEnd();
}

function addThinking() {
  const row = document.createElement("div"); row.className = "msg msg--ai"; row.id = "thinkingMsg";
  const bubble = document.createElement("div"); bubble.className = "bubble thinking";
  bubble.innerHTML = "<span></span><span></span><span></span>";
  row.appendChild(bubble); chat.appendChild(row); scrollEnd();
}
function removeThinking() { const el = document.getElementById("thinkingMsg"); if (el) el.remove(); }

async function loadSettings() {
  const s = await chrome.storage.local.get({ serverUrl: DEFAULT_SERVER, temperature: 0.0, maxNewTokens: 400, settingsOpen: false });
  serverUrlEl.value = (s.serverUrl || DEFAULT_SERVER).trim();
  tempEl.value = typeof s.temperature === "number" ? s.temperature : 0.0;
  tempValEl.textContent = String(tempEl.value);
  maxTokEl.value = typeof s.maxNewTokens === "number" ? s.maxNewTokens : 400;
  settingsEl.classList.toggle("hidden", !s.settingsOpen);
}

async function saveSettings() {
  await chrome.storage.local.set({ serverUrl: serverUrlEl.value.trim(), temperature: Number(tempEl.value), maxNewTokens: Number(maxTokEl.value) });
  await ping();
}

function normalizeBaseUrl(url) { return (url||"").trim().replace(/\/+$/, ""); }

async function ping() {
  const base = normalizeBaseUrl(serverUrlEl.value);
  if (!base) { setStatus(false); showError("Server-URL mangler."); return; }
  try {
    const r = await fetch(`${base}/health`, { cache: "no-store" });
    if (!r.ok) { setStatus(false); showError(`Server HTTP ${r.status}`); return; }
    setStatus(true); hideError();
  } catch { setStatus(false); showError("Kan ikke nå serveren — prøv igjen om litt."); }
}

async function askServer(message) {
  const base = normalizeBaseUrl(serverUrlEl.value);
  if (!base) throw new Error("Server-URL mangler.");
  const r = await fetch(`${base}/chat`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, session_id: sessionId, temperature: Number(tempEl.value), max_new_tokens: Number(maxTokEl.value) }),
  });
  if (!r.ok) { const txt = await r.text().catch(() => ""); throw new Error(`Server ${r.status}: ${txt}`.slice(0, 400)); }
  const data = await r.json().catch(() => ({}));
  if (data.session_id) sessionId = data.session_id;
  return (data.reply || "").trim();
}

async function send() {
  const text = input.value.trim();
  if (!text) return;
  hideError(); input.value = ""; input.style.height = "auto";
  addMsg(text, "user");
  if (isSmallTalk(text)) { addMsg(smallTalkReply(text), "ai"); input.focus(); return; }
  setLoading(true); addThinking();
  try {
    const reply = await askServer(text);
    removeThinking();
    addMsg(isEmpty(reply) ? "Jeg fikk ikke et brukbart svar. Prøv å omformulere." : reply, "ai");
    setStatus(true);
  } catch (e) {
    removeThinking(); addMsg(`Noe gikk galt: ${e.message}`, "ai");
    setStatus(false); showError(e.message);
  } finally { setLoading(false); input.focus(); }
}

tempEl.addEventListener("input", () => tempValEl.textContent = tempEl.value);
saveBtn.addEventListener("click", saveSettings);
sendBtn.addEventListener("click", send);
input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
document.querySelectorAll(".chip").forEach(btn => { btn.addEventListener("click", () => { input.value = btn.dataset.q || ""; autoGrow(input); input.focus(); }); });
toggleBtn.addEventListener("click", async () => { const open = settingsEl.classList.toggle("hidden") === false; await chrome.storage.local.set({ settingsOpen: open }); });
dismissBtn.addEventListener("click", hideError);

(async () => { await loadSettings(); await ping(); })();