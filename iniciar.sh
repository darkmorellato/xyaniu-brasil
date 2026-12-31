#!/usr/bin/env bash
# Inicia o Goofish BR e abre no navegador.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8787}"
HOST="${HOST:-127.0.0.1}"

if ! curl -s -o /dev/null "http://${HOST}:${PORT}/"; then
  nohup python3 server.py --host "${HOST}" --port "${PORT}" > /tmp/goofish_br.log 2>&1 &
  for _ in $(seq 1 30); do
    curl -s -o /dev/null "http://${HOST}:${PORT}/" && break
    sleep 0.2
  done
fi

URL="http://${HOST}:${PORT}/"
echo "Goofish BR rodando em ${URL}"
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
  xdg-open "${URL}" >/dev/null 2>&1 &
fi
