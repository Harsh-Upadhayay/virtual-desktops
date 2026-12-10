import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from browsers import files


class FileDrop(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        files.ROOT = self.dir
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), files.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/files/"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, name="", data=None):
        r = urllib.request.Request(self.base + name, data=data, method=method)
        with urllib.request.urlopen(r) as resp:
            return resp.read()

    def test_round_trip(self):
        blob = os.urandom(300_000)
        out = json.loads(self.req("PUT", "clip.mp4", blob))
        self.assertEqual(out["bytes"], len(blob))
        self.assertIn("clip.mp4", self.req("GET").decode())
        self.assertEqual(self.req("GET", "clip.mp4"), blob)
        self.req("DELETE", "clip.mp4")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "clip.mp4")))

    def test_traversal_refused(self):
        for name in ("..%2fetc%2fpasswd", "../x", "a/b/c"):
            with self.subTest(name=name), self.assertRaises(urllib.error.HTTPError):
                self.req("GET", name)


if __name__ == "__main__":
    unittest.main()
