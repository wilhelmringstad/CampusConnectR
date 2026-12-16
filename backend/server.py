#CampusConnect RAG Server v17

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import os, re, json, time, uuid
import urllib.request, urllib.error
from typing import List, Optional
from collections import OrderedDict

from rag import RAGIndex

SERVER_VERSION = "campusconnect-v17-final"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_DIR = os.path.join(BASE_DIR, "knowledge")

#Groq — upgraded to 70b for much better quality
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GROQ_BASE_URL = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1/chat/completions")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_TIMEOUT_S = int(os.environ.get("GROQ_TIMEOUT_S", "50"))

# RAG
RAG_TOP_K = int(os.environ.get("RAG_TOP_K", "8"))
RAG_CANDIDATES = int(os.environ.get("RAG_CANDIDATES", str(RAG_TOP_K * 4)))
RAG_MIN_FINAL = float(os.environ.get("RAG_MIN_FINAL", "0.10"))
RAG_MIN_AVG3 = float(os.environ.get("RAG_MIN_AVG3", "0.08"))

#Session
SESSION_TTL = int(os.environ.get("SESSION_TTL", "1800"))  #30 min
SESSION_MAX = int(os.environ.get("SESSION_MAX", "200"))
MAX_HISTORY = int(os.environ.get("MAX_HISTORY", "6"))  #keep last 6 messages (3 turns)

ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN")
ALLOWED_ORIGINS = os.environ.get("ALLOWED_ORIGINS", "*").split(",")

app = FastAPI(title="CampusConnect RAG Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in ALLOWED_ORIGINS] if ALLOWED_ORIGINS != ["*"] else ["*"],
    allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)


# Session store (in-memory, TTL-based)
class SessionStore:
    def __init__(self, max_sessions=SESSION_MAX, ttl=SESSION_TTL):
        self._store: OrderedDict[str, dict] = OrderedDict()
        self._max = max_sessions
        self._ttl = ttl

    def get(self, sid: str) -> Optional[dict]:
        if sid in self._store:
            s = self._store[sid]
            if time.time() - s["ts"] > self._ttl:
                del self._store[sid]
                return None
            s["ts"] = time.time()
            self._store.move_to_end(sid)
            return s
        return None

    def create(self) -> str:
        sid = uuid.uuid4().hex[:12]
        if len(self._store) >= self._max:
            self._store.popitem(last=False)
        self._store[sid] = {"ts": time.time(), "history": []}
        return sid

    def add_turn(self, sid: str, user_msg: str, assistant_msg: str):
        s = self.get(sid)
        if not s:
            return
        s["history"].append({"role": "user", "content": user_msg})
        s["history"].append({"role": "assistant", "content": assistant_msg})
        # Keep only last N messages
        if len(s["history"]) > MAX_HISTORY:
            s["history"] = s["history"][-MAX_HISTORY:]

sessions = SessionStore()


# Models
class ChatReq(BaseModel):
    message: str
    session_id: str | None = None
    temperature: float | None = 0.0
    max_new_tokens: int | None = 400
    debug: bool | None = False
    show_sources: bool | None = False
    allow_general: bool | None = True


# RAG init
rag = RAGIndex(knowledge_dir=KNOWLEDGE_DIR, max_chars=900, overlap=120)
rag.load()


# httpx client
_http_client = None
def _get_http_client():
    global _http_client
    if _http_client is None:
        try:
            import httpx
            _http_client = httpx.Client(
                timeout=httpx.Timeout(GROQ_TIMEOUT_S, connect=10), follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
                         "Accept": "application/json", "Accept-Language": "en-US,en;q=0.9"})
            print("[INIT] httpx ready")
        except ImportError:
            _http_client = "MISSING"
    return _http_client


