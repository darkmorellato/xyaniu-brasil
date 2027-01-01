#!/usr/bin/env python3
"""
Cliente direto do Goofish (Xianyu) — protocolo mtop reverso do site.

O site www.goofish.com fala com https://h5api.m.goofish.com/h5/<api>/1.0/ usando:
  - appKey fixo 34839810
  - assinatura sign = md5(token_do_cookie__m_h5_tk + "&" + t + "&" + appKey + "&" + data_json)
  - POST form-urlencoded com campo data=<json>
  - cookie _m_h5_tk (token anônimo ou de sessão; o servidor emite no 1º pedido)
  - parâmetros jsv=2.7.2, v=1.0, type=originaljson, accountSite=xianyu,
    dataType=json, timeout=20000, api=<api>, sessionOption=AutoLoginOnly
  - em navegador o baxia ainda anexa bx-ua/bx-umidtoken/bx_et ao corpo; via
    requests o gateway aceita a chamada com cookies válidos.

O que funciona do Brasil sem login (testado em 20/12/2026, IP residencial BR):
  - mtop.taobao.idlehome.home.webpc.feed (página 1: 20 anúncios)
  - mtop.taobao.idle.filter.hitnum.pc.get (contagem oficial da busca)
  - mtop.taobao.idlemtopsearch.pc.search.suggest (sugestões)
O que exige sessão logada (cookie `unb` do Xianyu/Taobao):
  - mtop.taobao.idlemtopsearch.pc.search (resultados da busca)
  - mtop.taobao.idle.item.web.recommend.list (similares de um item)
  - mtop.taobao.idle.pc.detail (detalhes do item)
Sem login o gateway responde RGV587_ERROR / FAIL_SYS_SESSION_EXPIRED.

Cookies: procure em GOOFISH_COOKIES (caminho de arquivo JSON ou header
"k=v; k2=v2"), ~/.config/goofish-br/cookies.json ou ./goofish_cookies.json.
Formatos aceitos: lista de cookies do Playwright/browser, storage_state
{"cookies": [...]}, dict {nome: valor} ou header "k=v; ...".
Use `node goofish_login.js` para abrir o login do Xianyu e salvar os cookies.
Proxy opcional (ex.: saída na China/Hong Kong): GOOFISH_PROXY=http://user:pass@host:port

CLI:
  python3 goofish_direct.py status
  python3 goofish_direct.py feed [--json]
  python3 goofish_direct.py hitnum "荣耀Magic9 Pro Max"
  python3 goofish_direct.py suggest iphone
  python3 goofish_direct.py search "荣耀Magic9 Pro Max" [--page 1]
  python3 goofish_direct.py recommend <itemId>
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

APP_KEY = "34839810"
H5API_ORIGIN = "https://h5api.m.goofish.com"
VERSION = "1.0"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

API_SEARCH = "mtop.taobao.idlemtopsearch.pc.search"
API_RECOMMEND = "mtop.taobao.idle.item.web.recommend.list"
API_FEED = "mtop.taobao.idlehome.home.webpc.feed"
API_HITNUM = "mtop.taobao.idle.filter.hitnum.pc.get"
API_SUGGEST = "mtop.taobao.idlemtopsearch.pc.search.suggest"
API_DETAIL = "mtop.taobao.idle.pc.detail"
API_AWESOME_DETAIL = "mtop.taobao.idle.awesome.detail"
API_ITEM_INFO = "mtop.taobao.idle.item.info"
API_SELLER_HEAD = "mtop.idle.web.user.page.head"
API_SELLER_ITEMS = "mtop.idle.web.xyh.item.list"
SELLER_MAX_PAGE = 50
SELLER_PAGE_SIZE = 20

CMD_SEARCH_SPM = ("a21ybx.search.0.0", "a21ybx.home.searchInput.0")
CMD_HOME_SPM = ("a21ybx.home.0.0", None)
CMD_ITEM_SPM = ("a21ybx.item.0.0", None)

BASE_DIR = Path(__file__).resolve().parent


class GoofishError(Exception):
    """Erro base do cliente direto."""


class GoofishLoginRequired(GoofishError):
    def __init__(self, message="Login no Xianyu necessario (cookie `unb` ausente ou sessao expirada)."):
        super().__init__(message)


class GoofishRiskError(GoofishError):
    """Bloqueio de risco do baxia (RGV587 / validacao)."""


class GoofishTimeout(GoofishError):
    """Gateway respondeu TIMEOUT::接口超时."""


# ---------------------------------------------------------------------------
# Cookies
# ---------------------------------------------------------------------------
def cookie_path() -> Path:
    env = os.environ.get("GOOFISH_COOKIES", "").strip()
    if env and not any(c in env for c in ("=", ";")) and "\n" not in env:
        return Path(env).expanduser()
    for p in (
        Path.home() / ".config" / "goofish-br" / "cookies.json",
        BASE_DIR / "goofish_cookies.json",
    ):
        if p.is_file():
            return p
    return Path.home() / ".config" / "goofish-br" / "cookies.json"


def _parse_cookie_value(raw: str, fmt: str) -> dict:
    raw = raw.strip()
    if fmt == "header" or (not raw.startswith(("{", "["))):
        out = {}
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                k, v = k.strip(), v.strip()
                if k:
                    out[k] = v
        return out
    data = json.loads(raw)
    return _normalize_cookies_obj(data)


def _normalize_cookies_obj(data) -> dict:
    if isinstance(data, dict) and isinstance(data.get("cookies"), list):
        data = data["cookies"]
    if isinstance(data, list):
        out = {}
        for c in data:
            if isinstance(c, dict) and c.get("name"):
                out[str(c["name"])] = str(c.get("value", ""))
            elif isinstance(c, str) and "=" in c:
                k, v = c.split("=", 1)
                out[k.strip()] = v.strip()
        return out
    if isinstance(data, dict):
        return {str(k): str(v) for k, v in data.items() if isinstance(v, (str, int, float))}
    return {}


def load_cookies() -> dict:
    env = os.environ.get("GOOFISH_COOKIES", "").strip()
    if env:
        if any(c in env for c in ("=", ";")) and not env.startswith(("{", "[")):
            return _parse_cookie_value(env, "header")
        if env.startswith(("{", "[")):
            try:
                return _parse_cookie_value(env, "json")
            except Exception:
                return {}
        p = Path(env).expanduser()
        if p.is_file():
            return _parse_cookie_value(p.read_text(encoding="utf-8-sig"), "json")
        return {}
    p = cookie_path()
    if p.is_file():
        try:
            return _parse_cookie_value(p.read_text(encoding="utf-8-sig"), "json")
        except Exception as e:  # noqa: BLE001
            print(f"[goofish_direct] falha ao ler cookies {p}: {e}", file=sys.stderr)
    return {}


def save_cookies(cookies: dict, path: str | Path | None = None) -> Path:
    p = Path(path).expanduser() if path else (Path.home() / ".config" / "goofish-br" / "cookies.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"name": k, "value": v, "domain": ".goofish.com", "path": "/"} for k, v in cookies.items()]
    p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p


def has_login(cookies: dict | None = None) -> bool:
    c = load_cookies() if cookies is None else cookies
    # `unb` só aparece depois do login no Xianyu/Taobao.
    return bool(str(c.get("unb") or "").strip())


def forced() -> bool:
    return os.environ.get("GOOFISH_FORCE_DIRECT", "").strip() in ("1", "true", "yes")


def available(cookies: dict | None = None) -> bool:
    return has_login(cookies) or forced()


def proxy_url() -> str | None:
    v = os.environ.get("GOOFISH_PROXY", "").strip()
    return v or None


def use_browser() -> bool:
    return os.environ.get("GOOFISH_BROWSER", "").strip() in ("1", "true", "yes")


def _browser_data(api: str, payload: dict, spm_cnt: str | None, spm_pre: str | None, timeout: float) -> dict:
    """Faz a chamada pelo navegador (fetch in-page com baxia), via goofish_browser.js."""
    script = BASE_DIR / "goofish_browser.js"
    if not script.is_file():
        raise GoofishError(f"goofish_browser.js nao encontrado em {script}")
    cmd = ["node", str(script), "raw", api, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))]
    cmd += [spm_cnt or "", spm_pre or ""]
    env = os.environ.copy()
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=max(30, timeout + 25), env=env
        )
    except FileNotFoundError as e:
        raise GoofishError("node nao encontrado para GOOFISH_BROWSER=1") from e
    except subprocess.TimeoutExpired as e:
        raise GoofishTimeout(f"goofish_browser.js estourou o tempo em {api}") from e
    out = (proc.stdout or "").strip().splitlines()
    try:
        res = json.loads(out[-1]) if out else {}
    except ValueError:
        raise GoofishError(f"resposta invalida do goofish_browser.js: {(proc.stdout or proc.stderr)[:200]}")
    if res.get("ok"):
        return res.get("data") or {}
    ret = res.get("ret") or res.get("error") or "erro"
    if res.get("error") == "login_required" or _is_login_error(str(ret)) or _is_risk_error(str(ret)):
        raise GoofishLoginRequired(f"Goofish pediu login/validacao (browser) em {api}: {ret}")
    raise GoofishTimeout(f"goofish_browser.js: {ret}") if "timeout" in str(res.get("error", "")).lower() else GoofishError(f"goofish_browser.js: {ret}")


# Pool de sessoes HTTP thread-local + cache de token anonimo (_m_h5_tk)
# para manter TLS keep-alive e evitar o 1o round-trip FAIL_SYS_TOKEN_EMPTY.
_TLS = threading.local()
_TOKEN_LOCK = threading.Lock()
_SHARED_TOKENS: dict[str, tuple[float, str, str]] = {}
_TOKEN_TTL = 1800.0


def _session_key() -> tuple:
    p = cookie_path()
    try:
        mtime = p.stat().st_mtime if p.is_file() else 0.0
    except OSError:
        mtime = 0.0
    return (
        os.environ.get("GOOFISH_COOKIES", ""),
        proxy_url() or "",
        str(p),
        mtime,
    )


def _get_shared_session() -> requests.Session:
    key = _session_key()
    cached = getattr(_TLS, "session", None)
    cached_key = getattr(_TLS, "session_key", None)
    if cached is not None and cached_key == key:
        return cached
    if cached is not None:
        try:
            cached.close()
        except Exception:  # noqa: BLE001
            pass
    s = _new_session()
    with _TOKEN_LOCK:
        tk = _SHARED_TOKENS.get(proxy_url() or "")
    if tk and time.time() - tk[0] < _TOKEN_TTL:
        if not any(c.name == "_m_h5_tk" for c in s.cookies):
            s.cookies.set("_m_h5_tk", tk[1], domain=".goofish.com")
        if tk[2] and not any(c.name == "_m_h5_tk_enc" for c in s.cookies):
            s.cookies.set("_m_h5_tk_enc", tk[2], domain=".goofish.com")
    _TLS.session = s
    _TLS.session_key = key
    return s


def _remember_tokens(session: requests.Session) -> None:
    tk = next((c.value for c in reversed(list(session.cookies)) if c.name == "_m_h5_tk"), "")
    tk_enc = next((c.value for c in reversed(list(session.cookies)) if c.name == "_m_h5_tk_enc"), "")
    if tk:
        with _TOKEN_LOCK:
            _SHARED_TOKENS[proxy_url() or ""] = (time.time(), tk, tk_enc)


def _api_data(
    api: str,
    payload: dict,
    *,
    spm_cnt: str | None = None,
    spm_pre: str | None = None,
    timeout: float = 20.0,
) -> dict:
    if use_browser():
        return _browser_data(api, payload, spm_cnt, spm_pre, timeout)
    s = _get_shared_session()
    j = _request(
        s,
        api,
        payload,
        spm_cnt=spm_cnt,
        spm_pre=spm_pre,
        timeout=timeout,
    )
    return j.get("data") or {}


# ---------------------------------------------------------------------------
# HTTP / mtop
# ---------------------------------------------------------------------------
def _new_session(cookies: dict | None = None) -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Referer": "https://www.goofish.com/",
            "Origin": "https://www.goofish.com",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,pt-BR;q=0.8",
        }
    )
    if cookies is None:
        cookies = load_cookies()
    for k, v in (cookies or {}).items():
        s.cookies.set(k, v, domain=".goofish.com")
    proxy = proxy_url()
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    try:
        adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
    except Exception:  # noqa: BLE001
        pass
    return s


def _ret_str(j: dict) -> str:
    ret = j.get("ret") if isinstance(j, dict) else None
    if isinstance(ret, list):
        return " | ".join(str(x) for x in ret)
    return str(ret or "")


def _is_login_error(ret: str) -> bool:
    r = ret.upper()
    return "FAIL_SYS_SESSION_EXPIRED" in r or "SESSION_EXPIRED" in r or "FAIL_SYS_TOKEN" in r


def _is_risk_error(ret: str) -> bool:
    r = ret.upper()
    return "RGV587" in r or "FAIL_SYS_USER_VALIDATE" in r or "USER_VALIDATE" in r


def _request(
    session: requests.Session,
    api: str,
    data: dict,
    *,
    spm_cnt: str | None = None,
    spm_pre: str | None = None,
    session_option: str = "AutoLoginOnly",
    timeout: float = 20.0,
    retries_token: int = 1,
) -> dict:
    """Faz uma chamada mtop assinada. Emite o token _m_h5_tk se ainda não existir."""
    data_json = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    url = f"{H5API_ORIGIN}/h5/{api}/{VERSION}/"
    last = None
    for attempt in range(retries_token + 1):
        token = ""
        # pode haver mais de um (dominios diferentes); session.cookies.get falharia
        tk_cookie = next((c.value for c in reversed(list(session.cookies)) if c.name == "_m_h5_tk"), "")
        if tk_cookie:
            token = tk_cookie.split("_")[0]
        t = int(time.time() * 1000)
        params = [
            ("jsv", "2.7.2"),
            ("appKey", APP_KEY),
            ("v", VERSION),
            ("type", "originaljson"),
            ("accountSite", "xianyu"),
            ("dataType", "json"),
            ("timeout", "20000"),
            ("api", api),
            ("sessionOption", session_option),
        ]
        if spm_cnt:
            params.append(("spm_cnt", spm_cnt))
        if spm_pre:
            params.append(("spm_pre", spm_pre))
        params.append(("t", str(t)))
        if token:
            sign = hashlib.md5(f"{token}&{t}&{APP_KEY}&{data_json}".encode("utf-8")).hexdigest()
            params.append(("sign", sign))
        try:
            r = session.post(url, params=params, data={"data": data_json}, timeout=timeout)
        except requests.Timeout as e:
            raise GoofishTimeout(f"tempo esgotado em {api}: {e}") from e
        except requests.RequestException as e:
            raise GoofishError(f"falha de conexao em {api}: {e}") from e
        _remember_tokens(session)
        try:
            j = r.json()
        except ValueError:
            raise GoofishError(f"resposta nao-JSON em {api} (HTTP {r.status_code})")
        last = j
        ret = _ret_str(j)
        if "FAIL_SYS_TOKEN_EMPTY" in ret or "FAIL_SYS_TOKEN_EXOIRED" in ret or "FAIL_SYS_TOKEN_EXPIRED" in ret:
            if attempt < retries_token:
                continue
        if "TIMEOUT" in ret.upper():
            raise GoofishTimeout(f"gateway respondeu {ret} em {api}")
        if "SUCCESS" in ret:
            return j
        if _is_risk_error(ret):
            raise GoofishRiskError(
                f"Goofish bloqueou/pediu validacao (risco) em {api}: {ret}"
            )
        if _is_login_error(ret):
            raise GoofishLoginRequired(
                f"Goofish pediu login/validacao em {api}: {ret}"
            )
        raise GoofishError(f"{api} respondeu: {ret or j}")
    ret = _ret_str(last or {})
    raise GoofishError(f"{api} falhou: {ret}")


# ---------------------------------------------------------------------------
# Parsing / normalizacao para o formato do projeto
# ---------------------------------------------------------------------------
def _clean(v) -> str:
    s = str(v or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return " ".join(s.split())


def _first(*vals) -> str:
    for v in vals:
        s = _clean(v)
        if s:
            return s
    return ""


def _price(v) -> float:
    if v is None:
        return 0.0
    s = str(v).replace(",", "").replace("¥", "").replace("￥", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(m.group(0))
    except ValueError:
        return 0.0


def _https(u: str) -> str:
    return u.replace("http://", "https://", 1) if u.startswith("http://") else u


def _tags_from_fish_tags(fish_tags) -> list[str]:
    out: list[str] = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("content"), str):
                c = x["content"].strip()
                if c and c not in out:
                    out.append(c)
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(x, list):
            for e in x:
                walk(e)

    walk(fish_tags)
    return out


def _condition_from_tags(tags: list[str], title: str = "") -> str:
    for t in tags:
        if t in ("全新", "几乎全新", "轻微使用痕迹", "明显使用痕迹") or re.match(r"^\d{2}新$", t):
            return t
    m = re.search(r"(\d{2,3})\s*新", title or "")
    if m:
        return f"{m.group(1)}新"
    if re.search(r"全新|未拆", title or ""):
        return "全新"
    return ""


def _base_item(
    item_id: str,
    title: str,
    price,
    image: str,
    seller: str,
    city: str,
    taxa: float | None,
    tags: list[str] | None = None,
    extra: dict | None = None,
) -> dict:
    price_f = _price(price)
    tags = tags or []
    item = {
        "id": str(item_id),
        "titulo": _clean(title),
        "descricao": _clean(title),
        "preco_cny": round(price_f, 2),
        "preco_brl_aprox": round(price_f / taxa, 2) if taxa else None,
        "imagem": _https(_clean(image)),
        "loja": _clean(seller),
        "cidade": _clean(city),
        "url_goofish": f"https://www.goofish.com/item?id={item_id}",
        "url_cssbuy": f"https://www.cssbuy.com/item-xianyu-{item_id}.html",
        "fonte": "goofish",
        "condicao": _condition_from_tags(tags, _clean(title)),
        "tags": tags,
    }
    if extra:
        item.update({k: v for k, v in extra.items() if v not in (None, "", [])})
    return item


def _parse_card(card: dict, taxa: float | None) -> dict | None:
    """Card do feed/recommend (cardData.detailParams...)."""
    c = card.get("cardData") if isinstance(card, dict) and "cardData" in card else card
    if not isinstance(c, dict):
        return None
    dp = c.get("detailParams") or {}
    am = c.get("attributeMap") or {}
    item_id = _first(dp.get("itemId"), c.get("itemId"), am.get("itemId"), am.get("uniqueCode"))
    if not item_id:
        return None
    title = _first(dp.get("title"), (c.get("titleSummary") or {}).get("text"), c.get("title"), am.get("title"))
    price = _first(dp.get("soldPrice"), am.get("soldPrice"), am.get("firstPrice"), (c.get("priceInfo") or {}).get("price"), c.get("price"))
    image = _first(dp.get("picUrl"), c.get("picUrl"), am.get("picUrl"), (c.get("mainPicInfo") or {}).get("url"))
    if not image:
        imgs = c.get("images") or []
        if imgs and isinstance(imgs[0], dict):
            image = imgs[0].get("url") or ""
    seller = _first(dp.get("userNick"), (c.get("user") or {}).get("userNick"), am.get("userNick"))
    city = _first(c.get("city"), dp.get("city"), am.get("city"))
    tags = _tags_from_fish_tags(c.get("fishTags"))
    hot = _first((c.get("hotPoint") or {}).get("text"))
    if hot:
        tags.append(hot)
    seller_id = _first(dp.get("sellerId"), am.get("sellerId"), c.get("sellerId"), (c.get("user") or {}).get("userId"))
    return _base_item(
        item_id, title, price, image, seller, city, taxa, tags,
        extra={"seller_id": str(seller_id) if seller_id else ""},
    )


def _parse_search_result(data: dict, taxa: float | None) -> list[dict]:
    """data.resultList do mtop.taobao.idlemtopsearch.pc.search."""
    out = []
    seen = set()
    for entry in data.get("resultList") or []:
        main = ((entry or {}).get("data") or {}).get("item", {}).get("main") or {}
        ex = main.get("exContent") or {}
        if not ex:
            continue
        dp = ex.get("detailParams") or {}
        args = ((main.get("clickParam") or {}).get("args")) or {}
        item_id = _first(dp.get("itemId"), ex.get("itemId"), args.get("item_id"), args.get("itemId"))
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)
        title = _first(dp.get("title"), ex.get("title"))
        price = _first(args.get("price"), dp.get("soldPrice"), ex.get("soldPrice"))
        image = _first(dp.get("picUrl"), ex.get("picUrl"), ex.get("picUrlUrl"))
        seller = _first(ex.get("userNickName"), dp.get("userNick"), args.get("userNick"))
        city = _first(ex.get("area"), args.get("area"), ex.get("province"), args.get("province"))
        tags = _tags_from_fish_tags(ex.get("fishTags"))
        cond = _first(ex.get("condition"), args.get("condition"), dp.get("condition"))
        if cond and cond not in tags:
            tags.append(cond)
        want = _first(ex.get("want"), args.get("wantNum"))
        out.append(
            _base_item(
                item_id,
                title,
                price,
                image,
                seller,
                city,
                taxa,
                tags,
                extra={
                    "quero": want,
                    "seller_id": _first(args.get("seller_id")),
                    "avatar_vendedor": _https(_first(ex.get("userAvatarUrl"))),
                },
            )
        )
    return out


# ---------------------------------------------------------------------------
# APIs publicas
# ---------------------------------------------------------------------------
def search_filters(
    sort: str = "",
    publish_days: int = 0,
    quick_filters: list[str] | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
) -> dict:
    """
    Campos de ordenacao/filtro como o site monta (funcao S em p_search-index.js):
    sortField/sortValue e propValueStr.searchFilter com publishDays, priceRange
    e quickFilter.
    """
    sorts = {
        "price": ("price", "asc"),
        "-price": ("price", "desc"),
        "reduce": ("reduce", "desc"),
        "modify": ("modify", "desc"),
        "credit": ("credit", "credit_desc"),
    }
    field, value = sorts.get(sort, ("", ""))
    spec = ""
    if publish_days:
        spec += f"publishDays:{int(publish_days)};"
    if price_min is not None or price_max is not None:
        lo = 0 if price_min is None else price_min
        hi = 99999999 if price_max is None else price_max
        spec += f"priceRange:{lo:g},{hi:.10g};"
    if quick_filters:
        spec += "quickFilter:" + ",".join(quick_filters) + ";"
    return {
        "fromFilter": bool(field or spec),
        "sortField": field,
        "sortValue": value,
        "propValueStr": {"searchFilter": spec} if spec else {},
    }


def search(
    keyword: str,
    page: int = 1,
    rows_per_page: int = 30,
    taxa: float | None = None,
    sort: str = "",
    publish_days: int = 0,
    quick_filters: list[str] | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
) -> list[dict]:
    """Busca oficial do Goofish (mtop.taobao.idlemtopsearch.pc.search). Exige login."""
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    payload = {
        "pageNumber": max(1, int(page)),
        "keyword": keyword,
        "rowsPerPage": max(1, min(int(rows_per_page or 30), 30)),
        "customDistance": "",
        "gps": "",
        "customGps": "",
        "searchReqFromPage": "pcSearch",
        "extraFilterValue": "{}",
        "userPositionJson": "{}",
    }
    payload.update(search_filters(sort, publish_days, quick_filters, price_min, price_max))
    data = _api_data(
        API_SEARCH,
        payload,
        spm_cnt=CMD_SEARCH_SPM[0],
        spm_pre=CMD_SEARCH_SPM[1],
        timeout=22,
    )
    return _parse_search_result(data, taxa)


def recommend(item_id: str, page: int = 1, page_size: int = 30, taxa: float | None = None) -> list[dict]:
    """Itens recomendados/similares do Goofish para um anúncio (precisa de login)."""
    iid = re.sub(r"\D", "", str(item_id or ""))
    if not iid:
        raise GoofishError("item_id invalido")
    payload = {
        "itemId": iid,
        "categoryId": "",
        "pageNum": max(1, int(page)),
        "pageSize": 30,
        "reqFrom": "xianyuweb",
    }
    data = _api_data(API_RECOMMEND, payload, spm_cnt=CMD_ITEM_SPM[0], timeout=20)
    cards = data.get("cardList") or []
    out, seen = [], set()
    for c in cards:
        item = _parse_card(c, taxa)
        if not item or item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    if not out and isinstance(data.get("list"), list):
        for c in data["list"]:
            item = _parse_card(c, taxa)
            if item and item["id"] not in seen:
                seen.add(item["id"])
                out.append(item)
    return out[:page_size]


def feed(page: int = 1, taxa: float | None = None) -> list[dict]:
    """Feed da home do Goofish. Página 1 funciona anônima do Brasil; página 2+ pede login."""
    data = _api_data(API_FEED, {"pageNumber": max(1, int(page))}, spm_cnt=CMD_HOME_SPM[0], timeout=18)
    out, seen = [], set()
    for c in data.get("cardList") or []:
        item = _parse_card(c, taxa)
        if not item or item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def hitnum(keyword: str, timeout: float = 10.0) -> int:
    """Contagem oficial de anúncios para o termo (funciona anônimo)."""
    keyword = (keyword or "").strip()
    if not keyword:
        return 0
    payload = {
        "pageNumber": 1,
        "keyword": keyword,
        "rowsPerPage": 30,
        "searchReqFromPage": "pcSearch",
        "extraFilterValue": "{}",
        "userPositionJson": "{}",
        "customDistance": "",
        "customGps": "",
        "gps": "",
    }
    data = _api_data(
        API_HITNUM,
        payload,
        spm_cnt=CMD_SEARCH_SPM[0],
        spm_pre=CMD_SEARCH_SPM[1],
        timeout=timeout,
    )
    try:
        return int(data.get("hitnum") or 0)
    except (TypeError, ValueError):
        return 0


def suggest(keyword: str, timeout: float = 10.0) -> list[dict]:
    """Sugestões de busca do Goofish (funciona anônimo)."""
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    payload = {
        "inputWords": keyword,
        "searchReqFromPage": "xyPcHome",
        "bucketId": 30,
        "type": 0,
    }
    data = _api_data(
        API_SUGGEST,
        payload,
        spm_cnt=CMD_SEARCH_SPM[0],
        spm_pre=CMD_SEARCH_SPM[1],
        timeout=timeout,
    )
    out = []
    for it in data.get("items") or []:
        text = _first(
            it.get("suggest") if isinstance(it, dict) else it,
            it.get("text") if isinstance(it, dict) else "",
            it.get("showText") if isinstance(it, dict) else "",
            it.get("word") if isinstance(it, dict) else "",
        )
        if text:
            out.append(
                {
                    "text": text,
                    "bucket_num": it.get("bucketNum") if isinstance(it, dict) else None,
                }
            )
    return out


# ---------------------------------------------------------------------------
# Vendedores (funcionam sem login: page.head + xyh.item.list)
# ---------------------------------------------------------------------------
def _int_ou_none(v):
    try:
        if v in (None, "", "-"):
            return None
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


def _parse_seller_profile(data: dict, uid: str) -> dict:
    data = data or {}
    base_info = data.get("baseInfo") or {}
    module = data.get("module") or {}
    base = module.get("base") or {}
    shop = module.get("shop") or {}
    social = module.get("social") or {}
    tabs = module.get("tabs") or {}
    item_tab = tabs.get("item") if isinstance(tabs.get("item"), dict) else {}
    rate_tab = tabs.get("rate") if isinstance(tabs.get("rate"), dict) else {}
    tags_raw = base.get("ylzTags") or []
    tags = []
    for t in tags_raw:
        if isinstance(t, dict):
            txt = _first(t.get("text"), t.get("title"), t.get("name"))
            if txt and txt not in tags:
                tags.append(_clean(txt))
    avatar = base.get("avatar")
    if isinstance(avatar, dict):
        avatar = avatar.get("avatar") or avatar.get("url")
    flags = base_info.get("tags") if isinstance(base_info.get("tags"), dict) else {}
    verified = bool(
        flags.get("real_name_certification_77")
        or flags.get("real_person_certification_77")
        or flags.get("idle_zhima_zheng")
        or flags.get("tb_xianyu_user")
    )
    praise = _int_ou_none(shop.get("praiseRatio"))
    review_num = _int_ou_none(shop.get("reviewNum"))
    item_count = _int_ou_none(item_tab.get("number"))
    followers = _int_ou_none(social.get("followers"))
    following = _int_ou_none(social.get("following"))
    nick = _first(base.get("displayName"), base.get("nick"), base_info.get("displayName"))
    bio = _clean(base.get("introduction"))
    profile = {
        "seller_id": str(uid),
        "nick": nick,
        "avatar": _https(_clean(avatar)),
        "bio": bio,
        "tags": tags[:8],
        "level": _clean(shop.get("level")),
        "praise_pct": praise,
        "reviews": review_num,
        "score": _int_ou_none(shop.get("score")),
        "followers": followers,
        "following": following,
        "items_total": item_count,
        "reviews_total": _int_ou_none(rate_tab.get("number")),
        "verified": verified,
        "user_type": _int_ou_none(base_info.get("userType")),
        "business_quality": _clean((shop.get("businessQuality") or {}).get("type"))
        if isinstance(shop.get("businessQuality"), dict)
        else "",
        "url_goofish": f"https://www.goofish.com/personal?userId={uid}",
        "fonte": "goofish",
    }
    profile = {k: v for k, v in profile.items() if v not in (None, "", [])}
    vinfo = {}
    if item_count is not None:
        vinfo["total_itens"] = item_count
    if review_num is not None:
        vinfo["avaliacao_pct"] = praise if praise is not None else None
        vinfo["avaliacoes"] = review_num
    if verified:
        vinfo["identidade_verificada"] = True
    if tags:
        vinfo["tags"] = tags[:6]
    if bio:
        vinfo["resumo"] = bio[:200]
    try:
        import compra as _compra

        vinfo = {k: v for k, v in vinfo.items() if v not in (None, "")}
        if vinfo:
            vinfo["confiabilidade"] = _compra.avaliar_vendedor(vinfo)
    except Exception:  # noqa: BLE001
        pass
    if vinfo:
        profile["vendedor_info"] = vinfo
    return profile


def seller_profile(seller_id: str, timeout: float = 18.0) -> dict:
    """Perfil publico do vendedor (funciona sem login)."""
    uid = re.sub(r"\D", "", str(seller_id or ""))
    if not uid:
        raise GoofishError("seller_id invalido")
    data = _api_data(API_SELLER_HEAD, {"self": False, "userId": uid}, timeout=timeout)
    return _parse_seller_profile(data, uid)


def _labels_from_card(card_data: dict) -> list[str]:
    out = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("tagList"), list):
                for t in o["tagList"]:
                    txt = ""
                    if isinstance(t, dict):
                        txt = _first(t.get("text"), t.get("title"), (t.get("data") or {}).get("text"))
                    elif isinstance(t, str):
                        txt = t
                    if txt and txt not in out:
                        out.append(_clean(txt))
            elif isinstance(o.get("text"), str) and len(o["text"]) <= 12 and o["text"] not in out:
                # tags simples dentro de itemLabelDataVO
                pass
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(card_data.get("itemLabelDataVO"))
    return out


def seller_items(
    seller_id: str,
    page: int = 1,
    page_size: int = SELLER_PAGE_SIZE,
    *,
    group_id: str | int | None = None,
    group_name: str | None = None,
    default_group: bool | None = None,
    taxa: float | None = None,
    seller: dict | None = None,
    timeout: float = 18.0,
) -> dict:
    """Anuncios de um vendedor (funciona sem login), paginados.

    O Goofish limita a 20 itens por pagina e 50 paginas (1000 itens) por grupo
    sem login; grupos diferentes podem ser consultados separadamente.
    """
    uid = re.sub(r"\D", "", str(seller_id or ""))
    if not uid:
        raise GoofishError("seller_id invalido")
    page = max(1, min(int(page or 1), SELLER_MAX_PAGE))
    page_size = max(1, min(int(page_size or SELLER_PAGE_SIZE), SELLER_PAGE_SIZE))
    payload = {
        "needGroupInfo": page == 1,
        "pageNumber": page,
        "userId": uid,
        "pageSize": page_size,
    }
    if group_id not in (None, ""):
        payload["groupId"] = group_id
    if group_name:
        payload["groupName"] = group_name
    if default_group is not None:
        payload["defaultGroup"] = bool(default_group)
    data = _api_data(API_SELLER_ITEMS, payload, timeout=timeout)
    nick = _first((seller or {}).get("nick"), (seller or {}).get("displayName"))
    avatar = _https(_clean((seller or {}).get("avatar")))
    out, vistos = [], set()
    for c in data.get("cardList") or []:
        item = _parse_card(c, taxa)
        if not item or item["id"] in vistos:
            continue
        vistos.add(item["id"])
        card_data = (c or {}).get("cardData") or {}
        extra_tags = _labels_from_card(card_data)
        if extra_tags:
            merged = list(item.get("tags") or [])
            for t in extra_tags:
                if t not in merged:
                    merged.append(t)
            item["tags"] = merged
            if not item.get("condicao"):
                item["condicao"] = _condition_from_tags(merged, item.get("titulo") or "")
        item["seller_id"] = uid
        if nick and not item.get("loja"):
            item["loja"] = nick
        if avatar and not item.get("avatar_vendedor"):
            item["avatar_vendedor"] = avatar
        out.append(item)
    groups = []
    for g in data.get("itemGroupList") or []:
        if not isinstance(g, dict):
            continue
        gid = g.get("groupId")
        if gid in (None, ""):
            continue
        groups.append(
            {
                "group_id": gid,
                "group_name": _clean(g.get("groupName")),
                "item_count": _int_ou_none(g.get("itemNumber")),
                "default": bool(g.get("defaultGroup")),
            }
        )
    has_more = bool(data.get("nextPage")) and page < SELLER_MAX_PAGE
    total = None
    if groups:
        for g in groups:
            if group_id in (None, "") and g.get("default"):
                total = g.get("item_count")
                break
            if group_id not in (None, "") and str(g.get("group_id")) == str(group_id):
                total = g.get("item_count")
                break
    return {
        "seller_id": uid,
        "page": page,
        "page_size": page_size,
        "itens": out,
        "has_more": has_more,
        "max_page": SELLER_MAX_PAGE,
        "total": total,
        "groups": groups,
    }


def _flow_strings(data, chaves):
    """Procura strings nao mascaradas dentro de flowData...data (ex.: nick completo)."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            d = o.get("data")
            if isinstance(d, dict):
                for k in chaves:
                    v = d.get(k)
                    if isinstance(v, str) and v and "*" not in v and v not in out:
                        out.append(v)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(data.get("flowData") or {})
    return out


