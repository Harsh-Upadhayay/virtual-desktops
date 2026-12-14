"""Kubernetes objects for one instance, built from its stored spec.

Every instance is one Deployment (three containers sharing /uploads), one
Service and, when DOMAIN is set, one tailnet-only IngressRoute:

  browser  b-<name>   screen: linuxserver Chromium (:3000)
                      mcp:    Playwright MCP attached over CDP (:8931/mcp)
                      files:  file drop (:8000/files/)
  desktop  d-<name>   screen: linuxserver Webtop, Ubuntu + Selkies (:3000)
                      mcp:    desktop_mcp, Pelorus screen control as MCP (:8931/mcp)
                      files:  file drop (:8000/files/)

The pure functions here take the spec and the tools image and return dicts, so
they are tested without a cluster (tests/test_templates.py).
"""
from __future__ import annotations

import hashlib
import json

from . import config as cfg

LABEL = "browsers.neovara.uk/instance"
SPEC_ANNOTATION = "browsers.neovara.uk/spec"
HASH_ANNOTATION = "browsers.neovara.uk/template-hash"
MANAGED = {"app.kubernetes.io/managed-by": "browser-manager"}
PREFIX = {"browser": "b-", "desktop": "d-"}
VOLUME_SUFFIX = {"browser": "profile", "desktop": "home"}


def full_name(spec: dict) -> str:
    return PREFIX[spec.get("kind", "browser")] + spec["name"]


def meta(name: str, inst: str, **extra) -> dict:
    return {"name": name, "namespace": cfg.NS, "labels": {LABEL: inst, **MANAGED}, **extra}


def small(name: str, image: str, command: list[str], port_name: str, port: int,
          mounts: list[dict], mem_limit: str = "128Mi", **extra) -> dict:
    """One of the light helper containers (mcp, files) from the tools image."""
    return {"name": name, "image": image, "command": command,
            "ports": [{"name": port_name, "containerPort": port}],
            "volumeMounts": mounts,
            "resources": {"requests": {"cpu": "10m", "memory": "32Mi"},
                          "limits": {"cpu": "500m", "memory": mem_limit}},
            **extra}


def files_container(tools: str) -> dict:
    return small("files", tools, ["python3", "-m", "browsers.files"], "files", 8000,
                 [{"name": "uploads", "mountPath": "/uploads"}])


