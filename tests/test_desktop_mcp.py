"""desktop_mcp against a fake Pelorus."""
import base64
import json
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from browsers import desktop_mcp

PNG = base64.b64encode(b"\x89PNG" + b"0" * 300).decode()


class FakePelorus(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, obj):
        d = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def do_GET(self):  # noqa: N802
        if self.path.endswith("/tools"):
            return self.reply({"tools": [
                {"name": "click", "description": "click", "input_schema": {"type": "object"}},
                {"name": "screenshot", "description": "grab screen"}]})
        if self.path.endswith("/desktop"):
            return self.reply({"windows": [{"id": "w1", "title": "Chromium"}]})
        return self.reply({"outline": "1 button OK"})

    def do_POST(self):  # noqa: N802
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if b.get("name") == "screenshot":
            return self.reply({"image": PNG})
        return self.reply({"ok": True, "echo": b})


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pel = serve(FakePelorus)
        desktop_mcp.BASE = f"http://127.0.0.1:{cls.pel.server_address[1]}/api/pelorus"
        cls.mcp = serve(desktop_mcp.Handler)
        cls.url = f"http://127.0.0.1:{cls.mcp.server_address[1]}/mcp"

    @classmethod
    def tearDownClass(cls):
        for srv in (cls.pel, cls.mcp):
            srv.shutdown()
            srv.server_close()

    def rpc(self, method, params=None, id_=1):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if id_ is not None:
            msg["id"] = id_
        r = urllib.request.Request(self.url, data=json.dumps(msg).encode(), method="POST",
                                   headers={"Content-Type": "application/json",
                                            "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(r) as resp:
            body = resp.read()
            return resp.status, (json.loads(body) if body else None)

    def test_initialize(self):
        _, out = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "t", "version": "0"}})
        self.assertIn("tools", out["result"]["capabilities"])

    def test_notification_is_accepted(self):
        status, _ = self.rpc("notifications/initialized", id_=None)
        self.assertEqual(status, 202)

    def test_tools_list_merges_static_and_pelorus(self):
        _, out = self.rpc("tools/list")
        names = {t["name"] for t in out["result"]["tools"]}
        self.assertTrue({"desktop_overview", "window_outline", "window_action", "click", "screenshot"} <= names)

    def test_screenshot_is_image_content(self):
        _, out = self.rpc("tools/call", {"name": "screenshot", "arguments": {}})
        self.assertEqual(out["result"]["content"][0]["type"], "image")

    def test_click_is_forwarded(self):
        _, out = self.rpc("tools/call", {"name": "click", "arguments": {"target": "OK"}})
        self.assertIn('"target": "OK"', out["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
