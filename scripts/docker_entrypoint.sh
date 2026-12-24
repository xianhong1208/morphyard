#!/bin/sh
# Entry point of the Docker image: run the server as the user "morphyard" (uid 10001), not as root.
#
# The container starts as root only to hand over the two folders the server writes to. Images up to 1.5.0 ran as root,
# so an existing data volume belongs to root; a bind mount belongs to whoever made it. Started with another user
# (docker run --user, Kubernetes runAsUser), it changes nothing: that user must be able to write to both folders.
set -eu

if [ "$(id -u)" = 0 ]; then
  data="${MORPHYARD_DATA_DIR:-/app/data}"
  mkdir -p "$data" /app/logs
  # -h: change a symbolic link itself, never the file it points to
  find "$data" /app/logs ! -user morphyard -exec chown -h morphyard:morphyard {} + ||
    echo "Could not hand $data and /app/logs to the user morphyard (uid 10001)" >&2
  export HOME=/home/morphyard
  set -- setpriv --reuid=morphyard --regid=morphyard --init-groups "$@"
fi
exec "$@"
