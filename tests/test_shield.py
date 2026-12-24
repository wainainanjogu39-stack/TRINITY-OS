import os, sys, socket, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as R
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import shield, util


class Shield(unittest.TestCase):
    def test_scope_enforced(self):
        for bad in ("8.8.8.0/24", "10.0.0.0/8"):
            with self.assertRaises(util.HttpError):
                shield.set_scope(R(body={"network": bad, "authorization": "me"}))
        shield.set_scope(R(body={"network": "127.0.0.1/32", "authorization": "me"}))
        with self.assertRaises(util.HttpError):
            shield.portscan(R(body={"target": "192.168.1.1"}))
        self.assertEqual(shield.portscan(R(body={"target": "127.0.0.1"}))["checked"], len(shield.PORTS))

    def test_evidence_report_sbom(self):
        shield.hardening(R(body={}))
        src = util.ROOT / "a.txt"
        src.write_text("x")
        cid = shield.new_case(R(body={"name": "c"}))["id"]
        shield.add_evidence(R(body={"id": cid, "path": str(src), "collector": "j"}))
        self.assertTrue(shield.cases(None)[cid]["evidence"][0]["intact"])
        for fn in (shield.report, shield.sbom):
            self.assertTrue((util.ROOT / fn(R(body={}))["path"].lstrip("/")).exists())


if __name__ == "__main__":
    unittest.main()