# Language + Query Expansion
def detect_language(text: str) -> str:
    t = (text or "").lower().strip()

    #Strong Norwegian signals: characters unique to Norwegian
    if any(ch in t for ch in "æøå"):
        return "no"

    #Score based detection
    en_words = {
        "what", "how", "where", "when", "can", "should", "is", "are", "do", "does",
        "the", "my", "get", "i", "me", "we", "you", "your", "they", "it", "this",
        "that", "have", "has", "will", "would", "could", "about", "tell", "give",
        "please", "help", "need", "want", "which", "who", "why", "with", "from",
        "open", "close", "find", "know", "show", "there", "here", "more", "any",
        "also", "just", "some", "other", "than", "been", "being", "was", "were",
        "not", "but", "or", "and", "for", "at", "on", "in", "of", "to", "a", "an",
    }
    no_words = {
        "hva", "hvordan", "hvor", "når", "kan", "skal", "må", "jeg", "du", "vi",
        "dere", "den", "det", "som", "har", "med", "fra", "til", "eller", "men",
        "ikke", "også", "bare", "noen", "alle", "hei", "takk", "hjelp", "trenger",
        "vil", "finn", "åpen", "stengt", "vennligst", "fortell", "gi", "meg",
        "er", "en", "et", "og", "på", "om", "for", "av", "de", "seg", "sin",
        "sitt", "dette", "disse", "denne", "enn", "ble", "blitt", "være", "vært",
    }

    words = set(re.findall(r"\b[a-zA-Z]+\b", t))

    #Handle ambiguous short words that exist in both languages
    ambiguous = {"er", "en", "for", "kan", "at", "on", "in", "or", "an", "i"}
    en_unique = len(words & (en_words - ambiguous))
    no_unique = len(words & (no_words - ambiguous))

    if en_unique > 0 and no_unique == 0:
        return "en"
    if no_unique > 0 and en_unique == 0:
        return "no"
    if en_unique > no_unique:
        return "en"
    if no_unique > en_unique:
        return "no"

    #Fallback: if roughly equal, use total score
    en_score = len(words & en_words)
    no_score = len(words & no_words)
    if en_score > no_score:
        return "en"

    return "no"

EN_TO_NO = [
    (r"\bcanteen\b", "kantine"), (r"\bcafeteria\b", "kantine"), (r"\blunch\b", "kantine lunsj"),
    (r"\bpark\b", "parkering"), (r"\bparking\b", "parkering"),
    (r"\bstudent card\b", "studentkort studentbevis"), (r"\bstudent id\b", "studentkort studentbevis"),
    (r"\bid card\b", "studentkort"), (r"\blibrary\b", "bibliotek"),
    (r"\bexam\b", "eksamen wiseflow"), (r"\bexamination\b", "eksamen wiseflow"),
    (r"\btimetable\b", "timeplan timeedit"), (r"\bschedule\b", "timeplan timeedit"),
    (r"\bwifi\b", "wifi eduroam"), (r"\bpassword\b", "passord feide"),
    (r"\bemail\b", "epost outlook"), (r"\bhousing\b", "studentboliger bolig"),
    (r"\bsemester registration\b", "semesterregistrering"), (r"\bregistration\b", "semesterregistrering"),
    (r"\bgrades?\b", "karakter sensur"), (r"\bappeal\b", "klage begrunnelse"),
    (r"\bfire safety\b", "brannsikkerhet"), (r"\bfire\b", "brann brannsikkerhet"),
    (r"\bopen\b", "åpen åpningstider"), (r"\bopening hours\b", "åpningstider"),
    (r"\bwhat is\b", "hva er"), (r"\bhow to\b", "hvordan"), (r"\bhow do i\b", "hvordan"),
    (r"\bwhen does\b", "når"), (r"\bwhen\b", "når"),
]

NO_FORMS = [
    (r"\bkantina\b", "kantine"), (r"\bkantinen\b", "kantine"),
    (r"\bbiblioteket\b", "bibliotek"), (r"\bbibben\b", "bibliotek"),
    (r"\bstudentkortet\b", "studentkort"), (r"\båpner\b", "åpen åpningstider"),
    (r"\båpningstidene\b", "åpningstider"), (r"\bstenger\b", "åpningstider stengt"),
    (r"\bpassordet\b", "passord"), (r"\bwifien\b", "wifi eduroam"),
    (r"\bmailen\b", "epost"), (r"\bparkeringa\b", "parkering"), (r"\bparkeringen\b", "parkering"),
    (r"\bregistrere\b", "semesterregistrering"), (r"\blesesalen\b", "lesesal"),
    (r"\btimeplanen\b", "timeplan timeedit"), (r"\binspera\b", "wiseflow eksamen"),
    (r"\beksamen\b", "eksamen wiseflow"), (r"\bsemesteravgift\b", "semesterregistrering semesteravgift"),
    (r"\bfadderuke\b", "fadderuka innstart"), (r"\bbolig\b", "studentboliger bolig sinn"),
]

def normalize_query(q: str) -> str:
    s = (q or "").lower().strip()
    for pat, rep in EN_TO_NO:
        if re.search(pat, s): s = re.sub(pat, lambda m: m.group(0) + " " + rep, s)
    for pat, exp in NO_FORMS:
        if re.search(pat, s): s = re.sub(pat, lambda m: m.group(0) + " " + exp, s)
    return s

