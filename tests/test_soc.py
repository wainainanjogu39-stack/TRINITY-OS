import os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as R
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import soc, vulns, util


class Soc(unittest.TestCase):
    def test_monitor_records_once(self):
        d = util.ROOT / "w"
        d.mkdir()
        (d / "a").write_text("1")
        vulns.baseline(R(body={"path": str(d)}))
        (d / "a").write_text("2")
        self.assertEqual([e["change"] for e in soc.check()], ["changed"])
        self.assertEqual(soc.check(), [])
        self.assertEqual(len(soc.correlate(soc.store.load()["events"])), 1)

    def test_triage_across_chunks(self):
        p = Path(tmp) / "img"
        p.write_bytes(b"\0" * 60 + b"http://evil.example/x" + b"\0" * 100 + b"%PDF-" + b"\0" * 50)
        out = soc.triage(p, chunk=64, overlap=32)
        self.assertIn("http://evil.example/x", out["indicators"]["url"])
        self.assertEqual(out["signatures"]["pdf"], [181])


if __name__ == "__main__":
    unittest.main()
