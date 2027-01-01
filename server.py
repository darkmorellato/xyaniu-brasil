#!/usr/bin/env python3
"""
Servidor local do Goofish BR.

- Serve o frontend em ./public
- Expoe /api/search: tenta a busca oficial do Goofish (goofish_direct.py) quando
  ha sessao/cookies; senao usa o Hubbuy como fallback (buscar_goofish.py)
- Expoe /api/similar: recomendacoes oficiais do Goofish (se logado) ou
  similares por variacoes de busca no Hubbuy (similar.py)
- Expoe /api/feed: feed da home do Goofish (funciona anonimo do Brasil)
- Expoe /api/hitnum: contagem oficial de anuncios do termo (anonimo)
- Expoe /api/suggest: sugestoes de busca do Goofish (anonimo)
- Expoe /api/status: se ha cookies de login / proxy configurados
- Expoe /api/link: converte codigo/link (Goofish, CSSBuy, m.tb.cn) em links prontos
- Expoe /api/rate (cotacao CNY -> BRL)

Uso:
  python3 server.py            # http://127.0.0.1:8787
  python3 server.py --port 9000
"""
import argparse
import concurrent.futures as cf
import gzip
import hashlib
import importlib.util
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")

BASE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(BASE, "public")
_LOCAL_SCRIPT = os.path.join(BASE, "buscar_goofish.py")
SCRIPT = os.environ.get("BUSCAR_GOOFISH") or (
    _LOCAL_SCRIPT if os.path.isfile(_LOCAL_SCRIPT) else "/home/dark/buscar_goofish.py"
)

spec = importlib.util.spec_from_file_location("buscar_goofish", SCRIPT)
bg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bg)

sys.path.insert(0, BASE)
import similar as sim  # noqa: E402
import goofish_direct as gd  # noqa: E402
import translate as tr  # noqa: E402
import compra  # noqa: E402
import auto_tradutor as autotr  # noqa: E402
import ai_assist as ia  # noqa: E402
import cssbuy_provider as cbp  # noqa: E402

sim.configure(lambda *a, **k: bg.buscar_pagina(*a, **k))

GOOFISH_HIT_CACHE = {}
GOOFISH_HIT_TTL = 600
PROVIDER_HEALTH = {
    "hubbuy": {"ok": True, "last_ok": 0, "last_fail": 0, "fails": 0, "latency_ms": None, "circuit_until": 0, "motivo": ""},
    "catalogo": {"ok": True, "last_ok": 0, "last_fail": 0, "fails": 0, "latency_ms": None, "circuit_until": 0, "motivo": ""},
    "everyinfra": {"ok": True, "last_ok": 0, "last_fail": 0, "fails": 0, "latency_ms": None, "circuit_until": 0, "motivo": ""},
    "cssbuy": {"ok": True, "last_ok": 0, "last_fail": 0, "fails": 0, "latency_ms": None, "circuit_until": 0, "motivo": ""},
}

PROVIDER_LOCK = threading.Lock()
PROVIDER_CIRCUIT_SECS = 90


def _provider_ok(nome, ms=None):
    with PROVIDER_LOCK:
        h = PROVIDER_HEALTH.setdefault(nome, {})
        h.update({"ok": True, "last_ok": time.time(), "fails": 0, "circuit_until": 0, "motivo": ""})
        if ms is not None:
            h["latency_ms"] = int(ms)


def _provider_fail(nome, motivo="", limite=3):
    with PROVIDER_LOCK:
        h = PROVIDER_HEALTH.setdefault(nome, {})
        h["fails"] = int(h.get("fails") or 0) + 1
        h["last_fail"] = time.time()
        h["motivo"] = str(motivo or "")[:160]
        h["ok"] = False
        if h["fails"] >= limite:
            h["circuit_until"] = time.time() + PROVIDER_CIRCUIT_SECS


def _provider_disponivel(nome):
    with PROVIDER_LOCK:
        h = PROVIDER_HEALTH.get(nome) or {}
        until = float(h.get("circuit_until") or 0)
        if until and time.time() < until:
            return False
        if until and time.time() >= until:
            h["circuit_until"] = 0
            h["fails"] = 0
        return True


def _providers_status():
    with PROVIDER_LOCK:
        out = {}
        for k, v in PROVIDER_HEALTH.items():
            item = dict(v)
            item["circuito_aberto"] = bool(float(item.get("circuit_until") or 0) > time.time())
            item["circuito_restante_s"] = max(0, int(float(item.get("circuit_until") or 0) - time.time())) if item["circuito_aberto"] else 0
            out[k] = item
        return out

# cache em memoria dos itens ja vistos (para /api/similar saber titulo/preco pelo id)
ITEM_CACHE = {}
ITEM_CACHE_MAX = 2000
SIMILAR_CACHE = {}
SIMILAR_TTL = 600
ITEM_DETAIL_CACHE = {}
ITEM_DETAIL_TTL = 1800
CACHE_LOCK = threading.Lock()
PAGE_CACHE = {}
PAGE_TTL = 300
PAGE_STALE_MAX = 7 * 24 * 3600  # guarda ate 7 dias p/ fallback quando o Hubbuy oscila
PAGE_CACHE_FILE = os.environ.get(
    "GOOFISH_SEARCH_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "goofish-br", "search_cache.json")
)
HIT_POOL = cf.ThreadPoolExecutor(max_workers=4)


_PAGE_SAVE_LOCK = threading.Lock()


def _page_cache_salvar():
    if not _PAGE_SAVE_LOCK.acquire(blocking=False):
        return
    try:
        with CACHE_LOCK:
            itens = sorted(
                ((k, v) for k, v in PAGE_CACHE.items() if isinstance(v[1], list) and v[1]),
                key=lambda kv: -kv[1][0],
            )[:200]
        data = {f"{k[0]}|{k[1]}": [ts, raw] for k, (ts, raw) in itens}
        os.makedirs(os.path.dirname(PAGE_CACHE_FILE), exist_ok=True)
        tmp = f"{PAGE_CACHE_FILE}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, PAGE_CACHE_FILE)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _PAGE_SAVE_LOCK.release()


def _page_cache_carregar():
    try:
        with open(PAGE_CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        agora = time.time()
        for k, v in (data or {}).items():
            try:
                termo, page = k.rsplit("|", 1)
                ts, raw = v
                if isinstance(raw, list) and raw and agora - float(ts) < PAGE_STALE_MAX:
                    PAGE_CACHE[(termo, int(page))] = (float(ts), raw)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass


_page_cache_carregar()

# Sessao HTTP compartilhada (keep-alive) para Hubbuy/Google/imagens
HTTP_SESSION = bg.requests.Session()
try:
    _adapter = bg.requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=32)
    HTTP_SESSION.mount("https://", _adapter)
    HTTP_SESSION.mount("http://", _adapter)
except Exception:  # noqa: BLE001
    pass

# Cache em disco do proxy de imagens (miniaturas redimensionadas pelo CDN)
IMG_CACHE_DIR = os.environ.get(
    "GOOFISH_IMG_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "goofish-br", "img")
)
IMG_CACHE_MAX_BYTES = max(10, int(os.environ.get("GOOFISH_IMG_CACHE_MAX_MB", "150") or 150)) * 1024 * 1024
_IMG_PRUNE_LOCK = threading.Lock()
_IMG_LAST_PRUNE = 0.0
IMG_W = {120, 160, 240, 360, 480, 720, 960, 1280, 1600}
IMG_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def _img_cache_prune():
    """Remove imagens mais antigas quando IMG_CACHE_DIR passa do limite."""
    if not _IMG_PRUNE_LOCK.acquire(blocking=False):
        return
    try:
        entries = []
        total = 0
        for root, _dirs, files in os.walk(IMG_CACHE_DIR):
            for name in files:
                if not name.endswith(".bin"):
                    continue
                p = os.path.join(root, name)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                total += st.st_size
                entries.append((st.st_mtime, st.st_size, p))
        if total <= IMG_CACHE_MAX_BYTES:
            return
        alvo = int(IMG_CACHE_MAX_BYTES * 0.8)
        entries.sort(key=lambda x: x[0])
        for _mt, sz, p in entries:
            if total <= alvo:
                break
            try:
                os.unlink(p)
                total -= sz
            except OSError:
                continue
            ct = p[:-4] + ".ct"
            try:
                os.unlink(ct)
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        _IMG_PRUNE_LOCK.release()


def _img_cache_prune_maybe():
    global _IMG_LAST_PRUNE
    agora = time.time()
    if agora - _IMG_LAST_PRUNE < 600:
        return
    _IMG_LAST_PRUNE = agora
    threading.Thread(target=_img_cache_prune, daemon=True).start()


def _img_url_permitida(u):
    try:
        p = urllib.parse.urlparse(u or "")
        if p.scheme not in ("http", "https"):
            return False
        host = (p.hostname or "").lower()
        return host == "alicdn.com" or host.endswith(".alicdn.com")
    except Exception:  # noqa: BLE001
        return False


def _img_resize(u, w):
    try:
        w = int(w)
    except (TypeError, ValueError):
        w = 0
    if w not in IMG_W:
        return u
    try:
        p = urllib.parse.urlparse(u)
        if not (p.hostname or "").lower().endswith("alicdn.com"):
            return u
        if re.search(r"_\d+x\d+", p.path):
            return u
        return urllib.parse.urlunparse(
            (p.scheme or "https", p.netloc, p.path + f"_{w}x{w}.jpg", p.params, p.query, p.fragment)
        )
    except Exception:  # noqa: BLE001
        return u


def _img_buscar(u, w):
    """Baixa a imagem (de preferencia ja redimensionada pelo CDN) e guarda em disco."""
    target = _img_resize(u, w)
    key = hashlib.sha1((target + "|" + str(w or "")).encode("utf-8")).hexdigest()
    folder = os.path.join(IMG_CACHE_DIR, key[:2])
    data_path = os.path.join(folder, key + ".bin")
    type_path = os.path.join(folder, key + ".ct")
    if os.path.isfile(data_path):
        try:
            with open(data_path, "rb") as f:
                body = f.read()
            ctype = "image/jpeg"
            if os.path.isfile(type_path):
                with open(type_path, "r", encoding="utf-8") as f:
                    ctype = f.read().strip() or ctype
            return body, ctype
        except Exception:  # noqa: BLE001
            pass

    headers = {
        "User-Agent": IMG_UA,
        "Referer": "https://www.goofish.com/",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    body, ctype = None, "image/jpeg"
    for url in (target, u):
        try:
            r = HTTP_SESSION.get(url, timeout=10, headers=headers)
            if r.status_code == 200 and r.content and len(r.content) <= 12 * 1024 * 1024:
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ct.startswith("image/") or url != target:
                    body, ctype = r.content, (ct if ct.startswith("image/") else "image/jpeg")
                    break
        except Exception:  # noqa: BLE001
            continue
    if body is None:
        raise RuntimeError("falha ao baixar imagem")
    try:
        os.makedirs(folder, exist_ok=True)
        tmp = data_path + f".{threading.get_ident()}.tmp"
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, data_path)
        with open(type_path, "w", encoding="utf-8") as f:
            f.write(ctype)
        _img_cache_prune_maybe()
    except Exception:  # noqa: BLE001
        pass
    return body, ctype

SORTS_LOCAIS = ("relevance", "price", "-price", "deal", "best")
# ordenacoes e filtros que so o Goofish oficial aplica (parametros do site)
SORTS_DIRETOS = ("reduce", "modify", "credit")
QUICK_FILTERS = (
    "filterPersonal", "filterAppraise", "filterFreePostage",
    "filterHighLevelYxpSeller", "filterNew", "inspectedPhone",
)
QUICK_LOCAIS = ("filterFreePostage", "filterNew")


def get_rate(session):
    """Cotacao atual: {cny_brl (reais por yuan), usd_brl, fonte}."""
    return compra.cotacao(lambda: bg.taxa_brl(session))


def divisor_brl(session):
    """buscar_goofish/goofish_direct calculam BRL = CNY / divisor."""
    cny_brl = get_rate(session)["cny_brl"]
    return 1.0 / cny_brl if cny_brl else None


def guardar(itens):
    """Anexa a analise do anuncio e guarda no cache em memoria."""
    for item in itens:
        compra.enriquecer(item)
    with CACHE_LOCK:
        for item in itens:
            ITEM_CACHE[item["id"]] = item
        if len(ITEM_CACHE) > ITEM_CACHE_MAX:
            for k in list(ITEM_CACHE.keys())[: len(ITEM_CACHE) - ITEM_CACHE_MAX]:
                ITEM_CACHE.pop(k, None)
    return itens


def build_items(raw, taxa, preco_min, preco_max):
    filtros = SimpleNamespace(min=preco_min, max=preco_max)
    itens, vistos = [], set()
    for it in raw:
        if it.get("platform") not in (None, "xianyu"):
            continue
        item = bg.montar_item(it, taxa, filtros)
        if not item or item["id"] in vistos:
            continue
        vistos.add(item["id"])
        # titulo completo (a descricao do anuncio vem junto do titulo na API)
        item["descricao"] = bg.limpar_titulo(it.get("title"))
        itens.append(item)
    return guardar(itens)


# ---------------------------------------------------------------------------
# Filtro "Global / Hong Kong": somente versoes internacionais, sem modelo chines
# ---------------------------------------------------------------------------
def global_queries(q, max_bases=2):
    """Consultas para achar versoes globais/HK no Xianyu (Xianyu exige todas as palavras)."""
    q = (q or "").strip()
    if not q:
        return []
    if compra.pede_versao_global(q):
        return [q]
    bases = [q]
    try:
        for v in bg.gerar_variantes(q, 4):
            v = (v or "").strip()
            if not v or v.lower() == q.lower():
                continue
            # evita variantes que so repetem o proprio termo (ex.: "荣耀Magic9 荣耀Magic9...")
            if q.lower() in v.lower() and len(v) > len(q):
                continue
            if v not in bases:
                bases.append(v)
            if len(bases) >= max_bases:
                break
    except Exception:  # noqa: BLE001
        pass
    sufixos = ["港版", "国际版", "海外版"]
    if re.search(r"[A-Za-z]", q):
        sufixos.append("Global")
    consultas = [q]
    vistos = {q.lower()}
    for base in bases:
        for suf in sufixos:
            if suf.lower() in base.lower():
                continue
            termo = f"{base} {suf}".strip()
            if termo.lower() not in vistos:
                vistos.add(termo.lower())
                consultas.append(termo)
    return consultas


def _coletar_paralelo(fn, consultas, timeout=32, workers=4):
    """Executa as consultas em paralelo e devolve (itens, erros) dentro da janela de tempo."""
    itens, erros = [], []
    if not consultas:
        return itens, erros
    ex = cf.ThreadPoolExecutor(max_workers=min(workers, len(consultas)))
    try:
        futs = [ex.submit(fn, termo) for termo in consultas]
        cf.wait(futs, timeout=timeout)
        # percorre na ordem das consultas para o resultado ser estavel
        for f in futs:
            if not f.done():
                erros.append("tempo esgotado")
                continue
            try:
                itens.extend(f.result() or [])
            except Exception as e:  # noqa: BLE001
                erros.append(str(e))
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return itens, erros


def goofish_hitnum(q):
    """Contagem oficial do Goofish (anonima), com cache. Devolve None se falhar."""
    now = time.time()
    with CACHE_LOCK:
        hit = GOOFISH_HIT_CACHE.get(q)
    if hit and now - hit[0] < GOOFISH_HIT_TTL:
        return hit[1]
    try:
        n = gd.hitnum(q, timeout=5)
    except Exception:  # noqa: BLE001
        return None
    with CACHE_LOCK:
        GOOFISH_HIT_CACHE[q] = (now, n)
        if len(GOOFISH_HIT_CACHE) > 300:
            for k in list(GOOFISH_HIT_CACHE.keys())[:100]:
                GOOFISH_HIT_CACHE.pop(k, None)
    return n


def _hubbuy_raw(termo, page=1, zero_retries=2, timeout=20):
    """Chamada crua ao Hubbuy com retry de zero transitorio; grava no cache."""
    chave = (termo.lower(), page)
    t0 = time.time()
    erro, respondeu = None, False
    for i in range(zero_retries + 1):
        t_call = time.time()
        try:
            raw = bg.buscar_pagina(
                HTTP_SESSION, termo, pagina=page, canal=7, tentativas=1, timeout=timeout, silencioso=True
            )
            respondeu = True
        except Exception as e:  # noqa: BLE001
            raw, erro = [], e
        if raw:
            _provider_ok("hubbuy", (time.time() - t_call) * 1000)
            with CACHE_LOCK:
                PAGE_CACHE[chave] = (time.time(), raw)
                if len(PAGE_CACHE) > 200:
                    for k in sorted(PAGE_CACHE, key=lambda k: PAGE_CACHE[k][0])[:50]:
                        PAGE_CACHE.pop(k, None)
            _page_cache_salvar()
            return raw
        if i >= zero_retries or time.time() - t0 >= 22:
            break
        time.sleep(1.0)
    if erro and not respondeu:
        ename = type(erro).__name__
        if ename in ("Timeout", "ConnectTimeout", "ReadTimeout", "ConnectionError", "HTTPError"):
            _provider_fail("hubbuy", str(erro)[:120])
        raise erro
    if respondeu and not erro:
        # vazio transitorio: depois de varios seguidos abre o circuito por um tempo
        with PROVIDER_LOCK:
            h = PROVIDER_HEALTH.setdefault("hubbuy", {})
            h["fails"] = int(h.get("fails") or 0) + 1
            h["last_fail"] = time.time()
            h["motivo"] = "respostas vazias seguidas"
            if h["fails"] >= 5:
                h["ok"] = False
                h["circuit_until"] = time.time() + PROVIDER_CIRCUIT_SECS
        # cache negativo bem curto (15s), MAS nunca apaga resultados bons ja salvos no cache
        with CACHE_LOCK:
            atual = PAGE_CACHE.get(chave)
            if not (atual and atual[1]):
                PAGE_CACHE[chave] = (time.time() - (PAGE_TTL - 15), [])
    return []


