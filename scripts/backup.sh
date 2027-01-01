#!/usr/bin/env bash
# Backup do Goofish BR: lista/watchlist, catálogo de vendedores, configuração de IA (sem expor em log),
# cache de busca e cookies (se existirem). Uso: ./scripts/backup.sh [destino.tar.gz]
set -euo pipefail
DEST="${1:-$HOME/goofish-br-backups/goofish-br-$(date +%Y%m%d-%H%M%S).tar.gz}"
mkdir -p "$(dirname "$DEST")"
FILES=()
for p in \
  "$HOME/.cache/goofish-br/sellers_catalog.json" \
  "$HOME/.cache/goofish-br/search_cache.json" \
  "$HOME/.cache/goofish-br/watch_alerts.json" \
  "$HOME/.config/goofish-br/ai.json" \
  "$HOME/.config/goofish-br/ai_usage.json" \
  "$HOME/.config/goofish-br/cookies.json"; do
  [ -f "$p" ] && FILES+=("$p")
done
# watchlist/lista ficam no navegador (localStorage) e são exportáveis em "Minha lista → Exportar backup"
if [ "${#FILES[@]}" -eq 0 ]; then
  echo "Nenhum arquivo de dados encontrado em ~/.cache/goofish-br ou ~/.config/goofish-br."
  exit 0
fi
chmod 600 "$DEST" 2>/dev/null || true
tar -czf "$DEST" -C / "${FILES[@]#/}"
chmod 600 "$DEST"
echo "Backup criado: $DEST"
echo "Arquivos: ${#FILES[@]} (contém dados sensíveis — mantenha o arquivo privado)"