def _urls_de_imagens(listas):
    urls = []

    def add(v):
        if isinstance(v, dict):
            v = _first(v.get("url"), v.get("originalUrl"), v.get("picUrl"), v.get("src"))
        u = _https(_clean(v if isinstance(v, str) else ""))
        if u and ("alicdn.com" in u or u.startswith("http")) and u not in urls:
            urls.append(u)

    for lista in listas:
        if isinstance(lista, list):
            for x in lista:
                add(x)
    return urls


_AWESOME_BLOCK_UNTIL = 0.0


def _parse_awesome_detail(data: dict, iid: str, taxa: float | None) -> dict:
    item_do = data.get("itemDO") or {}
    b2c_item = data.get("b2cItemDO") or {}
    seller_do = data.get("sellerDO") or {}
    b2c_seller = data.get("b2cSellerDO") or {}
    track = data.get("trackParams") or {}

    imagens = _urls_de_imagens(
        [
            data.get("b2cDetailImageInfos"),
            item_do.get("imageInfos"),
            b2c_item.get("imageInfos"),
        ]
    )
    title = _first(item_do.get("title"), b2c_item.get("title"), item_do.get("desc"), data.get("title"))
    desc = _first(item_do.get("desc"), b2c_item.get("desc"), title)
    price = _first(item_do.get("soldPrice"), b2c_item.get("soldPrice"), item_do.get("price"), data.get("soldPrice"))
    seller = _first(b2c_seller.get("nick"), seller_do.get("nick"), data.get("sellerNick"))
    if not seller or "*" in str(seller):
        nicks = _flow_strings(data, ("nick",))
        if nicks:
            seller = nicks[0]
    seller_id = _first(
        seller_do.get("sellerId"),
        b2c_seller.get("sellerId"),
        item_do.get("sellerId"),
        track.get("sellerId"),
    )
    city = _first(
        seller_do.get("city"),
        seller_do.get("publishCity"),
        b2c_seller.get("city"),
        b2c_seller.get("publishCity"),
        data.get("city"),
    )
    avatar = _first(
        seller_do.get("portraitUrl"),
        seller_do.get("avatar"),
        b2c_seller.get("portraitUrl"),
        b2c_seller.get("avatar"),
        item_do.get("userAvatarUrl"),
    )
    # outros anuncios do vendedor + selos/reputacao
    seller_itens = []
    vistos_si = set()
    for x in (seller_do.get("sellerItems") or b2c_seller.get("sellerItems") or []):
        if not isinstance(x, dict):
            continue
        sid = _first(x.get("itemId"), x.get("id"), x.get("offerId"))
        if not sid or str(sid) in vistos_si:
            continue
        vistos_si.add(str(sid))
        txt = str(x.get("text") or "")
        m_pr = re.search(r"[¥￥]\s*([\d,]+(?:\.\d+)?)", txt)
        preco_si = _first(x.get("soldPrice"), x.get("price"), (m_pr.group(1).replace(",", "") if m_pr else ""))
        seller_itens.append(
            {
                "id": str(sid),
                "titulo": _clean(_first(x.get("title"), txt)),
                "preco_cny": _price(preco_si) if preco_si else None,
                "imagem": _https(_clean(_first(x.get("iconUrl"), x.get("picUrl"), x.get("imageUrl")))),
                "loja": _clean(seller),
                "seller_id": str(seller_id) if seller_id and "*" not in str(seller_id) else "",
                "url_goofish": f"https://www.goofish.com/item?id={sid}",
                "url_cssbuy": f"https://www.cssbuy.com/item-xianyu-{sid}.html",
            }
        )
        if len(seller_itens) >= 8:
            break

    seller_tags = []
    for src in (seller_do, b2c_seller):
        for chave in ("identityTags", "sellerInfoTags", "sellerInfoTagsV2", "sellerBizTags"):
            for t in src.get(chave) or []:
                if isinstance(t, dict):
                    txt = _first(t.get("text"), t.get("title"), t.get("name"))
                    if txt and txt not in seller_tags:
                        seller_tags.append(_clean(txt))
    try:
        resposta = float(seller_do.get("replyIn24hRatioDouble") or 0)
    except (TypeError, ValueError):
        resposta = 0
    if not resposta:
        m_resp = re.search(r"(\d+(?:\.\d+)?)", str(seller_do.get("replyRatio24h") or ""))
        if m_resp:
            resposta = float(m_resp.group(1)) / 100.0

    def _int_ou(valor):
        try:
            if valor in (None, ""):
                return None
            return int(float(valor))
        except (TypeError, ValueError):
            return None

    def _trad_tempo_zh(txt):
        s = _clean(txt)
        if not s:
            return ""
        s = s.replace("刚刚来过", "online agora").replace("刚刚", "agora")
        s = s.replace("来过", " atrás")
        s = s.replace("分钟前", " min").replace("小时前", " h").replace("天前", " d")
        s = s.replace("分钟内", " min").replace("小时内", " h").replace("天内", " d")
        s = s.replace("分钟", " min").replace("小时", " h").replace("天", " d").replace("秒", " s")
        s = re.sub(r"\s+", " ", s).strip()
        if s.endswith("atrás") and not s.startswith(("online", "visto")):
            s = "visto há " + s[:-5].strip()
        return s

    def _trad_zhima(nome):
        n = _clean(nome)
        mapa = {
            "信用极好": "Crédito excelente",
            "信用优秀": "Crédito ótimo",
            "信用良好": "Crédito bom",
            "信用中等": "Crédito médio",
            "信用一般": "Crédito regular",
        }
        return mapa.get(n, n)

    remark = seller_do.get("remarkDO") or b2c_seller.get("remarkDO") or {}
    zhima_info = seller_do.get("zhimaLevelInfo") or b2c_seller.get("zhimaLevelInfo") or {}
    credit_tag = seller_do.get("idleFishCreditTag") or b2c_seller.get("idleFishCreditTag") or {}
    credit_tp = credit_tag.get("trackParams") or {} if isinstance(credit_tag, dict) else {}

    m_pct = re.search(r"(\d+(?:\.\d+)?)", str(_first(seller_do.get("newGoodRatioRate"), b2c_seller.get("newGoodRatioRate"))))
    av_pct = round(float(m_pct.group(1))) if m_pct else None
    av_boas = _int_ou(remark.get("sellerGoodRemarkCnt")) if isinstance(remark, dict) else None
    av_ruins = _int_ou(remark.get("sellerBadRemarkCnt")) if isinstance(remark, dict) else None
    av_padrao = _int_ou(remark.get("sellerDefaultRemarkCnt")) if isinstance(remark, dict) else None
    if av_pct is None and av_boas is not None and av_ruins is not None and (av_boas + av_ruins) > 0:
        av_pct = round(100 * av_boas / (av_boas + av_ruins))

    vendedor_info = {
        "total_itens": _int_ou(_first(seller_do.get("itemCount"), b2c_seller.get("itemCount"))),
        "vendidos": _int_ou(_first(seller_do.get("hasSoldNumInteger"), b2c_seller.get("hasSoldNumInteger"))),
        "resposta": round(resposta * 100) if resposta else "",
        "tempo_resposta": _trad_tempo_zh(_first(seller_do.get("replyInterval"), b2c_seller.get("replyInterval"))),
        "ultima_visita": _trad_tempo_zh(_first(seller_do.get("lastVisitTime"), b2c_seller.get("lastVisitTime"))),
        "dias_conta": _int_ou(_first(seller_do.get("userRegDay"), b2c_seller.get("userRegDay"))),
        "avaliacao_pct": av_pct,
        "av_boas": av_boas,
        "av_ruins": av_ruins,
        "av_padrao": av_padrao,
        "zhima_auth": bool(_first(seller_do.get("zhimaAuth"), b2c_seller.get("zhimaAuth"))) if (
            "zhimaAuth" in seller_do or "zhimaAuth" in b2c_seller
        ) else None,
        "zhima_nivel": _trad_zhima(zhima_info.get("levelName")) if isinstance(zhima_info, dict) else "",
        "zhima_codigo": _clean(zhima_info.get("levelCode")) if isinstance(zhima_info, dict) else "",
        "nivel_vendedor": _int_ou(credit_tp.get("sellerLevel")),
        "identidade_verificada": any("实人认证" in t for t in seller_tags),
        "loja_pro": bool(_first(seller_do.get("yxpPro"), b2c_seller.get("yxpPro"))) if (
            "yxpPro" in seller_do or "yxpPro" in b2c_seller
        ) else None,
        "assinatura": _clean(seller_do.get("signature")),
        "resumo": _clean(_first(seller_do.get("xianyuSummary"), b2c_seller.get("xianyuSummary")))[:200],
        "tags": seller_tags[:6],
    }
    vendedor_info = {k: v for k, v in vendedor_info.items() if v not in (None, "", [])}
    try:
        import compra as _compra

        vendedor_info["confiabilidade"] = _compra.avaliar_vendedor(vendedor_info)
    except Exception:  # noqa: BLE001
        pass
    extra = {
        "imagens": imagens,
        "seller_id": str(seller_id) if seller_id and "*" not in str(seller_id) else "",
        "avatar_vendedor": _https(_clean(avatar)),
        "vendedor_itens": seller_itens,
        "vendedor_info": vendedor_info,
        "fonte": "goofish",
    }
    base = _base_item(iid, title, price, imagens[0] if imagens else "", seller, city, taxa, None, extra)
    base["descricao"] = _clean(desc) or base["titulo"]
    base["imagens"] = imagens
    return base