def tokenize_keywords(text: str) -> List[str]:
    tokens = re.findall(r"[a-zA-ZæøåÆØÅ]{3,}", (text or "").lower())
    stop = {"hva","hvordan","hvor","når","kan","skal","må","jeg","du","vi","dere","den","det","som",
            "and","the","what","how","where","when","can","should","must","is","are","for","with",
            "does","have","has","this","that","from","they","their","but","not","you","your"}
    out, seen = [], set()
    for w in tokens:
        if w not in stop and w not in seen:
            seen.add(w); out.append(w)
    return out[:16]

def keyword_hits(kws, text):
    low = (text or "").lower()
    return sum(1 for w in kws if w in low) if kws else 0

def heading_overlap_score(kws, heading):
    if not kws or not heading: return 0.0
    h = heading.lower()
    return min(0.25, sum(1 for w in kws if w in h) * 0.06)

def detect_intent(query):
    q = (query or "").strip().lower()
    m = re.match(r"^(hva er|what is)\s+(.+)$", q)
    if m: return ("definition", m.group(2).strip())
    m = re.match(r"^(hvordan|how to|how do i)\s+(.+)$", q)
    if m: return ("howto", m.group(2).strip())
    if any(w in q for w in ["problem","feil","funker ikke","virker ikke","error"]): return ("troubleshoot","")
    return ("","")

def intent_heading_boost(intent, target, heading):
    h = (heading or "").lower().strip()
    if not h: return 0.0
    if intent == "definition" and h.startswith("hva er") and (not target or target in h): return 0.35
    if intent == "howto" and h.startswith("hvordan") and (not target or target in h): return 0.25
    if intent == "troubleshoot" and (h.startswith("problemer") or "feil" in h): return 0.20
    return 0.0


# Context + Prompts
def build_context(retrieved, max_total=6500):
    blocks, total, used = [], 0, set()
    for r in retrieved:
        src, heading, cid = r.get("source",""), r.get("heading",""), r.get("chunk_id")
        txt = (r.get("text") or "").strip()[:900]
        key = (src, cid)
        if not txt or key in used: continue
        used.add(key)
        block = f"[{src} / {heading}]\n{txt}" if heading else f"[{src}]\n{txt}"
        if total + len(block) > max_total: break
        blocks.append(block); total += len(block)
    return "\n\n---\n\n".join(blocks)

SYSTEM_NO = """Du er CampusConnect — en hjelpsom og vennlig AI-assistent for studenter ved Universitetet i Innlandet (INN).
Du støtter både norsk og engelsk, og svarer alltid på samme språk som brukeren skriver.

Slik svarer du:
1. Bruk CONTEXT som kilde til INN-spesifikke fakta. Hvis relevant info finnes der — bruk den aktivt og svar konkret.
2. Du KAN supplere med generelle tips og veiledning utover CONTEXT.
3. ALDRI finn på INN-spesifikke detaljer (åpningstider, priser, telefonnumre, URL-er) som IKKE står i CONTEXT.
4. Hvis spørsmålet faller utenfor CONTEXT: gi generelle tips og foreslå inn.no eller studentservice.
5. Du har tilgang til samtalehistorikk — bruk den for å forstå kontekst fra tidligere spørsmål.

VIKTIG: Brukeren skriver på NORSK. Svar på NORSK."""

SYSTEM_EN = """You are CampusConnect — a helpful, friendly AI assistant for students at INN University, Norway.
You support both Norwegian and English, and always reply in the same language the user writes in.

How to respond:
1. Use CONTEXT for INN-specific facts. If relevant info is there — use it and answer concretely.
2. You CAN supplement with general tips and guidance.
3. NEVER invent INN-specific details (hours, prices, phone numbers, URLs) not in CONTEXT.
4. If outside CONTEXT: give general tips, suggest inn.no or student services.
5. You have conversation history — use it to understand context from earlier questions.

IMPORTANT: The user is writing in ENGLISH. Reply in ENGLISH. Even though the source data may be in Norwegian, always translate your answer to English."""

def rag_messages(msg, context, lang, history=None):
    system = SYSTEM_EN if lang == "en" else SYSTEM_NO
    messages = [{"role": "system", "content": system}]
    if history:
        messages.extend(history)
    lang_reminder = "Reply in English." if lang == "en" else "Svar på norsk."
    user_content = f"CONTEXT:\n{context}\n\nQUESTION:\n{msg}\n\n{lang_reminder}\nANSWER:"
    messages.append({"role": "user", "content": user_content})
    return messages

