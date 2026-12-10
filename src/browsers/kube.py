"""Minimal Kubernetes API client: urllib plus the pod's ServiceAccount token."""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request

from .config import NS

API = "https://kubernetes.default.svc"
SA = "/var/run/secrets/kubernetes.io/serviceaccount"

PATHS = {
    "pvc": f"/api/v1/namespaces/{NS}/persistentvolumeclaims",
    "deploy": f"/apis/apps/v1/namespaces/{NS}/deployments",
    "svc": f"/api/v1/namespaces/{NS}/services",
    "route": f"/apis/traefik.io/v1alpha1/namespaces/{NS}/ingressroutes",
    "pods": f"/api/v1/namespaces/{NS}/pods",
}


def call(method: str, path: str, body=None, ctype: str = "application/json"):
    """One API call. GET/DELETE of something missing returns None; other errors raise."""
    with open(f"{SA}/token") as f:
        token = f.read().strip()
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Content-Type", ctype)
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code == 404 and method in ("GET", "DELETE"):
            return None
        raise RuntimeError(f"{method} {path}: {e.code} {e.read()[:300].decode('utf-8', 'replace')}")
