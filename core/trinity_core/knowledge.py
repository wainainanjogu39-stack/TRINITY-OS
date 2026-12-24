# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Universal Activity & Knowledge Graph, TRINITY AI and Intent Desktop."""
import os, re, ast, json, math, time, secrets, operator, shutil, threading, urllib.request
from pathlib import Path
from collections import Counter, defaultdict
from .app import route
from . import util
from .util import ROOT, DATA, HttpError, Store, Collection, safe, rel, audit, notify

kg = Store("knowledge", {"enabled": False, "exclude": [".git", "node_modules", "Archives"], "tags": {}, "links": []})
notes_c, tasks_c, events_c, contacts_c, marks_c = (Collection(n) for n in ("notes", "tasks", "events", "contacts", "bookmarks"))
TEXT = {".txt", ".md", ".csv", ".json", ".html", ".py", ".js", ".log", ".tw", ".tg", ".ts", ".xml", ".yaml", ".yml", ".sh", ".c", ".rs", ".go"}
STOP = set("a an the and or of to in on for with is are was were be this that it as at by from my me i we you your our about what which when where how".split())
SYN = {"budget": ["finance", "expenses", "money", "cost", "spending"], "report": ["summary", "analysis", "review"],
       "meeting": ["agenda", "minutes", "call", "standup"], "family": ["home", "household"], "presentation": ["slides", "deck", "stage"],
       "spreadsheet": ["grid", "workbook", "csv", "table"], "photo": ["picture", "image", "pictures"], "invoice": ["bill", "receipt", "payment"],
       "plan": ["roadmap", "schedule", "strategy"], "resume": ["cv"], "contract": ["agreement"]}
_idx = {"docs": {}, "inv": defaultdict(set), "built": 0, "stale": True}
_lock = threading.Lock()


def tok(s):
    out = []
    for w in re.findall(r"[a-z0-9]+", s.lower()):
        if w in STOP or len(w) < 2:
            continue
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        out.append(w)
    return out


def expand(words):
    ex = list(words)
    for w in words:
        for k, v in SYN.items():
            if w == k or w in [tok(x)[0] for x in v if tok(x)]:
                ex += tok(k) + [t for x in v for t in tok(x)]
    return ex


def touch(p=None):
    _idx["stale"] = True


def build():
    if not kg.load()["enabled"]:
        return
    ex = set(kg.load()["exclude"])
    docs = {}
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if not d.startswith(".") and d not in ex]
        for n in fn:
            p = Path(dp) / n
            try:
                st = p.stat()
            except OSError:
                continue
            text = ""
            if p.suffix.lower() in TEXT and st.st_size < 500_000:
                text = p.read_text(errors="ignore")
            docs["f:" + rel(p)] = {"type": "file", "title": n, "path": rel(p), "text": text, "t": st.st_mtime, "ext": p.suffix.lower()}
    for n in notes_c.all():
        docs["n:" + n["id"]] = {"type": "note", "title": n.get("title", "Untitled"), "text": n.get("body", "") + " " + " ".join(n.get("tags", [])), "t": n["updated"], "id": n["id"]}
    for n in tasks_c.all():
        docs["t:" + n["id"]] = {"type": "task", "title": n.get("title", ""), "text": n.get("notes", ""), "t": n["updated"], "id": n["id"]}
    for n in events_c.all():
        docs["e:" + n["id"]] = {"type": "event", "title": n.get("title", ""), "text": n.get("notes", "") + " " + n.get("location", ""), "t": n.get("start", n["updated"]), "id": n["id"]}
    for n in contacts_c.all():
        docs["c:" + n["id"]] = {"type": "person", "title": n.get("name", ""), "text": f"{n.get('email','')} {n.get('org','')}", "t": n["updated"], "id": n["id"]}
    for n in marks_c.all():
        docs["b:" + n["id"]] = {"type": "bookmark", "title": n.get("title", ""), "text": n.get("url", ""), "t": n["updated"], "id": n["id"]}
    tags = kg.load()["tags"]
    inv = defaultdict(set)
    for k, d in docs.items():
        d["tags"] = tags.get(k, [])
        d["tf"] = Counter(tok(d["title"]) * 3 + tok(d["text"]) + [t.lower() for t in d["tags"]] * 3)
        for w in d["tf"]:
            inv[w].add(k)
    with _lock:
        _idx.update(docs=docs, inv=inv, built=util.now(), stale=False)


