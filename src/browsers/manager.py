"""The manager: a web page and JSON API that creates, lists, restarts and deletes
instances in one namespace.

  GET    /                          the page (static/index.html)
  GET    /api/browsers              list instances with their addresses
  POST   /api/browsers              create one from a spec (see spec.py)
  PATCH  /api/browsers/<n>          change its settings (EDITABLE fields); restarts it
  POST   /api/browsers/<n>/restart  restart its pod
  DELETE /api/browsers/<n>?profile=1  delete it (profile=1 also drops its volume)

Stateless: each instance's spec lives in an annotation on its Deployment, so a
restart loses nothing. At start-up the manager also brings every existing
instance up to the current templates and tools image (see `upgrade_all`), which
is how a new release reaches running instances.

It talks to the Kubernetes API with its ServiceAccount, whose Role only reaches
this one namespace.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config as cfg
from . import kube, spec as specs, templates as tpl

STATIC = Path(__file__).parent / "static"
_tools_image = ""


def tools_image() -> str:
    """The image the helper containers run: TOOLS_IMAGE, else the manager's own."""
    global _tools_image
    if not _tools_image:
        _tools_image = cfg.TOOLS_IMAGE
    if not _tools_image:
        pod = kube.call("GET", f"{kube.PATHS['pods']}/{os.environ.get('HOSTNAME', '')}") or {}
        for c in pod.get("spec", {}).get("containers", []):
            if c.get("name") == "manager":
                _tools_image = c["image"]
    if not _tools_image:
        raise RuntimeError("cannot tell which tools image to use: set TOOLS_IMAGE")
    return _tools_image


def find(name: str) -> dict:
    """The instance's Deployment, whatever its kind."""
    for pre in tpl.PREFIX.values():
        d = kube.call("GET", f"{kube.PATHS['deploy']}/{pre}{name}")
        if d:
            return d
    raise ValueError(f"no browser or desktop named {name}")


def create(raw: dict) -> dict:
    spec = specs.clean(raw)
    for pre in tpl.PREFIX.values():  # one name, one instance, whatever its kind
        if kube.call("GET", f"{kube.PATHS['deploy']}/{pre}{spec['name']}"):
            raise ValueError(f"something named {spec['name']} already exists")
    objs = tpl.build(spec, tools_image())
    for kind in ("pvc", "svc", "route", "deploy"):  # PVC first so the pod can bind
        if kind not in objs:
            continue
        if kind == "pvc" and kube.call("GET", f"{kube.PATHS['pvc']}/{objs['pvc']['metadata']['name']}"):
            continue  # re-use a volume kept from an earlier instance of the same name
        kube.call("POST", kube.PATHS[kind], objs[kind])
    return spec


def delete(name: str, drop_volume: bool) -> None:
    full = find(name)["metadata"]["name"]
    for kind in ("deploy", "svc", "route"):
        kube.call("DELETE", f"{kube.PATHS[kind]}/{full}")
    if drop_volume:  # browsers keep a -profile volume, desktops a -home volume
        suffix = "home" if full.startswith(tpl.PREFIX["desktop"]) else "profile"
        kube.call("DELETE", f"{kube.PATHS['pvc']}/{full}-{suffix}")


def restart(name: str) -> None:
    patch = {"spec": {"template": {"metadata": {"annotations": {
        "browsers.neovara.uk/restartedAt": time.strftime("%Y-%m-%dT%H:%M:%S")}}}}}
    kube.call("PATCH", f"{kube.PATHS['deploy']}/{find(name)['metadata']['name']}", patch,
              "application/strategic-merge-patch+json")


def managed_deployments() -> list[dict]:
    sel = urllib.parse.quote("app.kubernetes.io/managed-by=browser-manager")
    return (kube.call("GET", f"{kube.PATHS['deploy']}?labelSelector={sel}") or {}).get("items", [])


EDITABLE = ("start_url", "chrome_flags", "memory", "node", "packages", "shell")


def _apply(d: dict, spec: dict) -> bool:
    """Patch Deployment d to what spec renders to. False if nothing changed."""
    md = d["metadata"]
    new = tpl.build(spec, tools_image())["deploy"]
    if md.get("annotations", {}) == {**md.get("annotations", {}), **new["metadata"]["annotations"]}:
        return False
    # JSON merge patch replaces lists wholesale, so containers and volumes
    # come out exactly as the template says (old ones are dropped).
    patch = {"metadata": {"annotations": new["metadata"]["annotations"]},
             "spec": {"template": new["spec"]["template"]}}
    kube.call("PATCH", f"{kube.PATHS['deploy']}/{md['name']}", patch, "application/merge-patch+json")
    return True


