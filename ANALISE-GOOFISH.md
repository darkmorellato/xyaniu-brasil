# Análise do goofish.com → melhorias no app

Data: 20/12/2026 · Fontes: HTML/CSS/JS públicos do `www.goofish.com`
(`g.alicdn.com/idle-pc/xy-site/0.0.192/js/p_item-index.js`, `p_search-index.js`,
`p_im-index.js`, `main.js`), respostas do gateway `h5api.m.goofish.com` (mtop) e
observação do comportamento logado/anônimo. Nada de credenciais ou dados privados.

## 1. Como o site original funciona

| Área | O que o Goofish faz | API/observação |
|---|---|---|
| Busca | Grid de 4 colunas (cartão ~240px), título em 2 linhas, preço `¥`, vendedor, cidade, tags | `mtop.taobao.idlemtopsearch.pc.search` (exige login; anônimo cai no Hubbuy) |
| Ordenação | Relevância, preço ↑/↓, atualizados há pouco (`modify`), baixou o preço (`reduce`), crédito do vendedor (`credit`) | `sortField`/`sortValue` |
| Filtros | Preço, condição, publicação (3/7/14 dias), frete grátis, particular, verificação, loja destaque, inspecionado, Global/HK | `propValueStr.searchFilter` |
| Contagem | “X anúncios” (satura em 800.000) | `idle.filter.hitnum.pc.get` |
| Sugestões | Autocomplete do que está sendo digitado | `idlemtopsearch.pc.search.suggest` |
| Feed/categorias | “Pra você”, categorias com carrosséis, banners | `idlehome.home.webpc.feed` (pág. 1 anônima), `gaia…index.get` |
| Anúncio | Galeria com miniaturas/setas, vídeo, preço, descrição, vendedor (avatar, cidade, crédito), “Quero”, similares | `idle.pc.detail` → `itemDetailDO.itemDO.imageInfos`, `sellerDO`; `recommend.list` |
| IM | Chat com vendedor em página própria (`/im?itemId=…&peerUserId=…`), mensagens, cartões de anúncio | `p_im-index.js`: SDK IMPaaS/ACCS + APIs `idlemessage.*` |
| Layout | Cabeçalho amarelo `#FFE60F`, painel branco de 1040px, cantos 20px, preço `#FF4400` | CSS público |

## 2. O que já existia no projeto

Visual fiel (cores/medidas do site), busca PT/EN→ZH, filtros, alertas em português,
calculadora de imposto, “Minha lista”, colar link, contagem oficial, sugestões,
feed, similares, galeria e mensagem (detalhe/IM exigem login).

## 3. O que foi implementado nesta rodada

1. **Exibição em lista com 12 / 24 / 36 / 48 por página** (+ paginação real)
   - Seletor “Por página” no filtro, persistido no navegador.
   - Paginação `‹ Anterior · 1 … N · Próxima ›` com página atual, contagem e indicação
     de “Página X · N por página”; páginas recarregam o grid (substituem, não acumulam).
   - Abas da home também respeitam o tamanho escolhido.
   - Backend já aceitava `limit` até 60; nenhuma mudança necessária na API de busca.
2. **Auto tradutor ZH → PT dos anúncios**
   - Novo `auto_tradutor.py`: endpoint gratuito do Google Translate em lote
     (`translate_a/t`, sem chave), cache em disco (`~/.cache/goofish-br/translations.json`),
     fila em lotes de 20 textos, fallback individual e glossário Xianyu
     (`国行` → “versão chinesa (国行)”, `99新` → “99% novo(a)”, “novo e fechado” → “novo e lacrado”…).
   - Nova rota `GET/POST /api/translate` (1 ou até 40 textos, ZH↔PT/EN).
   - No frontend: checkbox **“Traduzir anúncios (PT)”** (padrão ligado, salvo no navegador).
     Os títulos dos cards (busca, feed, abas e similares) são traduzidos automaticamente
     em lote com cache local (localStorage) + cache do servidor; o título original fica no
     `title` (tooltip) e a tradução é aplicada sem travar a renderização (erro de rede
     mantém o original). O modal mostra o título original e a tradução em destaque.
   - **Tradutor PT → 中文 no painel de mensagem**: botão “PT → 中文” traduz o texto
     antes de enviar ao vendedor.
3. **Relatório de análise** (este arquivo) com matriz de recursos e próximos passos.

## 4. Especialistas — avaliação por área

- **UX/Frontend (Goofish-like):** grid de 4 colunas mantido; paginação e seletor de
  itens por página ficam na barra de filtros, sem deslocar o layout; tradução aplicada
  no próprio título com tooltip do original e `mark` de busca preservado; controles
  acessíveis (`aria-label`, `select` nativo, botões com foco) e responsivos (2 colunas
  no mobile, botões de paginação compactos, `page-info` em linha própria).
- **Backend/Performance:** tradução desacoplada da busca (não atrasa `/api/search`),
  cache em dois níveis (memória/localStorage no browser + disco no servidor), lotes de
  20, timeout e fallback; requisições de tradução disparadas só depois do render.
- **Confiabilidade:** se o provedor de tradução falhar, os anúncios continuam em chinês
  sem erro visível; cache evita repetir chamadas; `/api/translate` valida tamanho
  (máx. ~20 mil caracteres) e rejeita lote vazio; nenhum recurso novo exige login.
- **Segurança/Privacidade:** nenhum dado sai do `localhost` além do texto enviado ao
  endpoint público do Google Translate; cookies do Goofish continuam só locais;
  `tests` não usam rede.
- **Testes:** suíte offline foi de 22 para 26 testes (glossário, lote/cache, texto vazio,
  GET/POST de `/api/translate`, além de busca/link/filtros já existentes) — todos OK.

## 5. Próximos passos sugeridos (não implementados)

- Busca por imagem (upload → `idlemtopsearch.pc.search` com imagem).
- Perfil público do vendedor (`/personal?userId=…`) e “outros anúncios” (exige login).
- Notificações de resposta do vendedor no IM (requer conexão ACCS/sessão longa).
- Histórico de preço/“baixou de preço” local para anúncios salvos.
- Tradução também das tags de condição e das perguntas prontas (já em PT).
- PWA/offline shell e exportação/importação da lista.
- Cache de páginas de busca para voltar sem refetch (hoje já existe `PAGE_CACHE` no servidor).