def search(q, limit=20, kinds=None):
    if not kg.load()["enabled"]:
        return None
    if _idx["stale"] or util.now() - _idx["built"] > 60:
        build()
    words = tok(q)
    if not words:
        return []
    exp = expand(words)
    N = max(1, len(_idx["docs"]))
    scores = defaultdict(float)
    for w in set(exp):
        df = len(_idx["inv"].get(w, ()))
        if not df:
            continue
        idf = math.log(1 + N / df)
        wt = 1.0 if w in words else 0.45
        for k in _idx["inv"][w]:
            d = _idx["docs"][k]
            scores[k] += wt * idf * (1 + math.log(d["tf"][w]))
    out = []
    for k, s in scores.items():
        d = _idx["docs"][k]
        if kinds and d["type"] not in kinds:
            continue
        age_days = max(0, (util.now() - d["t"]) / 86400)
        s *= 1 + 0.3 / (1 + age_days / 30)               # recency boost
        out.append({"key": k, "score": round(s, 3), "type": d["type"], "title": d["title"], "path": d.get("path"), "id": d.get("id"),
                    "t": d["t"], "snippet": _snippet(d["text"], words)})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def _snippet(text, words):
    low = text.lower()
    for w in words:
        i = low.find(w)
        if i >= 0:
            return text[max(0, i - 50): i + 110].replace("\n", " ")
    return text[:120].replace("\n", " ")


@route("GET", "/api/graph/status")
def g_status(r):
    s = kg.load()
    if s["enabled"] and _idx["stale"]:
        build()
    return {"enabled": s["enabled"], "exclude": s["exclude"], "indexed": len(_idx["docs"]), "built": _idx["built"], "links": len(s["links"])}


@route("POST", "/api/graph/config")
def g_cfg(r):
    def f(d):
        if "enabled" in r.body:
            d["enabled"] = bool(r.body["enabled"])
        if "exclude" in r.body:
            d["exclude"] = list(r.body["exclude"])
    kg.update(f)
    _idx["stale"] = True
    if not kg.load()["enabled"]:
        _idx.update(docs={}, inv=defaultdict(set))
    return g_status(r)


@route("GET", "/api/graph/search")
def g_search(r):
    res = search(r.q.get("q", ""), int(r.q.get("limit", 20)))
    if res is None:
        raise HttpError(412, "Knowledge Graph is off (opt-in). Enable it in TRINITY Search settings.")
    return res


@route("GET", "/api/graph/related")
def g_related(r):
    k = r.q["key"]
    d = _idx["docs"].get(k)
    if not d:
        return []
    top = [w for w, _ in d["tf"].most_common(6)]
    res = [x for x in (search(" ".join(top), 12) or []) if x["key"] != k]
    links = [l for l in kg.load()["links"] if k in (l["a"], l["b"])]
    return {"explicit": links, "similar": res[:8]}


@route("POST", "/api/graph/tag")
def g_tag(r):
    def f(d):
        d["tags"][r.body["key"]] = r.body.get("tags", [])
        if r.body.get("link"):
            d["links"].append({"a": r.body["key"], "b": r.body["link"], "label": r.body.get("label", "related")})
    kg.update(f)
    _idx["stale"] = True
    return {"ok": True}


@route("GET", "/api/graph/overview")
def g_overview(r):
    if not _idx["docs"] and kg.load()["enabled"]:
        build()
    by = Counter(d["type"] for d in _idx["docs"].values())
    return {"by_type": by, "recent": sorted(({"title": d["title"], "type": d["type"], "t": d["t"], "path": d.get("path")}
                                             for d in _idx["docs"].values()), key=lambda x: -x["t"])[:12]}


