# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Files + Archive: sandboxed file operations, search, trash, duplicates, encryption."""
import os, shutil, mimetypes, zipfile, tarfile, time, base64, hashlib, secrets, json, fnmatch
from pathlib import Path
from .app import route, Raw
from . import util
from .util import safe, rel, HttpError, ROOT, DATA

TEXT_EXT = {".txt", ".md", ".py", ".js", ".json", ".html", ".css", ".csv", ".tsv", ".xml", ".sh", ".c", ".h", ".rs",
            ".go", ".java", ".ts", ".yaml", ".yml", ".toml", ".ini", ".log", ".tw", ".tg", ".ts"}


def entry(p: Path):
    try:
        st = p.stat()
    except OSError:
        return None
    mt = mimetypes.guess_type(p.name)[0] or ("inode/directory" if p.is_dir() else "application/octet-stream")
    return {"name": p.name, "path": rel(p), "dir": p.is_dir(), "size": 0 if p.is_dir() else st.st_size,
            "mtime": st.st_mtime, "mime": mt, "ext": p.suffix.lower(), "hidden": p.name.startswith(".")}


@route("GET", "/api/files/list")
def ls(r):
    d = safe(r.q.get("path", ""))
    if not d.is_dir():
        raise HttpError(400, "not a directory")
    items = [e for e in (entry(c) for c in d.iterdir()) if e]
    items.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": rel(d) if d != ROOT else "", "items": items, "free": util.free_bytes(d)}


@route("GET", "/api/files/read")
def read(r):
    p = safe(r.q.get("path"))
    if not p.is_file():
        raise HttpError(404, "no such file")
    if p.stat().st_size > 5_000_000:
        raise HttpError(413, "file too large for the text editor")
    return {"path": rel(p), "content": p.read_text(errors="replace"), "mtime": p.stat().st_mtime}


@route("POST", "/api/files/write")
def write(r):
    p = safe(r.body.get("path"))
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists() and r.body.get("version", True):
        _version(p)
    tmp = p.with_name("." + p.name + ".tmp")
    tmp.write_text(r.body.get("content", ""))
    os.replace(tmp, p)
    from . import knowledge
    knowledge.touch(p)
    return {"ok": True, "path": rel(p)}


def _version(p):
    """Per-file version history for native documents."""
    vd = DATA / "snapshots" / "versions" / hashlib.sha1(str(p).encode()).hexdigest()
    vd.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, vd / f"{int(time.time()*1000)}{p.suffix}")
    for old in sorted(vd.iterdir())[:-20]:
        old.unlink()


@route("GET", "/api/files/versions")
def versions(r):
    p = safe(r.q.get("path"))
    vd = DATA / "snapshots" / "versions" / hashlib.sha1(str(p).encode()).hexdigest()
    return [{"id": f.name, "t": int(f.stem) / 1000, "size": f.stat().st_size} for f in sorted(vd.iterdir())] if vd.exists() else []


@route("POST", "/api/files/restore-version")
def restore_version(r):
    p = safe(r.body["path"])
    vd = DATA / "snapshots" / "versions" / hashlib.sha1(str(p).encode()).hexdigest()
    v = vd / Path(r.body["id"]).name
    if not v.exists():
        raise HttpError(404, "version not found")
    _version(p)
    shutil.copy2(v, p)
    return {"ok": True}


@route("POST", "/api/files/upload")
def upload(r):
    p = safe(r.q.get("path"))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(r.raw)
    return {"ok": True, "path": rel(p), "size": len(r.raw)}


@route("GET", "/api/files/raw")
def raw(r):
    p = safe(r.q.get("path"))
    if not p.is_file():
        raise HttpError(404, "no such file")
    ct = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    # never let user files execute as same-origin HTML/JS
    if ct in ("text/html", "image/svg+xml", "application/xhtml+xml"):
        return Raw(p.read_bytes(), ct, {"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"})
    hdr = {}
    if r.q.get("download"):
        hdr["Content-Disposition"] = f'attachment; filename="{p.name}"'
    return Raw(p.read_bytes(), ct, hdr)


@route("POST", "/api/files/mkdir")
def mkdir(r):
    p = safe(r.body["path"])
    p.mkdir(parents=True, exist_ok=True)
    return {"ok": True}


def _unique(dst: Path):
    if not dst.exists():
        return dst
    i = 1
    while True:
        c = dst.with_name(f"{dst.stem} ({i}){dst.suffix}")
        if not c.exists():
            return c
        i += 1


@route("POST", "/api/files/move")
def move(r):
    dst_in = safe(r.body["to"])
    out = []
    for s in r.body["paths"]:
        src = safe(s)
        dst = dst_in / src.name if dst_in.is_dir() else dst_in
        dst = _unique(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        out.append({"from": rel(src), "to": rel(dst)})
    util.audit("files.move", out)
    return {"moved": out}


@route("POST", "/api/files/rename")
def rename(r):
    src = safe(r.body["path"])
    dst = safe(src.parent / Path(r.body["name"]).name)
    if dst.exists():
        raise HttpError(409, "name already exists")
    src.rename(dst)
    return {"ok": True, "path": rel(dst)}


@route("POST", "/api/files/copy")
def copy(r):
    dst_in = safe(r.body["to"])
    for s in r.body["paths"]:
        src = safe(s)
        dst = _unique(dst_in / src.name)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)
    return {"ok": True}


