"""Smoke test of the newer features; prints one line per check."""
import os, shutil, sys, tempfile, pathlib, traceback
tmp = tempfile.mkdtemp()
os.environ["TRINITY_HOME"], os.environ["TRINITY_USER_DIR"] = tmp + "/data", tmp + "/home"
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "core"))
from trinity_core import app, util
app.load_services()
from trinity_core import selfheal, gov, publish, experiment


class R:
    def __init__(self, **body):
        self.body, self.q, self.params = body, {}, {}


def check(name, fn):
    try:
        fn(); print("PASS", name)
    except Exception:
        print("FAIL", name); traceback.print_exc(file=sys.stdout)


def policy():
    gov.put(R(password="correct-horse-battery", blocked=["terminal"]))
    try:
        gov.enforce("/api/term/open", {})
    except util.HttpError:
        return
    raise AssertionError("terminal not blocked")


def sandbox():
    (util.ROOT / "a.py").write_text("print('hi')")
    s = experiment.new(R(path="a.py"))
    out = experiment.run(R(id=s["id"], file="a.py"))
    assert out["exit"] == 0, out


check("self-heal snapshot", lambda: (selfheal.baseline(), selfheal.check()))
check("policy", policy)
check("publishers", lambda: publish.listing(R()))
check("dependency plan", lambda: [publish.plan(p, {}) for p in publish.packages().values()])
def publishing():
    import subprocess, json
    from trinity_core import trust
    top = pathlib.Path(__file__).resolve().parent.parent
    key = tmp + "/dev.key"
    py = lambda *a: subprocess.run([sys.executable, *a], check=True, capture_output=True, text=True).stdout.strip()
    publish.register(R(name="Dev", key=py(str(top / "tools/keygen.py"), key)))
    publish.approve(R(name="Dev", approved=True, password="correct-horse-battery"))
    for aid, deps in (("lib-a", {}), ("app-b", {"lib-a": ">=1.0"})):
        d = pathlib.Path(tmp, aid); d.mkdir()
        (d / "index.html").write_text("ok")
        (d / "manifest.json").write_text(json.dumps(dict(id=aid, name=aid, version="1.0.0", publisher="Dev", entry="index.html", dependencies=deps)))
        py(str(top / "tools/pack.py"), str(d), str(util.ROOT), "--key=" + key)
        publish.submit(R(path=aid + ".tpkg"))
    trust.store_install(R(file="app-b-1.0.0.tpkg"))
    assert set(trust.reg.load()["apps"]) >= {"lib-a", "app-b"}


check("publish and install with dependency", publishing)
if shutil.which("bwrap"):
    check("sandbox", sandbox)
else:
    print("SKIP sandbox: bubblewrap is not installed, so isolation was NOT tested")