# ----------------------------------- universal search --------------------------------------
SETTINGS_INDEX = [
    ("Appearance", "Dark mode / light mode theme", "dark light theme night mode appearance"), ("Appearance", "Accent colour", "accent color colour highlight"),
    ("Appearance", "Wallpaper", "wallpaper background"), ("Appearance", "Dock position", "dock taskbar position bottom left"),
    ("Appearance", "Animations and reduced motion", "animation motion reduce"), ("Display", "Resolution and scaling", "resolution scale zoom display size"),
    ("Sound", "Volume and devices", "volume sound audio speakers microphone"), ("Network", "Wi-Fi and Ethernet", "wifi wi-fi network internet connect vpn bluetooth"),
    ("Privacy", "Telemetry and diagnostics", "telemetry privacy diagnostics data sharing"), ("Privacy", "AI processing: local or cloud", "ai cloud local model privacy"),
    ("Security", "Sentinel, firewall", "security antivirus firewall virus malware"), ("Storage", "Storage usage and cleanup", "storage disk space cleanup clean"),
    ("Accounts", "Password, PIN and lock", "password pin lock account sign in passkey"), ("Accessibility", "Screen reader, magnifier, contrast", "accessibility contrast magnifier screen reader captions"),
    ("System", "Updates and channel", "update upgrade channel preview stable"), ("System", "Power profile", "power battery performance quiet profile"),
    ("System", "Hardware inventory", "hardware about device cpu ram specs"), ("System", "Language and region", "language region keyboard time zone"),
]


@route("GET", "/api/search")
def universal(r):
    q = r.q.get("q", "").strip()
    if not q:
        return {"q": q, "results": []}
    ql = q.lower()
    out = []
    for cat, title, kw in SETTINGS_INDEX:
        if ql in (title + " " + kw).lower() or any(w in kw for w in ql.split() if len(w) > 2):
            out.append({"type": "setting", "title": title, "subtitle": "Settings > " + cat, "cat": cat})
    for n in contacts_c.all():
        if ql in (n.get("name", "") + n.get("email", "")).lower():
            out.append({"type": "person", "title": n.get("name"), "subtitle": n.get("email", ""), "id": n["id"]})
    for e in events_c.all():
        if ql in e.get("title", "").lower():
            out.append({"type": "event", "title": e["title"], "subtitle": time.strftime("%a %d %b %H:%M", time.localtime(e.get("start", 0))), "id": e["id"]})
    g = search(q, 12)
    seen = set()
    if g:
        for x in g:
            seen.add(x.get("path"))
            out.append({"type": x["type"], "title": x["title"], "subtitle": x["path"] or x["snippet"], "path": x["path"], "id": x["id"], "ai": True})
    else:
        from .files import search as fsearch
        from types import SimpleNamespace
        for e in fsearch(SimpleNamespace(q={"q": q, "content": "0"}))[:15]:
            out.append({"type": "file", "title": e["name"], "subtitle": e["path"], "path": e["path"]})
    return {"q": q, "results": out[:40], "semantic": g is not None}


# ---------------------------------------- TRINITY AI -----------------------------------------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow,
       ast.USub: operator.neg, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
FN = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "abs": abs, "round": round, "pi": math.pi, "e": math.e}


def calc(expr):
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 100:
                raise ValueError("exponent too large")
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and n.id in FN and not callable(FN[n.id]):
            return FN[n.id]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FN:
            return FN[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("unsupported")
    return ev(ast.parse(expr.replace("^", "**").replace("×", "*").replace("÷", "/"), mode="eval").body)


def summarize(text, n=3):
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 25]
    if len(sents) <= n:
        return sents
    freq = Counter(tok(text))
    sc = [(sum(freq[w] for w in tok(s)) / (len(tok(s)) ** 0.6 + 1) + (1.5 if i == 0 else 0), i, s) for i, s in enumerate(sents)]
    top = sorted(sorted(sc, reverse=True)[:n], key=lambda x: x[1])
    return [s for _, _, s in top]


def ollama_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.6) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except Exception:
        return []


def _settings():
    return Store("settings", {}).load()


@route("GET", "/api/ai/status")
def ai_status(r):
    s = _settings()
    return {"mode": s.get("ai_mode", "local-only"), "local_models": ollama_models(),
            "cloud_configured": bool(os.environ.get("TRINITY_AI_URL") and os.environ.get("TRINITY_AI_KEY")),
            "builtin": "TRINITY Local Assistant (offline, rule-based + knowledge retrieval)", "memory": Store("ai_memory", {"items": []}).load()["items"]}


