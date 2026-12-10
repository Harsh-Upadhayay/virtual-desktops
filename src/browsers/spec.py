"""Validate what the page sends into a stored instance spec.

The spec is kept as an annotation on the instance's Deployment and is the only
record of it, so everything the templates use must pass through here.
"""
from __future__ import annotations

import re
import time

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,20}[a-z0-9]$")
URL_RE = re.compile(r"^https?://\S+$")
FLAGS_RE = re.compile(r"^(--[a-z0-9-]+(=[^\s'\"]+)?\s*)+$")
NODE_RE = re.compile(r"^[a-z0-9-]+$")
MEM_RE = re.compile(r"^\d+(Mi|Gi)$")
PKGS_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]*( [a-z0-9][a-z0-9.+-]*)*$")


def clean(raw: dict) -> dict:
    name = str(raw.get("name", "")).strip().lower()
    if not NAME_RE.match(name):
        raise ValueError("name: 3–22 characters, lowercase letters, digits and dashes")
    kind = "desktop" if raw.get("kind") == "desktop" else "browser"
    url = str(raw.get("start_url") or "").strip()
    if url and not URL_RE.match(url):
        raise ValueError("start URL must start with http:// or https://")
    flags = str(raw.get("chrome_flags") or "").strip()
    if flags and not FLAGS_RE.match(flags):
        raise ValueError("Chrome flags must be --flag or --flag=value, space separated")
    node = str(raw.get("node") or "").strip()
    if node and not NODE_RE.match(node):
        raise ValueError("node name is invalid")
    mem = str(raw.get("memory") or ("6Gi" if kind == "desktop" else "3Gi"))
    if not MEM_RE.match(mem):
        raise ValueError("memory must look like 3Gi")
    pkgs = " ".join(str(raw.get("packages") or "").replace(",", " ").split())
    if pkgs and not PKGS_RE.match(pkgs):
        raise ValueError("packages: distro package names separated by spaces")
    desktop = kind == "desktop"
    return {"name": name, "kind": kind,
            "shell": desktop and bool(raw.get("shell", True)),
            "packages": pkgs if desktop else "",
            "persistent": bool(raw.get("persistent", True)),
            "start_url": "" if desktop else url,
            "chrome_flags": "" if desktop else flags,
            "node": node, "memory": mem,
            "home_gi": int(raw.get("home_gi") or 20), "profile_gi": int(raw.get("profile_gi") or 5),
            "uploads_gi": int(raw.get("uploads_gi") or 20),
            "created": str(raw.get("created") or time.strftime("%Y-%m-%d %H:%M"))}
