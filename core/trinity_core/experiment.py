# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Safe Experiment Mode (spec 23.10): disposable bubblewrap sandbox for unknown scripts and programs."""
import os, re, secrets, shutil, subprocess
try:
    import resource  # not on Windows; the sandbox then refuses to run
except ImportError:
    resource = None
from pathlib import Path
from . import util, sentinel
from .app import route
from .util import HttpError

BASE = util.DATA / "experiments"
RUNNERS = {".py": ["python3"], ".sh": ["sh"], ".js": ["node"]}


def work(sid):
    w = BASE / str(sid) / "work"
    if not re.fullmatch(r"[0-9a-f]{12}", str(sid)) or not w.is_dir():
        raise HttpError(404, "No such experiment")
    return w


def inside(w, name):
    """A regular file really inside the sandbox; symlinks made by untrusted code are refused."""
    p = w / str(name)
    if p.is_symlink() or w.resolve() not in p.resolve().parents or not p.is_file():
        raise HttpError(403, "Not a regular file in this experiment")
    return p


def snapshot(w):
    return {str(p.relative_to(w)): util.sha256_file(p) for p in w.rglob("*") if p.is_file() and not p.is_symlink()}


def limits():
    for res, n in ((resource.RLIMIT_CPU, 60), (resource.RLIMIT_AS, 2 << 30),
                   (resource.RLIMIT_FSIZE, 100 << 20), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(res, (n, n))


@route("POST", "/api/experiment/new")
def new(r):
    src = util.safe(r.body.get("path"))
    if not src.is_file():
        raise HttpError(400, "Choose a file")
    sid = secrets.token_hex(6)
    w = BASE / sid / "work"
    w.mkdir(parents=True, mode=0o700)
    shutil.copyfile(src, w / src.name)
    util.audit("experiment.new", src.name)
    return {"id": sid, "file": src.name, "findings": sentinel.scan_file(w / src.name)}


@route("POST", "/api/experiment/run")
def run(r):
    w = work(r.body.get("id"))
    f = inside(w, r.body.get("file"))
    bwrap = shutil.which("bwrap")
    if not bwrap:  # fail closed: never run unisolated
        raise HttpError(503, "Isolation unavailable: install 'bubblewrap'. Nothing was run.")
    net = r.body.get("network") is True
    cmd = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
           "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "HOME", "/work",
           "--ro-bind", "/usr", "/usr", "--ro-bind-try", "/etc/alternatives", "/etc/alternatives",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--bind", str(w), "/work", "--chdir", "/work"]
    for d in ("bin", "sbin", "lib", "lib64"):
        p = Path("/") / d
        if p.is_symlink():
            cmd += ["--symlink", os.readlink(p), str(p)]
        elif p.exists():
            cmd += ["--ro-bind", str(p), str(p)]
    if net:
        cmd += ["--share-net", "--ro-bind-try", "/etc/resolv.conf", "/etc/resolv.conf"]
    if f.suffix not in RUNNERS:
        f.chmod(0o700)
    before = snapshot(w)
    log = w.parent / "output.log"
    with open(log, "wb") as out:
        try:
            code = subprocess.run(cmd + RUNNERS.get(f.suffix, []) + ["/work/" + str(f.relative_to(w))],
                                  stdin=subprocess.DEVNULL, stdout=out, stderr=out, timeout=30,
                                  preexec_fn=limits).returncode
        except subprocess.TimeoutExpired:
            code = "stopped after 30 s"
    after = snapshot(w)
    util.audit("experiment.run", f"{f.name} network={net} exit={code}")
    with open(log, "rb") as fh:
        text = fh.read(20000).decode("utf-8", "replace")
    return {"exit": code, "output": text, "files": sorted(after),
            "created": sorted(after.keys() - before.keys()), "deleted": sorted(before.keys() - after.keys()),
            "changed": sorted(k for k in after.keys() & before.keys() if after[k] != before[k])}


@route("POST", "/api/experiment/export")
def export(r):
    p = inside(work(r.body.get("id")), r.body.get("file"))
    found = sentinel.scan_file(p)
    if found:
        raise HttpError(409, "Sentinel blocked export: " + ", ".join(x["name"] for x in found))
    dest = util.safe("Downloads/Experiments")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{secrets.token_hex(3)}-{p.name}"
    shutil.copyfile(p, out)
    util.audit("experiment.export", p.name)
    return {"path": util.rel(out)}


@route("POST", "/api/experiment/discard")
def discard(r):
    shutil.rmtree(work(r.body.get("id")).parent)
    return {"ok": True}
