# One image for everything this project runs itself:
#   manager      python3 -m browsers.manager      (the page and API)
#   files        python3 -m browsers.files        (each instance's file drop)
#   desktop mcp  python3 -m browsers.desktop_mcp  (each desktop's screen-control MCP)
#   browser mcp  playwright-mcp ...               (each browser's Playwright MCP)
# The screens themselves (Chromium, Webtop) are linuxserver's images, used as is.
#
# Node base because Playwright MCP is a Node package; Python comes from Debian.
# Playwright MCP attaches to the instance's Chromium over CDP, so no browser
# binaries are downloaded into this image.
FROM node:22.23.4-bookworm-slim

# The last step: Playwright treats a browser reached over CDP as remote unless told it is
# local, and then streams uploads through the protocol with a 50 MB cap.
# Here Chromium and Playwright MCP share /uploads at the same path in one pod,
# so passing the path is correct and has no size cap. Playwright MCP has no
# option for this, so mark its CDP connection local. The grep fails the build
# if a new Playwright version changes this code, instead of silently
# bringing the cap back.
ARG PLAYWRIGHT_MCP_VERSION=0.0.86
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-fund --no-audit "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}" \
 && npm cache clean --force \
 && f="$(grep -rl 'async function createCDPBrowser' /usr/local/lib/node_modules/@playwright/mcp/node_modules/playwright-core/lib/coreBundle.js /usr/local/lib/node_modules/playwright-core/lib/coreBundle.js 2>/dev/null | head -1)" \
 && test -n "$f" \
 && sed -i '/async function createCDPBrowser/,/^}/ s/noDefaults: true,/noDefaults: true, isLocal: true,/' "$f" \
 && grep -A8 'async function createCDPBrowser' "$f" | grep -q 'isLocal: true'

COPY src/ /app/
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# uid 1000 = the image's "node" user; numeric so runAsNonRoot can verify it.
USER 1000
EXPOSE 8080
CMD ["python3", "-m", "browsers.manager"]