def screen_container(spec: dict) -> dict:
    """The container people and agents see: Chromium or a whole desktop."""
    env = [{"name": "TZ", "value": cfg.TZ}, {"name": "PUID", "value": "1000"},
           {"name": "PGID", "value": "1000"}]
    if spec["kind"] == "desktop":
        image, data, limits = cfg.WEBTOP_IMAGE, "home", {"cpu": "4", "memory": spec.get("memory", "6Gi")}
        requests = {"cpu": "500m", "memory": "1536Mi"}
        # Pelorus: the computer-use API desktop_mcp bridges to MCP. No PASSWORD
        # is set (tailnet-only, by choice), so it needs no token.
        env.append({"name": "PELORUS", "value": "true"})
        if spec.get("shell"):
            # Adds Pelorus' shell tool: agents can run commands (and, with the
            # image's passwordless sudo, install system packages).
            env.append({"name": "SELKIES_COMMAND_ENABLED", "value": "true"})
        if spec.get("packages"):
            # linuxserver's universal-package-install mod: installs these distro
            # packages at every start, since system folders reset on restart.
            env += [{"name": "DOCKER_MODS", "value": "linuxserver/mods:universal-package-install"},
                    {"name": "INSTALL_PACKAGES", "value": "|".join(spec["packages"].split())}]
    else:
        image, data, limits = cfg.CHROMIUM_IMAGE, "profile", {"cpu": "2", "memory": spec.get("memory", "3Gi")}
        requests = {"cpu": "250m", "memory": "1Gi"}
        # DevTools on 127.0.0.1 only: just the mcp container in this pod can
        # drive Chromium. Chrome 136+ refuses the debugging port on its default
        # profile, hence the explicit --user-data-dir.
        flags = ["--remote-debugging-port=9222", "--user-data-dir=/config/profile",
                 "--no-first-run", "--start-maximized"]
        flags += [f for f in [spec.get("chrome_flags", "").strip(), spec.get("start_url", "")] if f]
        env.append({"name": "CHROME_CLI", "value": " ".join(flags)})
    c = {"name": spec["kind"], "image": image, "env": env,
            "ports": [{"name": "desktop", "containerPort": 3000}],
            # Chromium's sandbox needs syscalls the default seccomp profile
            # blocks (linuxserver's documented requirement for both images).
            "securityContext": {"seccompProfile": {"type": "Unconfined"}},
            "volumeMounts": [{"name": data, "mountPath": "/config"},
                             {"name": "shm", "mountPath": "/dev/shm"},
                             {"name": "uploads", "mountPath": "/uploads"}],
            "resources": {"requests": requests, "limits": limits}}
    if spec["kind"] == "browser":
        # Policies for every browser instance (deploy/browser-policies.yaml).
        # BrowserSignin=0: no Chromium-level Google account. Otherwise Chromium
        # adopts a web sign-in as a browser account and, after a restart, clears
        # the Google sign-in cookies, signing every site out.
        c["volumeMounts"].append({"name": "policies", "mountPath": "/etc/chromium/policies/managed",
                                  "readOnly": True})
        # On stop, the image's s6 finish script signals every process at once and
        # waits only 5 s. Ask Chromium alone to quit first and wait for it, so it
        # writes its cookies and session out (Google rotates its sign-in cookies,
        # and a stale copy on disk signs the profile out).
        c["lifecycle"] = {"preStop": {"exec": {"command": ["sh", "-c", CHROMIUM_STOP]}}}
        # The image doesn't relaunch Chromium if it exits (it did once, with the
        # pod still "running"). Restart the container instead; same pod, same
        # host name, so Chromium takes over its own stale profile lock.
        c["livenessProbe"] = {"exec": {"command": ["pgrep", "-f", CHROMIUM]},
                              "initialDelaySeconds": 120, "periodSeconds": 30, "failureThreshold": 4}
    return c


CHROMIUM = "^/usr/lib/chromium/chromium"
CHROMIUM_STOP = (f"pkill -TERM -o -f '{CHROMIUM}' || exit 0; "
                 f"for i in $(seq 40); do pgrep -f '{CHROMIUM}' >/dev/null || exit 0; sleep 0.5; done")
STOP_GRACE = 45


def unlock_container(tools: str) -> dict:
    """Chromium refuses a profile whose SingletonLock names another host, and
    every new pod has a new host name; after any unclean stop it would sit at
    "profile in use" forever. The volume is RWO and the strategy Recreate, so
    no other Chromium can be using it when this runs."""
    return {"name": "unlock", "image": tools,
            "command": ["sh", "-c", "rm -f /config/profile/SingletonLock /config/profile/SingletonSocket "
                                    "/config/profile/SingletonCookie"],
            "volumeMounts": [{"name": "profile", "mountPath": "/config"}],
            "resources": {"requests": {"cpu": "10m", "memory": "16Mi"},
                          "limits": {"cpu": "100m", "memory": "64Mi"}}}


