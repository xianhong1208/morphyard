#!/usr/bin/env bash
# End-to-end check of a built Docker image, used by CI and by the publish workflow:
#
#   docker build -t morphyard:ci . && bash scripts/docker_smoke.sh morphyard:ci
#
# Starts the image without authentication on port 5056 (where scripts/mcp_smoke.py expects it), then checks that it
# installs nothing at start, that every conversion route works with the image's own engines and fonts, and that a
# real MCP client can use the tools. The container is removed on exit, after its log is printed.
set -euo pipefail

IMAGE="${1:?usage: docker_smoke.sh <image>}"
NAME=morphyard-smoke

docker run -d --name "$NAME" -p 5056:5056 \
  -e AUTH_ENABLED=false -e SERVER_PORT=5056 -e MORPHYARD_REVOCATION_ENABLED=false \
  -e MORPHYARD_BASE_URL=http://127.0.0.1:5056 \
  "$IMAGE" > /dev/null
trap 'echo "--- server log"; docker logs "$NAME" 2>&1 | tail -200; docker rm -f "$NAME" > /dev/null' EXIT

for _ in $(seq 1 60); do curl -sf http://127.0.0.1:5056/health > /dev/null && break; sleep 2; done
curl -sf http://127.0.0.1:5056/health; echo

if docker logs "$NAME" 2>&1 | grep -E "Installed [0-9]+ package|Downloading "; then
  echo "uv synced at container start"; exit 1
fi

# The licence texts the README points at ship with the engines
docker exec "$NAME" ls /usr/share/doc/{libreoffice-writer,pandoc,poppler-utils,tesseract-ocr,fonts-noto-cjk}/copyright

docker exec "$NAME" uv run --no-sync python scripts/sweep_routes.py --strict
docker exec "$NAME" uv run --no-sync python scripts/mcp_smoke.py