def _parse_item_info(data: dict, iid: str, taxa: float | None) -> dict:
    """Fallback publico (idle.item.info): traz todas as fotos, titulo, descricao e preco."""
    imagens = _urls_de_imagens([data.get("imageInfos"), data.get("absoluteMajorPicture")])
    title = _first(data.get("title"), data.get("description"))
    desc = _first(data.get("description"), data.get("title"))
    reserve = data.get("reservePriceMoney") or {}
    price = _first(
        data.get("reservePrice"),
        reserve.get("amount") if isinstance(reserve, dict) else "",
        data.get("originalPrice"),
        data.get("price"),
    )
    seller_id = data.get("sellerId")
    if str(seller_id) in ("0", "None", ""):
        seller_id = ""
    city = _first(data.get("city"), data.get("area"))
    extra = {
        "imagens": imagens,
        "seller_id": str(seller_id) if seller_id else "",
        "fonte": "goofish",
    }
    base = _base_item(iid, title, price, imagens[0] if imagens else "", "", city, taxa, None, extra)
    base["descricao"] = _clean(desc) or base["titulo"]
    base["imagens"] = imagens
    return base


def detail_public(item_id: str, taxa: float | None = None) -> dict:
    """Detalhe publico (funciona sem login): galeria completa, titulo, descricao, preco e vendedor."""
    global _AWESOME_BLOCK_UNTIL
    iid = re.sub(r"\D", "", str(item_id or ""))
    if not iid:
        raise GoofishError("item_id invalido")
    erro_awesome = None
    if time.time() >= _AWESOME_BLOCK_UNTIL:
        try:
            data = _api_data(API_AWESOME_DETAIL, {"itemId": iid}, spm_cnt=CMD_ITEM_SPM[0], timeout=18)
            return _parse_awesome_detail(data, iid, taxa)
        except (GoofishRiskError, GoofishLoginRequired) as e:
            # RGV587/risco: nao insiste por 2 min, usa o fallback
            _AWESOME_BLOCK_UNTIL = time.time() + 120
            erro_awesome = e
        except GoofishError as e:
            erro_awesome = e
            if "DEL_NOT_FOUND" in str(e):
                raise
        except Exception as e:  # noqa: BLE001
            erro_awesome = e
    # fallback publico (tambem traz imageInfos)
    try:
        data = _api_data(API_ITEM_INFO, {"itemId": iid}, spm_cnt=CMD_ITEM_SPM[0], timeout=15)
        return _parse_item_info(data, iid, taxa)
    except Exception:
        if erro_awesome:
            raise erro_awesome
        raise


