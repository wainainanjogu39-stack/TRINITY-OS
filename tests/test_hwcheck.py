import os, sys, tempfile, unittest
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import hwcheck


class Hardware(unittest.TestCase):
    def test_missing_driver(self):
        d = Path(tmp) / "pci/0000:01"
        d.mkdir(parents=True)
        for n, v in (("class", "0x020000"), ("vendor", "0x8086"), ("device", "0x1234")):
            (d / n).write_text(v + "\n")
        self.assertEqual(hwcheck.scan(d.parent), [{"kind": "Network", "id": "8086:1234", "driver": False}])


if __name__ == "__main__":
    unittest.main()
