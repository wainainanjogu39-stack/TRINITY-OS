import os, sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as R
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import respond, shield, util


class Respond(unittest.TestCase):
    def test_all(self):
        src = util.ROOT / "a.py"
        src.write_text("x = 1\neval(input())\n")
        self.assertEqual([i["line"] for i in respond.review(R(body={"path": str(src)}))["issues"]], [2])
        shield.keep("t", [shield.finding("evil\nrm -rf /", "a", "e", "Low", "fix")])
        respond.remediation(R(body={}))
        self.assertNotIn("\nrm -rf", (util.ROOT / "Documents/remediation.sh").read_text())
        cid = shield.new_case(R(body={"name": "c"}))["id"]
        shield.add_evidence(R(body={"id": cid, "path": str(src), "collector": "j"}))
        path = respond.timeline(R(body={"id": cid}))["path"]
        self.assertIn("source last modified", (util.ROOT / path.lstrip("/")).read_text())


if __name__ == "__main__":
    unittest.main()