@route("POST", "/api/files/delete")
def delete(r):
    """Move to TRINITY Trash (recoverable). Use secure=true for secure erase."""
    done = []
    for s in r.body["paths"]:
        src = safe(s)
        if src == ROOT:
            raise HttpError(403, "cannot delete the user root")
        if r.body.get("secure") and src.is_file():
            n = src.stat().st_size
            with open(src, "r+b") as f:
                for _ in range(2):
                    f.seek(0)
                    f.write(os.urandom(n))
                    f.flush()
                    os.fsync(f.fileno())
            src.unlink()
            done.append(rel(src))
            continue
        tid = f"{int(time.time()*1000)}-{src.name}"
        dst = DATA / "trash" / tid
        shutil.move(str(src), str(dst))
        (DATA / "trash" / (tid + ".meta")).write_text(json.dumps({"orig": str(src), "t": util.now()}))
        done.append(rel(src))
    util.audit("files.delete", done)
    return {"deleted": done}


@route("GET", "/api/files/trash")
def trash(r):
    out = []
    for m in sorted((DATA / "trash").glob("*.meta")):
        meta = json.loads(m.read_text())
        out.append({"id": m.stem, **meta})
    return out


@route("POST", "/api/files/trash/restore")
def trash_restore(r):
    tid = Path(r.body["id"]).name
    meta = json.loads((DATA / "trash" / (tid + ".meta")).read_text())
    dst = _unique(safe(meta["orig"]))
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(DATA / "trash" / tid), str(dst))
    (DATA / "trash" / (tid + ".meta")).unlink()
    return {"ok": True, "path": rel(dst)}


@route("POST", "/api/files/trash/empty")
def trash_empty(r):
    for f in (DATA / "trash").iterdir():
        shutil.rmtree(f) if f.is_dir() else f.unlink()
    return {"ok": True}


@route("GET", "/api/files/search")
def search(r):
    q = r.q.get("q", "").lower()
    base = safe(r.q.get("path", ""))
    hits = []
    content = r.q.get("content") == "1"
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for n in fn + dn:
            p = Path(dp) / n
            if q in n.lower():
                e = entry(p)
                e and hits.append(e)
            elif content and p.suffix.lower() in TEXT_EXT:
                try:
                    if p.stat().st_size < 1_000_000 and q in p.read_text(errors="ignore").lower():
                        e = entry(p)
                        e and hits.append(e)
                except OSError:
                    pass
            if len(hits) >= 200:
                return hits
    return hits


@route("GET", "/api/files/info")
def info(r):
    p = safe(r.q.get("path"))
    e = entry(p)
    st = p.stat()
    e.update({"mode": oct(st.st_mode)[-3:], "ctime": st.st_ctime, "atime": st.st_atime})
    if p.is_file():
        e["sha256"] = util.sha256_file(p)
    return e


@route("GET", "/api/files/usage")
def usage(r):
    """Storage usage analysis by top-level folder + file types + biggest files."""
    by_dir, by_type, big = {}, {}, []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        for n in fn:
            p = Path(dp) / n
            try:
                s = p.stat().st_size
            except OSError:
                continue
            top = rel(p).split(os.sep)[0] if os.sep in rel(p) else "(root)"
            by_dir[top] = by_dir.get(top, 0) + s
            t = (p.suffix.lower() or "none")
            by_type[t] = by_type.get(t, 0) + s
            big.append((s, rel(p)))
    big.sort(reverse=True)
    du = shutil.disk_usage(ROOT)
    return {"total": du.total, "used": du.used, "free": du.free,
            "by_folder": sorted(by_dir.items(), key=lambda x: -x[1])[:15],
            "by_type": sorted(by_type.items(), key=lambda x: -x[1])[:12],
            "largest": big[:15]}


@route("GET", "/api/files/duplicates")
def duplicates(r):
    sizes = {}
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for n in fn:
            p = Path(dp) / n
            try:
                s = p.stat().st_size
            except OSError:
                continue
            if s > 0:
                sizes.setdefault(s, []).append(p)
    groups = []
    for s, ps in sizes.items():
        if len(ps) < 2:
            continue
        h = {}
        for p in ps:
            h.setdefault(util.sha256_file(p), []).append(rel(p))
        groups += [{"size": s, "files": f} for f in h.values() if len(f) > 1]
    return sorted(groups, key=lambda g: -g["size"] * len(g["files"]))[:50]