@route("POST", "/api/ai/memory")
def ai_memory(r):
    st = Store("ai_memory", {"items": []})
    def f(d):
        if r.body.get("add"):
            d["items"].append({"id": secrets.token_hex(3), "text": r.body["add"][:300], "t": util.now()})
        if r.body.get("delete"):
            d["items"] = [i for i in d["items"] if i["id"] != r.body["delete"]]
        if r.body.get("clear"):
            d["items"] = []
    st.update(f)
    return {"items": st.load()["items"]}


def _llm(messages, system, cloud=None):
    """cloud = (messages, system) to use instead if the request leaves the device."""
    """Optional model backends. Order: local Ollama (private) -> cloud (only if user enabled cloud mode)."""
    s = _settings()
    models = ollama_models()
    if models:
        body = json.dumps({"model": models[0], "messages": [{"role": "system", "content": system}] + messages, "stream": False}).encode()
        req = urllib.request.Request("http://127.0.0.1:11434/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)["message"]["content"], f"ollama:{models[0]}"
    if s.get("ai_mode") == "cloud" and os.environ.get("TRINITY_AI_URL"):
        if cloud:
            messages, system = cloud
        body = json.dumps({"model": os.environ.get("TRINITY_AI_MODEL", "default"), "messages": [{"role": "system", "content": system}] + messages}).encode()
        req = urllib.request.Request(os.environ["TRINITY_AI_URL"].rstrip("/") + "/chat/completions", body,
                                     {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["TRINITY_AI_KEY"]})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)["choices"][0]["message"]["content"], "cloud"
    return None, None


@route("POST", "/api/ai/chat")
def ai_chat(r):
    msg = r.body["message"].strip()
    ctx_file = r.body.get("file")                         # user-approved file access only
    context, sources = "", []
    if ctx_file:
        p = safe(ctx_file)
        context = p.read_text(errors="ignore")[:20000]
        sources.append({"title": p.name, "path": rel(p)})
    hits = search(msg, 4) if not ctx_file else None
    if hits:
        for h in hits[:3]:
            sources.append({"title": h["title"], "path": h["path"], "type": h["type"]})
    mem = [i["text"] for i in Store("ai_memory", {"items": []}).load()["items"]]
    base = "You are TRINITY AI, the assistant built into TRINITY OS. Be concise. User preferences: " + "; ".join(mem)
    shared = base + ("\nGrounding material (cite titles):\n" + context if context else "")
    system = shared
    if hits:
        system = base + "\nGrounding material (cite titles):\n" + "\n".join(f"[{h['title']}] {h['snippet']}" for h in hits)
    hist_in = [h for h in r.body.get("history", [])[-8:] if h.get("role") in ("user", "assistant")]
    clean = lambda hs: [{"role": h["role"], "content": str(h.get("content", ""))} for h in hs]
    now_msg = [{"role": "user", "content": msg}]
    # search results, and earlier replies built from them, never go to a cloud service
    cloud = (clean(h for h in hist_in if not h.get("private")) + now_msg, shared)
    try:
        text, engine = _llm(clean(hist_in) + now_msg, system, cloud)
    except Exception as e:
        audit("ai.model_error", repr(e), "ai")
        text, engine = None, None
    if not text:
        text, engine = _builtin(msg, context, hits), "builtin"
    if engine == "cloud":
        sources = sources if ctx_file else []
    audit("ai.chat", {"engine": engine, "file": ctx_file}, "ai")
    return {"reply": text, "engine": engine, "sources": sources, "private": bool(hits) and engine != "cloud"}


