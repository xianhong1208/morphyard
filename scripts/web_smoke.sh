#!/usr/bin/env bash
# The web app of a server without sign-in, over HTTP as a browser uses it: waits for the server, uploads a web page,
# converts it to PDF (LibreOffice), downloads the PDF, and checks that a foreign host name is refused.
#
#   bash scripts/web_smoke.sh http://127.0.0.1:5055
set -euo pipefail

BASE="${1:?usage: web_smoke.sh <address>}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
fail() { echo "$1"; exit 1; }
api() { curl -sf -b "$work/cookies" -c "$work/cookies" -H "X-Morphyard-Web: 1" "$@"; }
field() { grep -oE "\"$1\": ?\"[^\"]+\"" | head -1 | sed -E 's/.*"([^"]+)"$/\1/'; }

for _ in $(seq 1 60); do curl -sf -o /dev/null "$BASE/health" && break; sleep 2; done
curl -sf "$BASE/" | grep -q '<div id="root"' || fail "$BASE/ is not the web app's page"

file="$(echo '<h1>Quick start</h1><p>It works.</p>' | api -H "X-File-Name: hello.html" --data-binary @- "$BASE/api/web/files" | field file_id)"
job="$(api -H "Content-Type: application/json" "$BASE/api/web/jobs" \
  -d "{\"tool\": \"convert_document\", \"options\": {\"target_format\": \"pdf\", \"output_name\": \"hello\"}, \"files\": [\"$file\"]}" | field job_id)"
for _ in 1 2 3 4 5 6; do
  answer="$(api "$BASE/api/web/jobs/$job?wait=20")"
  status="$(field status <<< "$answer")"
  [ "$status" = queued ] || [ "$status" = running ] || break
done
[ "$status" = completed ] || fail "the conversion did not finish: $answer"
api -o "$work/hello.pdf" "$BASE$(field download <<< "$answer")"
[ "$(head -c 5 "$work/hello.pdf")" = "%PDF-" ] || fail "the result is not a PDF"

code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: evil.example" "$BASE/")"
[ "$code" = 421 ] || fail "a foreign host name got $code instead of 421"
echo "web app: converted a file and refused a foreign host name"
