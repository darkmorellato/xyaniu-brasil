# 闲鱼 BR — comprar no Xianyu/Goofish pelo Brasil

App web local, com o visual do goofish.com, para buscar no Xianyu, avaliar o anúncio,
estimar o custo no Brasil e levar o link para o CSSBuy.

## Rodar

```bash
cd ~/Projects/goofish-br
./iniciar.sh            # ou: python3 server.py --port 8787
```

Abra http://127.0.0.1:8787. Requer Python 3 com `requests` e `~/buscar_goofish.py`
(ou `BUSCAR_GOOFISH=/caminho`).

## O que faz

- **Busca** em português (categorias comuns viram chinês), em chinês ou em inglês.
- **Filtros como os do site:** preço, estado, frete grátis, novo, Global / HK, ocultar iscas e aluguel.
- **Leitura do anúncio:** alertas em português (bloqueio de operadora, MDM, trava de conta, água,
  conserto, tela trocada, sinal, aluguel, preço muito baixo). São palavras-chave no título: a falta
  de alerta **não garante** que o aparelho esteja bom.
- **Colar link:** código, link do Goofish, do CSSBuy ou o `m.tb.cn` do app viram link do CSSBuy.
  A busca do topo também aceita link.
- **Calculadora:** produto + frete + Imposto de Importação de 60% + ICMS (compra por
  redirecionador, fora do Remessa Conforme). Frete internacional e taxa do agente são informados por você.
- **Recado em chinês** para colar na observação do pedido no CSSBuy.
- **Minha lista:** salvar, copiar todos os links, baixar CSV.
- **Rapidez:** prefetch da próxima página (servidor) e das abas, cache de busca no cliente (90 s), cache em disco do Hubbuy com stale-while-revalidate, miniaturas via proxy local e tradução em lotes paralelos.
- **Detalhes de UX:** atalho `/` para buscar, foco restaurado ao fechar modal, `limite` na URL (12/24/36/48), condição em português (“99% novo”), botão “Copiar título em PT”.
- **Similares** no detalhe de cada anúncio.
- **Lista com 12 / 24 / 36 / 48 anúncios por página** e paginação (`‹ 1 2 3 ›`), com a escolha salva no navegador.
- **Auto tradutor ZH → PT** dos títulos (cards, feed, similares) e do anúncio no modal, com cache local/servidor e glossário do Xianyu (`国行`, `99新`…). Pode ser desligado pelo checkbox “Traduzir anúncios (PT)”.
- **Tradutor PT → 中文** no painel de mensagem antes de enviar ao vendedor.
- **Galeria de fotos do anúncio (sem login):** miniaturas, setas, contador, teclado (←/→), **swipe no celular**, lightbox com zoom e prefetch ao passar o mouse. Usa o detalhe público `mtop.taobao.idle.awesome.detail` (`itemDO.imageInfos` / `b2cDetailImageInfos`) com fallback automático para `mtop.taobao.idle.item.info` (também traz `imageInfos`) quando há rate-limit (RGV587).
- **Falar com o vendedor:** painel com atalhos de mensagem em chinês, botão **Enviar pelo Goofish**
  (`POST /api/message` → `goofish_im.js` via Chromium/Playwright, exige cookies de login) e
  **Abrir conversa ↗** (deep link oficial `goofish.com/im?itemId=...&peerUserId=...`, funciona no
  seu navegador já logado mesmo sem os cookies no app).

Regras de imposto e câmbio mudam; confira antes de pagar. Celular sem homologação da Anatel
pode ser retido na chegada.

## Com e sem login

| | Sem login | Com login no Xianyu |
|---|---|---|
| Busca | Hubbuy | Goofish oficial |
| Similares | variações do modelo (Hubbuy) | recomendação oficial |
| Feed, contagem, sugestões | Goofish oficial | Goofish oficial |
| Baixou o preço, publicação, vendedor particular, verificação, loja destaque, inspecionado | desativados | ativos |

Login: `node goofish_login.js` (abre um Chromium; os cookies ficam em
`~/.config/goofish-br/cookies.json`). Se o Goofish falhar, o app volta ao Hubbuy sozinho.
**A busca logada ainda não foi testada com uma conta real**; a montagem dos filtros segue o
JavaScript do site e a leitura das respostas pode precisar de ajuste.