def _fetch_everyinfra(termo, timeout=20):
    """Provedor extra OPCIONAL (EVERYINFRA_API_KEY): busca anônima no Xianyu via EveryInfra.
    Sem chave configurada retorna [] e não interfere em nada."""
    key = os.environ.get("EVERYINFRA_API_KEY", "").strip()
    if not key:
        return []
    url = "https://api.everyinfra.com/api/v1/social"
    payload = {"platform": "xianyu", "action": "search", "params": {"keyword": termo, "sort": "relevance"}}
    t0 = time.time()
    try:
        r = HTTP_SESSION.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if r.status_code >= 400:
            _provider_fail("everyinfra", f"HTTP {r.status_code}")
            return []
        j = r.json()
    except Exception as e:  # noqa: BLE001
        _provider_fail("everyinfra", str(e)[:100])
        return []
    lista = []

    def _walk(o, prof=0):
        if prof > 5 or lista:
            return
        if isinstance(o, dict):
            for k in ("items", "results", "list", "data"):
                v = o.get(k)
                if isinstance(v, list) and v and isinstance(v[0], dict):
                    lista.extend(v)
                    return
                if isinstance(v, dict):
                    _walk(v, prof + 1)
        elif isinstance(o, list) and o and isinstance(o[0], dict):
            lista.extend(o)

    _walk(j)
    out = []
    for it in lista:
        if not isinstance(it, dict):
            continue
        oid = str(it.get("item_id") or it.get("itemId") or it.get("id") or "")
        if not oid:
            continue
        vendedor = it.get("seller_name") or (it.get("shop") or {}).get("name") if isinstance(it.get("shop"), dict) else it.get("seller_name")
        out.append(
            {
                "offerId": oid,
                "title": it.get("title") or "",
                "price": it.get("price") or 0,
                "platform": "xianyu",
                "image": it.get("image_url") or it.get("image") or "",
                "storeName": vendedor or "",
                "city": it.get("city") or "",
            }
        )
    if out:
        _provider_ok("everyinfra", (time.time() - t0) * 1000)
    return out


_CSSBUY_BROWSER_CACHE = {}
_CSSBUY_BROWSER_LOCK = threading.Lock()
_CSSBUY_BROWSER_TTL = 600.0
_CSSBUY_INGEST = {"ts": 0.0, "itens": [], "href": ""}
_CSSBUY_INGEST_LOCK = threading.Lock()
_CSSBUY_SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".config", "goofish-br", "cssbuy_settings.json")


def _cssbuy_settings_load():
    data = _arquivo_json_load(_CSSBUY_SETTINGS_FILE, {})
    return {"auto_browser": bool(data.get("auto_browser", False))}


def _cssbuy_settings_public():
    return {**_cssbuy_settings_load(), "arquivo": _CSSBUY_SETTINGS_FILE}


def do_cssbuy_settings(payload=None):
    payload = payload if isinstance(payload, dict) else {}
    atual = _cssbuy_settings_load()
    if "auto_browser" in payload:
        atual["auto_browser"] = bool(payload.get("auto_browser"))
    _arquivo_json_save(_CSSBUY_SETTINGS_FILE, atual)
    return {"ok": True, "settings": {**atual, "arquivo": _CSSBUY_SETTINGS_FILE}}, 200


def _cssbuy_profile_dir():
    return os.environ.get("GOOFISH_CSSBUY_PROFILE") or os.path.join(os.path.expanduser("~"), ".config", "goofish-br", "cssbuy_profile")


def _cssbuy_profile_ready():
    """Garante que o perfil persistente do Chromium tem a sessão CSSBuy atual (roda cssbuy_profile.js)."""
    prof = _cssbuy_profile_dir()
    marker = os.path.join(prof, ".goofish-session-mtime")
    try:
        sess_m = os.path.getmtime(str(cbp.SESSION_FILE))
        if os.path.isfile(marker) and float(open(marker).read().strip() or 0) / 1000.0 >= sess_m - 1.0:
            return True
    except Exception:  # noqa: BLE001
        pass
    node = shutil.which("node") or "node"
    script = os.path.join(BASE, "cssbuy_profile.js")
    if not os.path.isfile(script):
        return False
    try:
        subprocess.run(
            [node, script, "--session", str(cbp.SESSION_FILE), "--profile", prof],
            capture_output=True, text=True, timeout=70, cwd=BASE,
        )
    except Exception:  # noqa: BLE001
        return False
    try:
        return os.path.isfile(marker) and float(open(marker).read().strip() or 0) / 1000.0 >= os.path.getmtime(str(cbp.SESSION_FILE)) - 1.0
    except Exception:  # noqa: BLE001
        return True


def _cssbuy_chromium_exe():
    cands = []
    env_exe = os.environ.get("GOOFISH_CHROMIUM") or os.environ.get("CHROME_PATH")
    if env_exe:
        cands.append(env_exe)
    import glob as _glob

    base_pw = os.path.expanduser("~/.cache/ms-playwright")
    for pat in ("chromium-*/chrome-linux64/chrome", "chromium-*/chrome-linux/chrome", "chromium-*/chrome-linux*/chrome"):
        cands.extend(sorted(_glob.glob(os.path.join(base_pw, pat)), reverse=True))
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        p = shutil.which(name)
        if p:
            cands.append(p)
    for p in cands:
        try:
            if p and os.path.isfile(p) and os.access(p, os.X_OK):
                return p
        except OSError:
            continue
    return ""


def _cssbuy_ingest(payload):
    """Recebe itens capturados pela extensão do Chromium (POST /api/cssbuy/ingest)."""
    payload = payload if isinstance(payload, dict) else {}
    if payload.get("ping"):
        with _CSSBUY_INGEST_LOCK:
            _CSSBUY_INGEST.update({"ping_ts": time.time(), "ping_href": str(payload.get("href") or "")[:240]})
        return 0
    itens_brutos = payload.get("itens") if isinstance(payload.get("itens"), list) else []
    itens = [x for x in (cbp._normalize_item(i) for i in itens_brutos) if x]
    with _CSSBUY_INGEST_LOCK:
        _CSSBUY_INGEST.update({"ts": time.time(), "itens": itens, "href": str(payload.get("href") or "")[:200]})
    return len(itens)


def _fetch_cssbuy_browser(termo, page=1, timeout=115):
    """Modo assistido: abre um Chromium 'de verdade' (sem CDP/Playwright) com o perfil persistente do
    CSSBuy e uma extensão que captura a resposta da busca do Xianyu e envia para /api/cssbuy/ingest.
    O usuário só resolve a verificação Cloudflare (Turnstile) na janela, se ela aparecer."""
    key = (str(termo or "").lower(), int(page or 1))
    with PROVIDER_LOCK:
        hit = _CSSBUY_BROWSER_CACHE.get(key)
        if hit and time.time() - hit[0] < _CSSBUY_BROWSER_TTL:
            return [dict(x) for x in hit[1]]
    if not _CSSBUY_BROWSER_LOCK.acquire(blocking=False):
        return []
    try:
        exe = _cssbuy_chromium_exe()
        ext = os.path.join(BASE, "cssbuy_ext")
        if not exe or not os.path.isdir(ext):
            _provider_fail("cssbuy", "Chromium ou extensão cssbuy_ext não encontrados", limite=9999)
            return []
        if not _cssbuy_profile_ready():
            _provider_fail("cssbuy", "não foi possível preparar o perfil do Chromium", limite=9999)
            return []
        url = "https://www.cssbuy.com/shop/shopSearch?search=" + urllib.parse.quote(str(termo)) + "&type=text"
        start_ts = time.time()
        # limpa eventual ingestão antiga para não confundir com esta busca
        with _CSSBUY_INGEST_LOCK:
            _CSSBUY_INGEST["ts"] = min(float(_CSSBUY_INGEST.get("ts") or 0), start_ts)
            _CSSBUY_INGEST["itens"] = []
        # perfil persistente: mantém cf_clearance/cookies após a verificação (menos desafios nas próximas)
        profile_dir = _cssbuy_profile_dir()
        for lockname in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
            try:
                os.unlink(os.path.join(profile_dir, lockname))
            except OSError:
                pass
        args = [
            exe,
            f"--user-data-dir={profile_dir}",
            f"--disable-extensions-except={ext}",
            f"--load-extension={ext}",
            "--no-sandbox",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-blink-features=AutomationControlled",
            "--window-size=1280,900",
            url,
        ]
        try:
            proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except Exception as e:  # noqa: BLE001
            _provider_fail("cssbuy", f"não foi possível abrir o Chromium: {e}", limite=9999)
            return []
        captured = []
        try:
            deadline = time.time() + max(25, int(timeout))
            while time.time() < deadline:
                with _CSSBUY_INGEST_LOCK:
                    if float(_CSSBUY_INGEST.get("ts") or 0) > start_ts and _CSSBUY_INGEST.get("itens"):
                        captured = [dict(x) for x in _CSSBUY_INGEST["itens"]]
                        break
                if proc.poll() is not None:
                    break
                time.sleep(0.4)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
            for lockname in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
                try:
                    os.unlink(os.path.join(profile_dir, lockname))
                except OSError:
                    pass
        if captured:
            with PROVIDER_LOCK:
                _CSSBUY_BROWSER_CACHE[key] = (time.time(), captured)
                if len(_CSSBUY_BROWSER_CACHE) > 60:
                    for k in list(_CSSBUY_BROWSER_CACHE.keys())[:20]:
                        _CSSBUY_BROWSER_CACHE.pop(k, None)
            return captured
        _provider_fail("cssbuy", "verificação Cloudflare não concluída (janela fechada ou tempo esgotado)", limite=9999)
        return []
    finally:
        _CSSBUY_BROWSER_LOCK.release()


def _fetch_cssbuy(termo, page=1, timeout=35, force_browser=False):
    """Busca no Xianyu usando a conta CSSBuy (se houver sessão salva).
    Tenta a API direta; se o CSSBuy exigir verificação Cloudflare, só abre o Chromium quando:
      - force_browser=True (botão explícito "Buscar no CSSBuy" / testar), ou
      - auto_browser estiver ligado nas configurações do CSSBuy.
    Assim buscas normais nunca abrem janela por conta própria."""
    if not cbp.has_session() or not _provider_disponivel("cssbuy"):
        return []
    t0 = time.time()
    try:
        raw = cbp.search(termo, page=page, timeout=timeout)
    except cbp.CSSBuyLoginRequired as e:
        # sessão expirada: não abre circuit breaker (o usuário precisa relogar e voltar a funcionar)
        _provider_fail("cssbuy", str(e)[:120], limite=9999)
        return []
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        if any(k in msg.lower() for k in ("cloudflare", "verification", "verifica", "turnstile")):
            auto = _cssbuy_settings_load().get("auto_browser", False)
            if (force_browser or auto) and os.environ.get("GOOFISH_CSSBUY_BROWSER", "1") != "0":
                raw = _fetch_cssbuy_browser(termo, page, timeout=max(45, min(115, int(timeout) + 60)))
                if raw:
                    _provider_ok("cssbuy", (time.time() - t0) * 1000)
                return raw
            _provider_fail("cssbuy", "verificação Cloudflare necessária — use o botão 'Buscar no CSSBuy' (abre o Chromium uma vez)", limite=9999)
            return []
        _provider_fail("cssbuy", msg[:120], limite=5)
        return []
    if raw:
        _provider_ok("cssbuy", (time.time() - t0) * 1000)
    return raw


