#!/usr/bin/env bash
# End-to-end check of a built Docker image, used by CI and by the publish workflow:
#
#   docker build -t morphyard:ci . && bash scripts/docker_smoke.sh morphyard:ci
#
# Starts the image without authentication on port 5056 (where scripts/mcp_smoke.py expects it), on a data volume left
# by a server that ran as root (as images up to 1.5.0 did). Then checks that the server does not run as root and kept
# that volume's signing key, that it installs nothing at start, that every conversion route works with the image's own
# engines and fonts, and that a real MCP client can use the tools. The image must also start with --user and no
# capabilities. Last, the README's quick start command, as written there, must give a web app that converts a file.
# The containers and volumes are removed on exit, after the main container's log is printed.
#
# The quick start uses port 5055 and the names "morphyard" and "morphyard-data": on a computer that already has them,
# the check stops and changes nothing of theirs.
set -euo pipefail

IMAGE="${1:?usage: docker_smoke.sh <image>}"
NAME=morphyard-smoke
ENVS=(-e AUTH_ENABLED=false -e SERVER_PORT=5056 -e MORPHYARD_REVOCATION_ENABLED=false
      -e MORPHYARD_BASE_URL=http://127.0.0.1:5056)

quick=
cleanup() {
  echo "--- server log"; docker logs "$NAME" 2>&1 | tail -200
  docker rm -f "$NAME" "$NAME-old" "$NAME-user" > /dev/null 2>&1 || true
  docker volume rm "$NAME-data" "$NAME-user-data" > /dev/null 2>&1 || true
  if [ -n "$quick" ]; then
    docker logs morphyard 2>&1 | tail -50
    docker rm -f morphyard > /dev/null 2>&1 || true
    docker volume rm morphyard-data > /dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

healthy() {  # healthy <container>: wait until its server answers from inside
  for _ in $(seq 1 60); do
    docker exec "$1" .venv/bin/python -c \
      'import urllib.request as u; print(u.urlopen("http://127.0.0.1:5056/health", timeout=2).read().decode())' \
      2> /dev/null && return
    sleep 2
  done
  echo "$1 did not become healthy"; docker logs "$1" 2>&1 | tail -50; return 1
}
key() { docker exec "$1" sha256sum /app/data/.signing_key; }
fail() { echo "$1"; exit 1; }

# The volume as an image that ran as root leaves it
docker run -d --name "$NAME-old" --entrypoint .venv/bin/python -v "$NAME-data:/app/data" "${ENVS[@]}" "$IMAGE" \
  main.py --config config/config.yaml > /dev/null
healthy "$NAME-old"
[ "$(docker exec "$NAME-old" stat -c %U /app/data/.signing_key)" = root ] || fail "the old volume is not root's"
old_key="$(key "$NAME-old")"
docker rm -f "$NAME-old" > /dev/null

docker run -d --name "$NAME" -p 5056:5056 -v "$NAME-data:/app/data" "${ENVS[@]}" "$IMAGE" > /dev/null
healthy "$NAME"
curl -sf http://127.0.0.1:5056/health; echo

# The web app's page and its script are in the image
page="$(curl -sf http://127.0.0.1:5056/)"
script="$(grep -oE '/assets/[^"]+\.js' <<< "$page")" || fail "/ is not the web app's page"
curl -sf -o /dev/null "http://127.0.0.1:5056$script" || fail "the web app's script is missing"

[ "$(docker exec "$NAME" stat -c %U /proc/1)" = morphyard ] || fail "the server does not run as morphyard"
[ -z "$(docker exec "$NAME" find /app/data /app/logs ! -user morphyard)" ] || fail "files of another user are left"
[ "$(key "$NAME")" = "$old_key" ] || fail "the signing key of the old volume was replaced"

if docker logs "$NAME" 2>&1 | grep -E "Installed [0-9]+ package|Downloading "; then
  echo "uv synced at container start"; exit 1
fi

# The licence texts the README points at ship with the engines
docker exec "$NAME" ls /usr/share/doc/{libreoffice-writer,pandoc,poppler-utils,tesseract-ocr,fonts-noto-cjk}/copyright

# As the server's user: the engines must work without root
docker exec -u morphyard "$NAME" .venv/bin/python scripts/sweep_routes.py --strict
docker exec -u morphyard "$NAME" .venv/bin/python scripts/mcp_smoke.py

# Never root, not even at start (Kubernetes runAsNonRoot), on a new volume
docker run -d --name "$NAME-user" --user 10001:10001 --cap-drop ALL -v "$NAME-user-data:/app/data" "${ENVS[@]}" \
  "$IMAGE" > /dev/null
healthy "$NAME-user"

# The quick start: the first command of the README, with this image instead of the published one
command="$(awk '/^## Quick start/ {on=1} on && /^```$/ {exit} on && run {print} on && /^```bash/ {run=1}' README.md)"
[[ "$command" == "docker run "*" tonyhuang1101/morphyard:latest" ]] || fail "no quick start command in README.md"
! docker container inspect morphyard > /dev/null 2>&1 || fail "there already is a container named morphyard"
! docker volume inspect morphyard-data > /dev/null 2>&1 || fail "there already is a volume named morphyard-data"
quick=yes
bash -c "${command/tonyhuang1101\/morphyard:latest/$IMAGE}" > /dev/null
bash scripts/web_smoke.sh http://127.0.0.1:5055
