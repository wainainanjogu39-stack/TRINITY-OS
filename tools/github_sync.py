#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY GitHub setup and automatic sync (Windows, Linux, TRINITY).

  python tools/github_sync.py setup [--repo NAME] [--remote URL] [--no-timer]
  python tools/github_sync.py sync [--allow-public]   commit + push the dev branch (safe to repeat)
  python tools/github_sync.py status | stop | check
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASK = "TrinityGitSync"
WIN = os.name == "nt"
SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{40,}|AKIA[0-9A-Z]{16}|sk-(ant-)?[A-Za-z0-9_-]{32,}")
BAD_NAME = re.compile(r"(^|/)(\.env(\..*)?|session\.token|id_rsa|id_ed25519|signing/.*)$|\.(key|pem|pfx|p12)$", re.I)
MAX_BYTES = 50 * 1024 * 1024

def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    old = ROOT / ".git" / "trinity-sync.log"
    if old.exists() and old.stat().st_size > 1_000_000: old.replace(old.with_suffix(".log.1"))
    if sys.stdout: print(line, flush=True)
    d = ROOT / ".git"
    if d.is_dir():
        with open(d / "trinity-sync.log", "a", encoding="utf-8") as f: f.write(line + "\n")

def run(*cmd, check=True):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0") if "sync" in sys.argv else None
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, creationflags=0x08000000 if WIN else 0)
    if check and r.returncode: raise SystemExit(f"FAILED: {' '.join(cmd)}\n{r.stdout}{r.stderr}")
    return r

def git(*a, **k): return run("git", *a, **k)