Variáveis: `GOOFISH_COOKIES`, `GOOFISH_PROXY`, `GOOFISH_BROWSER=1` (chamadas pelo Chromium),
`GOOFISH_FORCE_DIRECT=1`.


## Vendedores do Goofish + catálogo local (sem login)

O Goofish expõe **perfil e anúncios de qualquer vendedor sem pedir login** (os endpoints de
vendedor não passam pelo risco RGV587 da busca). O app usa isso na aba **🏪 Vendedores**:

- **Adicionar vendedor** por link `goofish.com/personal?userId=…`, link de anúncio ou ID numérico.
  O perfil (nome, avatar, bio, seguidores, avaliações, nota de confiabilidade) e os anúncios são
  baixados direto do `goofish.com`.
- **Ver anúncios ao vivo** com paginação (20 por página; o Goofish libera até **50 páginas = 1.000
  anúncios** por vendedor/grupo sem login) e filtro pelos **grupos/coleções** do vendedor (ex.:
  “鱼竿”, “在售”, “已售出”).
- **Importar para o catálogo local**: guarda os anúncios em `~/.cache/goofish-br/sellers_catalog.json`
  para **buscar em todos os vendedores importados** por texto (PT/EN/中文 no título), preço,
  vendedor e ordenação — e o catálogo também aparece no app offline.
- **Sincronizar mais**: baixa +100 anúncios por clique (ou recalcula do zero) até o limite de 50
  páginas; o progresso fica salvo por vendedor.
- No modal de qualquer anúncio, os botões **“🏪 Ver catálogo completo do vendedor”** e
  **“＋ Importar p/ catálogo local”** fazem o mesmo a partir do `seller_id` do anúncio.

### O que funciona direto no Goofish sem conta

| Recurso | Sem login | Observação |
|---|---|---|
| Perfil do vendedor | ✅ | `mtop.idle.web.user.page.head` |
| Anúncios do vendedor (paginado + grupos) | ✅ | `mtop.idle.web.xyh.item.list` (máx. 20/página, 50 páginas/grupo) |
| Feed da home | ✅ página 1 | página 2+ pede login |
| Contagem e sugestões | ✅ | sugestões em `items[].suggest` |
| Detalhe/fotos do anúncio | ✅ | `idle.awesome.detail` / `idle.item.info` |
| Busca oficial por palavra-chave | ❌ direto | responde `RGV587` sem sessão; o app usa o Hubbuy como fonte anônima |
| Similares oficiais | ❌ | precisa de login; o app usa variações no Hubbuy |

Rotas novas: `GET /api/seller?id=&page=&grupo=`, `POST /api/seller/sync` `{id, pages, reset}`,
`GET /api/catalog/sellers`, `GET /api/catalog/search?q=&seller=&min=&max=&sort=&page=`,
`POST /api/catalog/import` `{texto|id|ids, pages}`, `POST /api/catalog/remove` `{id}`.

## IA opcional (DeepSeek / opencode-go)

A IA entra como camada de interpretação e ranking — os anúncios, preços, ids e links
continuam vindo do Goofish/Hubbuy.

- **Configurar:** clique na engrenagem **⚙** no cabeçalho, escolha o provedor no seletor
  (OpenCode Go, OpenCode Console, Experiential Labs ou Personalizado), confira URL base/modelo
  e cole a **chave API do opencode-go**. A chave fica só no servidor em
  `~/.config/goofish-br/ai.json` (permissão 600) e nunca é devolvida ao navegador.
  - **OpenCode Go** (assinatura Go, chave `oc_...`): URL base
    `https://opencode.ai/inference/go/openai/v1`, modelo `deepseek-v4.1-flash` (ou
    `deepseek-v4.1-flash-fast`). O servidor envia o header `x-opencode-session` exigido pelo Go.
  - **OpenCode Console** (pay-as-you-go): `https://opencode.ai/inference/openai/v1`,
    modelo `deepseek-v4.1-flash` (billing pela conta Console).
  - **Experiential Labs**: `https://api.experientiallabs.ai/v1`, modelo
    `deepseek-v4.1-flash-1214`.
  - Também funciona com variáveis de ambiente: `GOOFISH_AI_API_KEY`, `OPENCODE_GO_API_KEY`,
    `OPENCODE_API_KEY` ou `EXPLABS_API_KEY`.