def _builtin(msg, context, hits):
    low = msg.lower().strip()
    m = re.fullmatch(r"(?:what(?:'s| is)|calculate|calc|compute)?\s*([-+*/^().\d\s%a-z×÷]+?)\s*\??", low)
    if m and re.search(r"\d", low) and re.search(r"[-+*/^×÷]|sqrt|sin|cos|log", low):
        try:
            v = calc(m.group(1))
            return f"{m.group(1).strip()} = {round(v, 10):g}"
        except Exception:
            pass
    if re.search(r"\b(summari[sz]e|tl;?dr|key points)\b", low):
        if context:
            return "Summary of the selected document:\n" + "\n".join("• " + s for s in summarize(context, 4))
        body = re.split(r"summari[sz]e\s*:?", msg, 1, flags=re.I)[-1]
        if len(body) > 80:
            return "Summary:\n" + "\n".join("• " + s for s in summarize(body, 3))
        return "Open a document and ask me to summarize it, or paste the text after 'summarize:'."
    if re.search(r"\b(word count|how many words)\b", low) and context:
        return f"{len(context.split())} words, {len(context.splitlines())} lines."
    for cat, title, kw in SETTINGS_INDEX:
        if any(w in low for w in kw.split() if len(w) > 3) and re.search(r"\b(how|where|change|turn|enable|disable|set)\b", low):
            return f"You'll find that under Settings > {cat} ({title}). I can open it for you: say 'open settings {cat.lower()}'."
    if re.search(r"\b(hardware|cpu|ram|specs?)\b", low):
        from . import hardware
        i = hardware.inventory()
        return f"This device: {i['cpu']['model']}, {i['cpu']['threads']} threads, {i['memory']['total']/2**30:.1f} GB RAM, {i['firmware']} firmware. Recommended power profile: {i['adaptive']['recommended']}."
    if hits:
        return "Here is what I found in your files and notes:\n" + "\n".join(f"• {h['title']} - {h['snippet'][:100]}" for h in hits[:3])
    if re.search(r"\b(hello|hi|hey)\b", low):
        return "Hello! I'm TRINITY AI. I can find your files, summarise documents, calculate, explain settings and run tasks via the Intent Desktop. Install a local model (Ollama) or enable cloud AI in Settings for open-ended chat."
    return ("I'm running in offline built-in mode, so I handle calculations, summaries, settings help, search and desktop commands. "
            "For open-ended conversation install a local model (e.g. `ollama pull llama3`) - TRINITY AI will detect it automatically - or enable cloud AI in Settings > Privacy.")


# ------------------------------------- Intent Desktop ----------------------------------------
PLANS = {}
hist = Store("intent_history", {"runs": []})
APPS_KW = {"write": "write", "word": "write", "document editor": "write", "grid": "grid", "spreadsheet": "grid", "stage": "stage", "slides": "stage",
           "mail": "mail", "email": "mail", "calendar": "calendar", "notes": "notes", "tasks": "tasks", "pixel": "pixel", "web": "web", "browser": "web",
           "terminal": "terminal", "files": "files", "settings": "settings", "sentinel": "sentinel", "store": "store", "code": "code",
           "backup": "timemachine", "time machine": "timemachine", "compass": "compass", "automation": "automation", "media": "media",
           "workspaces": "workspaces", "monitor": "monitor", "capture": "capture", "ai": "ai"}
TYPE_DIRS = {"Pictures": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".svg"}, "Documents": {".pdf", ".doc", ".docx", ".odt", ".txt", ".md", ".xls", ".xlsx", ".csv", ".ppt", ".pptx"},
             "Music": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a"}, "Videos": {".mp4", ".mkv", ".webm", ".mov", ".avi"},
             "Archives": {".zip", ".tar", ".gz", ".7z", ".rar"}, "Projects": {".py", ".js", ".ts", ".c", ".rs", ".go", ".html"}}


def _step(label, action, args=None, consequential=False):
    return {"label": label, "action": action, "args": args or {}, "consequential": consequential}