# Ready only when Chromium answers on its DevTools port (127.0.0.1, shared with
# the mcp container): a browser stuck at a dialog doesn't show as ready.
DEVTOOLS_PROBE = {"exec": {"command": [
    "node", "-e", "fetch('http://127.0.0.1:9222/json/version')"
    ".then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]},
    "periodSeconds": 15, "timeoutSeconds": 5, "failureThreshold": 4}


def mcp_container(spec: dict, tools: str) -> dict:
    uploads = [{"name": "uploads", "mountPath": "/uploads"}]
    if spec["kind"] == "desktop":
        return small("mcp", tools, ["python3", "-m", "browsers.desktop_mcp"], "mcp", 8931, [],
                     mem_limit="256Mi")
    args = ["--cdp-endpoint", "http://127.0.0.1:9222", "--port", "8931", "--host", "0.0.0.0",
            # Reached through Traefik and cluster DNS, so the Host header is never
            # localhost; the tailnet is the access boundary (no login, by choice).
            "--allowed-hosts", "*",
            # One shared context: every client sees the same signed-in tabs.
            "--shared-browser-context",
            # Remote clients send their own (non-existent here) workspace roots;
            # without this, uploads from /uploads would be refused.
            "--allow-unrestricted-file-access",
            "--output-dir", "/uploads/out", "--file-paths", "absolute"]
    c = small("mcp", tools, ["playwright-mcp", *args], "mcp", 8931, uploads,
              mem_limit="768Mi", workingDir="/uploads")
    c["resources"] = {"requests": {"cpu": "50m", "memory": "128Mi"},
                      "limits": {"cpu": "1", "memory": "768Mi"}}
    c["readinessProbe"] = DEVTOOLS_PROBE
    return c


def build(spec: dict, tools: str) -> dict:
    """All objects for one instance, keyed deploy / svc / route / pvc."""
    spec = {**spec, "kind": spec.get("kind", "browser")}
    n, full, kind = spec["name"], full_name(spec), spec["kind"]
    data = VOLUME_SUFFIX[kind]
    pod = {
        "terminationGracePeriodSeconds": STOP_GRACE,
        "containers": [screen_container(spec), mcp_container(spec, tools), files_container(tools)],
        "volumes": [
            ({"name": data, "persistentVolumeClaim": {"claimName": f"{full}-{data}"}}
             if spec.get("persistent") else {"name": data, "emptyDir": {}}),
            {"name": "shm", "emptyDir": {"medium": "Memory",
                                         "sizeLimit": "2Gi" if kind == "desktop" else "1Gi"}},
            {"name": "uploads", "emptyDir": {"sizeLimit": f"{spec.get('uploads_gi', 20)}Gi"}},
        ],
    }
    if kind == "browser":
        pod["initContainers"] = [unlock_container(tools)]
        pod["volumes"].append({"name": "policies", "configMap": {"name": "browser-policies", "optional": True}})
    if spec.get("node"):
        pod["nodeSelector"] = {"kubernetes.io/hostname": spec["node"]}
    sel = {LABEL: n}
    template = {"metadata": {"labels": {**sel, **MANAGED}}, "spec": pod}
    objs = {
        "deploy": {"apiVersion": "apps/v1", "kind": "Deployment",
                   "metadata": meta(full, n, annotations={SPEC_ANNOTATION: json.dumps(spec),
                                                          HASH_ANNOTATION: template_hash(template)}),
                   "spec": {"replicas": 1, "strategy": {"type": "Recreate"},
                            "selector": {"matchLabels": sel}, "template": template}},
        "svc": {"apiVersion": "v1", "kind": "Service", "metadata": meta(full, n),
                "spec": {"type": "ClusterIP", "selector": sel, "ports": [
                    {"name": "desktop", "port": 80, "targetPort": "desktop"},
                    {"name": "mcp", "port": 8931, "targetPort": "mcp"},
                    {"name": "files", "port": 8000, "targetPort": "files"}]}},
    }
    if cfg.DOMAIN:
        host = f"Host(`{full}.{cfg.DOMAIN}`)"
        # Same shape as every internal route in homelab-k8s: websecure, an *.in
        # name, the default TLSStore wildcard cert, reachable only on the tailnet.
        objs["route"] = {"apiVersion": "traefik.io/v1alpha1", "kind": "IngressRoute", "metadata": meta(full, n),
                         "spec": {"entryPoints": ["websecure"], "tls": {}, "routes": [
                             {"match": f"{host} && PathPrefix(`/mcp`)", "kind": "Rule",
                              "services": [{"name": full, "port": 8931}]},
                             {"match": f"{host} && PathPrefix(`/files`)", "kind": "Rule",
                              "services": [{"name": full, "port": 8000}]},
                             {"match": host, "kind": "Rule", "services": [{"name": full, "port": 80}]}]}}
    if spec.get("persistent"):
        size = spec.get("home_gi", 20) if kind == "desktop" else spec.get("profile_gi", 5)
        objs["pvc"] = {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": meta(f"{full}-{data}", n),
                       "spec": {"accessModes": ["ReadWriteOnce"], "storageClassName": cfg.STORAGE_CLASS,
                                "resources": {"requests": {"storage": f"{size}Gi"}}}}
    return objs


def template_hash(template: dict) -> str:
    return hashlib.sha256(json.dumps(template, sort_keys=True).encode()).hexdigest()[:16]