- **✨ Melhorar com IA** (na barra de filtros da busca): reescreve a consulta (ex.: `llano v12`
  → `llano散热器v12`, `绿巨能 V12 笔记本散热器`), sugere termos a evitar (`配件`, `支架`,
  `定金`…) e **reordena os anúncios atuais** com nota de relevância 0–100, motivo e riscos
  (badge `✨ IA 95` em cada card).
- **✨ Analisar com IA** (no modal do anúncio): resumo em PT, pontos positivos, riscos,
  recomendação (`comprar/avaliar/evitar`) e perguntas prontas para copiar e enviar ao vendedor.
- **Sem chave:** o app funciona igual; os botões abrem o ⚙ para configurar.
- **Rotas:** `GET/POST /api/ai/config`, `POST /api/ai/test`, `POST /api/ai/melhorar`,
  `POST /api/ai/analisar`.
- **Privacidade/custos:** só título/preço/condição/vendedor/alertas dos anúncios avaliados vão
  para a API de IA; respostas ficam em cache por 30 min no servidor; há timeout e fallback sem IA.

## Fase 3 — busca aplicada, ranking, alertas e operação

- **IA agindo na busca:** botão **🔎 Buscar com a consulta da IA** (usa a melhor sugestão e mantém as
  exclusões sugeridas), checkbox **✨ Só produto principal (IA)** (oculta acessórios/peças e termos
  como `支架`, `配件`, `定金`), **💎 Oportunidades IA** e ordenação combinada **Melhor compra**
  (score de compra + relevância/risco da IA). Se a busca normal voltar vazia e houver IA configurada,
  o servidor reescreve a consulta e tenta de novo automaticamente (`GOOFISH_AI_AUTO_SEARCH=0` desliga).
- **Ranking v2:** mediana por capacidade (ex.: 1TB), penalidade para vendedor que inunda a busca,
  remoção de anúncios duplicados (mesmo título + preço) e score final explicável.
- **Cobertura e resiliência:** Hubbuy com **circuit breaker** e saúde por provedor (`GET /api/providers`),
  fallback automático para **catálogo local** (funciona offline) e provedor extra opcional
  **EveryInfra** (`EVERYINFRA_API_KEY`, busca anônima via API paga). Cache antigo (7 dias) continua
  como resgate e é atualizado em segundo plano.
- **Vendedores:** **🏪 Importar vendedores desta busca**, **⚖ Comparar vendedores**,
  **↻ Sincronizar todos (+100)**, **🗂 Sincronizar por grupos** (ultrapassa 1.000 itens/grupo),
  **🔔 Monitorar** vendedor (alerta + webhook quando publicar anúncio novo) e **✨ Resumo do vendedor com IA**.
- **Alertas e digest:** **📤 Enviar resumo agora** (5 melhores anúncios do catálogo/watchlist por
  webhook ou copiado) e **digest diário automático** (24h) nas configurações da Minha lista.
- **Comparador com IA:** botão **✨ Comparar com IA** no comparador (melhor anúncio, ranking,
  prós/contras e alerta).
- **IA com controle de custo:** limite diário de chamadas (`GOOFISH_AI_DAILY_LIMIT`, padrão 300),
  contador exibido no ⚙, cache de 30 min, presets OpenCode Go / Go rápido (`deepseek-v4.1-flash-fast`) /
  Console / Experiential Labs.
- **Login Goofish pela interface:** em *Como comprar* → **Abrir login no Chromium (QR Code)** e
  **Atualizar status** (`GET /api/login/status`, `POST /api/login/start`).
- **PWA offline:** service worker guarda as últimas respostas de `/api/catalog/sellers` e
  `/api/catalog/search` para consultar o catálogo local sem internet.