def split_due(title, now=None):
    """'call Sam tomorrow at 5pm' -> ('call Sam', timestamp). Only clear endings are read; otherwise no due time."""
    now = now or util.now()
    m = re.search(r"\s+in (\d{1,3}) (minute|hour|day)s?$", title, re.I)
    if m:
        return title[:m.start()], now + int(m[1]) * {"minute": 60, "hour": 3600, "day": 86400}[m[2].lower()]
    m = re.search(r"(?:\s+(today|tomorrow))?(?:\s+at (\d{1,2})(?::(\d\d))?\s*(am|pm)?)?(?:\s+(today|tomorrow))?$", title, re.I)
    day, hh, mm, ap, day2 = m.groups()
    day = (day or day2 or "").lower()
    if not (day or hh) or (hh and not (mm or ap)):
        return title, None
    h, mi = int(hh or 9), int(mm or 0)
    if mi > 59 or h > (12 if ap else 23) or (ap and h < 1):
        return title, None
    if ap:
        h = h % 12 + (12 if ap.lower() == "pm" else 0)
    lt = time.localtime(now)
    at = lambda add: time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + add, h, mi, 0, 0, 0, -1))
    due = at(1 if day == "tomorrow" else 0)
    if due <= now and not day:
        due = at(1)
    return title[:m.start()], due


def make_plan(text):
    t = text.strip()
    low = t.lower()
    steps, title = [], t
    m = re.match(r"(?:open|launch|start|go to)\s+(?:settings\s+)?(.+)", low)
    if m and not re.search(r"\b(file|folder)\b", low):
        target = m.group(1).strip()
        if low.startswith("open settings") or "settings" in low.split()[:2]:
            sec = target.replace("settings", "").strip().title() or "System"
            steps = [_step(f"Open Settings > {sec}", "open_app", {"app": "settings", "section": sec})]
        else:
            app = next((v for k, v in APPS_KW.items() if k in target), None)
            if app:
                steps = [_step(f"Open TRINITY {app.title()}", "open_app", {"app": app})]
    elif re.search(r"^(add|create|new)\s+(a\s+)?task", low) or re.match(r"remind me to (.+)", low):
        title = re.sub(r"^(add|create|new)\s+(a\s+)?task( to| called| named)?:?\s*|^remind me to\s*", "", t, flags=re.I)
        title, due = split_due(title)
        when = time.strftime(" (due %a %d %b %H:%M)", time.localtime(due)) if due else " (no reminder time)"
        steps = [_step(f"Create task '{title}'{when}", "task", {"title": title, "due": due})]
    elif re.search(r"^(note|take a note|create a note|new note)", low):
        body = re.sub(r"^(take a note|create a note|new note|note)( that| about|:)?\s*", "", t, flags=re.I)
        steps = [_step("Create a note", "note", {"title": body[:40] or "Note", "body": body})]
    elif re.search(r"prepare (for )?my (next )?meeting|meeting prep", low):
        steps = [_step("Find your next calendar event", "next_event"), _step("Create a prep note with related documents", "meeting_prep"),
                 _step("Open Calendar and Notes", "open_app", {"app": "calendar"})]
    elif re.search(r"(organi[sz]e|sort|tidy|clean up)", low):
        folder = next((f for f in util.HOME_FOLDERS if f.lower() in low), None)
        if "photo" in low or "picture" in low or "image" in low:
            folder = folder or "Downloads"
            steps = [_step(f"Sort photos in {folder} into Pictures/<year>-<month>", "organize", {"folder": folder, "mode": "photos"}, True)]
        else:
            folder = folder or "Downloads"
            steps = [_step(f"Sort files in {folder} by type", "organize", {"folder": folder, "mode": "type"}, True)]
    elif re.search(r"(find|search|locate|where is|show me)\s+(.+)", low):
        q = re.sub(r"^(find|search for|search|locate|where is|show me)\s+(the\s+)?", "", low).strip()
        steps = [_step(f"Search your files and notes for '{q}'", "find", {"q": q})]
    elif re.search(r"\b(scan|check)\b.*\b(download|downloads|documents|desktop|everything|computer|pc)\b|\bscan\b", low):
        k = "full" if re.search(r"everything|computer|pc|full", low) else "quick"
        steps = [_step(f"Run a Sentinel {k} scan", "scan", {"kind": k})]
    elif re.search(r"back ?up|restore point|checkpoint|snapshot", low):
        steps = [_step("Create a Time Machine checkpoint", "checkpoint", {"name": t[:50]}, False)]
    elif re.search(r"empty (the )?trash", low):
        steps = [_step("Permanently empty the Trash", "empty_trash", {}, True)]
    elif re.search(r"(lock|focus mode|do not disturb|quiet)", low):
        steps = [_step("Enable Focus workspace", "focus", {"on": True})]
    elif re.search(r"(workspace|project)\s+(?:called\s+|named\s+)?(.+)", low) and re.search(r"open|restore|switch", low):
        nm = re.search(r"(?:workspace|project)\s+(?:called\s+|named\s+)?(.+)", low).group(1)
        steps = [_step(f"Restore workspace '{nm}'", "workspace", {"name": nm})]
    elif re.search(r"hardware|system info|my (pc|computer|laptop) specs", low):
        steps = [_step("Show hardware inventory", "open_app", {"app": "settings", "section": "System"})]
    if not steps:
        return None
    pid = secrets.token_hex(5)
    plan = {"id": pid, "text": t, "steps": steps, "needs_confirmation": any(s["consequential"] for s in steps), "created": util.now()}
    for s in steps:
        s["preview"] = preview(s)
    PLANS[pid] = plan
    return plan


