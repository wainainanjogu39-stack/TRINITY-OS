"""End-to-end test of tools/github_sync.py against a local bare repository (no network)."""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path
src = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp()); work = tmp / "work"; bare = tmp / "remote.git"
env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
(work / "tools").mkdir(parents=True); (work / ".github").mkdir()
shutil.copy(src / "tools" / "github_sync.py", work / "tools"); shutil.copy(src / ".gitignore", work)
(work / "a.txt").write_text("one")
def sh(*a, cwd=work): return subprocess.run(a, cwd=cwd, env=env, capture_output=True, text=True)
def tool(*a): return sh(sys.executable, "tools/github_sync.py", *a)
passed = failed = 0
def ok(name, cond):
    global passed, failed
    passed += bool(cond); failed += not cond; print(("  ok   " if cond else "  FAIL ") + name)
def remote(path): return sh("git", "show", "dev:" + path, cwd=bare)
sh("git", "init", "-q", "--bare", str(bare), cwd=tmp)
r = tool("setup", "--remote", str(bare), "--no-timer"); ok("setup pushes dev", r.returncode == 0 and remote("a.txt").stdout == "one")
(work / "a.txt").write_text("two"); tool("sync"); ok("sync pushes a change", remote("a.txt").stdout == "two")
(work / "oops.txt").write_text("-----BEGIN " + "PRIVATE KEY-----\n"); r = tool("sync")
ok("secret content is blocked", r.returncode == 2 and remote("oops.txt").returncode != 0)
(work / "oops.txt").unlink(); (work / "x.pem").write_text("x"); tool("sync"); ok("key file never uploaded", remote("x.pem").returncode != 0)
(work / "leak.txt").write_text("-----BEGIN " + "PRIVATE KEY-----\n")
sh("git", "add", "leak.txt"); sh("git", "commit", "-q", "--no-verify", "-m", "skip hook"); r = tool("sync")
ok("secret in a hand-made commit is not pushed", r.returncode == 2 and remote("leak.txt").returncode != 0)
sh("git", "reset", "-q", "--hard", "HEAD~1")
(work / ".git" / "trinity-sync.lock").write_text(""); (work / "a.txt").write_text("locked"); tool("sync")
ok("second sync waits for the first", remote("a.txt").stdout == "two"); (work / ".git" / "trinity-sync.lock").unlink()
sh("git", "checkout", "-q", "--", "a.txt")
sh("git", "checkout", "-q", "main"); (work / "a.txt").write_text("three"); tool("sync"); ok("no auto-commit on main", remote("a.txt").stdout == "two")
shutil.rmtree(tmp, ignore_errors=True)
print(f"{passed} passed, {failed} failed"); sys.exit(1 if failed else 0)