def update(name: str, changes: dict) -> dict:
    """Change an instance's settings. Name, kind, volumes and sizes stay as they
    are; only EDITABLE fields can change."""
    d = find(name)
    old = json.loads(d["metadata"].get("annotations", {}).get(tpl.SPEC_ANNOTATION, "{}"))
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"can't change {', '.join(sorted(unknown))}")
    spec = specs.clean({**old, **changes})
    _apply(d, spec)
    return spec


def upgrade_all() -> None:
    """Re-render every instance from its stored spec and patch the ones whose pod
    template changed (new tools image, new templates). Unchanged ones are left
    alone, so a manager restart doesn't restart every browser."""
    for d in managed_deployments():
        md = d["metadata"]
        spec = json.loads(md.get("annotations", {}).get(tpl.SPEC_ANNOTATION, "null") or "null")
        if not spec:
            continue
        if _apply(d, spec):
            print(f"[manager] upgraded {md['name']}", flush=True)


def listing() -> list[dict]:
    sel = urllib.parse.quote("app.kubernetes.io/managed-by=browser-manager")
    pods = (kube.call("GET", f"{kube.PATHS['pods']}?labelSelector={sel}") or {}).get("items", [])
    out = []
    for d in managed_deployments():
        n = d["metadata"]["labels"][tpl.LABEL]
        spec = json.loads(d["metadata"].get("annotations", {}).get(tpl.SPEC_ANNOTATION, "{}"))
        state = "starting"
        for p in (p for p in pods if p["metadata"]["labels"].get(tpl.LABEL) == n):
            cs = p.get("status", {}).get("containerStatuses", [])
            if cs and all(c.get("ready") for c in cs):
                state = "ready"
            elif any((c.get("state", {}).get("waiting") or {}).get("reason") == "CrashLoopBackOff" for c in cs):
                state = "failing"
        full = d["metadata"]["name"]
        cluster = f"http://{full}.{cfg.NS}.svc.cluster.local"
        out.append({"name": n, "kind": spec.get("kind", "browser"), "state": state, "spec": spec,
                    "desktop": f"https://{full}.{cfg.DOMAIN}/" if cfg.DOMAIN else "",
                    "mcp": f"https://{full}.{cfg.DOMAIN}/mcp" if cfg.DOMAIN else "",
                    "files": f"https://{full}.{cfg.DOMAIN}/files/" if cfg.DOMAIN else "",
                    "mcp_cluster": f"{cluster}:8931/mcp",
                    "files_cluster": f"{cluster}:8000/files/"})
    return sorted(out, key=lambda x: x["name"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        print(f"[manager] {self.address_string()} {fmt % a}", flush=True)

    def send(self, code: int, body, ctype: str = "application/json"):
        data = body if isinstance(body, bytes) else (
            body.encode() if isinstance(body, str) else json.dumps(body).encode())
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def guard(self, fn):
        try:
            fn()
        except ValueError as e:
            self.send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001 — surface API errors to the page
            self.send(500, {"error": str(e)})

    def do_GET(self):  # noqa: N802
        if self.path == "/healthz":
            return self.send(200, "ok", "text/plain")
        if self.path.startswith("/api/browsers"):
            return self.guard(lambda: self.send(200, listing()))
        name = "index.html" if self.path in ("/", "") else self.path.removeprefix("/static/")
        f = STATIC / name
        if "/" in name or not f.is_file():
            return self.send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        self.send(200, f.read_bytes(), f"{ctype}; charset=utf-8")

    def do_POST(self):  # noqa: N802
        m = re.match(r"^/api/browsers/([a-z0-9-]+)/restart$", self.path)
        if m:
            return self.guard(lambda: (restart(m.group(1)), self.send(200, {"ok": True})))
        if self.path == "/api/browsers":
            n = int(self.headers.get("Content-Length") or 0)
            raw = json.loads(self.rfile.read(n) or b"{}")
            return self.guard(lambda: self.send(201, create(raw)))
        self.send(404, {"error": "not found"})

    def do_PATCH(self):  # noqa: N802
        m = re.match(r"^/api/browsers/([a-z0-9-]+)$", self.path)
        if not m:
            return self.send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        raw = json.loads(self.rfile.read(n) or b"{}")
        self.guard(lambda: self.send(200, update(m.group(1), raw)))

    def do_DELETE(self):  # noqa: N802
        m = re.match(r"^/api/browsers/([a-z0-9-]+)(\?profile=([01]))?$", self.path)
        if not m:
            return self.send(404, {"error": "not found"})
        self.guard(lambda: (delete(m.group(1), m.group(3) == "1"), self.send(200, {"ok": True})))


def main() -> None:
    try:
        upgrade_all()
    except Exception as e:  # noqa: BLE001 — never keep the page down over this
        print(f"[manager] upgrading instances failed: {e}", flush=True)
    print(f"[manager] serving on :{cfg.PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", cfg.PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
