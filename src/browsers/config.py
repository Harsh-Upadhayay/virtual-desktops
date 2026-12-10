"""Settings, all from the environment so the manifests own them."""
import os

NS = os.environ.get("NAMESPACE", "browsers")
# Instances are served at <b|d>-<name>.<DOMAIN>. Leave empty to skip creating
# IngressRoutes (in-cluster use only).
DOMAIN = os.environ.get("DOMAIN", "in.neovara.uk")
CHROMIUM_IMAGE = os.environ.get("CHROMIUM_IMAGE", "lscr.io/linuxserver/chromium:075b0b99-ls64")
# Webtop's default flavour: Ubuntu with the Selkies window manager, the one Pelorus
# can read window positions from (on XFCE/KDE flavours it falls back to screenshots).
WEBTOP_IMAGE = os.environ.get("WEBTOP_IMAGE", "lscr.io/linuxserver/webtop:6846b674-ls329")
# This project's own image (files, desktop_mcp and Playwright MCP live in it).
# Empty means "whatever image the manager itself runs", read from its own pod,
# so one tag bump in the manifests upgrades every instance.
TOOLS_IMAGE = os.environ.get("TOOLS_IMAGE", "")
STORAGE_CLASS = os.environ.get("STORAGE_CLASS", "longhorn-replicated")
TZ = os.environ.get("TZ", "Asia/Tokyo")
PORT = int(os.environ.get("PORT", "8080"))
