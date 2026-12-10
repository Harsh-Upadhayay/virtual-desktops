"""The manager's operations against an in-memory fake of the Kubernetes API."""
import json
import unittest
from unittest import mock

from browsers import kube, manager, spec, templates

TOOLS = "ghcr.io/example/browsers:2.0.0"


class FakeKube:
    def __init__(self):
        self.objs, self.patches = {}, []

    def __call__(self, method, path, body=None, ctype="application/json"):
        base, _, query = path.partition("?")
        if method == "POST":
            self.objs[f"{base}/{body['metadata']['name']}"] = body
            return body
        if method == "GET" and query:
            return {"items": [o for p, o in self.objs.items() if p.rsplit("/", 1)[0] == base]}
        if method == "GET":
            return self.objs.get(base)
        if method == "DELETE":
            return self.objs.pop(base, None)
        if method == "PATCH":
            self.patches.append((base, body, ctype))
            return {}
        raise AssertionError(method)


class Manager(unittest.TestCase):
    def setUp(self):
        self.k = FakeKube()
        patches = [mock.patch.object(kube, "call", self.k), mock.patch.object(manager, "_tools_image", TOOLS)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_create_list_delete(self):
        manager.create({"name": "dev", "kind": "desktop"})
        with self.assertRaises(ValueError):
            manager.create({"name": "dev"})  # same name, other kind
        [item] = manager.listing()
        self.assertEqual((item["name"], item["kind"]), ("dev", "desktop"))
        self.assertEqual(item["mcp_cluster"], "http://d-dev.browsers.svc.cluster.local:8931/mcp")
        manager.delete("dev", drop_volume=True)
        self.assertEqual(self.k.objs, {})

    def test_update_settings(self):
        manager.create({"name": "social", "memory": "2Gi", "start_url": "https://a.b"})
        out = manager.update("social", {"memory": "4Gi", "chrome_flags": "--enable-logging"})
        self.assertEqual((out["memory"], out["start_url"], out["chrome_flags"]), ("4Gi", "https://a.b", "--enable-logging"))
        [(path, body, _)] = self.k.patches
        self.assertTrue(path.endswith("/b-social"))
        [c] = [c for c in body["spec"]["template"]["spec"]["containers"] if c["name"] == "browser"]
        self.assertEqual(c["resources"]["limits"]["memory"], "4Gi")
        with self.assertRaises(ValueError):
            manager.update("social", {"name": "other"})
        with self.assertRaises(ValueError):
            manager.update("social", {"memory": "lots"})

    def test_upgrade_patches_only_changed(self):
        manager.create({"name": "same"})
        old = templates.build(spec.clean({"name": "old"}), "alpine:3.24.4")
        old["deploy"]["metadata"]["annotations"].pop(templates.HASH_ANNOTATION)  # made by 0.0.x
        self.k.objs[f"{kube.PATHS['deploy']}/b-old"] = old["deploy"]
        manager.upgrade_all()
        self.assertEqual([p[0].rsplit("/", 1)[1] for p in self.k.patches], ["b-old"])
        _, body, ctype = self.k.patches[0]
        self.assertEqual(ctype, "application/merge-patch+json")
        images = {c["name"]: c["image"] for c in body["spec"]["template"]["spec"]["containers"]}
        self.assertEqual(images["files"], TOOLS)


class Page(unittest.TestCase):
    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), manager.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path):
        import urllib.request
        with urllib.request.urlopen(self.base + path) as r:
            return r.headers["Content-Type"], r.read().decode()

    def test_static_files(self):
        ctype, body = self.get("/")
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn("/static/app.js", body)
        self.assertTrue(self.get("/static/app.js")[0].startswith(("text/javascript", "application/javascript")))
        self.assertTrue(self.get("/static/style.css")[0].startswith("text/css"))

    def test_static_traversal_refused(self):
        import urllib.error
        for path in ("/static/../manager.py", "/static/x/../../manager.py", "/manager.py"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError):
                self.get(path)


if __name__ == "__main__":
    unittest.main()
