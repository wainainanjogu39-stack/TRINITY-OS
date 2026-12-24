import hashlib, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace as R
tmp = tempfile.mkdtemp()
os.environ.update(TRINITY_HOME=tmp + "/h", TRINITY_USER_DIR=tmp + "/u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import assess, shield, util


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


class Assess(unittest.TestCase):
    def test_web_and_scope(self):
        srv = HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        shield.set_scope(R(body={"network": "127.0.0.1/32", "authorization": "me"}))
        out = assess.webcheck(R(body={"target": "127.0.0.1", "port": srv.server_port, "api": True}))
        self.assertIn("Endpoint answered without credentials", [f["title"] for f in out["findings"]])
        with self.assertRaises(util.HttpError):
            assess.webcheck(R(body={"target": "10.0.0.1"}))
        srv.shutdown()

    def test_passwords(self):
        lines = "bob:" + hashlib.sha256(b"letmein").hexdigest() + "\nann:" + "0" * 64
        out = assess.passwords(R(body={"hashes": lines, "authorization": "me"}))
        self.assertEqual((out["checked"], out["weak"]), (2, ["bob"]))


if __name__ == "__main__":
    unittest.main()