def detail(item_id: str, taxa: float | None = None) -> dict:
    """Detalhe completo do anuncio (exige login). Extrai galeria, vendedor e descricao."""
    iid = re.sub(r"\D", "", str(item_id or ""))
    if not iid:
        raise GoofishError("item_id invalido")
    data = _api_data(API_DETAIL, {"itemId": iid}, spm_cnt=CMD_ITEM_SPM[0], timeout=20)
    item_detail = data.get("itemDetailDO") or {}
    item_do = item_detail.get("itemDO") or data.get("itemDO") or data.get("item") or {}
    seller_do = item_detail.get("sellerDO") or item_do.get("sellerDO") or data.get("sellerDO") or {}
    track = item_detail.get("trackParams") or data.get("trackParams") or {}
    dp = item_do.get("detailParams") or {}

    title = _first(
        item_do.get("title"), item_do.get("desc"), dp.get("title"), data.get("title")
    )
    desc = _first(
        item_do.get("desc"),
        item_do.get("description"),
        item_do.get("title"),
        dp.get("title"),
        data.get("title"),
    )
    price = _first(
        item_do.get("soldPrice"),
        item_do.get("price"),
        (item_do.get("priceInfo") or {}).get("price"),
        dp.get("soldPrice"),
        data.get("price"),
    )

    imagens: list[str] = []

    def _add_img(val):
        if isinstance(val, dict):
            val = _first(val.get("url"), val.get("originalUrl"), val.get("picUrl"), val.get("src"))
        u = _https(_clean(val if isinstance(val, str) else ""))
        if u and u not in imagens:
            imagens.append(u)

    infos = item_do.get("imageInfos") or data.get("imageInfos") or []
    if isinstance(infos, list):
        for x in infos:
            _add_img(x)

    vinfo = item_do.get("videoPlayInfo") or {}
    video = ""
    if isinstance(vinfo, dict):
        video = _first(vinfo.get("url"), vinfo.get("videoUrl"), vinfo.get("playUrl"))
        if video:
            video = _https(_clean(video))

    # fallback para anuncio com foto unica
    for cand in (
        dp.get("picUrl"),
        item_do.get("picUrl"),
        ((item_do.get("images") or [{}])[0] or {}).get("url") if item_do.get("images") else "",
    ):
        _add_img(cand)

    seller = _first(
        seller_do.get("nick"), item_do.get("userNickName"), dp.get("userNick"), data.get("sellerNick")
    )
    city = _first(seller_do.get("publishCity"), seller_do.get("city"), item_do.get("city"), dp.get("city"))
    seller_id = _first(
        seller_do.get("sellerId"),
        seller_do.get("userId"),
        track.get("sellerId"),
        item_do.get("sellerId"),
        dp.get("sellerId"),
    )
    avatar = _first(seller_do.get("portraitUrl"), seller_do.get("avatar"), item_do.get("userAvatarUrl"))
    tags = _tags_from_fish_tags(item_do.get("fishTags"))

    extra = {
        "imagens": imagens,
        "seller_id": str(seller_id) if seller_id else "",
        "avatar_vendedor": _https(_clean(avatar)),
        "video": video,
        "fonte": "goofish",
    }
    item = _base_item(
        iid, title, price, imagens[0] if imagens else "", seller, city, taxa, tags, extra
    )
    item["descricao"] = _clean(desc) or item["titulo"]
    item["imagens"] = imagens
    return item


