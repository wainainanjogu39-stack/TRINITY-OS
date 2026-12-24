import os, sys, tempfile, unittest
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import simple


class Simple(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(simple.summarize([], [], 0.5, True)["level"], "green")
        self.assertEqual(simple.summarize([], [], 0.05, True)["level"], "yellow")
        self.assertEqual(simple.summarize([], [{"status": "proposed"}], 0.5, True)["level"], "red")


if __name__ == "__main__":
    unittest.main()