def _buscar_cache_antigo(termos, page=1):
    """Procura resultados salvos anteriormente (ate 7 dias) p/ nao deixar a busca vazia."""
    agora = time.time()
    vistos = set()
    achados, menor_idade, termo_usado = [], None, None
    with CACHE_LOCK:
        for termo in termos:
            chave = ((termo or "").lower(), page)
            if not chave[0] or chave in vistos:
                continue
            vistos.add(chave)
            hit = PAGE_CACHE.get(chave)
            if hit and hit[1]:
                idade = max(0, int(agora - float(hit[0])))
                if idade <= PAGE_STALE_MAX:
                    if not termo_usado:
                        termo_usado = termo
                        menor_idade = idade
                    achados.extend(hit[1])
    if not achados and page == 1:
        # tambem reaproveita itens ja salvos em cache de outras buscas se baterem todos os tokens
        with CACHE_LOCK:
            snapshot = list(PAGE_CACHE.items())
        for termo in termos:
            toks = [t for t in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", (termo or "").lower()) if len(t) >= 2]
            if not toks:
                continue
            dedup = set()
            for (_ct, _cp), (ts, raw) in sorted(snapshot, key=lambda kv: -kv[1][0]):
                if not raw or agora - float(ts) > PAGE_STALE_MAX:
                    continue
                for it in raw:
                    oid = str(it.get("offerId") or "")
                    if not oid or oid in dedup:
                        continue
                    title_l = str(it.get("title") or "").lower()
                    if all(tok in title_l for tok in toks):
                        dedup.add(oid)
                        achados.append(it)
                        if menor_idade is None:
                            menor_idade = max(0, int(agora - float(ts)))
                            termo_usado = termo
                if len(achados) >= 30:
                    break
            if achados:
                break
    return achados, termo_usado, menor_idade


def _refresh_page_bg(termo, page):
    try:
        _hubbuy_raw(termo, page, zero_retries=0, timeout=10)
    except Exception:  # noqa: BLE001
        pass


_PREFETCH_LOCK = threading.Lock()
_PREFETCH_ANDAMENTO = set()


def _prefetch_pagina(termo, page):
    """Aquece a proxima pagina em segundo plano (nao bloqueia a resposta atual)."""
    chave = (termo.lower(), page)
    with CACHE_LOCK:
        hit = PAGE_CACHE.get(chave)
        if hit and time.time() - hit[0] < PAGE_TTL:
            return
    with _PREFETCH_LOCK:
        if chave in _PREFETCH_ANDAMENTO:
            return
        _PREFETCH_ANDAMENTO.add(chave)
    try:
        _hubbuy_raw(termo, page, zero_retries=0, timeout=10)
    except Exception:  # noqa: BLE001
        pass
    finally:
        with _PREFETCH_LOCK:
            _PREFETCH_ANDAMENTO.discard(chave)


def _fetch_hubbuy(termo, page=1, zero_retries=2, timeout=20):
    """
    Busca no Hubbuy com cache. Se a entrada estiver vencida (ate 1h), devolve o
    resultado antigo na hora e atualiza em segundo plano (stale-while-revalidate).
    """
    chave = (termo.lower(), page)
    with CACHE_LOCK:
        hit = PAGE_CACHE.get(chave)
    if hit:
        idade = time.time() - hit[0]
        if idade < PAGE_TTL:
            return hit[1]
        if hit[1] and idade < 3600:
            threading.Thread(target=_refresh_page_bg, args=(termo, page), daemon=True).start()
            return hit[1]
    return _hubbuy_raw(termo, page, zero_retries, timeout)


def _ler_params(params):
    def texto(name, default=""):
        return (params.get(name) or [default])[0].strip()

    def numero(name):
        try:
            v = texto(name)
            return float(v.replace(",", ".")) if v else None
        except ValueError:
            return None

    def inteiro(name, default):
        try:
            return int(texto(name) or default)
        except ValueError:
            return default

    def flag(name):
        return texto(name) in ("1", "true", "sim")

    sort = texto("sort", "relevance")
    cond = texto("condicao").lower()
    publicado = inteiro("publicado", 0)
    cap_raw = texto("capacidade").upper().replace(" ", "")
    capacidade = {"256GB": "256GB", "512GB": "512GB", "1TB": "1TB", "2TB": "2TB"}.get(
        {"256G": "256GB", "512G": "512GB", "1T": "1TB", "2T": "2TB"}.get(cap_raw, cap_raw), ""
    )
    return SimpleNamespace(
        q=texto("q"),
        pmin=numero("min"),
        pmax=numero("max"),
        limit=max(1, min(inteiro("limit", 30), 60)),
        page=max(1, inteiro("page", 1)),
        sort=sort if sort in SORTS_LOCAIS + SORTS_DIRETOS else "relevance",
        similares=flag("similares") or flag("ampliar"),
        usar_original=flag("usar_original"),
        idioma=texto("idioma", "auto").lower() if texto("idioma", "auto").lower() in ("auto", "pt", "en", "zh") else "auto",
        global_=flag("global"),
        cond=cond if cond in ("novo", "lacrado", "99", "95", "usado") else "",
        ocultar_iscas=flag("ocultar_iscas"),
        sem_alertas=flag("sem_alertas"),
        so_daigou=flag("so_daigou"),
        capacidade=capacidade,
        publicado=publicado if publicado in (3, 7, 14) else 0,
        quick=[f for f in texto("quick").split(",") if f in QUICK_FILTERS],
    )


def _buscar_direto(p, consultas, taxa):
    """Goofish oficial. Devolve (itens, consulta_usada, consultas_buscadas); levanta se tudo falhar."""
    def um(termo):
        return gd.search(
            termo,
            page=p.page,
            rows_per_page=30,
            taxa=taxa,
            sort=p.sort,
            publish_days=p.publicado,
            quick_filters=p.quick,
            price_min=p.pmin,
            price_max=p.pmax,
        )

    if p.global_ or p.similares:
        alvo = list(consultas)[: (6 if p.global_ else 4)]
        itens, erros = _coletar_paralelo(um, alvo)
        if erros and not itens:
            raise gd.GoofishError(erros[0])
        return itens, alvo[0], alvo
    for termo in consultas:
        itens = um(termo)
        if itens:
            return itens, termo, [termo]
    return [], consultas[0], [consultas[0]]


def _variacoes_formato(q):
    """Variacoes simples do termo para aumentar a chance de resposta rapida do Hubbuy."""
    q = " ".join((q or "").split())
    out = []
    joined = re.sub(r"(?<=[A-Za-z])\s+(?=\d)", "", q)
    if joined != q:
        out.append(joined)
    # nao separa siglas de hardware/capacidade como DDR5 -> DDR 5 ou 32GB -> 32 GB
    if not re.search(r"\b(?:ddr[345]|pc[45]|gddr\d|hbm\d|wifi\d|lpddr\d)\b", q, re.I):
        sep = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", q)
        if sep != q:
            out.append(sep)
    return out


def _candidatos_busca(q, primaria, extras, limite=3):
    cands = []

    def add(x):
        # remove tokens repetidos em sequencia (ex.: "日本 日本 代购" -> "日本 代购")
        partes = []
        for tok in str(x or "").split():
            if not partes or partes[-1].lower() != tok.lower():
                partes.append(tok)
        x = " ".join(partes)
        if x and x.lower() not in {c.lower() for c in cands}:
            cands.append(x)

    add(primaria)
    # Prioriza variacoes curadas (traducao remota, EN, 32GB, 16*2, 拆机, 全新)
    for v in extras or []:
        add(v)
        if len(cands) >= limite:
            return cands[:limite]
    add(q)
    for base in list(cands):
        for v in _variacoes_formato(base):
            add(v)
            if len(cands) >= limite:
                return cands[:limite]
    # fallback: ultimo token de modelo (ex.: "rtx 3060" -> "3060"), ignorando capacidades soltas ("32G", "1TB")
    for base in [primaria, q]:
        toks = [t for t in re.split(r"\s+", base) if t]
        if len(toks) > 1:
            last = toks[-1]
            if (
                len(last) >= 3
                and any(ch.isdigit() for ch in last)
                and not re.match(r"^\d+(?:tb|gb|t|g|mhz)$", last, re.I)
            ):
                add(last)
                if len(cands) >= limite:
                    return cands[:limite]
    for v in bg.gerar_variantes(q, 4) + bg.gerar_variantes(primaria, 3):
        add(v)
        if len(cands) >= limite:
            break
    return cands[:limite]


def _corrida_hubbuy(cands, page, deadline=10, timeout=11, hedge=4.0):
    """Consultas em paralelo com 'hedge' escalonado: comeca so pela principal e
    so dispara a proxima se ela demorar (menos carga no Hubbuy, mesma velocidade)."""
    if not cands:
        return None, None
    ex = cf.ThreadPoolExecutor(max_workers=min(3, len(cands)))
    pendentes, por_iniciar = {}, list(cands)[:3]
    achado, erro, respondeu = None, None, False
    fim = time.time() + deadline
    proximo_hedge = 0.0

    def lancar():
        termo = por_iniciar.pop(0)
        f = ex.submit(_fetch_hubbuy, termo, page, 0, timeout)
        pendentes[f] = termo

    try:
        lancar()
        proximo_hedge = time.time() + hedge
        while time.time() < fim:
            if not pendentes and not por_iniciar:
                break
            if por_iniciar and (not pendentes or time.time() >= proximo_hedge):
                lancar()
                proximo_hedge = time.time() + 3.0
            espera = max(0.05, fim - time.time())
            if por_iniciar and pendentes:
                espera = max(0.05, min(espera, max(0.05, proximo_hedge - time.time())))
            done, _ = cf.wait(
                list(pendentes.keys()), timeout=espera, return_when=cf.FIRST_COMPLETED
            )
            if not done:
                continue
            for f in done:
                termo = pendentes.pop(f)
                try:
                    raw = f.result() or []
                    respondeu = True
                except Exception as e:  # noqa: BLE001
                    raw = []
                    erro = str(e) or type(e).__name__
                if not raw and por_iniciar:
                    # vazio: nao espera o intervalo do hedge para tentar a proxima
                    proximo_hedge = 0.0
                if raw and achado is None:
                    achado = (termo, raw)
            if achado:
                break
            if por_iniciar and not pendentes:
                lancar()
                proximo_hedge = time.time() + 3.0
    finally:
        for f in list(pendentes):
            f.cancel()
        ex.shutdown(wait=False, cancel_futures=True)
    return achado, (None if (achado or respondeu) else erro)


HUBBUY_PAGE_FULL = 8  # Hubbuy limita cada pagina do Xianyu a 10 anuncios


def _buscar_hubbuy(p, consultas, extras, taxa):
    """Hubbuy (sem login). Devolve dict com itens crus e o que foi usado."""
    r = {
        "itens": [],
        "tamanho": 0,
        "consulta": consultas[0],
        "consultas_buscadas": [],
        "variacoes": False,
        "erro": None,
    }

    if not _provider_disponivel("hubbuy"):
        r["erro"] = "Hubbuy temporariamente indisponível (circuit breaker ativo)"
        return r

    if p.global_:
        raw, erros = _coletar_paralelo(
            lambda t: _fetch_hubbuy(t, p.page, 1, 14), consultas, timeout=28, workers=2
        )
        r["itens"] = build_items(raw, taxa, None, None)
        r["tamanho"] = len(raw)
        r["consultas_buscadas"] = list(consultas)
        r["erro"] = erros[0] if erros and not raw else None
        return r

    # Modo ampliado (PT/EN/ZH + variacoes): usa concorrencia moderada (workers=2)
    # porque o Hubbuy devolve vazio transitorio quando recebe muitas chamadas juntas.
    if p.similares:
        variantes = _candidatos_busca(p.q, consultas[0], extras, limite=5)
        raw_partes, erros = [], []

        def _buscar_var(termo):
            res = _fetch_hubbuy(termo, p.page, 1, 16)
            return [(termo, res)] if res else []

        pares, erros = _coletar_paralelo(_buscar_var, variantes, timeout=30, workers=2)
        usadas = []
        for termo, lote in pares:
            if termo not in usadas:
                usadas.append(termo)
            raw_partes.extend(lote)
        if raw_partes:
            r["consulta"] = usadas[0]
            r["consultas_buscadas"] = usadas
            r["variacoes"] = len(usadas) > 1 or usadas[0].lower() != p.q.lower()
            r["tamanho"] = max((len(lote) for _, lote in pares), default=0)
            r["itens"] = build_items(raw_partes, taxa, None, None)
            if p.page <= 2:
                threading.Thread(target=_prefetch_pagina, args=(usadas[0], p.page + 1), daemon=True).start()
            return r
        r["erro"] = erros[0] if erros else None
        r["consultas_buscadas"] = list(variantes)
        return r

    cands = _candidatos_busca(p.q, consultas[0], extras, limite=3)
    # Hubbuy devolve no maximo 10 itens por pagina: busca multiplas paginas conforme limit
    pages_needed = max(1, min(4, (p.limit + 9) // 10))
    start_page = (p.page - 1) * pages_needed + 1

    achado, erro_msg = _corrida_hubbuy(cands, start_page, deadline=15, timeout=14, hedge=4.5)
    if not achado and erro_msg:
        # so tenta segunda chance se a primeira falhou de verdade (erro/timeout)
        achado, erro_msg = _corrida_hubbuy(cands[:2], start_page, deadline=9, timeout=11, hedge=3.5)

    raw = []
    ultimo_tamanho = 0
    if achado:
        termo, raw = achado
        ultimo_tamanho = len(raw)
        r["consulta"] = termo
        r["consultas_buscadas"] = [termo]
        r["variacoes"] = termo.lower() != p.q.lower()
        for offset in range(1, pages_needed):
            if ultimo_tamanho < HUBBUY_PAGE_FULL:
                break
            try:
                mais_raw = _fetch_hubbuy(termo, start_page + offset, 1, 12)
            except Exception:  # noqa: BLE001
                break
            if not mais_raw:
                ultimo_tamanho = 0
                break
            raw = list(raw) + list(mais_raw)
            ultimo_tamanho = len(mais_raw)
        if p.page <= 2 and ultimo_tamanho >= HUBBUY_PAGE_FULL:
            threading.Thread(
                target=_prefetch_pagina, args=(termo, start_page + pages_needed), daemon=True
            ).start()
    else:
        r["erro"] = erro_msg

    r["tamanho"] = ultimo_tamanho if achado else 0
    r["itens"] = build_items(raw, taxa, None, None)
    return r


def filtrar(itens, p, direto):
    """Aplica os filtros locais. Devolve (itens, contagem_de_ocultados)."""
    ocultados = {"iscas": 0, "alertas": 0, "condicao": 0, "preco": 0, "global": 0, "frete": 0, "daigou": 0, "capacidade": 0}
    saida, vistos = [], set()
    for it in itens:
        oid = str(it.get("id") or "")
        if not oid or oid in vistos:
            continue
        vistos.add(oid)
        preco = float(it.get("preco_cny") or 0)
        if getattr(p, "so_daigou", False) and not it.get("daigou"):
            ocultados["daigou"] += 1
        elif getattr(p, "capacidade", "") and not compra.tem_versao(it, p.capacidade):
            ocultados["capacidade"] += 1
        elif p.global_ and not compra.is_global_item(it):
            ocultados["global"] += 1
        elif (p.pmin is not None and preco < p.pmin) or (p.pmax is not None and preco > p.pmax):
            ocultados["preco"] += 1
        elif p.ocultar_iscas and compra.nao_e_venda(it):
            ocultados["iscas"] += 1
        elif p.sem_alertas and it.get("alertas"):
            ocultados["alertas"] += 1
        elif not compra.combina_condicao(it, p.cond):
            ocultados["condicao"] += 1
        elif not direto and "filterNew" in p.quick and not compra.combina_condicao(it, "novo"):
            ocultados["condicao"] += 1
        elif not direto and "filterFreePostage" in p.quick and not it.get("frete_gratis"):
            ocultados["frete"] += 1
        else:
            saida.append(it)
    cap = getattr(p, "capacidade", "")

    def preco_ord(x):
        if cap:
            pv = compra.preco_versao(x, cap)
            if pv is not None:
                return pv
        return float(x.get("preco_cny") or 0)

    medianas = compra.calcular_medianas(saida, preco_fn=preco_ord)
    for it in saida:
        sub = it.get("sub_condicao") or ""
        nota = it.get("nota_condicao")
        if sub in ("lacrado", "novo") or (nota is not None and nota >= 100):
            med_ref = medianas["novos"] or medianas["geral"]
        elif sub == "usado" or (nota is not None and nota < 100):
            med_ref = medianas["usados"] or medianas["geral"]
        else:
            med_ref = medianas["geral"]
        it["compra"] = compra.avaliar_compra(it, med_ref, preco_override=preco_ord(it))

    if p.sort == "price":
        saida.sort(key=lambda x: (preco_ord(x), x["id"]))
    elif p.sort == "-price":
        saida.sort(key=lambda x: (-preco_ord(x), x["id"]))
    elif p.sort == "deal":
        vals = sorted(preco_ord(x) for x in saida if preco_ord(x) > 0)
        med = vals[len(vals) // 2] if vals else 0
        saida.sort(key=lambda x: ((preco_ord(x) / med) if (med and preco_ord(x) > 0) else 9e9, x["id"]))
    elif p.sort == "best":
        saida.sort(key=lambda x: (-(x.get("compra") or {}).get("score", 0), preco_ord(x), x["id"]))
    return saida, ocultados, medianas


def do_search(params):
    p = _ler_params(params)
    if not p.q:
        return {"error": "Informe o termo de busca."}, 400
    t_inicio_busca = time.time()

    session = HTTP_SESSION
    info = get_rate(session)
    taxa = 1.0 / info["cny_brl"] if info["cny_brl"] else None

    # Traducao PT/EN -> ZH (dicionario local + fallback remoto) e candidatas de busca
    traducao_remota = False
    traducao_en = None
    sugestoes_goofish = []
    if getattr(p, "usar_original", False):
        cands = [p.q]
        _, termos = tr.traduzir(p.q)
    else:
        exp = tr.candidatos_ampliados(
            p.q,
            tradutor_fn=lambda txt, de, para: autotr.traduzir(txt, de=de, para=para, timeout=5),
            ampliar=p.similares,
            idioma=getattr(p, "idioma", "auto"),
        )
        cands = exp["cands"]
        termos = exp["termos"]
        traducao_remota = exp["traducao_remota"]
        traducao_en = exp["traducao_en"]
        # Sugestoes anonimas do proprio Goofish: costumam trazer o tipo do produto
        # junto da marca/modelo (ex.: "llano v12" -> "llano散热器v12"). Quando a
        # sugestao preserva os tokens do usuario e acrescenta contexto em chines,
        # ela vira a primeira candidata (mais fiel ao que os anuncios usam).
        try:
            q_tokens = [t for t in re.findall(r"[a-z0-9]+", p.q.lower()) if len(t) >= 2]
            for s in gd.suggest(p.q, timeout=5) or []:
                txt = (s.get("text") if isinstance(s, dict) else str(s) or "").strip()
                if not txt or txt.lower() == p.q.lower():
                    continue
                compact = txt.lower().replace(" ", "")
                if q_tokens and not all(tok in compact for tok in q_tokens):
                    continue
                if txt in sugestoes_goofish:
                    continue
                sugestoes_goofish.append(txt)
                if len(sugestoes_goofish) >= 4:
                    break
            if sugestoes_goofish and not tr.tem_chines(p.q):
                promovidas = []
                for s in sugestoes_goofish:
                    cjk = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff")
                    if 0 < cjk <= 8 and s.lower() not in {c.lower() for c in cands}:
                        promovidas.append(s)
                if promovidas:
                    cands = promovidas + [c for c in cands if c.lower() not in {x.lower() for x in promovidas}]
                    for s in promovidas:
                        for tok in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", s.lower()):
                            if tok not in termos:
                                termos.append(tok)
        except Exception:  # noqa: BLE001
            pass
    primaria = cands[0] if cands else p.q
    extras = []
    if p.cond == "lacrado":
        for suf in ("全新未拆", "未拆封"):
            v = f"{primaria} {suf}".strip()
            if suf not in primaria and v.lower() not in {primaria.lower(), p.q.lower()}:
                extras.append(v)
    elif p.cond == "novo" and "全新" not in primaria:
        extras.append(f"{primaria} 全新".strip())
    for v in sugestoes_goofish + cands[1:] + bg.gerar_variantes(p.q, 4) + bg.gerar_variantes(primaria, 3):
        if v and v.lower() not in {primaria.lower(), p.q.lower()} and v not in extras:
            extras.append(v)

    if p.global_:
        consultas = global_queries(primaria)
        termo_contagem = primaria if compra.pede_versao_global(primaria) else f"{primaria} 港版"
    else:
        consultas = [primaria]
        termo_contagem = primaria
    with CACHE_LOCK:
        _hit = GOOFISH_HIT_CACHE.get(termo_contagem)
    total_em_cache = _hit[1] if (_hit and time.time() - _hit[0] < GOOFISH_HIT_TTL) else None
    if not _hit or total_em_cache is None:
        HIT_POOL.submit(goofish_hitnum, termo_contagem)

    itens, fonte, goofish_erro = [], "hubbuy", None
    consulta_usada, usou_variacoes, tamanho = primaria, False, 0
    consultas_buscadas = []
    consultas_ia, ia_usada, fontes_usadas = [], False, []
    hubbuy_erro = None

    # 1) Goofish oficial se ha cookie de login (`unb`) ou GOOFISH_FORCE_DIRECT=1
    if gd.available():
        diretas = list(consultas)
        if p.similares and not p.global_:
            for v in extras:
                if v.lower() not in {d.lower() for d in diretas}:
                    diretas.append(v)
        elif not p.global_ and primaria.lower() != p.q.lower():
            diretas.append(p.q)
        try:
            itens, consulta_usada, consultas_buscadas = _buscar_direto(p, diretas, taxa)
            guardar(itens)
            tamanho = len(itens)
            fonte = "goofish"
            usou_variacoes = len(consultas_buscadas) > 1
        except Exception as e:  # noqa: BLE001
            goofish_erro = str(e)

    # 2) Fallback: Hubbuy (funciona sem login a partir do Brasil)
    em_cache_antigo = False
    cache_idade_s = None
    if fonte == "goofish":
        fontes_usadas = ["goofish"]
    else:
        r = _buscar_hubbuy(p, consultas, extras, taxa)
        itens, tamanho = r["itens"], r["tamanho"]
        consulta_usada, usou_variacoes = r["consulta"], r["variacoes"]
        consultas_buscadas = r.get("consultas_buscadas") or ([consulta_usada] if consulta_usada else [])
        hubbuy_erro = r.get("erro")
        if itens:
            fontes_usadas = ["hubbuy"]
            # 2a) "Ampliar busca" com sessão CSSBuy: soma anúncios do CSSBuy aos do Hubbuy
            if p.similares and not p.global_ and cbp.has_session() and _provider_disponivel("cssbuy"):
                raw_cb = _fetch_cssbuy(consulta_usada or primaria, p.page, timeout=32)
                if raw_cb:
                    extras_cb = build_items(raw_cb, taxa, None, None)
                    vistos_cb = {str(x.get("id") or "") for x in itens}
                    novos_cb = [x for x in extras_cb if str(x.get("id") or "") not in vistos_cb]
                    if novos_cb:
                        itens = itens + novos_cb
                        tamanho = max(tamanho, len(raw_cb))
                        fontes_usadas.append("cssbuy")
        # 2b) Fallback com IA: se a busca normal voltou vazia, a IA reescreve e tenta de novo
        if (
            not itens
            and os.environ.get("GOOFISH_AI_AUTO_SEARCH", "1") != "0"
            and not getattr(p, "usar_original", False)
            and not p.global_
            and (time.time() - t_inicio_busca) < 12
            and _provider_disponivel("hubbuy")
        ):
            try:
                if ia.public_config().get("has_key"):
                    ia_info = ia.reescrever_busca(p.q)
                    consultas_ia = ia_info.get("consultas") or []
                    for termo_ia in consultas_ia[:2]:
                        termo_ia = str(termo_ia or "").strip()
                        if not termo_ia:
                            continue
                        if (time.time() - t_inicio_busca) >= 20:
                            break
                        try:
                            raw_ia = _fetch_hubbuy(termo_ia, p.page, 0, 8)
                        except Exception:  # noqa: BLE001
                            raw_ia = []
                        if raw_ia:
                            itens = build_items(raw_ia, taxa, None, None)
                            tamanho = len(raw_ia)
                            consulta_usada = termo_ia
                            consultas_buscadas = [termo_ia]
                            usou_variacoes = termo_ia.lower() != p.q.lower()
                            ia_usada = True
                            fontes_usadas = ["hubbuy", "ia"]
                            break
            except Exception:  # noqa: BLE001
                pass
        # 2b1) Fallback: conta CSSBuy (se conectada) como provedor extra do Xianyu
        if not itens and cbp.has_session() and _provider_disponivel("cssbuy"):
            cands_cb = []
            for t_cb in [primaria, p.q] + list(consultas_ia[:2]) + list(extras[:2]):
                t_cb = str(t_cb or "").strip()
                if t_cb and t_cb not in cands_cb:
                    cands_cb.append(t_cb)
            for t_cb in cands_cb[:4]:
                raw_cb = _fetch_cssbuy(t_cb, p.page, timeout=34)
                if raw_cb:
                    itens = build_items(raw_cb, taxa, None, None)
                    tamanho = len(raw_cb)
                    fonte = "cssbuy"
                    consulta_usada = t_cb
                    consultas_buscadas = [t_cb]
                    usou_variacoes = t_cb.lower() != p.q.lower()
                    fontes_usadas = ["cssbuy"]
                    hubbuy_erro = None
                    em_cache_antigo = False
                    break
        # 2b2) Fallback: provedor extra opcional (EveryInfra), se houver chave configurada
        if not itens and os.environ.get("EVERYINFRA_API_KEY", "").strip() and p.page == 1:
            for termo_ev in [p.q, primaria] + list(consultas_ia[:2]):
                termo_ev = str(termo_ev or "").strip()
                if not termo_ev:
                    continue
                raw_ev = _fetch_everyinfra(termo_ev, timeout=18)
                if raw_ev:
                    itens = build_items(raw_ev, taxa, None, None)
                    tamanho = len(raw_ev)
                    consulta_usada = termo_ev
                    consultas_buscadas = [termo_ev]
                    usou_variacoes = termo_ev.lower() != p.q.lower()
                    fontes_usadas = ["everyinfra"]
                    hubbuy_erro = None
                    em_cache_antigo = False
                    break
        # 2c) Fallback: resultados salvos de buscas anteriores (ate 7 dias)
        if not itens:
            termos_resgate = [primaria] + extras + ([p.q] if p.q else [])
            stale_raw, stale_termo, stale_idade = _buscar_cache_antigo(termos_resgate, page=p.page)
            if stale_raw:
                itens = build_items(stale_raw, taxa, None, None)
                tamanho = len(stale_raw)
                consulta_usada = stale_termo or primaria
                em_cache_antigo = True
                cache_idade_s = stale_idade
                consultas_buscadas = [consulta_usada]
                fontes_usadas = ["cache"]
                if stale_termo:
                    threading.Thread(target=_refresh_page_bg, args=(stale_termo, p.page), daemon=True).start()
        # 2d) Fallback: catalogo local de vendedores importados (funciona mesmo offline)
        if not itens:
            try:
                cs_params = {"q": [p.q], "limit": [str(min(p.limit, 24))], "page": [str(p.page)]}
                if p.pmin:
                    cs_params["min"] = [str(p.pmin)]
                if p.pmax:
                    cs_params["max"] = [str(p.pmax)]
                cs_res, cs_st = do_catalog_search(cs_params)
                if cs_st == 200 and cs_res.get("itens"):
                    itens = cs_res["itens"]
                    tamanho = len(itens)
                    fonte = "catalogo"
                    consulta_usada = p.q
                    consultas_buscadas = [p.q]
                    fontes_usadas = ["catalogo"]
                    em_cache_antigo = False
                    hubbuy_erro = None
                    _provider_ok("catalogo")
            except Exception:  # noqa: BLE001
                pass
        if not itens and hubbuy_erro:
            return {"error": f"O Hubbuy não respondeu: {hubbuy_erro}"}, 502

    direto = fonte == "goofish"
    itens, ocultados, medianas = filtrar(itens, p, direto)
    # Marca precos fora do padrao APOS filtrar iscas/alugueis/condicao, separando novos e usados
    novos_grp = [x for x in itens if (x.get("sub_condicao") or "") in ("lacrado", "novo") or (x.get("nota_condicao") or 0) >= 100]
    usados_grp = [x for x in itens if x not in novos_grp]
    if len(novos_grp) >= 6:
        compra.marcar_precos_fora_do_padrao(novos_grp)
    if len(usados_grp) >= 6:
        compra.marcar_precos_fora_do_padrao(usados_grp)
    if len(novos_grp) < 6 and len(usados_grp) < 6:
        compra.marcar_precos_fora_do_padrao(itens)
    total_bruto = len(itens)

    ignorados = []
    if not direto:
        ignorados += [f for f in p.quick if f not in QUICK_LOCAIS]
        if p.sort in SORTS_DIRETOS:
            ignorados.append(p.sort)
        if p.publicado:
            ignorados.append("publicado")

    has_more = tamanho >= HUBBUY_PAGE_FULL or len(itens) > p.limit
    itens = itens[: p.limit]
    total_oficial = total_em_cache

    consultas_sugeridas = _candidatos_busca(p.q, primaria, extras, limite=5)
    return {
        "query": p.q,
        "itens": itens,
        "cny_brl": info["cny_brl"],
        "total": len(itens),
        "total_bruto": total_bruto,
        "fonte": fonte,
        "fontes_usadas": fontes_usadas,
        "ia_usada": ia_usada,
        "consultas_ia": consultas_ia,
        "goofish_total": total_oficial,
        "goofish_erro": goofish_erro,
        "consulta_usada": consulta_usada,
        "consultas_buscadas": consultas_buscadas,
        "consultas_sugeridas": consultas_sugeridas,
        "em_cache_antigo": em_cache_antigo,
        "cache_idade_s": cache_idade_s,
        "consulta_traduzida": primaria if primaria.lower() != p.q.lower() else None,
        "traducao_remota": traducao_remota,
        "traducao_en": traducao_en,
        "usar_original": getattr(p, "usar_original", False),
        "usou_similares": usou_variacoes,
        "termos": termos,
        "has_more": has_more,
        "medianas": medianas,
        "ocultados": ocultados,
        "filtros_ignorados": ignorados,
        "filtro_global": p.global_,
        "consultas_globais": consultas if p.global_ else [],
    }, 200


def do_similar(params):
    oid = (params.get("id") or [""])[0].strip()
    if not oid:
        return {"error": "Informe o id do item."}, 400

    title = (params.get("title") or [""])[0].strip()
    try:
        price = float((params.get("price") or ["0"])[0].replace(",", ".") or 0)
    except ValueError:
        price = 0.0
    try:
        limit = max(1, min(int((params.get("limit") or ["24"])[0]), 60))
    except ValueError:
        limit = 24
    refresh = (params.get("refresh") or ["0"])[0] in ("1", "true")

    cached_item = None
    with CACHE_LOCK:
        cached_item = ITEM_CACHE.get(oid)
    if cached_item and not title:
        title = cached_item.get("descricao") or cached_item.get("titulo") or ""
        if not price:
            price = cached_item.get("preco_cny") or 0.0
    if not title:
        return {
            "error": "Nao sei o titulo desse item. Busque pelo termo primeiro ou passe title/preco na URL."
        }, 404

    cache_key = (oid, title[:80], round(price, 2), limit)
    now = time.time()
    if not refresh:
        with CACHE_LOCK:
            hit = SIMILAR_CACHE.get(cache_key)
        if hit and now - hit[0] < SIMILAR_TTL:
            return hit[1], 200

    session = HTTP_SESSION
    taxa = divisor_brl(session)

    fonte = "hubbuy"
    goofish_erro = None

    # 1) Similares oficiais do Goofish (mtop.taobao.idle.item.web.recommend.list)
    if gd.available():
        try:
            diretos, vistos = [], set()
            paginas = max(1, min(3, (limit + 29) // 30))
            for pg in range(1, paginas + 1):
                lote = gd.recommend(oid, page=pg, page_size=30, taxa=taxa)
                for x in lote:
                    if x["id"] == str(oid) or x["id"] in vistos:
                        continue
                    vistos.add(x["id"])
                    diretos.append(x)
                if len(lote) < 30:
                    break
            if diretos:
                base = sim.extract(title)
                info = {
                    "brand": base.get("brand"),
                    "zh": base.get("zh"),
                    "core": base.get("core"),
                    "queries": [],
                }
                itens = guardar(diretos[:limit])
                fonte = "goofish"
                result = {
                    "id": oid,
                    "itens": itens,
                    "base": info,
                    "total": len(itens),
                    "fonte": fonte,
                    "goofish_erro": None,
                }
                with CACHE_LOCK:
                    SIMILAR_CACHE[cache_key] = (now, result)
                return result, 200
        except Exception as e:  # noqa: BLE001
            goofish_erro = str(e)

    # 2) Fallback: similares por variacoes de busca no Hubbuy (similar.py)
    itens, info = sim.find_similar(
        oid,
        title,
        price,
        limit=limit,
        taxa=taxa,
        montar_item=bg.montar_item,
    )
    guardar(itens)

    result = {
        "id": oid,
        "itens": itens,
        "base": info,
        "total": len(itens),
        "fonte": fonte,
        "goofish_erro": goofish_erro,
    }
    with CACHE_LOCK:
        SIMILAR_CACHE[cache_key] = (now, result)
        if len(SIMILAR_CACHE) > 300:
            for k in list(SIMILAR_CACHE.keys())[:100]:
                SIMILAR_CACHE.pop(k, None)
    return result, 200


def do_feed(params):
    try:
        page = max(1, min(int((params.get("page") or ["1"])[0]), 5))
    except ValueError:
        page = 1
    info = get_rate(HTTP_SESSION)
    taxa = 1.0 / info["cny_brl"] if info["cny_brl"] else None
    try:
        itens = guardar(gd.feed(page=page, taxa=taxa))
    except gd.GoofishError as e:
        return {"error": f"Feed do Goofish: {e}"}, 502
    return {
        "itens": itens,
        "cny_brl": info["cny_brl"],
        "total": len(itens),
        "fonte": "goofish",
        "pagina": page,
    }, 200


def do_hitnum(params):
    q = (params.get("q") or [""])[0].strip()
    if not q:
        return {"error": "Informe o termo de busca."}, 400
    n = goofish_hitnum(q)
    if n is None:
        return {"error": "Nao foi possivel consultar a contagem no Goofish."}, 502
    return {"query": q, "total": n, "fonte": "goofish"}, 200


def do_suggest(params):
    q = (params.get("q") or [""])[0].strip()
    if not q:
        return {"error": "Informe o termo de busca."}, 400
    traduzida, _ = tr.traduzir(q)
    consulta_trad = traduzida if (traduzida.lower() != q.lower() and tr.tem_chines(traduzida)) else None
    sugestoes, vistos, erro = [], set(), None

    def _add(txt, origem="goofish"):
        txt = (txt or "").strip()
        k = txt.lower()
        if txt and k not in vistos:
            vistos.add(k)
            sugestoes.append({"text": txt, "origem": origem})

    if consulta_trad:
        _add(consulta_trad, "traducao")
        try:
            for s in gd.suggest(consulta_trad) or []:
                _add(s.get("text") if isinstance(s, dict) else str(s), "goofish")
        except gd.GoofishError as e:
            erro = e

    try:
        for s in gd.suggest(q) or []:
            _add(s.get("text") if isinstance(s, dict) else str(s), "goofish")
    except gd.GoofishError as e:
        if not sugestoes:
            erro = e

    if not sugestoes and erro:
        return {"error": f"Sugestoes do Goofish: {erro}"}, 502
    return {
        "query": q,
        "consulta_traduzida": consulta_trad,
        "sugestoes": sugestoes[:10],
        "fonte": "goofish",
    }, 200


def do_link(params):
    texto = (params.get("texto") or [""])[0].strip()[:2000]
    if not texto:
        return {"error": "Cole um link ou código do anúncio."}, 400
    oid = compra.extrair_id(texto)
    if not oid:
        return {
            "error": "Não achei o código do anúncio. Cole o link do Goofish, do CSSBuy "
            "ou o link m.tb.cn do botão compartilhar do app."
        }, 404
    with CACHE_LOCK:
        item = ITEM_CACHE.get(oid)
    return {
        "id": oid,
        "url_goofish": f"https://www.goofish.com/item?id={oid}",
        "url_cssbuy": f"https://www.cssbuy.com/item-xianyu-{oid}.html",
        "item": item,
    }, 200


def do_item(params):
    """Detalhe completo do anuncio: galeria de fotos, vendedor, descricao."""
    oid = (params.get("id") or [""])[0].strip()
    if not oid:
        return {"error": "Informe o id do item."}, 400
    refresh = (params.get("refresh") or ["0"])[0] in ("1", "true")
    now = time.time()
    with CACHE_LOCK:
        cached = ITEM_CACHE.get(oid)
        hit = ITEM_DETAIL_CACHE.get(oid)
    if hit and not refresh and now - hit[0] < ITEM_DETAIL_TTL:
        return {"item": hit[1], "fonte": "goofish", "login_required": False}, 200

    erro = None
    login_required = False
    info = get_rate(HTTP_SESSION)
    cny_brl = info.get("cny_brl") if isinstance(info, dict) else None
    taxa = (1.0 / cny_brl) if cny_brl else None

    def _devolver(det, fonte="goofish"):
        if cached:
            merged = dict(cached)
            for k, v in det.items():
                if v not in (None, "", [], {}):
                    merged[k] = v
            det = merged
        if not det.get("imagens"):
            det["imagens"] = [det.get("imagem")] if det.get("imagem") else []
        try:
            frete_antes = bool(det.get("frete_gratis"))
            alertas_antes = list(det.get("alertas") or [])
            analise = compra.analisar(
                det.get("descricao") or det.get("titulo") or "",
                det.get("preco_cny"),
                det.get("loja") or "",
            )
            # Preserva alertas ja existentes (ex.: "barato" ou mock de cache) e soma os novos da descricao
            vistos_a = {a.get("id") for a in alertas_antes if isinstance(a, dict)}
            alertas_merged = list(alertas_antes)
            for a in analise.get("alertas") or []:
                if a.get("id") not in vistos_a:
                    alertas_merged.append(a)
                    vistos_a.add(a.get("id"))
            det["alertas"] = alertas_merged
            if frete_antes or analise.get("frete_gratis") or "包邮" in (det.get("tags") or []):
                det["frete_gratis"] = True
            for k in ("nota_condicao", "sub_condicao", "condicao", "specs", "destaques", "daigou", "daigou_origem", "versoes", "capacidades"):
                v = analise.get(k)
                if v not in (None, "", [], False):
                    det[k] = v
                elif k not in det:
                    det[k] = v
        except Exception:  # noqa: BLE001
            pass
        with CACHE_LOCK:
            ITEM_CACHE[oid] = det
            ITEM_DETAIL_CACHE[oid] = (now, det)
        return {
            "item": det,
            "fonte": fonte,
            "login_required": False,
            "imagens_completas": len(det.get("imagens") or []) > 1,
        }, 200

    # 1) Detalhe publico (funciona sem login e traz todas as fotos: itemDO.imageInfos)
    try:
        det = gd.detail_public(oid, taxa=taxa)
        if det:
            return _devolver(det)
    except gd.GoofishError as e:
        erro = str(e)
    except Exception as e:  # noqa: BLE001
        erro = str(e)

    # 2) Com login, tenta o detalhe oficial completo como complemento
    if gd.available():
        try:
            det = gd.detail(oid, taxa=taxa)
            if det:
                return _devolver(det)
        except gd.GoofishLoginRequired as e:
            login_required = True
            erro = str(e)
        except Exception as e:  # noqa: BLE001
            erro = str(e)

    if cached:
        item = dict(cached)
        if not item.get("imagens"):
            item["imagens"] = [item.get("imagem")] if item.get("imagem") else []
        return {
            "item": item,
            "fonte": "cache",
            "login_required": login_required,
            "aviso": erro or "Não foi possível carregar o detalhe agora.",
        }, 200

    return {
        "error": "Detalhe indisponível agora. Busque o anúncio primeiro para carregá-lo no cache."
    }, 404


def do_sellers(payload):
    """Consulta reputacao/confiabilidade dos vendedores em lote usando cache de detalhe."""
    raw_ids = (payload or {}).get("ids") if isinstance(payload, dict) else []
    if not isinstance(raw_ids, list):
        return {"error": "Informe uma lista 'ids'."}, 400
    ids, vistos = [], set()
    for x in raw_ids:
        oid = re.sub(r"\D", "", str(x or ""))
        if oid and oid not in vistos:
            vistos.add(oid)
            ids.append(oid)
        if len(ids) >= 24:
            break
    if not ids:
        return {"vendedores": {}, "erros": 0}, 200

    now = time.time()
    vendedores, faltando = {}, []
    with CACHE_LOCK:
        for oid in ids:
            hit = ITEM_DETAIL_CACHE.get(oid)
            if hit and now - hit[0] < ITEM_DETAIL_TTL:
                det = hit[1]
                vendedores[oid] = {
                    "vendedor_info": det.get("vendedor_info") or {},
                    "loja": det.get("loja") or "",
                    "cidade": det.get("cidade") or "",
                    "seller_id": det.get("seller_id") or "",
                    "avatar_vendedor": det.get("avatar_vendedor") or "",
                }
            else:
                faltando.append(oid)

    erros = 0
    if faltando:
        info = get_rate(HTTP_SESSION)
        taxa = 1.0 / info["cny_brl"] if info["cny_brl"] else None
        bloqueado = threading.Event()

        def _buscar_um(oid):
            if bloqueado.is_set():
                return oid, None, "skip"
            try:
                det = gd.detail_public(oid, taxa=taxa)
            except (gd.GoofishRiskError, gd.GoofishLoginRequired) as e:
                bloqueado.set()
                return oid, None, str(e)
            except Exception as e:  # noqa: BLE001
                return oid, None, str(e)
            if det and isinstance(det, dict):
                with CACHE_LOCK:
                    cached = ITEM_CACHE.get(oid) or {}
                    merged = dict(cached)
                    for k, v in det.items():
                        if v not in (None, "", []):
                            merged[k] = v
                    ITEM_CACHE[oid] = merged
                    ITEM_DETAIL_CACHE[oid] = (time.time(), merged)
                return oid, merged, None
            return oid, None, "vazio"

        ex = cf.ThreadPoolExecutor(max_workers=min(3, len(faltando)))
        try:
            futs = [ex.submit(_buscar_um, oid) for oid in faltando]
            cf.wait(futs, timeout=16)
            for f in futs:
                if not f.done():
                    erros += 1
                    continue
                oid, det, err = f.result()
                if det:
                    vendedores[oid] = {
                        "vendedor_info": det.get("vendedor_info") or {},
                        "loja": det.get("loja") or "",
                        "cidade": det.get("cidade") or "",
                        "seller_id": det.get("seller_id") or "",
                        "avatar_vendedor": det.get("avatar_vendedor") or "",
                    }
                elif err and err != "skip":
                    erros += 1
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

    return {"vendedores": vendedores, "erros": erros}, 200


# ---------------------------------------------------------------------------
# Vendedores do Goofish + catalogo local (funciona sem login)
# ---------------------------------------------------------------------------
SELLER_CATALOG_FILE = os.environ.get(
    "GOOFISH_SELLER_CATALOG",
    os.path.join(os.path.expanduser("~"), ".cache", "goofish-br", "sellers_catalog.json"),
)
SELLER_PROFILE_TTL = 6 * 3600
SELLER_LOCK = threading.RLock()
_SELLER_CATALOG = None
_SELLER_PROFILE_CACHE = {}
_SELLER_GROUPS = {}


def _catalog_load():
    global _SELLER_CATALOG
    with SELLER_LOCK:
        if _SELLER_CATALOG is None:
            data = _arquivo_json_load(SELLER_CATALOG_FILE, {})
            if not isinstance(data.get("sellers"), dict):
                data["sellers"] = {}
            if not isinstance(data.get("items"), dict):
                data["items"] = {}
            _SELLER_CATALOG = data
        return _SELLER_CATALOG


def _catalog_save():
    with SELLER_LOCK:
        if _SELLER_CATALOG is not None:
            _arquivo_json_save(SELLER_CATALOG_FILE, _SELLER_CATALOG)


def _catalog_reset_cache():
    global _SELLER_CATALOG
    with SELLER_LOCK:
        _SELLER_CATALOG = None


def _extrair_seller_id(texto):
    """Aceita id numerico, link /personal?userId=... ou link de anuncio (resolve o vendedor)."""
    raw = str(texto or "").strip()
    if not raw:
        return ""
    if raw.isdigit() and len(raw) >= 5:
        return raw
    m = re.search(r"(?:userId|sellerId|peerUserId|user_id|seller_id)=(\d{5,})", raw, re.I)
    if m:
        return m.group(1)
    m = re.search(r"/(?:personal|user|seller|profile)/(\d{5,})", raw, re.I)
    if m:
        return m.group(1)
    oid = compra.extrair_id(raw, resolver=False) if ("item" in raw or "cssbuy" in raw or "goofish" in raw or "tb.cn" in raw or raw.isdigit()) else None
    if oid:
        try:
            det = gd.detail_public(str(oid))
            sid = re.sub(r"\D", "", str((det or {}).get("seller_id") or ""))
            return sid
        except Exception:  # noqa: BLE001
            return ""
    if re.fullmatch(r"\d{5,}", raw):
        return raw
    return ""


def _seller_profile(uid, refresh=False):
    uid = re.sub(r"\D", "", str(uid or ""))
    if not uid:
        raise gd.GoofishError("seller_id invalido")
    now = time.time()
    with SELLER_LOCK:
        hit = _SELLER_PROFILE_CACHE.get(uid)
        if hit and not refresh and now - hit[0] < SELLER_PROFILE_TTL:
            return dict(hit[1])
        cat = _catalog_load()
        saved = (cat.get("sellers") or {}).get(uid)
        if saved and not refresh and now - float(saved.get("profile_at") or 0) < SELLER_PROFILE_TTL:
            prof = {k: v for k, v in saved.items() if k not in ("sync", "sync_grupos", "added_at", "profile_at")}
            _SELLER_PROFILE_CACHE[uid] = (now, prof)
            return dict(prof)
    prof = gd.seller_profile(uid)
    with SELLER_LOCK:
        _SELLER_PROFILE_CACHE[uid] = (now, prof)
        cat = _catalog_load()
        if uid in cat["sellers"]:
            cat["sellers"][uid].update({k: v for k, v in prof.items()})
            cat["sellers"][uid]["profile_at"] = now
            _catalog_save()
    return dict(prof)


def _catalogo_info(uid):
    with SELLER_LOCK:
        cat = _catalog_load()
        s = cat["sellers"].get(str(uid))
        if not s:
            return {"importado": False}
        sync = dict(s.get("sync") or {})
        cached = sum(1 for it in cat["items"].values() if str(it.get("seller_id") or "") == str(uid))
        return {
            "importado": True,
            "itens_no_catalogo": cached,
            "pagina_atual": sync.get("next_page", 1),
            "paginas_sincronizadas": sync.get("pages_synced", 0),
            "tem_mais": bool(sync.get("has_more", True)) and int(sync.get("next_page", 1)) <= gd.SELLER_MAX_PAGE,
            "limite_paginas": gd.SELLER_MAX_PAGE,
            "ultima_sync": sync.get("last_sync"),
        }


def _synced_seller_key(uid, group_id):
    return str(group_id) if group_id not in (None, "") else ""


def _sync_seller(uid, pages=1, reset=False, group_id=None, group_name=None):
    """Baixa N paginas (20 itens cada) do vendedor para o catalogo local. Devolve resumo."""
    pages = max(1, min(int(pages or 1), 10))
    uid = re.sub(r"\D", "", str(uid or ""))
    if not uid:
        raise gd.GoofishError("seller_id invalido")
    prof = _seller_profile(uid)
    info = get_rate(HTTP_SESSION)
    taxa = 1.0 / info["cny_brl"] if info["cny_brl"] else None
    gkey = _synced_seller_key(uid, group_id)
    now = time.time()
    with SELLER_LOCK:
        cat = _catalog_load()
        s = cat["sellers"].get(uid)
        if s is None:
            s = {
                "seller_id": uid,
                "added_at": now,
                "sync": {"next_page": 1, "pages_synced": 0, "items_cached": 0, "has_more": True, "done": False},
                "sync_grupos": {},
            }
            s.update(prof)
            s["profile_at"] = now
            cat["sellers"][uid] = s
        if gkey:
            sg = s.setdefault("sync_grupos", {}).get(gkey) or {
                "group_id": group_id,
                "group_name": group_name or "",
                "next_page": 1,
                "pages_synced": 0,
                "items_cached": 0,
                "has_more": True,
                "done": False,
            }
            if group_name:
                sg["group_name"] = group_name
            state = sg
        else:
            state = s.setdefault("sync", {"next_page": 1, "pages_synced": 0, "items_cached": 0, "has_more": True, "done": False})
        if reset:
            state.update({"next_page": 1, "pages_synced": 0, "items_cached": 0, "has_more": True, "done": False})
            for iid in [k for k, it in cat["items"].items() if str(it.get("seller_id") or "") == uid and (not gkey or str(it.get("_group_id") or "") == gkey)]:
                cat["items"].pop(iid, None)
        start_page = int(state.get("next_page") or 1)

    added_new = 0
    itens_novos = []
    fetched = 0
    last_error = None
    page = start_page
    groups_seen = []
    has_more = False
    total = None
    for _ in range(pages):
        if page > gd.SELLER_MAX_PAGE:
            has_more = False
            break
        try:
            res = gd.seller_items(
                uid, page=page, group_id=group_id, group_name=group_name, taxa=taxa, seller=prof
            )
        except gd.GoofishError as e:
            last_error = str(e)
            break
        except Exception as e:  # noqa: BLE001
            last_error = str(e)
            break
        itens = guardar(res.get("itens") or [])
        fetched += len(itens)
        if res.get("groups"):
            groups_seen = res["groups"]
            with SELLER_LOCK:
                _SELLER_GROUPS[uid] = groups_seen
        with SELLER_LOCK:
            cat = _catalog_load()
            for it in itens:
                iid = str(it.get("id") or "")
                if not iid:
                    continue
                it2 = dict(it)
                it2["seller_id"] = uid
                it2["loja"] = it2.get("loja") or prof.get("nick") or ""
                it2["avatar_vendedor"] = it2.get("avatar_vendedor") or prof.get("avatar") or ""
                it2.setdefault("url_goofish", f"https://www.goofish.com/item?id={iid}")
                it2.setdefault("url_cssbuy", f"https://www.cssbuy.com/item-xianyu-{iid}.html")
                old = cat["items"].get(iid)
                if old is None:
                    added_new += 1
                    it2["_first_seen"] = now
                    if len(itens_novos) < 20:
                        itens_novos.append(
                            {
                                "id": iid,
                                "titulo": it2.get("titulo") or "",
                                "preco_cny": it2.get("preco_cny"),
                                "loja": it2.get("loja") or prof.get("nick") or "",
                            }
                        )
                else:
                    it2["_first_seen"] = old.get("_first_seen") or now
                it2["_last_seen"] = now
                if gkey:
                    it2["_group_id"] = gkey
                cat["items"][iid] = it2
        has_more = bool(res.get("has_more"))
        total = res.get("total") if res.get("total") is not None else total
        page += 1
        if not has_more:
            break
    # grava estado final
    with SELLER_LOCK:
        cat = _catalog_load()
        s = cat["sellers"].get(uid)
        if s is not None:
            s.update({k: v for k, v in prof.items()})
            s["profile_at"] = now
            if gkey:
                st = s.setdefault("sync_grupos", {}).setdefault(gkey, {"group_id": group_id, "group_name": group_name or ""})
            else:
                st = s.setdefault("sync", {})
            st.update(
                {
                    "next_page": page,
                    "pages_synced": int(st.get("pages_synced") or 0) + (page - start_page),
                    "items_cached": sum(
                        1
                        for it in cat["items"].values()
                        if str(it.get("seller_id") or "") == uid and (not gkey or str(it.get("_group_id") or "") == str(gkey))
                    ),
                    "has_more": has_more and page <= gd.SELLER_MAX_PAGE,
                    "done": not has_more or page > gd.SELLER_MAX_PAGE,
                    "last_sync": time.time(),
                    "limit_page": gd.SELLER_MAX_PAGE,
                }
            )
            if group_name:
                st["group_name"] = group_name
            if last_error:
                st["last_error"] = last_error
            else:
                st.pop("last_error", None)
            _catalog_save()
    return {
        "seller_id": uid,
        "adicionados": added_new,
        "itens_novos": itens_novos,
        "baixados": fetched,
        "paginas": page - start_page,
        "proxima_pagina": page,
        "has_more": has_more and page <= gd.SELLER_MAX_PAGE,
        "limite_paginas": gd.SELLER_MAX_PAGE,
        "total_vendedor": total if total is not None else prof.get("items_total"),
        "erro": last_error,
        "catalogo": _catalogo_info(uid),
    }


def do_seller(params):
    """Perfil + anuncios de um vendedor direto do Goofish (sem login)."""
    raw = (params.get("id") or params.get("seller_id") or params.get("url") or [""])[0].strip()
    uid = _extrair_seller_id(raw)
    if not uid:
        return {"error": "Informe o id do vendedor (ex.: 2221403668794) ou o link goofish.com/personal?userId=..."}, 400
    try:
        page = max(1, min(int((params.get("page") or ["1"])[0]), gd.SELLER_MAX_PAGE))
    except ValueError:
        page = 1
    refresh = (params.get("refresh") or ["0"])[0] in ("1", "true")
    grupo = (params.get("grupo") or params.get("group_id") or [""])[0].strip()
    grupo_nome = (params.get("grupo_nome") or params.get("group_name") or [""])[0].strip()
    if grupo and not grupo_nome:
        with SELLER_LOCK:
            for g in _SELLER_GROUPS.get(uid, []) or []:
                if str(g.get("group_id")) == grupo:
                    grupo_nome = g.get("group_name") or ""
                    break
    try:
        prof = _seller_profile(uid, refresh=refresh)
    except gd.GoofishError as e:
        return {"error": f"Perfil do vendedor: {e}"}, 502
    info = get_rate(HTTP_SESSION)
    taxa = 1.0 / info["cny_brl"] if info["cny_brl"] else None
    try:
        res = gd.seller_items(
            uid, page=page, group_id=grupo or None, group_name=grupo_nome or None,
            taxa=taxa, seller=prof,
        )
    except gd.GoofishError as e:
        return {"error": f"Anuncios do vendedor: {e}", "seller": prof, "catalogo": _catalogo_info(uid)}, 502
    itens = guardar(res.get("itens") or [])
    for it in itens:
        it["seller_id"] = uid
        if not it.get("loja"):
            it["loja"] = prof.get("nick") or ""
        if not it.get("avatar_vendedor"):
            it["avatar_vendedor"] = prof.get("avatar") or ""
    grupos = res.get("groups") or []
    if grupos:
        with SELLER_LOCK:
            _SELLER_GROUPS[uid] = grupos
    elif not grupo:
        with SELLER_LOCK:
            grupos = _SELLER_GROUPS.get(uid, [])
    else:
        with SELLER_LOCK:
            grupos = _SELLER_GROUPS.get(uid, [])
    return {
        "seller": prof,
        "itens": itens,
        "page": page,
        "has_more": bool(res.get("has_more")),
        "max_page": gd.SELLER_MAX_PAGE,
        "total": res.get("total") if res.get("total") is not None else prof.get("items_total"),
        "groups": grupos,
        "grupo_atual": grupo,
        "catalogo": _catalogo_info(uid),
        "cny_brl": info.get("cny_brl"),
        "fonte": "goofish",
        "login_required": False,
    }, 200


def do_seller_sync(payload):
    payload = payload if isinstance(payload, dict) else {}
    raw = str(payload.get("id") or payload.get("seller_id") or payload.get("url") or "").strip()
    uid = _extrair_seller_id(raw)
    if not uid:
        return {"error": "Informe o id ou link do vendedor."}, 400
    pages = payload.get("pages") or payload.get("paginas") or 1
    reset = bool(payload.get("reset"))
    grupo = payload.get("grupo") or payload.get("group_id")
    grupo_nome = payload.get("grupo_nome") or payload.get("group_name")
    try:
        res = _sync_seller(uid, pages=pages, reset=reset, group_id=grupo, group_name=grupo_nome)
    except gd.GoofishError as e:
        return {"error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"error": f"Erro ao sincronizar: {e}"}, 500
    return {"ok": True, "resultado": res, "catalogo": _catalogo_info(uid)}, 200


def _catalogo_seller_resumo(uid):
    with SELLER_LOCK:
        cat = _catalog_load()
        s = cat["sellers"].get(str(uid))
        if not s:
            return None
        out = {k: v for k, v in s.items() if k not in ("sync", "sync_grupos", "added_at", "profile_at")}
        out["seller_id"] = str(uid)
        out["added_at"] = s.get("added_at")
        out["sync"] = dict(s.get("sync") or {})
        out["sync_grupos"] = dict(s.get("sync_grupos") or {})
        out["cached_items"] = sum(1 for it in cat["items"].values() if str(it.get("seller_id") or "") == str(uid))
        return out


def do_catalog_sellers(params=None):
    with SELLER_LOCK:
        cat = _catalog_load()
        sellers = []
        counts = {}
        for it in cat["items"].values():
            sid = str(it.get("seller_id") or "")
            counts[sid] = counts.get(sid, 0) + 1
        for uid, s in cat["sellers"].items():
            out = {k: v for k, v in s.items() if k not in ("sync", "sync_grupos", "added_at", "profile_at")}
            out["seller_id"] = str(uid)
            out["added_at"] = s.get("added_at")
            out["sync"] = dict(s.get("sync") or {})
            out["sync_grupos"] = dict(s.get("sync_grupos") or {})
            out["cached_items"] = counts.get(str(uid), 0)
            sellers.append(out)
        sellers.sort(key=lambda x: -(float(x.get("added_at") or 0)))
        return {
            "vendedores": sellers,
            "total_vendedores": len(sellers),
            "total_itens": len(cat["items"]),
        }, 200


def do_catalog_import(payload):
    payload = payload if isinstance(payload, dict) else {}
    bruto = []
    if isinstance(payload.get("ids"), list):
        bruto = [str(x) for x in payload["ids"]]
    elif payload.get("id") or payload.get("seller_id"):
        bruto = [str(payload.get("id") or payload.get("seller_id"))]
    elif payload.get("texto"):
        bruto = re.split(r"[\s,;]+", str(payload.get("texto")))
    tokens = []
    for t in bruto:
        t = t.strip()
        if t and t not in tokens:
            tokens.append(t)
    if not tokens:
        return {"error": "Informe um ou mais links/ids de vendedores."}, 400
    if len(tokens) > 20:
        tokens = tokens[:20]
    pages = max(1, min(int(payload.get("pages") or payload.get("paginas") or 1), 5))
    adicionados, erros = [], []
    for raw in tokens:
        uid = _extrair_seller_id(raw)
        if not uid:
            erros.append({"entrada": raw[:120], "erro": "id/link de vendedor invalido"})
            continue
        try:
            res = _sync_seller(uid, pages=pages, reset=False)
            prof = _seller_profile(uid)
            adicionados.append(
                {
                    "seller_id": uid,
                    "nick": prof.get("nick") or "",
                    "items_total": prof.get("items_total"),
                    "added": res.get("adicionados", 0),
                    "catalogo": _catalogo_info(uid),
                }
            )
        except Exception as e:  # noqa: BLE001
            erros.append({"entrada": raw[:120], "seller_id": uid, "erro": str(e)[:200]})
    return {"ok": bool(adicionados), "adicionados": adicionados, "erros": erros}, 200


def do_catalog_remove(payload):
    payload = payload if isinstance(payload, dict) else {}
    uid = _extrair_seller_id(payload.get("id") or payload.get("seller_id") or "")
    if not uid:
        return {"error": "Informe o id do vendedor."}, 400
    with SELLER_LOCK:
        cat = _catalog_load()
        cat["sellers"].pop(uid, None)
        removidos = [k for k, it in cat["items"].items() if str(it.get("seller_id") or "") == uid]
        for k in removidos:
            cat["items"].pop(k, None)
        _catalog_save()
    return {"ok": True, "seller_id": uid, "itens_removidos": len(removidos)}, 200


def _texto_busca_item(it):
    partes = [str(it.get("titulo") or ""), str(it.get("descricao") or ""), str(it.get("loja") or "")]
    for t in it.get("tags") or []:
        partes.append(str(t))
    return " ".join(partes).lower()


def do_catalog_search(params):
    q = (params.get("q") or [""])[0].strip()
    seller_raw = (params.get("seller") or params.get("seller_id") or params.get("vendedor") or [""])[0].strip()
    uid = _extrair_seller_id(seller_raw) if seller_raw else ""
    try:
        page = max(1, int((params.get("page") or ["1"])[0]))
    except ValueError:
        page = 1
    try:
        limit = max(1, min(int((params.get("limit") or ["24"])[0]), 60))
    except ValueError:
        limit = 24
    pmin = _float_ou_none((params.get("min") or [""])[0])
    pmax = _float_ou_none((params.get("max") or [""])[0])
    sort = (params.get("sort") or ["relevance"])[0].strip()
    tokens = [t for t in re.split(r"\s+", q.lower()) if t]
    with SELLER_LOCK:
        cat = _catalog_load()
        todos = list(cat["items"].values())
        sellers_total = len(cat["sellers"])
    filtrados = []
    for it in todos:
        sid = str(it.get("seller_id") or "")
        if uid and sid != uid:
            continue
        preco = float(it.get("preco_cny") or 0)
        if pmin is not None and preco < pmin:
            continue
        if pmax is not None and preco > pmax:
            continue
        if tokens:
            txt = _texto_busca_item(it)
            if not all(t in txt for t in tokens):
                continue
        filtrados.append(it)
    if sort == "price":
        filtrados.sort(key=lambda x: float(x.get("preco_cny") or 0))
    elif sort == "-price":
        filtrados.sort(key=lambda x: -float(x.get("preco_cny") or 0))
    elif sort in ("new", "recent", "added"):
        filtrados.sort(key=lambda x: -float(x.get("_first_seen") or 0))
    else:
        # relevancia simples: titulo contem o termo inteiro primeiro, depois mais recente
        if q:
            ql = q.lower()
            filtrados.sort(
                key=lambda x: (
                    0 if ql in str(x.get("titulo") or "").lower() else 1,
                    -float(x.get("_first_seen") or 0),
                )
            )
        else:
            filtrados.sort(key=lambda x: -float(x.get("_first_seen") or 0))
    total = len(filtrados)
    start = (page - 1) * limit
    pagina = filtrados[start : start + limit]
    info = get_rate(HTTP_SESSION)
    itens = []
    for it in pagina:
        it2 = {k: v for k, v in it.items() if not k.startswith("_")}
        if not it2.get("compra"):
            compra.enriquecer(it2)
        itens.append(it2)
    return {
        "query": q,
        "itens": itens,
        "total": total,
        "page": page,
        "limit": limit,
        "has_more": start + limit < total,
        "fonte": "catalogo",
        "cny_brl": info.get("cny_brl"),
        "catalogo": {"vendedores": sellers_total, "itens": len(todos)},
        "vendedor": uid or None,
    }, 200


def _float_ou_none(v):
    try:
        s = str(v or "").strip().replace(",", ".")
        if not s:
            return None
        n = float(s)
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


def do_catalog_watch(payload):
    """Liga/desliga o monitoramento de novos anúncios de um vendedor do catálogo."""
    payload = payload if isinstance(payload, dict) else {}
    uid = _extrair_seller_id(payload.get("id") or payload.get("seller_id") or "")
    if not uid:
        return {"error": "Informe o id do vendedor."}, 400
    monitorar = bool(payload.get("monitorar"))
    with SELLER_LOCK:
        cat = _catalog_load()
        s = cat["sellers"].get(uid)
        if not s:
            return {"error": "Vendedor não está no catálogo local. Importe-o primeiro."}, 404
        s["monitorar"] = monitorar
        s["monitorar_desde"] = time.time() if monitorar else 0
        _catalog_save()
    return {"ok": True, "seller_id": uid, "monitorar": monitorar}, 200


def _check_seller_monitors(webhook="", limite=8):
    """Verifica vendedores monitorados: sincroniza +1 página e alerta sobre anúncios novos."""
    alertas_novos = []
    with SELLER_LOCK:
        cat = _catalog_load()
        monitorados = [uid for uid, s in (cat.get("sellers") or {}).items() if isinstance(s, dict) and s.get("monitorar")]
    for uid in monitorados[:limite]:
        try:
            res = _sync_seller(uid, pages=1, reset=False)
        except Exception:  # noqa: BLE001
            continue
        novos = res.get("itens_novos") or []
        if not novos:
            continue
        prof = _seller_profile(uid)
        nick = prof.get("nick") or uid
        for it in novos[:3]:
            try:
                preco = float(it.get("preco_cny") or 0)
            except (TypeError, ValueError):
                preco = 0.0
            texto = (
                f"🏪 Novo anúncio de {nick}: ¥{preco:.0f} — {(it.get('titulo') or '')[:70]} "
                f"https://www.goofish.com/item?id={it.get('id')}"
            )
            alertas_novos.append(
                {
                    "ts": int(time.time()),
                    "id": str(it.get("id") or ""),
                    "titulo": it.get("titulo") or "",
                    "tipo": "vendedor",
                    "texto": texto,
                }
            )
    if alertas_novos:
        antigos = _alerts_load()
        _alerts_save(alertas_novos + antigos)
        if webhook:
            for a in alertas_novos[:10]:
                _enviar_webhook(webhook, a["texto"])
    return alertas_novos


def _gerar_digest(payload=None):
    """Resumo dos melhores anúncios do catálogo local/watchlist; envia ao webhook se houver."""
    payload = payload if isinstance(payload, dict) else {}
    w = _watch_load()
    webhook = _webhook_url_valida(payload.get("webhook")) or w.get("webhook") or os.environ.get("GOOFISH_WEBHOOK_URL") or ""
    with SELLER_LOCK:
        cat = _catalog_load()
        itens = [dict(x) for x in (cat.get("items") or {}).values()]
    if not itens:
        itens = [dict(x) for x in (w.get("itens") or []) if isinstance(x, dict)]
    for it in itens:
        if not it.get("compra"):
            try:
                compra.enriquecer(it)
            except Exception:  # noqa: BLE001
                pass
    def _score(x):
        c = x.get("compra") if isinstance(x.get("compra"), dict) else {}
        return float(c.get("score") or 0)
    bons = [x for x in itens if _score(x) >= 55 and float(x.get("preco_cny") or 0) > 1]
    bons.sort(key=lambda x: (-_score(x), float(x.get("preco_cny") or 0)))
    top = bons[: int(payload.get("limit") or 5)]
    linhas = [f"🔥 Resumo Goofish BR — {time.strftime('%d/%m/%Y %H:%M')}"]
    for i, it in enumerate(top, 1):
        c = it.get("compra") if isinstance(it.get("compra"), dict) else {}
        linhas.append(
            f"{i}. ¥{float(it.get('preco_cny') or 0):.0f} · nota {int(_score(it))} · {(it.get('titulo') or '')[:70]} — "
            f"https://www.goofish.com/item?id={it.get('id')}"
        )
    if not top:
        linhas.append("Nenhum anúncio com boa nota no catálogo local ainda. Importe vendedores/salve itens na lista.")
    texto = "\n".join(linhas)
    enviado = False
    if webhook:
        _enviar_webhook(webhook, texto)
        enviado = True
    return {"ok": True, "texto": texto, "enviado": enviado, "itens": len(top), "webhook_configurado": bool(webhook)}


_LOGIN_PROC = None


def do_login_status(params=None):
    st = gd.status()
    with PROVIDER_LOCK:
        running = bool(_LOGIN_PROC is not None and _LOGIN_PROC.poll() is None)
    return {
        "logado": bool(st.get("login")),
        "rodando": running,
        "cookies_file_exists": bool(st.get("cookies_file_exists")),
        "cookies_path": st.get("cookies_path"),
        "direct_available": bool(st.get("direct_available")),
    }, 200


def do_login_start(payload=None):
    global _LOGIN_PROC
    st = gd.status()
    if st.get("login"):
        return {"ok": True, "ja_logado": True, "mensagem": "Você já está logado no Goofish."}, 200
    with PROVIDER_LOCK:
        if _LOGIN_PROC is not None and _LOGIN_PROC.poll() is None:
            return {"ok": True, "rodando": True, "pid": _LOGIN_PROC.pid}, 200
    node = shutil.which("node") or "node"
    script = os.path.join(BASE, "goofish_login.js")
    if not os.path.isfile(script):
        return {"error": "goofish_login.js não encontrado no projeto."}, 400
    log_path = os.path.join(os.path.dirname(SELLER_CATALOG_FILE), "login.log")
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        logf = open(log_path, "ab")
        proc = subprocess.Popen([node, script], stdout=logf, stderr=subprocess.STDOUT, cwd=BASE, start_new_session=True)
        with PROVIDER_LOCK:
            _LOGIN_PROC = proc
        return {"ok": True, "iniciado": True, "pid": proc.pid, "log": log_path}, 202
    except FileNotFoundError:
        return {"error": "node não encontrado para abrir o login."}, 400
    except Exception as e:  # noqa: BLE001
        return {"error": f"Não foi possível abrir o login: {e}"}, 500


_CSSBUY_LOGIN_PROC = None


def do_cssbuy_status(params=None):
    st = cbp.public_status()
    with PROVIDER_LOCK:
        running = bool(_CSSBUY_LOGIN_PROC is not None and _CSSBUY_LOGIN_PROC.poll() is None)
    ok = None
    with PROVIDER_LOCK:
        h = PROVIDER_HEALTH.get("cssbuy") or {}
        if h:
            ok = bool(h.get("ok", True))
    with _CSSBUY_INGEST_LOCK:
        ping_ts = float(_CSSBUY_INGEST.get("ping_ts") or 0)
        ext_vista = bool(ping_ts)
        ping_idade = int(time.time() - ping_ts) if ping_ts else None
        res_ts = float(_CSSBUY_INGEST.get("ts") or 0)
        res_idade = int(time.time() - res_ts) if res_ts else None
        n_itens = len(_CSSBUY_INGEST.get("itens") or [])
    return {
        **st, "login_rodando": running, "saude": ok, "extensao_vista": ext_vista,
        "extensao_ping_idade_s": ping_idade, "ultimo_resultado_idade_s": res_idade, "ultimos_itens": n_itens,
        "auto_browser": _cssbuy_settings_load().get("auto_browser", False),
    }, 200


def do_cssbuy_login_start(payload=None):
    global _CSSBUY_LOGIN_PROC
    if cbp.has_session():
        return {"ok": True, "ja_conectado": True, "mensagem": "Sessão CSSBuy já salva."}, 200
    with PROVIDER_LOCK:
        if _CSSBUY_LOGIN_PROC is not None and _CSSBUY_LOGIN_PROC.poll() is None:
            return {"ok": True, "rodando": True, "pid": _CSSBUY_LOGIN_PROC.pid}, 200
    node = shutil.which("node") or "node"
    script = os.path.join(BASE, "cssbuy_login.js")
    if not os.path.isfile(script):
        return {"error": "cssbuy_login.js não encontrado no projeto."}, 400
    log_path = os.path.join(os.path.dirname(SELLER_CATALOG_FILE), "cssbuy_login.log")
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        logf = open(log_path, "ab")
        proc = subprocess.Popen([node, script], stdout=logf, stderr=subprocess.STDOUT, cwd=BASE, start_new_session=True)
        with PROVIDER_LOCK:
            _CSSBUY_LOGIN_PROC = proc
        return {"ok": True, "iniciado": True, "pid": proc.pid, "log": log_path}, 202
    except FileNotFoundError:
        return {"error": "node não encontrado para abrir o login do CSSBuy."}, 400
    except Exception as e:  # noqa: BLE001
        return {"error": f"Não foi possível abrir o login do CSSBuy: {e}"}, 500


def do_cssbuy_logout(payload=None):
    cbp.logout()
    _provider_ok("cssbuy")
    return {"ok": True, "status": cbp.public_status()}, 200


def do_cssbuy_test(payload=None):
    """Testa a busca no CSSBuy agora. Se o CSSBuy pedir verificação Cloudflare, abre o Chromium
    com a extensão e aguarda você clicar na verificação (o resultado chega sozinho)."""
    payload = payload if isinstance(payload, dict) else {}
    if not cbp.has_session():
        return {"error": "CSSBuy não conectado. Faça o login pelo ⚙ primeiro."}, 400
    q = " ".join(str(payload.get("q") or "llano散热器v12").split())[:100]
    try:
        itens = _fetch_cssbuy(q, 1, timeout=35, force_browser=True)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Falha no teste CSSBuy: {e}"}, 502
    if itens:
        return {
            "ok": True,
            "q": q,
            "total": len(itens),
            "amostra": [
                {"id": x.get("offerId"), "titulo": str(x.get("title") or "")[:80], "preco": x.get("price")}
                for x in itens[:5]
            ],
        }, 200
    with PROVIDER_LOCK:
        motivo = (PROVIDER_HEALTH.get("cssbuy") or {}).get("motivo") or "sem resultados (verifique a sessão ou tente outro termo)"
    return {"ok": False, "q": q, "error": motivo}, 200


def do_cssbuy_search(payload=None):
    """Busca explícita no CSSBuy (botão 🏪 Buscar no CSSBuy): abre o Chromium com verificação
    se o Cloudflare exigir, captura os anúncios do Xianyu e devolve prontos para entrar na grade."""
    payload = payload if isinstance(payload, dict) else {}
    if not cbp.has_session():
        return {"error": "CSSBuy não conectado. Faça o login pelo ⚙ primeiro."}, 400
    q = " ".join(str(payload.get("q") or "").split())[:120]
    if not q:
        return {"error": "Informe o termo de busca."}, 400
    try:
        raw = _fetch_cssbuy(q, 1, timeout=35, force_browser=True)
    except Exception as e:  # noqa: BLE001
        return {"error": f"CSSBuy: {e}"}, 502
    if not raw:
        with PROVIDER_LOCK:
            motivo = (PROVIDER_HEALTH.get("cssbuy") or {}).get("motivo") or "sem resultados (verificação não concluída ou busca vazia)"
        return {"ok": False, "error": motivo}, 200
    info = get_rate(HTTP_SESSION)
    taxa = 1.0 / info["cny_brl"] if info.get("cny_brl") else None
    itens = guardar(build_items(raw, taxa, None, None))
    for it in itens:
        it.setdefault("fonte", "cssbuy")
    return {
        "ok": True,
        "query": q,
        "itens": itens,
        "total": len(itens),
        "fonte": "cssbuy",
        "fontes_usadas": ["cssbuy"],
        "cny_brl": info.get("cny_brl"),
        "has_more": False,
        "termos": [],
    }, 200


# ---------------------------------------------------------------------------
# Assistente de IA (opcional, configurado pelo ⚙ do frontend)
# ---------------------------------------------------------------------------
def do_ai_config_get(params=None):
    return ia.public_config(), 200


def do_ai_config_post(payload):
    try:
        cfg = ia.save_config(payload if isinstance(payload, dict) else {})
    except ValueError as e:
        return {"error": str(e)}, 400
    except Exception as e:  # noqa: BLE001
        return {"error": f"Não foi possível salvar a configuração: {e}"}, 500
    return {"ok": True, "config": cfg}, 200


def do_ai_test(payload):
    payload = payload if isinstance(payload, dict) else {}
    try:
        res = ia.testar(override=payload)
    except ia.AIError as e:
        return {"ok": False, "error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Falha ao testar IA: {e}"}, 500
    return {"ok": True, **res}, 200


def do_ai_melhorar(payload):
    payload = payload if isinstance(payload, dict) else {}
    q = str(payload.get("q") or "").strip()[:200]
    if not q:
        return {"error": "Informe o termo da busca."}, 400
    itens = payload.get("itens")
    if not isinstance(itens, list):
        itens = []
    itens = [x for x in itens if isinstance(x, dict)][:40]
    if not ia.load_config().get("api_key"):
        return {"error": "Chave de API não configurada. Abra ⚙ Configurações e cole sua chave do opencode-go."}, 400
    try:
        res = ia.melhorar(q, itens)
    except ia.AIError as e:
        return {"error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"error": f"Erro na IA: {e}"}, 500
    return {"ok": True, **res}, 200


def do_ai_analisar(payload):
    payload = payload if isinstance(payload, dict) else {}
    item = payload.get("item") if isinstance(payload.get("item"), dict) else payload
    if not ia.load_config().get("api_key"):
        return {"error": "Chave de API não configurada. Abra ⚙ Configurações e cole sua chave do opencode-go."}, 400
    try:
        res = ia.analisar(item)
    except ia.AIError as e:
        return {"error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"error": f"Erro na IA: {e}"}, 500
    return {"ok": True, "analise": res}, 200


def do_ai_comparar(payload):
    payload = payload if isinstance(payload, dict) else {}
    itens = payload.get("itens")
    if not isinstance(itens, list):
        itens = []
    itens = [x for x in itens if isinstance(x, dict)][:4]
    if len(itens) < 2:
        return {"error": "Selecione ao menos 2 anúncios para comparar."}, 400
    if not ia.load_config().get("api_key"):
        return {"error": "Chave de API não configurada. Abra ⚙ Configurações e cole sua chave do opencode-go."}, 400
    try:
        res = ia.comparar(itens, str(payload.get("q") or "")[:200])
    except ia.AIError as e:
        return {"error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"error": f"Erro na IA: {e}"}, 500
    return {"ok": True, **res}, 200


def do_ai_vendedor(payload):
    payload = payload if isinstance(payload, dict) else {}
    seller = payload.get("seller") if isinstance(payload.get("seller"), dict) else None
    uid = _extrair_seller_id(payload.get("id") or (seller or {}).get("seller_id") or "")
    if not seller and uid:
        try:
            seller = _seller_profile(uid)
        except Exception as e:  # noqa: BLE001
            return {"error": f"Não foi possível obter o perfil do vendedor: {e}"}, 502
    if not seller:
        return {"error": "Informe o vendedor (id ou objeto seller)."}, 400
    if not ia.load_config().get("api_key"):
        return {"error": "Chave de API não configurada. Abra ⚙ Configurações e cole sua chave do opencode-go."}, 400
    itens = payload.get("itens") if isinstance(payload.get("itens"), list) else None
    if itens is None and uid:
        with SELLER_LOCK:
            cat = _catalog_load()
            itens = [dict(x) for x in cat.get("items", {}).values() if str(x.get("seller_id") or "") == uid][:20]
    try:
        res = ia.analisar_vendedor(seller, itens or [])
    except ia.AIError as e:
        return {"error": str(e)}, 502
    except Exception as e:  # noqa: BLE001
        return {"error": f"Erro na IA: {e}"}, 500
    return {"ok": True, "analise": res}, 200


def do_message(payload):
    """Envia mensagem ao vendedor via Playwright (goofish_im.js). Exige login."""
    oid = str(payload.get("id") or "").strip()
    seller_id = str(payload.get("seller_id") or "").strip()
    texto = str(payload.get("texto") or payload.get("text") or "").strip()
    if not oid or not texto:
        return {"error": "Informe o item e a mensagem."}, 400
    if len(texto) > 500:
        return {"error": "Mensagem muito longa (máximo 500 caracteres)."}, 400

    if not gd.has_login():
        return {
            "error": "login_required",
            "detail": "O envio automático precisa da sua sessão logada no Goofish. Rode `node goofish_login.js` e escaneie o QR code no app Xianyu. Enquanto isso, use “Abrir conversa” no seu navegador já logado.",
            "item_id": oid,
            "seller_id": seller_id,
        }, 401

    if not seller_id:
        try:
            det = gd.detail(oid, taxa=None)
            seller_id = str(det.get("seller_id") or "")
        except Exception as e:  # noqa: BLE001
            return {"error": f"Não consegui obter o id do vendedor: {e}"}, 502
    if not seller_id:
        return {"error": "Não consegui identificar o vendedor deste anúncio."}, 400

    script = os.path.join(BASE, "goofish_im.js")
    node = shutil.which("node") or "node"
    try:
        proc = subprocess.run(
            [node, script, oid, seller_id, texto],
            capture_output=True,
            text=True,
            timeout=90,
        )
    except subprocess.TimeoutExpired:
        return {"error": "Tempo esgotado ao enviar a mensagem."}, 504

    data = {}
    for line in reversed((proc.stdout or "").strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    if not data:
        data = {"ok": False, "error": (proc.stderr or "sem resposta do script")[:300]}

    if data.get("ok"):
        return {
            "ok": True,
            "enviado": texto,
            "seller_id": seller_id,
            "verificado": bool(data.get("verificado")),
        }, 200
    if data.get("error") == "login_required":
        return {"error": "login_required", "detail": data.get("detail") or "Login necessário."}, 401
    return {"error": data.get("error") or "Falha ao enviar a mensagem", "detail": data.get("detail")}, 502


def do_translate(params=None, payload=None):
    """Traduz um texto ou lote (ZH<->PT) usando auto_tradutor com cache."""
    if payload is not None:
        textos = payload.get("textos")
        if textos is None and "texto" in payload:
            textos = [payload.get("texto")]
        de = str(payload.get("de") or payload.get("from") or "zh-CN")
        para = str(payload.get("para") or payload.get("to") or "pt")
    else:
        params = params or {}
        textos = params.get("textos") or []
        if not textos:
            textos = [(params.get("texto") or [""])[0]]
        de = (params.get("de") or params.get("from") or ["zh-CN"])[0]
        para = (params.get("para") or params.get("to") or ["pt"])[0]
    if isinstance(textos, str):
        textos = [textos]
    if not isinstance(textos, list) or not textos:
        return {"error": "Informe texto ou textos para traduzir."}, 400
    textos = ["" if t is None else str(t) for t in textos[:40]]
    if not any(t.strip() for t in textos):
        return {"error": "Informe texto ou textos para traduzir."}, 400
    de = de if de in ("zh-CN", "zh", "pt", "en") else "zh-CN"
    para = para if para in ("zh-CN", "zh", "pt", "en") else "pt"
    if sum(len(t) for t in textos) > 20000:
        return {"error": "Muitos textos de uma vez (máximo ~20 mil caracteres)."}, 400
    try:
        traducoes = autotr.traduzir_lote(textos, de=de, para=para)
    except Exception as e:  # noqa: BLE001
        return {"error": f"Falha ao traduzir: {e}"}, 502
    return {"traducoes": traducoes, "de": de, "para": para, "provedor": autotr.PROVEDOR}, 200


# ---------------------------------------------------------------------------
# Watchlist (Minha lista) + verificacao de precos / alertas
# ---------------------------------------------------------------------------
WATCH_FILE = os.environ.get(
    "GOOFISH_WATCHLIST", os.path.join(os.path.expanduser("~"), ".cache", "goofish-br", "watchlist.json")
)
WATCH_ALERTS_FILE = os.environ.get(
    "GOOFISH_WATCH_ALERTS", os.path.join(os.path.expanduser("~"), ".cache", "goofish-br", "watch_alerts.json")
)
WATCH_INTERVAL = int(os.environ.get("GOOFISH_WATCH_INTERVAL", "1200") or 1200)
WATCH_LOCK = threading.Lock()
WATCH_BG_STARTED = False


def _arquivo_json_load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, type(default)) else default
    except Exception:  # noqa: BLE001
        return default


def _arquivo_json_save(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _watch_load():
    with WATCH_LOCK:
        return _arquivo_json_load(WATCH_FILE, {})


def _watch_save(data):
    with WATCH_LOCK:
        _arquivo_json_save(WATCH_FILE, data)


def _alerts_load():
    with WATCH_LOCK:
        return _arquivo_json_load(WATCH_ALERTS_FILE, [])


def _alerts_save(alertas):
    limpos = [a for a in (alertas or []) if isinstance(a, dict)]
    limpos.sort(key=lambda a: int(a.get("ts") or 0), reverse=True)
    with WATCH_LOCK:
        _arquivo_json_save(WATCH_ALERTS_FILE, limpos[:100])


def _webhook_url_valida(url):
    u = str(url or "").strip()[:500]
    if not u:
        return ""
    try:
        p = urllib.parse.urlparse(u)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    return u


def _sanitizar_watch_itens(itens):
    limpos = []
    for it in (itens or [])[:50]:
        if not isinstance(it, dict):
            continue
        oid = str(it.get("id") or "").strip()
        if not oid:
            continue
        limpo = {"id": oid}
        for k in ("titulo", "rotulo", "preco", "preco_base", "preco_versao", "versoes", "capacidades", "loja", "imagem", "condicao"):
            if it.get(k) is not None:
                limpo[k] = it[k]
        limpos.append(limpo)
    return limpos


def _enviar_webhook(url, texto):
    if not url or not str(url).startswith(("http://", "https://")):
        return
    try:
        if "discord.com/api/webhooks" in url:
            HTTP_SESSION.post(url, json={"content": texto}, timeout=8)
        elif "api.telegram.org" in url:
            HTTP_SESSION.get(url, params={"text": texto}, timeout=8)
        else:
            HTTP_SESSION.post(
                url, data=texto.encode("utf-8"), headers={"Content-Type": "text/plain; charset=utf-8"}, timeout=8
            )
    except Exception:  # noqa: BLE001
        pass


def _versoes_do_item(det):
    versoes = det.get("versoes")
    if not isinstance(versoes, list) or not versoes:
        try:
            versoes = compra.extrair_versoes(
                det.get("descricao") or det.get("titulo") or "", det.get("preco_cny"), det.get("titulo") or ""
            )
        except Exception:  # noqa: BLE001
            versoes = []
    return versoes


def check_watchlist(itens=None, notify=True):
    """Verifica precos/estoque dos itens salvos e gera alertas (com webhook opcional)."""
    w = _watch_load()
    lista = itens if isinstance(itens, list) else (w.get("itens") or [])
    webhook = w.get("webhook") or os.environ.get("GOOFISH_WEBHOOK_URL") or ""
    alertas_novos, resultados, novos_itens = [], [], []
    for item in lista[:30]:
        if not isinstance(item, dict):
            continue
        oid = str(item.get("id") or "").strip()
        if not oid:
            continue
        atual = dict(item)
        msg, tipo, antes_f, depois, rot = None, "ok", None, None, str(atual.get("rotulo") or "")
        try:
            det = gd.detail_public(oid, taxa=None)
            versoes = _versoes_do_item(det)
            preco_v = compra.preco_versao({"versoes": versoes}, rot) if rot else None
            base = det.get("preco_cny")
            try:
                base = float(base) if base is not None else None
            except (TypeError, ValueError):
                base = None
            depois = preco_v if preco_v is not None else base
            antes = atual.get("preco")
            try:
                antes_f = float(antes) if antes is not None else None
            except (TypeError, ValueError):
                antes_f = None
            if antes_f is not None and depois is not None and depois < antes_f - 0.01:
                tipo = "baixou"
                msg = f"⬇ Baixou ¥{antes_f:.0f} → ¥{depois:.0f}: {atual.get('titulo', '')[:60]}"
            elif antes_f is not None and depois is not None and depois > antes_f + 0.01:
                tipo = "subiu"
                msg = f"⬆ Subiu ¥{antes_f:.0f} → ¥{depois:.0f}: {atual.get('titulo', '')[:60]}"
            capac_novas = compra.extrair_capacidades(det.get("descricao") or det.get("titulo") or "")
            atual_caps = {"versoes": atual.get("versoes") or [], "capacidades": atual.get("capacidades") or []}
            novas_caps = {"versoes": versoes, "capacidades": capac_novas}
            if tipo == "ok" and rot and not compra.tem_versao(atual_caps, rot) and compra.tem_versao(novas_caps, rot):
                tipo = "versao"
                msg = f"✅ {rot} disponível agora: {atual.get('titulo', '')[:60]}"
            atual.update(
                {
                    "preco": depois if depois is not None else atual.get("preco"),
                    "preco_base": base,
                    "versoes": versoes,
                    "capacidades": capac_novas,
                    "status": "ok",
                    "verificado_em": int(time.time()),
                    "erro": "",
                }
            )
            if not atual.get("titulo") and det.get("titulo"):
                atual["titulo"] = det.get("titulo")
            if rot and depois is not None:
                atual["preco_versao"] = depois
            resultados.append(
                {
                    "id": oid,
                    "status": "ok",
                    "preco": depois,
                    "preco_base": base,
                    "tipo": tipo,
                    "mensagem": msg or "",
                    "rotulo": rot,
                    "versoes": versoes,
                    "capacidades": capac_novas,
                }
            )
        except gd.GoofishError as e:
            texto = str(e)
            removido = "DEL_NOT_FOUND" in texto or "不存在" in texto
            atual.update(
                {"status": "removido" if removido else "erro", "verificado_em": int(time.time()), "erro": texto[:200]}
            )
            msg = ("❌ Anúncio removido/indisponível: " if removido else "⚠ Falha ao verificar: ") + str(
                atual.get("titulo", "")
            )[:60]
            tipo = atual["status"]
            resultados.append({"id": oid, "status": tipo, "tipo": tipo, "mensagem": msg, "erro": texto[:200]})
            if removido:
                alertas_novos.append(
                    {"ts": int(time.time()), "id": oid, "titulo": atual.get("titulo", ""), "tipo": "removido", "texto": msg}
                )
        except Exception as e:  # noqa: BLE001
            atual.update({"status": "erro", "verificado_em": int(time.time()), "erro": str(e)[:200]})
            msg = "⚠ Falha ao verificar: " + str(e)[:80]
            tipo = "erro"
            resultados.append({"id": oid, "status": "erro", "tipo": "erro", "mensagem": msg, "erro": str(e)[:200]})
        if msg and tipo in ("baixou", "subiu", "versao"):
            alertas_novos.append(
                {
                    "ts": int(time.time()),
                    "id": oid,
                    "titulo": atual.get("titulo", ""),
                    "tipo": tipo,
                    "texto": msg,
                    "rotulo": rot,
                    "antes": antes_f,
                    "depois": depois,
                }
            )
        novos_itens.append(atual)
    w["itens"] = novos_itens
    w["ultimo_check"] = int(time.time())
    _watch_save(w)
    if alertas_novos:
        atuais = _alerts_load()
        atuais.extend(alertas_novos)
        _alerts_save(atuais)
        if notify and webhook:
            for a in alertas_novos:
                _enviar_webhook(webhook, a.get("texto", ""))
    return {"itens": novos_itens, "resultados": resultados, "alertas": alertas_novos}


def _check_buscas_alvo(buscas=None, webhook=""):
    """Verifica buscas-alvo salvas (teto de preco + condicao + vendedor confiavel)."""
    w = _watch_load()
    if buscas is None:
        buscas = w.get("buscas") or []
    webhook = webhook or w.get("webhook") or os.environ.get("GOOFISH_WEBHOOK_URL") or ""
    alertas_novos = []
    novas_buscas = []
    for b in buscas[:10]:
        if not isinstance(b, dict) or not b.get("q"):
            continue
        b = dict(b)
        q = str(b["q"]).strip()
        cond = str(b.get("cond") or "")
        max_cny = float(b.get("max_cny") or 0)
        min_score = int(b.get("min_score") or 0)
        params = {"q": [q], "ampliar": ["1"], "ocultar_iscas": ["1"], "limit": ["24"]}
        if cond:
            params["condicao"] = [cond]
        if max_cny > 0:
            params["max"] = [str(max_cny)]
        try:
            res, st = do_search(params)
        except Exception:  # noqa: BLE001
            b["ultimo_check"] = int(time.time())
            novas_buscas.append(b)
            continue
        if st != 200:
            b["ultimo_check"] = int(time.time())
            novas_buscas.append(b)
            continue
        candidatos = res.get("itens") or []
        vistos = set(b.get("vistos") or [])
        if min_score > 0 and candidatos:
            top_ids = [x["id"] for x in candidatos[:8]]
            sres, sst = do_sellers({"ids": top_ids})
            vmap = (sres or {}).get("vendedores") or {} if sst == 200 else {}
            for it in candidatos:
                if it["id"] in vmap:
                    it["vendedor_info"] = vmap[it["id"]].get("vendedor_info") or {}
        achados = []
        for it in candidatos:
            oid = str(it.get("id") or "")
            if not oid or oid in vistos:
                continue
            preco = float(it.get("preco_cny") or 0)
            if max_cny > 0 and preco > max_cny:
                continue
            vscore = ((it.get("vendedor_info") or {}).get("confiabilidade") or {}).get("score")
            if min_score > 0 and (vscore is None or vscore < min_score):
                continue
            vistos.add(oid)
            achados.append(it)
            if len(achados) >= 3:
                break
        b["vistos"] = list(vistos)[-80:]
        b["ultimo_check"] = int(time.time())
        b["achados"] = len(achados)
        novas_buscas.append(b)
        for it in achados:
            texto = (
                f"🎯 Oferta para '{q}': ¥{it.get('preco_cny', 0):.0f} "
                f"({it.get('condicao') or 'novo?'}) — {(it.get('titulo') or '')[:60]} "
                f"https://www.goofish.com/item?id={it.get('id')}"
            )
            alertas_novos.append({"id": str(it.get("id")), "tipo": "busca", "texto": texto, "ts": int(time.time())})
    w["buscas"] = novas_buscas
    _watch_save(w)
    if alertas_novos:
        antigos = _alerts_load()
        _alerts_save(alertas_novos + antigos)
        if webhook:
            for a in alertas_novos:
                _enviar_webhook(webhook, a["texto"])
    return {"buscas": novas_buscas, "alertas": alertas_novos}


def do_watchlist(params=None, payload=None):
    if payload is not None:
        acao = str(payload.get("acao") or "")
        if acao == "save-search":
            q = str(payload.get("q") or "").strip()[:120]
            if not q:
                return {"error": "Informe o termo da busca."}, 400
            atual = _watch_load()
            buscas = list(atual.get("buscas") or [])
            try:
                max_cny = float(str(payload.get("max_cny") or 0).replace(",", "."))
            except ValueError:
                max_cny = 0.0
            try:
                min_score = max(0, min(100, int(payload.get("min_score") or 0)))
            except (TypeError, ValueError):
                min_score = 0
            cond = str(payload.get("cond") or "")
            if cond not in ("", "novo", "lacrado", "99", "95", "usado"):
                cond = ""
            bid = hashlib.sha1(f"{q.lower()}|{cond}|{max_cny}|{min_score}".encode("utf-8")).hexdigest()[:12]
            buscas = [x for x in buscas if isinstance(x, dict) and x.get("id") != bid]
            buscas.insert(0, {
                "id": bid, "q": q, "cond": cond, "max_cny": max_cny, "min_score": min_score,
                "vistos": [], "ultimo_check": 0, "achados": 0,
            })
            atual["buscas"] = buscas[:10]
            _watch_save(atual)
            return {"ok": True, "buscas": atual["buscas"]}, 200
        if acao == "remove-search":
            bid = str(payload.get("id") or "").strip()
            atual = _watch_load()
            atual["buscas"] = [x for x in (atual.get("buscas") or []) if isinstance(x, dict) and x.get("id") != bid]
            _watch_save(atual)
            return {"ok": True, "buscas": atual["buscas"]}, 200
        if acao == "check-searches":
            res = _check_buscas_alvo()
            w = _watch_load()
            webhook = w.get("webhook") or os.environ.get("GOOFISH_WEBHOOK_URL") or ""
            alertas_vend = _check_seller_monitors(webhook)
            res["alertas"] = list(res.get("alertas") or []) + list(alertas_vend or [])
            res["alertas_vendedores"] = alertas_vend
            return res, 200
        if acao == "digest":
            return _gerar_digest(payload), 200
        if acao == "digest-cfg":
            atual = _watch_load()
            try:
                atual["digest_intervalo"] = max(0, int(payload.get("digest_intervalo") or 0))
            except (TypeError, ValueError):
                atual["digest_intervalo"] = 0
            _watch_save(atual)
            return {"ok": True, "digest_intervalo": atual["digest_intervalo"]}, 200
        if acao in ("check", "verificar"):
            if isinstance(payload.get("itens"), list):
                atual = _watch_load()
                atual["itens"] = _sanitizar_watch_itens(payload["itens"])
                if payload.get("webhook") is not None:
                    atual["webhook"] = _webhook_url_valida(payload.get("webhook"))
                _watch_save(atual)
            return check_watchlist(), 200
        if acao in ("ler", "clear-alerts"):
            _alerts_save([])
            return {"ok": True, "alertas": []}, 200
        itens = payload.get("itens")
        if not isinstance(itens, list):
            return {"error": "Informe itens (lista)."}, 400
        atual = _watch_load()
        limpos = _sanitizar_watch_itens(itens)
        try:
            intervalo = int(payload.get("intervalo") or atual.get("intervalo") or WATCH_INTERVAL)
        except (TypeError, ValueError):
            intervalo = atual.get("intervalo") or WATCH_INTERVAL
        webhook_val = (
            _webhook_url_valida(payload.get("webhook"))
            if payload.get("webhook") is not None
            else (atual.get("webhook") or "")
        )
        atual.update(
            {
                "itens": limpos,
                "webhook": webhook_val,
                "intervalo": max(60, min(intervalo, 86400)),
            }
        )
        _watch_save(atual)
        return {"ok": True, "itens": limpos, "buscas": atual.get("buscas") or [], "alertas": _alerts_load(), "intervalo": atual["intervalo"]}, 200
    w = _watch_load()
    return {
        "itens": w.get("itens") or [],
        "buscas": w.get("buscas") or [],
        "alertas": _alerts_load(),
        "webhook": bool(w.get("webhook") or os.environ.get("GOOFISH_WEBHOOK_URL")),
        "intervalo": w.get("intervalo") or WATCH_INTERVAL,
        "ultimo_check": w.get("ultimo_check", 0),
    }, 200


def _watch_bg_loop():
    time.sleep(20)
    ultimo_buscas = 0.0
    ultimo_monitores = 0.0
    ultimo_digest = 0.0
    while True:
        try:
            w = _watch_load()
            try:
                intervalo = max(60, int(w.get("intervalo") or WATCH_INTERVAL or 1200))
            except (TypeError, ValueError):
                intervalo = 1200
            agora = time.time()
            itens = w.get("itens") or []
            if itens and agora - int(w.get("ultimo_check") or 0) >= intervalo:
                check_watchlist(itens)
            buscas = w.get("buscas") or []
            if buscas and agora - ultimo_buscas >= intervalo:
                ultimo_buscas = agora
                _check_buscas_alvo(buscas)
            if agora - ultimo_monitores >= intervalo:
                ultimo_monitores = agora
                _check_seller_monitors(w.get("webhook") or "")
            # digest diario opcional (quando ativado em watchlist: digest_intervalo em segundos)
            try:
                dint = int(w.get("digest_intervalo") or 0)
            except (TypeError, ValueError):
                dint = 0
            if dint and agora - max(ultimo_digest, float(w.get("ultimo_digest") or 0)) >= dint:
                ultimo_digest = agora
                _gerar_digest({})
                w2 = _watch_load()
                w2["ultimo_digest"] = int(agora)
                _watch_save(w2)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(30)


def _iniciar_watch_bg():
    global WATCH_BG_STARTED
    if WATCH_BG_STARTED or os.environ.get("GOOFISH_WATCH_BG") == "0":
        return
    WATCH_BG_STARTED = True
    threading.Thread(target=_watch_bg_loop, daemon=True).start()


def do_image_search(payload):
    """Busca por imagem no Hubbuy (experimental; o Xianyu pode retornar vazio)."""
    b64 = str(payload.get("imageBase64") or "").strip()
    url = str(payload.get("imageUrl") or "").strip()
    if not b64 and not url:
        return {"error": "Envie uma imagem ou informe a URL de uma imagem."}, 400
    if url and not re.match(r"^https?://", url, re.I):
        return {"error": "URL de imagem inválida."}, 400
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[-1]
    if b64 and len(b64) > 4 * 1024 * 1024:
        return {"error": "Imagem muito grande (máximo ~3 MB)."}, 400
    body = {"channel": 7, "pageId": 1, "pageSize": 20}
    if b64:
        body["imageBase64"] = b64
    else:
        body["imageUrl"] = url
    try:
        headers = bg._headers() if hasattr(bg, "_headers") else {"Content-Type": "application/json"}
        r = HTTP_SESSION.post(
            "https://api.hubbuy.com/hubbuy_order/pub/get/goods/list", headers=headers, json=body, timeout=35
        )
        d = r.json()
    except Exception as e:  # noqa: BLE001
        return {"error": f"Falha na busca por imagem: {e}"}, 502
    if d.get("code") != 0:
        return {"error": f"Hubbuy: {d.get('msg') or 'erro'}"}, 502
    raw = (d.get("data") or {}).get("list") or []
    info = get_rate(HTTP_SESSION)
    taxa = 1.0 / info["cny_brl"] if info.get("cny_brl") else None
    itens = build_items(raw, taxa, None, None) if raw else []
    return {
        "itens": itens,
        "total": len(itens),
        "fonte": "hubbuy",
        "aviso": None
        if itens
        else "O Hubbuy não retornou resultados para busca por imagem no Xianyu agora (limitação do provedor). Tente descrever o produto na busca por texto.",
    }, 200


def do_status(params=None):
    st = gd.status()
    with SELLER_LOCK:
        cat = _catalog_load()
        cat_info = {"vendedores": len(cat.get("sellers") or {}), "itens": len(cat.get("items") or {})}
    with PROVIDER_LOCK:
        login_rodando = bool(_LOGIN_PROC is not None and _LOGIN_PROC.poll() is None)
    return {
        "goofish": st,
        "busca": "goofish" if st.get("direct_available") else "hubbuy",
        "similares": "goofish" if st.get("direct_available") else "hubbuy",
        "feed": "goofish",
        "detalhe": "goofish" if st.get("direct_available") else "foto_principal",
        "mensagem": "goofish_im" if st.get("direct_available") else "deep_link",
        "vendedores": "goofish_anonimo",
        "catalogo": cat_info,
        "provedores": _providers_status(),
        "ia": ia.public_config(),
        "login_rodando": login_rodando,
        "cssbuy": {**cbp.public_status(), "login_rodando": bool(_CSSBUY_LOGIN_PROC is not None and _CSSBUY_LOGIN_PROC.poll() is None)},
    }, 200


class Handler(BaseHTTPRequestHandler):
    server_version = "GoofishBR/2.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def _aceita_gzip(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "").lower()

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        use_gz = len(body) > 1024 and self._aceita_gzip()
        if use_gz:
            body = gzip.compress(body, compresslevel=5)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if use_gz:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_img(self, params):
        u = (params.get("u") or params.get("url") or [""])[0].strip()
        w = (params.get("w") or ["0"])[0]
        if not u or not _img_url_permitida(u):
            return self._json({"error": "url de imagem inválida"}, 400)
        try:
            body, ctype = _img_buscar(u, w)
        except Exception:  # noqa: BLE001
            return self._json({"error": "imagem indisponível"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=604800, immutable")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    MAX_POST_BYTES = 6 * 1024 * 1024

    def _origem_permitida(self):
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        if origin.lower().startswith("chrome-extension://"):
            return True
        try:
            po = urllib.parse.urlparse(origin)
            ohost = (po.hostname or "").lower()
            host_hdr = (self.headers.get("Host") or "").strip()
            hhost = (urllib.parse.urlparse("//" + host_hdr).hostname or "").lower()
        except ValueError:
            return False
        if not ohost:
            return False
        if ohost == hhost:
            return True
        loopbacks = {"127.0.0.1", "localhost", "::1"}
        return ohost in loopbacks and hhost in loopbacks

    def do_POST(self):  # noqa: N802
        if not self._origem_permitida():
            return self._json({"error": "origem não permitida"}, 403)
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._json({"error": "Content-Length inválido"}, 400)
        if length < 0:
            return self._json({"error": "Content-Length inválido"}, 400)
        if length > self.MAX_POST_BYTES:
            return self._json({"error": "Requisição muito grande"}, 413)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:  # noqa: BLE001
            return self._json({"error": "JSON inválido"}, 400)
        if path == "/api/message":
            try:
                obj, status = do_message(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/translate":
            try:
                obj, status = do_translate(payload=payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/image-search":
            try:
                obj, status = do_image_search(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/sellers":
            try:
                obj, status = do_sellers(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/seller/sync":
            try:
                obj, status = do_seller_sync(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/catalog/import":
            try:
                obj, status = do_catalog_import(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/catalog/remove":
            try:
                obj, status = do_catalog_remove(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/config":
            try:
                obj, status = do_ai_config_post(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/test":
            try:
                obj, status = do_ai_test(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/melhorar":
            try:
                obj, status = do_ai_melhorar(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/analisar":
            try:
                obj, status = do_ai_analisar(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/comparar":
            try:
                obj, status = do_ai_comparar(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/ai/vendedor":
            try:
                obj, status = do_ai_vendedor(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/catalog/watch":
            try:
                obj, status = do_catalog_watch(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/login/start":
            try:
                obj, status = do_login_start(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/cssbuy/ingest":
            try:
                n = _cssbuy_ingest(payload)
                return self._json({"ok": True, "recebidos": n}, 200)
            except Exception as e:  # noqa: BLE001
                return self._json({"error": f"Erro interno: {e}"}, 500)
        if path == "/api/cssbuy/login/start":
            try:
                obj, status = do_cssbuy_login_start(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/cssbuy/test":
            try:
                obj, status = do_cssbuy_test(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/cssbuy/search":
            try:
                obj, status = do_cssbuy_search(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/cssbuy/settings":
            try:
                obj, status = do_cssbuy_settings(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/cssbuy/logout":
            try:
                obj, status = do_cssbuy_logout(payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        if path == "/api/watchlist":
            try:
                obj, status = do_watchlist(payload=payload)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)
        return self._json({"error": "nao encontrado"}, 404)

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        params = urllib.parse.parse_qs(parsed.query)

        if path == "/api/img":
            return self._serve_img(params)

        rotas = {
            "/api/search": do_search,
            "/api/similar": do_similar,
            "/api/item": do_item,
            "/api/translate": do_translate,
            "/api/feed": do_feed,
            "/api/hitnum": do_hitnum,
            "/api/suggest": do_suggest,
            "/api/link": do_link,
            "/api/watchlist": do_watchlist,
            "/api/status": do_status,
            "/api/rate": lambda _p: (get_rate(HTTP_SESSION), 200),
            "/api/seller": do_seller,
            "/api/catalog/sellers": do_catalog_sellers,
            "/api/catalog/search": do_catalog_search,
            "/api/ai/config": do_ai_config_get,
            "/api/login/status": do_login_status,
            "/api/cssbuy/status": do_cssbuy_status,
            "/api/providers": lambda _p: ({"provedores": _providers_status()}, 200),
        }
        if path in rotas:
            try:
                obj, status = rotas[path](params)
            except Exception as e:  # noqa: BLE001
                obj, status = {"error": f"Erro interno: {e}"}, 500
            return self._json(obj, status)

        if path in ("/", ""):
            path = "/index.html"
        target = os.path.normpath(os.path.join(PUBLIC, path.lstrip("/")))
        if not target.startswith(PUBLIC + os.sep) or not os.path.isfile(target):
            return self._json({"error": "nao encontrado"}, 404)

        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        try:
            st = os.stat(target)
        except OSError:
            return self._json({"error": "nao encontrado"}, 404)
        etag = f'"{int(st.st_mtime)}-{st.st_size}"'
        cache_ctl = (
            "no-cache"
            if os.path.basename(target) in ("index.html", "sw.js", "manifest.webmanifest", "app.js", "styles.css")
            else "public, max-age=300"
        )
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache_ctl)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with open(target, "rb") as f:
            data = f.read()
        use_gz = (
            len(data) > 1024
            and self._aceita_gzip()
            and (ctype.startswith("text/") or ctype.startswith("application/javascript"))
        )
        if use_gz:
            data = gzip.compress(data, compresslevel=5)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        if use_gz:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_ctl)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    ap = argparse.ArgumentParser(description="Servidor local do Goofish BR")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    _iniciar_watch_bg()
    print(f"Goofish BR rodando em http://{args.host}:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando...")


if __name__ == "__main__":
    main()