def status() -> dict:
    cookies = load_cookies()
    return {
        "login": has_login(cookies),
        "force_direct": forced(),
        "direct_available": available(cookies),
        "cookies_count": len(cookies),
        "cookies_path": str(cookie_path()),
        "cookies_file_exists": cookie_path().is_file(),
        "proxy": bool(proxy_url()),
        "browser_mode": use_browser(),
    }


def _print_items(itens: list[dict], as_json: bool):
    if as_json:
        print(json.dumps(itens, ensure_ascii=False, indent=2))
        return
    if not itens:
        print("(nenhum item)")
        return
    for i, it in enumerate(itens, 1):
        print(f"{i:>2}. CNY {it['preco_cny']:,.2f}  {it['id']}  {it['titulo'][:80]}")
        if it.get("loja"):
            print(f"    loja: {it['loja']}  cidade: {it.get('cidade','')}")


def main():
    ap = argparse.ArgumentParser(description="Cliente direto do Goofish/Xianyu (mtop reverso).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p_feed = sub.add_parser("feed")
    p_feed.add_argument("--page", type=int, default=1)
    p_feed.add_argument("--json", action="store_true")
    p_hit = sub.add_parser("hitnum")
    p_hit.add_argument("q")
    p_sug = sub.add_parser("suggest")
    p_sug.add_argument("q")
    p_sug.add_argument("--json", action="store_true")
    p_search = sub.add_parser("search")
    p_search.add_argument("q")
    p_search.add_argument("--page", type=int, default=1)
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--json", action="store_true")
    p_rec = sub.add_parser("recommend")
    p_rec.add_argument("item_id")
    p_rec.add_argument("--limit", type=int, default=20)
    p_rec.add_argument("--json", action="store_true")
    p_sel = sub.add_parser("seller")
    p_sel.add_argument("seller_id")
    p_sel.add_argument("--json", action="store_true")
    p_si = sub.add_parser("seller-items")
    p_si.add_argument("seller_id")
    p_si.add_argument("--page", type=int, default=1)
    p_si.add_argument("--limit", type=int, default=20)
    p_si.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        if args.cmd == "status":
            print(json.dumps(status(), ensure_ascii=False, indent=2))
        elif args.cmd == "feed":
            itens = feed(page=args.page)
            _print_items(itens, args.json)
        elif args.cmd == "hitnum":
            print(hitnum(args.q))
        elif args.cmd == "suggest":
            sug = suggest(args.q)
            if args.json:
                print(json.dumps(sug, ensure_ascii=False, indent=2))
            else:
                for s in sug:
                    print(s["text"])
        elif args.cmd == "search":
            itens = search(args.q, page=args.page, rows_per_page=30)
            _print_items(itens[: args.limit], args.json)
        elif args.cmd == "recommend":
            itens = recommend(args.item_id)
            _print_items(itens[: args.limit], args.json)
        elif args.cmd == "seller":
            prof = seller_profile(args.seller_id)
            print(json.dumps(prof, ensure_ascii=False, indent=2))
        elif args.cmd == "seller-items":
            res = seller_items(args.seller_id, page=args.page)
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                _print_items(res["itens"][: args.limit], False)
    except GoofishError as e:
        print(f"Erro Goofish: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
