#!/usr/bin/env bash
# Instala o Goofish BR como serviço systemd de usuário (inicia com o login, reinicia se cair).
# Uso: ./scripts/instalar-servico.sh [--remover]
set -euo pipefail
cd "$(dirname "$0")/.."
PROJ="$(pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/goofish-br.service"

if [ "${1:-}" = "--remover" ]; then
  systemctl --user disable --now goofish-br.service 2>/dev/null || true
  rm -f "$UNIT"
  systemctl --user daemon-reload 2>/dev/null || true
  echo "Serviço goofish-br removido."
  exit 0
fi

mkdir -p "$UNIT_DIR"
sed "s#%h/Projects/goofish-br#$PROJ#g" scripts/goofish-br.service > "$UNIT"
systemctl --user daemon-reload 2>/dev/null || true
# para o servidor manual antigo, se estiver rodando na mesma porta
if [ -f /tmp/goofish_br.pid ]; then
  kill "$(cat /tmp/goofish_br.pid)" 2>/dev/null || true
  rm -f /tmp/goofish_br.pid
fi
systemctl --user enable --now goofish-br.service 2>/dev/null || {
  echo "systemd --user não disponível neste ambiente; unidade criada em $UNIT"
  exit 0
}
sleep 1
systemctl --user --no-pager status goofish-br.service | head -12 || true
echo "Goofish BR rodando como serviço em http://127.0.0.1:8787"