def problems():
    """Inspect what is staged. Returns a list of reasons to refuse the commit."""
    out = []
    for name in filter(None, git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").stdout.split("\0")):
        size = int(git("cat-file", "-s", ":" + name).stdout)
        if BAD_NAME.search(name): out.append(f"{name}: looks like a key or secret file")
        elif size > MAX_BYTES: out.append(f"{name}: larger than 50 MB")
        else:
            blob = subprocess.run(["git", "cat-file", "blob", ":" + name], cwd=ROOT, capture_output=True,
                                  creationflags=0x08000000 if WIN else 0).stdout
            if SECRET.search(blob): out.append(f"{name}: contains something that looks like a secret")
    return out

def outgoing_problems():
    """Scan every commit not yet on GitHub, including ones that skipped the hook."""
    out = []
    for c in git("rev-list", "HEAD", "--not", "--remotes=origin").stdout.split():
        for name in filter(None, git("diff-tree", "--root", "-r", "--no-commit-id", "--name-only", "--diff-filter=ACMR", "-z", c).stdout.split("\0")):
            blob = subprocess.run(["git", "cat-file", "blob", f"{c}:{name}"], cwd=ROOT, capture_output=True,
                                  creationflags=0x08000000 if WIN else 0).stdout
            if BAD_NAME.search(name) or SECRET.search(blob) or len(blob) > MAX_BYTES:
                out.append(f"{name} in commit {c[:8]}")
    return out

def commit(message):
    git("add", "-A")
    bad = problems()
    if bad:
        git("reset", "-q", check=False)
        log("BLOCKED, nothing committed or pushed:\n  " + "\n  ".join(bad))
        raise SystemExit(2)
    if git("diff", "--cached", "--quiet", check=False).returncode:
        git("commit", "-q", "-m", message); log("committed: " + message)

def is_public():
    url = git("remote", "get-url", "origin", check=False).stdout.strip()
    if "github.com" not in url: return False
    if not shutil.which("gh"): return True   # cannot tell: be careful
    r = run("gh", "repo", "view", url, "--json", "visibility", check=False)
    return r.returncode != 0 or "PRIVATE" not in r.stdout

def sync(allow_public=False):
    lock = ROOT / ".git" / "trinity-sync.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > 600: lock.unlink(missing_ok=True)   # left by a crash
    try: os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
    except FileExistsError: return log("skipped: another sync is running")
    try:
        branch = git("branch", "--show-current").stdout.strip()
        if branch != "dev": return log(f"skipped: auto-sync only runs on 'dev' (you are on '{branch}')")
        if (ROOT / ".git" / "MERGE_HEAD").exists() or git("ls-files", "-u").stdout:
            return log("skipped: finish resolving the merge conflict first")
        if is_public() and not allow_public:
            return log("skipped: repository is public or visibility unknown. Publish by hand, or run setup again with --allow-public.")
        commit("auto-sync " + time.strftime("%Y-%m-%d %H:%M"))
        if git("ls-remote", "--exit-code", "--heads", "origin", "dev", check=False).returncode == 0:
            if git("pull", "--rebase", "origin", "dev", check=False).returncode:
                git("rebase", "--abort", check=False)
                log("CONFLICT: GitHub and this computer changed the same lines. Run: git pull --rebase origin dev")
                raise SystemExit(3)
        bad = outgoing_problems()
        if bad:
            log("BLOCKED, not pushed (remove from history first):\n  " + "\n  ".join(bad)); raise SystemExit(2)
        r = git("push", "-u", "origin", "dev", check=False)
        if r.returncode: log("PUSH FAILED: " + r.stderr.strip()); raise SystemExit(4)
    finally:
        lock.unlink(missing_ok=True)

def install_hook():
    hook = ROOT / ".git" / "hooks" / "pre-commit"
    py = Path(sys.executable).as_posix()
    hook.write_bytes(f'#!/bin/sh\nexec "{py}" tools/github_sync.py check\n'.encode()); hook.chmod(0o755)

def timer(on, allow_public=False):
    script, py = str(ROOT / "tools" / "github_sync.py"), sys.executable
    extra = " --allow-public" if allow_public else ""
    if WIN:
        pyw = Path(py).with_name("pythonw.exe"); py = str(pyw if pyw.exists() else py)
        if on: run("schtasks", "/Create", "/F", "/SC", "MINUTE", "/MO", "5", "/TN", TASK, "/TR", f'"{py}" "{script}" sync{extra}')
        else: run("schtasks", "/Delete", "/F", "/TN", TASK, check=False)
        return log("automatic sync " + ("ON (every 5 minutes while you are signed in)" if on else "OFF"))
    unit = Path.home() / ".config" / "systemd" / "user"
    has_systemd = shutil.which("systemctl") and run("systemctl", "--user", "show-environment", check=False).returncode == 0
    if has_systemd:
        if on:
            unit.mkdir(parents=True, exist_ok=True)
            (unit / f"{TASK}.service").write_text(f'[Service]\nType=oneshot\nExecStart="{py}" "{script}" sync{extra}\n')
            (unit / f"{TASK}.timer").write_text("[Timer]\nOnStartupSec=2min\nOnUnitActiveSec=5min\n[Install]\nWantedBy=timers.target\n")
            run("systemctl", "--user", "daemon-reload"); run("systemctl", "--user", "enable", "--now", f"{TASK}.timer")
        else: run("systemctl", "--user", "disable", "--now", f"{TASK}.timer", check=False)
    elif shutil.which("crontab"):
        old = [l for l in run("crontab", "-l", check=False).stdout.splitlines() if TASK not in l]
        if on: old.append(f'*/5 * * * * "{py}" "{script}" sync{extra} # {TASK}')
        subprocess.run(["crontab", "-"], input="\n".join(old) + "\n", text=True, check=True)
    else: return log("No systemd or cron found: run 'python3 tools/github_sync.py sync' by hand.")
    log("automatic sync " + ("ON (every 5 minutes)" if on else "OFF"))

def github_extras(slug):
    def api(*a):
        r = run("gh", *a, check=False)
        if r.returncode: log(f"note: '{' '.join(a[:3])}' not applied: {r.stderr.strip()[:160]}")
        return r
    api("repo", "edit", slug, "--enable-issues", "--enable-discussions",
        "--description", "An open, AI-native operating system and community-built computing platform.")
    for label in ("bug", "enhancement", "documentation", "good first issue", "help wanted", "security", "needs-triage", "hardware"):
        api("label", "create", label, "-R", slug, "--force")
    body = {"required_status_checks": {"strict": False, "contexts": ["test"]}, "enforce_admins": False,
            "required_pull_request_reviews": {"required_approving_review_count": 1}, "restrictions": None,
            "allow_force_pushes": False, "allow_deletions": False}
    tmp = ROOT / ".git" / "protect.json"; tmp.write_text(json.dumps(body))
    api("api", "-X", "PUT", f"repos/{slug}/branches/main/protection", "--input", str(tmp))
    listed = api("issue", "list", "-R", slug, "--state", "all", "--limit", "200", "--json", "title")
    if listed.returncode: return
    have = {i["title"] for i in json.loads(listed.stdout or "[]")}
    for item in json.loads((ROOT / "tools" / "initial_issues.json").read_text(encoding="utf-8")):
        if item["title"] not in have: api("issue", "create", "-R", slug, "--title", item["title"], "--body", item["body"])

def setup(a):
    if not shutil.which("git"): raise SystemExit("Install git first.")
    slug = None
    if not a.remote:
        if not shutil.which("gh"): raise SystemExit("Install GitHub CLI (gh) first: https://cli.github.com")
        if run("gh", "auth", "status", check=False).returncode:
            print("A browser sign-in to GitHub is needed once.")
            subprocess.run(["gh", "auth", "login", "--web", "--git-protocol", "https"], check=True)
        run("gh", "auth", "setup-git")
        user = json.loads(run("gh", "api", "user").stdout); slug = f'{user["login"]}/{a.repo}'
    if not (ROOT / ".git").exists(): git("init", "-q"); git("symbolic-ref", "HEAD", "refs/heads/main")
    if slug:
        if not git("config", "user.name", check=False).stdout.strip(): git("config", "user.name", user["login"])
        if not git("config", "user.email", check=False).stdout.strip():
            git("config", "user.email", f'{user["id"]}+{user["login"]}@users.noreply.github.com')
        (ROOT / ".github" / "CODEOWNERS").write_bytes(f'* @{user["login"]}\n'.encode())
    install_hook()
    if git("rev-parse", "--verify", "-q", "HEAD", check=False).returncode: commit("Initial import of TRINITY OS")
    if git("remote", "get-url", "origin", check=False).returncode:
        if a.remote: git("remote", "add", "origin", a.remote)
        else:
            if run("gh", "repo", "view", slug, check=False).returncode: run("gh", "repo", "create", slug, "--private")
            git("remote", "add", "origin", f"https://github.com/{slug}.git")
    if git("ls-remote", "--exit-code", "--heads", "origin", "main", check=False).returncode:
        r = git("push", "-u", "origin", "main", check=False)
        if r.returncode: raise SystemExit("Could not push main:\n" + r.stderr)
    else:
        git("fetch", "-q", "origin", "main")
        if git("merge-base", "HEAD", "FETCH_HEAD", check=False).returncode:
            raise SystemExit("That GitHub repository already has unrelated content. Use --repo with a new name.")
    if git("rev-parse", "--verify", "-q", "dev", check=False).returncode: git("checkout", "-q", "-b", "dev")
    else: git("checkout", "-q", "dev")
    sync(a.allow_public)
    if slug: github_extras(slug)
    if not a.no_timer: timer(True, a.allow_public)
    log("SETUP COMPLETE: " + (f"https://github.com/{slug}" if slug else a.remote))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["setup", "sync", "status", "stop", "check"])
    p.add_argument("--repo", default="TRINITY-OS"); p.add_argument("--remote")
    p.add_argument("--no-timer", action="store_true"); p.add_argument("--allow-public", action="store_true")
    a = p.parse_args()
    if a.cmd == "setup": setup(a)
    elif a.cmd == "sync": sync(a.allow_public)
    elif a.cmd == "stop": timer(False)
    elif a.cmd == "check":
        bad = problems()
        if bad: print("Commit blocked:\n  " + "\n  ".join(bad)); raise SystemExit(1)
    else:
        print(git("status", "-sb", check=False).stdout)
        f = ROOT / ".git" / "trinity-sync.log"
        print("".join(f.read_text(encoding="utf-8").splitlines(True)[-10:]) if f.exists() else "No sync log yet.")

if __name__ == "__main__": main()