- **Operação:** `scripts/instalar-servico.sh` instala como serviço systemd de usuário
  (`scripts/goofish-br.service`) e `scripts/backup.sh` gera backup dos dados/configurações.

## CSSBuy como provedor extra (opcional, com sua conta)

- **Conectar:** abra **⚙ Configurações → 🏪 CSSBuy → Abrir login CSSBuy no Chromium**, entre na sua
  conta CSSBuy na janela que abrir e aguarde o script salvar a sessão em
  `~/.config/goofish-br/cssbuy_session.json` (chmod 600). A senha nunca é pedida nem armazenada;
  só o token `css-token`, refresh token, device id e cookies ficam no seu computador.
- **Como entra nas buscas:** o provedor usa a API interna do CSSBuy para Xianyu
  (`/api/v3/search/keyword` com `source=11` + polling `/api/v3/search/result`):
  - **🏪 Buscar no CSSBuy** (botão na barra de filtros da busca): busca explícita — abre o Chromium
    com a verificação Cloudflare (se exigida), captura os anúncios e **adiciona à grade atual**;
  - **fallback** quando Hubbuy/catálogo/AI não retornam nada (aparece `fonte: CSSBuy`);
  - **“Ampliar busca” (`similares=1`)**: soma os anúncios do CSSBuy aos do Hubbuy, com
    deduplicação por ID (`fontes_usadas: ["hubbuy", "cssbuy"]`).
- **Sem janela automática:** por padrão (`auto_browser: false`) as buscas normais **nunca abrem
  janela**; o Chromium só abre no botão 🏪 Buscar no CSSBuy ou 🔎 Testar busca CSSBuy. Se quiser que
  abra sozinho quando o Hubbuy falhar, ligue o checkbox em ⚙ → CSSBuy (`POST /api/cssbuy/settings`).
- **Status/desconectar:** `GET /api/cssbuy/status`, `POST /api/cssbuy/login/start`,
  `POST /api/cssbuy/logout`; o status aparece no ⚙ e em `/api/status`.
- **Verificação Cloudflare/Turnstile:** a busca do Xianyu no CSSBuy exige um token Turnstile.
  Primeiro o servidor tenta a API direta; se o CSSBuy responder `Cloudflare verification failed`,
  ele abre um Chromium **sem automação/CDP** com uma cópia limpa do perfil `cssbuy_profile` e a
  extensão `cssbuy_ext/` (injeta a sessão, clica na aba 闲鱼 e captura a resposta da busca enviando
  para `POST /api/cssbuy/ingest`). Basta clicar na verificação “human verification” na janela;
  o resultado volta automaticamente e fica em cache por 10 min. Em **⚙ → CSSBuy → 🔎 Testar busca
  CSSBuy** dá para validar o fluxo. `GOOFISH_CSSBUY_BROWSER=0` desliga esse modo assistido.
  `cssbuy_profile.js` sincroniza a sessão salva com o perfil persistente do Chromium.
- **Atenção:** a sessão CSSBuy expira de tempos em tempos (basta reconectar no ⚙); use em ritmo normal.
- **CLI:** `python3 cssbuy_provider.py status` / `python3 cssbuy_provider.py search "llano v12"`.

## Recursos avancados (novos)