# ------------------------------ TRINITY Archive -------------------------------
@route("POST", "/api/archive/create")
def a_create(r):
    out = safe(r.body["output"])
    fmt = r.body.get("format", "zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    srcs = [safe(p) for p in r.body["paths"]]
    if fmt == "zip":
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for s in srcs:
                if s.is_dir():
                    for dp, _, fn in os.walk(s):
                        for n in fn:
                            z.write(Path(dp) / n, Path(dp).relative_to(s.parent) / n)
                else:
                    z.write(s, s.name)
    else:
        mode = {"tar": "w", "tar.gz": "w:gz", "tgz": "w:gz"}.get(fmt)
        if not mode:
            raise HttpError(400, "unsupported format")
        with tarfile.open(out, mode) as t:
            for s in srcs:
                t.add(s, arcname=s.name)
    return {"ok": True, "path": rel(out), "size": out.stat().st_size, "sha256": util.sha256_file(out)}


@route("POST", "/api/archive/extract")
def a_extract(r):
    src = safe(r.body["path"])
    dst = safe(r.body.get("to") or src.parent / src.stem)
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    if zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            for m in z.infolist():                       # zip-slip protection
                t = (dst / m.filename).resolve()
                if dst.resolve() not in t.parents and t != dst.resolve():
                    raise HttpError(400, "archive contains unsafe path: " + m.filename)
            z.extractall(dst)
            n = len(z.namelist())
    elif tarfile.is_tarfile(src):
        with tarfile.open(src) as t:
            t.extractall(dst, filter="data")
            n = len(t.getnames())
    else:
        raise HttpError(400, "not a supported archive")
    return {"ok": True, "extracted": n, "to": rel(dst)}


@route("GET", "/api/archive/list")
def a_list(r):
    src = safe(r.q["path"])
    if zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            return [{"name": i.filename, "size": i.file_size} for i in z.infolist()]
    with tarfile.open(src) as t:
        return [{"name": m.name, "size": m.size} for m in t.getmembers()]


# ----------------------- file encryption (AES via Fernet / PBKDF2) --------------------
def _fernet(password, salt):
    from cryptography.fernet import Fernet
    k = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 400_000)
    return Fernet(base64.urlsafe_b64encode(k))


@route("POST", "/api/files/encrypt")
def encrypt(r):
    p = safe(r.body["path"])
    salt = secrets.token_bytes(16)
    out = p.with_name(p.name + ".tenc")
    out.write_bytes(b"TENC1" + salt + _fernet(r.body["password"], salt).encrypt(p.read_bytes()))
    if r.body.get("remove_original"):
        p.unlink()
    return {"ok": True, "path": rel(out)}


@route("POST", "/api/files/decrypt")
def decrypt(r):
    p = safe(r.body["path"])
    b = p.read_bytes()
    if not b.startswith(b"TENC1"):
        raise HttpError(400, "not a TRINITY encrypted file")
    try:
        data = _fernet(r.body["password"], b[5:21]).decrypt(b[21:])
    except Exception:
        raise HttpError(403, "wrong password or corrupted file")
    out = _unique(p.with_name(p.name[:-5] if p.name.endswith(".tenc") else p.name + ".dec"))
    out.write_bytes(data)
    return {"ok": True, "path": rel(out)}


# ------------------------------------- TRINITY PDF tools (pypdf) --------------------------------
def _pypdf():
    try:
        import pypdf
        return pypdf
    except ImportError:
        raise HttpError(501, "PDF tools need the 'pypdf' package (installer adds python3-pypdf)")


def _pages(spec, n):
    out = []
    for part in str(spec).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    bad = [p for p in out if p < 1 or p > n]
    if bad:
        raise HttpError(400, f"page out of range: {bad[0]} (document has {n} pages)")
    return [p - 1 for p in out]


@route("GET", "/api/pdf/info")
def pdf_info(r):
    rd = _pypdf().PdfReader(str(safe(r.q["path"])))
    m = rd.metadata or {}
    return {"pages": len(rd.pages), "encrypted": rd.is_encrypted, "title": str(m.get("/Title", "")), "author": str(m.get("/Author", "")),
            "fields": list((rd.get_fields() or {}).keys())[:50]}


@route("POST", "/api/pdf/merge")
def pdf_merge(r):
    pp = _pypdf()
    w = pp.PdfWriter()
    for p in r.body["paths"]:
        w.append(str(safe(p)))
    out = safe(r.body["output"])
    with open(out, "wb") as f:
        w.write(f)
    return {"ok": True, "path": rel(out), "pages": len(w.pages)}


@route("POST", "/api/pdf/extract")
def pdf_extract(r):
    pp = _pypdf()
    rd = pp.PdfReader(str(safe(r.body["path"])))
    w = pp.PdfWriter()
    for i in _pages(r.body["pages"], len(rd.pages)):
        w.add_page(rd.pages[i])
    out = safe(r.body["output"])
    with open(out, "wb") as f:
        w.write(f)
    return {"ok": True, "path": rel(out), "pages": len(w.pages)}


@route("POST", "/api/pdf/rotate")
def pdf_rotate(r):
    pp = _pypdf()
    rd = pp.PdfReader(str(safe(r.body["path"])))
    w = pp.PdfWriter()
    for pg in rd.pages:
        pg.rotate(int(r.body.get("degrees", 90)))
        w.add_page(pg)
    out = safe(r.body["output"])
    with open(out, "wb") as f:
        w.write(f)
    return {"ok": True, "path": rel(out)}
