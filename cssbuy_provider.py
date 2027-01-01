#!/usr/bin/env python3
"""
Provedor extra OPCIONAL: busca do Xianyu via conta CSSBuy.

O site do CSSBuy usa a API interna:
  1) GET https://www.cssbuy.com/api/v3/search/keyword?keyword=...&page=1&source=11
     (source 11 = xianyu; retorna data = taskId; exige login -> token Bearer no header)
  2) GET https://www.cssbuy.com/api/v3/search/result?taskId=...
     (poll até data.searchTaskResultVOList ter itens)
Campos dos cards: itemId, itemName, itemPrice, itemImage, itemUrl, ...

A sessão (token do localStorage `css-token`, refresh token, device_id e cookies) é capturada
por `node cssbuy_login.js` e salva em ~/.config/goofish-br/cssbuy_session.json (chmod 600).
Nada é enviado ao frontend; apenas o servidor local usa a sessão.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
API_BASE = "https://www.cssbuy.com/api"
SOURCE_XIANYU = 11
SESSION_FILE = Path(
    os.environ.get("GOOFISH_CSSBUY_SESSION")
    or (Path.home() / ".config" / "goofish-br" / "cssbuy_session.json")
)
_LOCK = threading.RLock()
_CACHE: dict[tuple, tuple[float, list]] = {}
_CACHE_TTL = 600.0


class CSSBuyError(Exception):
    pass


class CSSBuyLoginRequired(CSSBuyError):
    def __init__(self, msg="Login no CSSBuy necessário. Abra ⚙ → CSSBuy → Abrir login CSSBuy."):
        super().__init__(msg)


def _session_file() -> Path:
    return Path(SESSION_FILE)


def load_session() -> dict:
    p = _session_file()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _mascarar(v: str) -> str:
    s = str(v or "")
    if len(s) <= 10:
        return "•" * len(s)
    return "•" * 8 + s[-4:]


def has_session() -> bool:
    return bool(str(load_session().get("token") or "").strip())


def public_status() -> dict:
    s = load_session()
    token = str(s.get("token") or "")
    info = s.get("userinfo") if isinstance(s.get("userinfo"), dict) else {}
    nick = info.get("nickName") or info.get("username") or info.get("nickname") or info.get("email") or ""
    return {
        "conectado": bool(token),
        "token_hint": _mascarar(token) if token else "",
        "usuario": str(nick)[:60],
        "saved_at": s.get("saved_at"),
        "arquivo": str(_session_file()),
        "origem": "cssbuy",
    }


def logout() -> None:
    p = _session_file()
    try:
        if p.is_file():
            p.unlink()
    except OSError:
        pass
    _CACHE.clear()


def _headers(s: dict) -> dict:
    token = str(s.get("token") or "").strip()
    h = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
        "Lang": str(s.get("lang") or "en") if str(s.get("lang") or "") in ("en", "cn", "pt") else "en",
        "Device-Id": str(s.get("device_id") or ""),
        "Origin": "https://www.cssbuy.com",
        "Referer": "https://www.cssbuy.com/shop/shopSearch?type=text",
        "Kb-referer": "https://www.cssbuy.com/shop/shopSearch?type=text",
        "User-Agent": UA,
    }
    return h


def _cookies(s: dict) -> dict:
    out = {}
    for c in s.get("cookies") or []:
        if isinstance(c, dict) and c.get("name"):
            out[str(c["name"])] = str(c.get("value") or "")
    return out


def _api_get(path: str, params: dict, timeout: float = 25.0) -> dict:
    s = load_session()
    if not str(s.get("token") or "").strip():
        raise CSSBuyLoginRequired()
    url = API_BASE + path
    try:
        r = requests.get(url, params=params, headers=_headers(s), cookies=_cookies(s), timeout=timeout)
    except requests.Timeout as e:
        raise CSSBuyError("Tempo esgotado ao chamar o CSSBuy.") from e
    except requests.RequestException as e:
        raise CSSBuyError(f"Falha de conexão com o CSSBuy: {e}") from e
    if r.status_code in (401, 403):
        raise CSSBuyLoginRequired(f"CSSBuy recusou a sessão (HTTP {r.status_code}). Refaça o login pelo ⚙.")
    try:
        j = r.json()
    except ValueError as e:
        txt = (r.text or "")[:160].replace("\n", " ")
        if "login" in txt.lower() or "cf-" in txt.lower() or "challenge" in txt.lower():
            raise CSSBuyLoginRequired("CSSBuy pediu login/verificação. Refaça o login pelo ⚙.") from e
        raise CSSBuyError(f"CSSBuy respondeu algo que não é JSON (HTTP {r.status_code}).") from e
    if not isinstance(j, dict):
        raise CSSBuyError("Resposta inesperada do CSSBuy.")
    code = j.get("code")
    msg = str(j.get("msg") or j.get("message") or "")
    if code == 9999 or "login request" in msg.lower() or "not login" in msg.lower():
        raise CSSBuyLoginRequired("CSSBuy pediu login (sessão expirada ou não salva). Refaça o login pelo ⚙.")
    if code not in (0, "0", 200, "200", None):
        raise CSSBuyError(f"CSSBuy respondeu: {msg or code}")
    return j


def _extrair_id_do_url(u: str) -> str:
    try:
        qs = parse_qs(urlparse(str(u or "")).query)
        for k in ("id", "itemId", "item_id"):
            if qs.get(k):
                m = re.search(r"\d{5,}", qs[k][0])
                if m:
                    return m.group(0)
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"item\?id=(\d{5,})", str(u or ""))
    return m.group(1) if m else ""


def _normalize_item(it: dict) -> dict | None:
    if not isinstance(it, dict):
        return None
    url = str(it.get("itemUrl") or it.get("url") or "")
    oid = str(it.get("itemId") or it.get("item_id") or it.get("id") or "").strip()
    if not oid:
        oid = _extrair_id_do_url(url)
    if not oid:
        return None
    price = it.get("itemPrice")
    if price is None:
        price = it.get("price")
    title = it.get("itemName") or it.get("title") or ""
    image = it.get("itemImage") or it.get("image") or it.get("picUrl") or ""
    loja = (
        it.get("sellerName") or it.get("seller_name") or it.get("shopName") or
        it.get("nick") or it.get("userNickName") or ""
    )
    cidade = it.get("area") or it.get("city") or it.get("province") or ""
    return {
        "offerId": str(oid),
        "title": str(title or ""),
        "price": price if price not in (None, "") else 0,
        "platform": "xianyu",
        "image": str(image or ""),
        "storeName": str(loja or ""),
        "city": str(cidade or ""),
        "source": "cssbuy",
    }


def _task_id_from(j: dict) -> str:
    d = j.get("data")
    if isinstance(d, str):
        return d.strip()
    if isinstance(d, dict):
        for k in ("taskId", "task_id", "id"):
            if d.get(k):
                return str(d[k])
    return ""


def search(keyword: str, page: int = 1, timeout: float = 38.0) -> list[dict]:
    """Busca anúncios do Xianyu no CSSBuy. Devolve lista no formato cru do projeto."""
    kw = " ".join(str(keyword or "").split())[:120]
    if not kw:
        return []
    page = max(1, int(page or 1))
    key = (kw.lower(), page)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            return [dict(x) for x in hit[1]]
    params = {
        "keyword": kw,
        "page": page,
        "source": SOURCE_XIANYU,
        "cf-turnstile-response": str(load_session().get("cf_token") or ""),
    }
    j = _api_get("/v3/search/keyword", params, timeout=25.0)
    # algumas respostas podem já trazer a lista direto
    d0 = j.get("data")
    if isinstance(d0, dict) and isinstance(d0.get("searchTaskResultVOList"), list):
        out = [x for x in (_normalize_item(i) for i in d0["searchTaskResultVOList"]) if x]
        with _LOCK:
            _CACHE[key] = (time.time(), out)
        return [dict(x) for x in out]
    task_id = _task_id_from(j)
    if not task_id:
        raise CSSBuyError("CSSBuy não retornou o id da busca (taskId).")
    deadline = time.time() + max(5.0, timeout - 3.0)
    last_err = None
    while time.time() < deadline:
        try:
            j2 = _api_get("/v3/search/result", {"taskId": task_id}, timeout=20.0)
        except CSSBuyLoginRequired:
            raise
        except CSSBuyError as e:
            last_err = e
            time.sleep(1.0)
            continue
        d = j2.get("data") if isinstance(j2.get("data"), dict) else {}
        lst = d.get("searchTaskResultVOList")
        if isinstance(lst, list) and lst:
            out = [x for x in (_normalize_item(i) for i in lst) if x]
            with _LOCK:
                _CACHE[key] = (time.time(), out)
            return [dict(x) for x in out]
        time.sleep(1.0)
    if last_err:
        raise last_err
    raise CSSBuyError("O CSSBuy demorou para responder a busca (task sem resultados).")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Provedor CSSBuy (busca Xianyu via conta CSSBuy)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p_s = sub.add_parser("search")
    p_s.add_argument("q")
    p_s.add_argument("--page", type=int, default=1)
    args = ap.parse_args()
    try:
        if args.cmd == "status":
            print(json.dumps(public_status(), ensure_ascii=False, indent=2))
        elif args.cmd == "search":
            res = search(args.q, args.page)
            print(json.dumps(res[:5], ensure_ascii=False, indent=2))
            print(f"({len(res)} itens)")
    except CSSBuyError as e:
        print(f"Erro CSSBuy: {e}")
        raise SystemExit(2)
