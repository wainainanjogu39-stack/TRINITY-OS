import os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as R
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import posture, util


class Posture(unittest.TestCase):
    def test_all(self):
        rule = {"direction": "in", "proto": "tcp", "port": 22}
        self.assertEqual(len(posture.rule_conflicts([dict(rule, action="allow"), dict(rule, action="deny")])), 1)
        (util.ROOT / "Documents").mkdir(exist_ok=True)
        (util.ROOT / "Documents/k.txt").write_text("password = hunter2222")
        self.assertEqual(len(posture.sensitive(None)["files"]), 1)
        for fn in (posture.wifi, posture.network, posture.integrity):
            self.assertIsInstance(fn(None), dict)
        self.assertTrue(posture.assistant(R(body={}))["answer"])
        self.assertTrue(posture.pdf_report(R(body={}))["path"].endswith(".pdf"))
        (Path(tmp) / "t.pdf").write_bytes(posture.make_pdf(["a (b)"] * 60))


if __name__ == "__main__":
    unittest.main()
