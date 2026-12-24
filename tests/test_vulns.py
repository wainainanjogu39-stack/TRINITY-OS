import os, sys, shutil, tempfile, unittest
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import vulns


def adv(eco, name, *events):
    return {"id": "T-1", "affected": [{"package": {"ecosystem": eco, "name": name},
                                       "ranges": [{"type": "ECOSYSTEM", "events": list(events)}]}]}


class Match(unittest.TestCase):
    def run_one(self, a, pkg, release="12"):
        return [f["status"] for f in vulns.match([a], [pkg], "debian", release)]

    def test_pypi_ranges(self):
        a = adv("PyPI", "Foo_Bar", {"introduced": "1.0"}, {"fixed": "1.5"})
        for v, want in (("0.9", []), ("1.0", ["affected version"]), ("1.4.9", ["affected version"]),
                        ("1.5", []), ("2.0rc1", ["possible match"])):
            self.assertEqual(self.run_one(a, ("pypi", "foo-bar", v)), want, v)

    @unittest.skipUnless(shutil.which("dpkg"), "needs dpkg")
    def test_dpkg_release(self):
        a = adv("Debian:12", "zlib", {"introduced": "0"}, {"fixed": "1:1.3-2"})
        self.assertEqual(self.run_one(a, ("dpkg", "zlib", "1:1.3-1")), ["affected version"])
        self.assertEqual(self.run_one(a, ("dpkg", "zlib", "1:1.3-1"), "13"), ["possible match"])
        self.assertEqual(self.run_one(a, ("dpkg", "zlib", "1:1.3-2")), [])


if __name__ == "__main__":
    unittest.main()
