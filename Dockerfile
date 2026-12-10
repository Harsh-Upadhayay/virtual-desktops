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

ARG PLAYWRIGHT_MCP_VERSION=0.0.86
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-fund --no-audit "@playwright/mcp@${PLAYWRIGHT_MCP_VERSION}" \
 && npm cache clean --force

COPY src/ /app/
ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# uid 1000 = the image's "node" user; numeric so runAsNonRoot can verify it.
USER 1000
EXPOSE 8080
CMD ["python3", "-m", "browsers.manager"]