def preview(s):
    a = s["action"]
    if a == "organize":
        base = ROOT / s["args"]["folder"]
        mv = _organize_moves(s["args"]["folder"], s["args"]["mode"])
        return {"moves": [{"from": f, "to": t} for f, t in mv[:25]], "total": len(mv)}
    if a == "empty_trash":
        return {"items": len(list((DATA / "trash").glob("*.meta")))}
    return None


def _organize_moves(folder, mode):
    base = ROOT / folder
    mv = []
    if not base.exists():
        return mv
    for p in sorted(base.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        ext = p.suffix.lower()
        if mode == "photos":
            if ext in TYPE_DIRS["Pictures"]:
                d = time.strftime("%Y-%m", time.localtime(p.stat().st_mtime))
                mv.append((rel(p), f"Pictures/{d}/{p.name}"))
        else:
            dest = next((k for k, v in TYPE_DIRS.items() if ext in v), None)
            if dest and dest != folder:
                mv.append((rel(p), f"{dest}/{p.name}"))
    return mv


def run_step(s, ctx):
    a, g = s["action"], s["args"]
    if a == "open_app":
        return {"ui": {"open": g["app"], **({"section": g["section"]} if "section" in g else {})}}
    if a == "find":
        res = search(g["q"], 10)
        if res is None:
            from .files import search as fsearch
            class R: q = {"q": g["q"], "content": "1"}
            res = [{"title": e["name"], "path": e["path"], "type": "file", "snippet": ""} for e in fsearch(R)[:10]]
        return {"results": res, "ui": {"open": "files", "path": (res[0]["path"].rsplit("/", 1)[0] if res and res[0].get("path") and "/" in res[0]["path"] else "")} if res else None}
    if a == "organize":
        moves = _organize_moves(g["folder"], g["mode"])
        done = []
        for f, t in moves:
            src, dst = safe(f), safe(t)
            dst.parent.mkdir(parents=True, exist_ok=True)
            n = 1
            while dst.exists():
                dst = dst.with_name(f"{Path(t).stem} ({n}){dst.suffix}")
                n += 1
            shutil.move(str(src), str(dst))
            done.append({"from": f, "to": rel(dst)})
        ctx["undo"].append({"type": "moves", "moves": done})
        return {"moved": len(done)}
    if a == "scan":
        from . import sentinel
        class R: body = {"kind": g["kind"]}
        return {"scan_job": sentinel.scan(R)["id"], "ui": {"open": "sentinel"}}
    if a == "checkpoint":
        from . import vault
        return vault.checkpoint(g.get("name", "Intent checkpoint"), "manual")
    if a == "task":
        t = tasks_c.add({"title": g["title"], "done": False, "priority": "normal", "list": "Inbox", **({"due": g["due"]} if g.get("due") else {})})
        ctx["undo"].append({"type": "delete", "coll": "tasks", "id": t["id"]})
        return {"task": t["id"], "ui": {"open": "tasks"}}
    if a == "note":
        n = notes_c.add({"title": g["title"], "body": g["body"], "tags": ["intent"]})
        ctx["undo"].append({"type": "delete", "coll": "notes", "id": n["id"]})
        _idx["stale"] = True
        return {"note": n["id"], "ui": {"open": "notes"}}
    if a == "next_event":
        up = sorted((e for e in events_c.all() if e.get("start", 0) >= util.now() - 1800), key=lambda e: e["start"])
        ctx["event"] = up[0] if up else None
        return {"event": ctx["event"]}
    if a == "meeting_prep":
        e = ctx.get("event")
        if not e:
            return {"note": "No upcoming meeting found"}
        rel_docs = search(e["title"] + " " + e.get("notes", ""), 5) or []
        body = f"# Prep: {e['title']}\nWhen: {time.strftime('%a %d %b %H:%M', time.localtime(e['start']))}\n"
        if e.get("link"):
            body += f"Link: {e['link']}\n"
        body += "\n## Related material\n" + "\n".join(f"- {d['title']} ({d.get('path') or d['type']})" for d in rel_docs) + "\n\n## Agenda\n- \n"
        n = notes_c.add({"title": "Prep: " + e["title"], "body": body, "tags": ["meeting"]})
        ctx["undo"].append({"type": "delete", "coll": "notes", "id": n["id"]})
        return {"note": n["id"], "related": len(rel_docs)}
    if a == "empty_trash":
        for f in (DATA / "trash").iterdir():
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        return {"emptied": True}
    if a == "focus":
        return {"ui": {"focus": g["on"]}}
    if a == "workspace":
        from . import workspace
        ws = next((w for w in workspace.ws_c.all() if g["name"] in w["name"].lower()), None)
        return {"ui": {"workspace": ws["id"]}} if ws else {"note": "workspace not found"}
    raise HttpError(400, "unknown action " + a)


@route("POST", "/api/intent/plan")
def intent_plan(r):
    p = make_plan(r.body["text"])
    if not p:
        return {"plan": None, "hint": "I didn't recognise that command. Try: 'find the latest budget', 'organize my downloads', 'prepare my meeting', 'scan downloads', 'add task call Sam', 'open grid'."}
    return {"plan": p}


@route("POST", "/api/intent/run")
def intent_run(r):
    p = PLANS.get(r.body["id"])
    if not p:
        raise HttpError(404, "plan expired")
    if p["needs_confirmation"] and not r.body.get("confirmed"):
        raise HttpError(412, "This plan changes data. Review the preview and confirm.")
    ctx = {"undo": []}
    results = []
    for s in p["steps"]:
        try:
            results.append({"step": s["label"], "ok": True, "result": run_step(s, ctx)})
        except Exception as e:
            results.append({"step": s["label"], "ok": False, "error": str(e)})
            break
    rec = {"id": p["id"], "text": p["text"], "t": util.now(), "results": results, "undo": ctx["undo"], "undone": False}
    hist.update(lambda d: (d["runs"].append(rec), d.__setitem__("runs", d["runs"][-100:])))
    audit("intent.run", {"text": p["text"], "ok": all(x["ok"] for x in results)}, "intent")
    return {"results": results, "can_undo": bool(ctx["undo"]), "id": p["id"]}


@route("POST", "/api/intent/undo")
def intent_undo(r):
    run = next((x for x in hist.load()["runs"] if x["id"] == r.body["id"]), None)
    if not run or run["undone"]:
        raise HttpError(404, "nothing to undo")
    n = 0
    for u in reversed(run["undo"]):
        if u["type"] == "moves":
            for m in reversed(u["moves"]):
                try:
                    dst = safe(m["from"])
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(safe(m["to"])), str(dst))
                    n += 1
                except Exception:
                    pass
        elif u["type"] == "delete":
            Collection(u["coll"]).delete(u["id"])
            n += 1
    hist.update(lambda d: [x.__setitem__("undone", True) for x in d["runs"] if x["id"] == r.body["id"]])
    _idx["stale"] = True
    audit("intent.undo", run["text"], "intent")
    return {"ok": True, "reverted": n}


@route("GET", "/api/intent/history")
def intent_hist(r):
    return [{k: v for k, v in x.items() if k != "undo"} | {"can_undo": bool(x["undo"]) and not x["undone"]} for x in reversed(hist.load()["runs"])][:30]