def general_messages(msg, lang, history=None):
    if lang == "en":
        system = ("You are CampusConnect for INN University. You support both Norwegian and English. "
                  "Give helpful general guidance. Don't invent INN-specific facts. Suggest inn.no for specifics. "
                  "Be warm and helpful. The user is writing in ENGLISH. Reply in ENGLISH.")
    else:
        system = ("Du er CampusConnect for INN. Du støtter både norsk og engelsk. "
                  "Gi nyttig generell veiledning. Ikke finn på INN-spesifikke fakta. Foreslå inn.no for detaljer. "
                  "Vær varm og hjelpsom. Brukeren skriver på NORSK. Svar på NORSK.")
    messages = [{"role": "system", "content": system}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": msg})
    return messages


# Groq
def groq_chat(messages, temperature, max_new_tokens):
    if not GROQ_API_KEY: return "", "GROQ_API_KEY not set"
    payload = {"model": GROQ_MODEL, "messages": messages, "temperature": temperature, "max_tokens": max_new_tokens, "stream": False}

    client = _get_http_client()
    if client and client != "MISSING":
        try:
            resp = client.post(GROQ_BASE_URL, json=payload,
                headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"})
            if resp.status_code == 200:
                choices = resp.json().get("choices") or []
                if choices: return (choices[0].get("message") or {}).get("content", "").strip(), None
                return "", "No choices"
            print(f"[GROQ-HTTPX] {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            print(f"[GROQ-HTTPX] {e}")

    try:
        data = json.dumps(payload).encode()
        req = urllib.request.Request(GROQ_BASE_URL, data=data,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {GROQ_API_KEY}", "User-Agent": "CampusConnect/2.0"},
            method="POST")
        with urllib.request.urlopen(req, timeout=GROQ_TIMEOUT_S) as resp:
            choices = json.loads(resp.read().decode()).get("choices") or []
            if choices: return (choices[0].get("message") or {}).get("content", "").strip(), None
            return "", "No choices"
    except urllib.error.HTTPError as e:
        detail = ""
        try: detail = e.read().decode("utf-8", errors="ignore")[:400]
        except: pass
        return "", f"Groq HTTP {e.code}: {detail}".strip()
    except Exception as e:
        return "", f"Groq error: {e}"

def postprocess(reply):
    if not reply: return ""
    return re.sub(r"^(assistant|Assistant)\s*:\s*", "", reply.strip()).strip()


# Extractive fallback
def extractive_answer(msg, top_chunks, lang):
    if not top_chunks:
        return ("Jeg fant ikke spesifikk info. Sjekk inn.no eller kontakt studentservice." if lang == "no"
                else "I couldn't find specific info. Check inn.no or contact student services.")
    parts, seen = [], set()
    for chunk in top_chunks[:3]:
        if chunk.get("final", chunk.get("score", 0)) < 0.05: break
        text = (chunk.get("text") or "").strip()
        heading = (chunk.get("heading") or "").strip()
        source = chunk.get("source", "")
        text = re.sub(r"^[A-Za-zæøåÆØÅ ]+\n", "", text, count=1)
        text = re.sub(r"^#{1,4}\s+.*$", "", text, flags=re.MULTILINE).strip()
        text = re.sub(r"\n{3,}", "\n\n", text)
        if len(text) > 500:
            cut = text[:500].rfind(".")
            text = text[:cut+1] if cut > 150 else text[:500] + "…"
        if text and source not in seen:
            parts.append(f"**{heading}:**\n{text}" if heading else text)
            seen.add(source)
    if not parts:
        return "Jeg fant ikke nok info. Prøv inn.no." if lang == "no" else "Not enough info found. Try inn.no."
    combined = "\n\n".join(parts)
    return f"Her er det jeg fant:\n\n{combined}" if lang == "no" else f"Here's what I found:\n\n{combined}"


# Rerank
def _rerank(candidates, kws, nq):
    intent, target = detect_intent(nq)
    scored = []
    for r in candidates:
        tfidf = float(r.get("score", 0))
        heading = r.get("heading","") or ""
        text = r.get("text","") or ""
        hb = heading_overlap_score(kws, heading)
        kb = min(0.20, keyword_hits(kws, text) * 0.03)
        ib = intent_heading_boost(intent, target, heading)
        rr = dict(r)
        rr.update({"final": tfidf*0.70 + hb + kb + ib, "head_boost": hb, "intent_boost": ib, "kw_hits": keyword_hits(kws, text)})
        scored.append(rr)
    scored.sort(key=lambda x: x["final"], reverse=True)
    return scored

def _require_admin(token):
    if ADMIN_TOKEN and token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")


# Routes
@app.get("/")
def root():
    return {"ok": True, "service": "campusconnect", "version": SERVER_VERSION}

@app.get("/health")
def health():
    md = len([f for f in os.listdir(KNOWLEDGE_DIR) if f.endswith(".md")]) if os.path.isdir(KNOWLEDGE_DIR) else 0
    c = _get_http_client()
    return {"ok": True, "version": SERVER_VERSION, "model": GROQ_MODEL,
            "groq_key_set": bool(GROQ_API_KEY), "httpx": c not in (None, "MISSING"),
            "knowledge_files": md, "active_sessions": len(sessions._store), "rag": rag.meta}

@app.get("/debug/retrieve")
def debug_retrieve(q: str):
    nq = normalize_query(q)
    kws = tokenize_keywords(nq)
    reranked = _rerank(rag.retrieve_candidates(nq, n=RAG_CANDIDATES), kws, nq)
    return {"query": q, "normalized": nq, "keywords": kws,
            "results": [{"final": round(r["final"],4), "tfidf": round(r.get("score",0),4),
                         "source": r["source"], "heading": r.get("heading",""),
                         "preview": r.get("text","")[:200]} for r in reranked[:15]]}

@app.post("/reindex")
def reindex(x_admin_token: Optional[str] = Header(default=None)):
    _require_admin(x_admin_token)
    return {"ok": True, **rag.build()}

@app.post("/session")
def create_session():
    return {"session_id": sessions.create()}

@app.post("/chat")
def chat(req: ChatReq):
    msg = (req.message or "").strip()
    if not msg:
        return {"reply": "Skriv inn et spørsmål.", "sources": [], "session_id": req.session_id}

    # Session handling
    sid = req.session_id
    if sid:
        s = sessions.get(sid)
        if not s:
            sid = sessions.create()
    else:
        sid = sessions.create()

    history = (sessions.get(sid) or {}).get("history", [])

    lang = detect_language(msg)
    temp = max(0.0, min(1.2, float(req.temperature or 0.0)))
    max_new = max(96, min(600, int(req.max_new_tokens or 400)))

    nq = normalize_query(msg)
    kws = tokenize_keywords(nq)
    reranked = _rerank(rag.retrieve_candidates(nq, n=RAG_CANDIDATES), kws, nq)
    top = reranked[:RAG_TOP_K]

    best = float(top[0]["final"]) if top else 0.0
    avg3 = (sum(x["final"] for x in top[:3]) / 3.0) if len(top) >= 3 else best
    best_kw = int(top[0].get("kw_hits", 0)) if top else 0
    use_rag = bool(top and (best >= RAG_MIN_FINAL or avg3 >= RAG_MIN_AVG3 or best_kw >= 2))

    reply = ""
    groq_err = None

    if use_rag:
        ctx = build_context(top)
        msgs = rag_messages(msg, ctx, lang, history=history)
        text, err = groq_chat(msgs, temp, max_new)
        if err:
            groq_err = err
            reply = extractive_answer(msg, top, lang)
        else:
            reply = postprocess(text) or extractive_answer(msg, top, lang)
    else:
        if req.allow_general is not False:
            msgs = general_messages(msg, lang, history=history)
            text, err = groq_chat(msgs, temp, max_new)
            if err:
                groq_err = err
                reply = ("AI-tjenesten er midlertidig nede. Prøv igjen om litt eller sjekk inn.no." if lang == "no"
                         else "AI service temporarily down. Try again or check inn.no.")
            else:
                reply = postprocess(text) or ("Prøv å omformulere spørsmålet." if lang == "no" else "Try rephrasing.")
        else:
            reply = "Jeg har ikke nok info til å svare presist." if lang == "no" else "Not enough info for a precise answer."

    # Save to session
    sessions.add_turn(sid, msg, reply)

    if req.debug or req.show_sources:
        return {"reply": reply, "session_id": sid, "sources": top[:5], "debug": {
            "nq": nq, "kws": kws, "best": best, "avg3": avg3, "use_rag": use_rag,
            "groq_error": groq_err, "history_len": len(history)}}

    return {"reply": reply, "session_id": sid, "sources": []}