- **Filtro por capacidade** (256GB / 512GB / 1TB / 2TB) e ordenacao **Oportunidades** (preco vs mediana, com selo “▼ X%”). Quando o filtro de capacidade esta ativo, os cards mostram o **preco daquela versao**.
- **Monitor de precos / Minha lista**: botao “Verificar precos agora”, historico com sparkline, status (baixou/subiu/removido/versao disponivel), monitoramento automatico a cada ~15 min (servidor + enquanto o app esta aberto), notificacoes do navegador e **webhook opcional** (ntfy / Discord / Telegram) configurado na lista ou por `GOOFISH_WEBHOOK_URL`.
- **Alertas no servidor**: thread em background verifica a watchlist a cada `GOOFISH_WATCH_INTERVAL` segundos (padrao 1200) e grava alertas em `~/.cache/goofish-br/watch_alerts.json`; o app consulta e notifica.
- **Deep link e compartilhar**: `/?item=<id>&ver=1TB` abre o anuncio ja na versao escolhida; botao “Compartilhar” copia link/resumo.
- **Comparador**: selecione 2–4 anuncios (⚖ nos cards/modal), veja tabela lado a lado com versoes/precos, vendedor, selos e alertas; exporta CSV.
- **Outros anuncios do vendedor + reputacao**: secao “Mais anuncios deste vendedor” com total de anuncios, vendidos, % de resposta, selos e mini-cards clicaveis (quando o detalhe publico os traz).
- **Alternancia PT / original** no modal (`Ver so PT` / `Ver original 中文`).
- **Backup**: exportar/importar JSON com lista, variantes, comparacao, historico de precos, calculadora e preferencias.
- **PWA**: manifest + service worker (instalavel, shell offline, cache de imagens em `public/sw.js`, icones 192/512).
- **Busca por imagem (experimental)**: botao 📷 envia imagem/URL ao Hubbuy; o provedor atualmente retorna vazio para Xianyu (limite deles) — a UI avisa e sugere busca por texto.
- **Rotas novas**: `GET/POST /api/watchlist`, `POST /api/image-search`.

## Como o site busca (engenharia reversa)

- Gateway: `https://h5api.m.goofish.com/h5/<api>/1.0/`, POST com `data=<json>`, appKey `34839810`.
- `sign = md5(token + "&" + t + "&" + appKey + "&" + data)`; `token` é a parte antes de `_` no
  cookie `_m_h5_tk`. No navegador, o baxia acrescenta `bx-ua`/`bx-umidtoken`/`bx_et`.
- APIs `mtop.taobao.*`: `idlemtopsearch.pc.search` (busca, exige login), `idlehome.home.webpc.feed`,
  `idle.filter.hitnum.pc.get`, `idlemtopsearch.pc.search.suggest`,
  `idle.item.web.recommend.list`, `idle.pc.detail`.
- Ordenação: `sortField`/`sortValue` = `price`/`asc|desc`, `reduce`/`desc`, `modify`/`desc`,
  `credit`/`credit_desc`.
- Filtros em `propValueStr.searchFilter`: `publishDays:3;`, `priceRange:100,500;`,
  `quickFilter:filterPersonal,filterFreePostage,filterNew;` (também `filterAppraise`,
  `filterHighLevelYxpSeller`, `inspectedPhone`).

## API local

| Rota | Uso |
|---|---|
| `/api/search?q=` | `page, limit, sort, min, max, condicao, global, ocultar_iscas, sem_alertas, similares, publicado, quick` |
| `/api/similar?id=&title=&price=` | parecidos |
| `/api/item?id=` | detalhe público (funciona **sem login** via `idle.awesome.detail`): todas as fotos (`imagens`), vendedor (`seller_id`, avatar), descrição |
| `POST /api/message` `{id, seller_id, texto}` | envia mensagem ao vendedor pelo chat web (requer login); sem login responde 401 `login_required` |
| `/api/link?texto=` | converte link/código |
| `GET/POST /api/translate` | traduz texto(s) ZH↔PT com cache (`texto`/`textos`, `de`, `para`) |
| `GET/POST /api/watchlist` | sincroniza a Minha lista, verifica precos (`acao: check`), le/limpa alertas, salva webhook/intervalo |
| `POST /api/image-search` | busca por imagem (experimental; `imageBase64` ou `imageUrl`) |
| `/manifest.webmanifest`, `/sw.js` | PWA instalavel e shell offline |
| `/api/feed`, `/api/hitnum?q=`, `/api/suggest?q=`, `/api/status`, `/api/rate` | auxiliares |

## Arquivos

`server.py` (HTTP), `compra.py` (alertas, link, câmbio), `translate.py` (PT→ZH),
`similar.py` (parecidos), `auto_tradutor.py` (tradução ZH↔PT), `goofish_direct.py` / `goofish_browser.js` / `goofish_login.js` /
`goofish_im.js` (Goofish oficial + envio de mensagem pelo chat web), `public/` (interface), `tests/`, `ANALISE-GOOFISH.md`.

## Testes

```bash
python3 -m unittest discover -s tests
```
