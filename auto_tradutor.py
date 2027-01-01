#!/usr/bin/env python3
"""
Auto tradutor de anúncios do Xianyu (ZH <-> PT) com cache em disco.

Usa o endpoint público do Google Translate (translate_a/t, sem chave), em lote,
com cache por texto + idioma e um pequeno glossário de termos do Xianyu para
corrigir traduções literais comuns ("国行" -> "National Bank", "99新" -> "99 novos").
"""
import concurrent.futures as cf
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

import requests

PROVEDOR = "google-gtx"
URL = "https://translate.googleapis.com/translate_a/t"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"}
SESSION = requests.Session()
try:
    _ad = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16)
    SESSION.mount("https://", _ad)
except Exception:  # noqa: BLE001
    pass
CACHE_FILE = Path(
    os.environ.get(
        "GOOFISH_TRANSLATE_CACHE",
        str(Path.home() / ".cache" / "goofish-br" / "translations.json"),
    )
)
MAX_CACHE = 6000
MAX_LOTE = 20
MAX_TEXTO = 2000
MAX_TOTAL = 16000

_LOCK = threading.Lock()
_CACHE = None
_DIRTY = False


def _carregar():
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            _CACHE = data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        _CACHE = {}
    return _CACHE


def _salvar():
    global _DIRTY
    if not _DIRTY:
        return
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_CACHE, f, ensure_ascii=False)
        os.replace(tmp, CACHE_FILE)
        _DIRTY = False
    except Exception:  # noqa: BLE001
        pass


def _chave(texto, de, para):
    h = hashlib.sha1((texto or "").encode("utf-8")).hexdigest()[:20]
    return f"{de}>{para}:{h}"


def _pos_processar(texto, de, para):
    if not texto:
        return texto
    if de.startswith("zh") and para.startswith("pt"):
        # "国行" costuma virar "National Bank"/"Banco Nacional"
        texto = re.sub(
            r"\b(?:National Bank|Banco Nacional|banco nacional)\b",
            "versão chinesa (国行)",
            texto,
            flags=re.I,
        )
        # "99新" vira "99 novos" / "98 nova"
        texto = re.sub(r"\b(\d{2})\s+nov[oa]s?\b", r"\1% novo(a)", texto, flags=re.I)
        texto = re.sub(r"\bBanco da China\b", "versão chinesa (国行)", texto)
        # ajustes leves de terminologia
        texto = texto.replace("versão da China continental", "versão chinesa (国行)")
        texto = texto.replace("novo e fechado", "novo e lacrado")
        texto = texto.replace("Sem espelho", "Mirrorless (sem espelho)")
        texto = texto.replace("sem espelho", "mirrorless (sem espelho)")
    return texto


def _requisitar(lote, de, para, timeout=12):
    params = {"client": "gtx", "sl": de, "tl": para}
    data = [("q", t) for t in lote]
    r = SESSION.post(URL, params=params, data=data, headers=HEADERS, timeout=timeout)
    r.raise_for_status()
    resp = r.json()
    # formatos: ["a", "b"] (lote), "a" (único), ["a"] ou [["a", ...]]
    if isinstance(resp, str):
        return [resp]
    if isinstance(resp, list):
        out = []
        for x in resp:
            if isinstance(x, str):
                out.append(x)
            elif isinstance(x, list) and x and isinstance(x[0], str):
                out.append(x[0])
            elif isinstance(x, dict) and isinstance(x.get("trans"), str):
                out.append(x["trans"])
            else:
                out.append("")
        return out
    return []


def _traduzir_lote_rede_status(lote, de, para, timeout=12):
    """Tenta o lote inteiro; se falhar, tenta individualmente.
    Retorna lista de (texto_traduzido, ok) para nunca gravar falhas no cache.
    """
    for tentativa in range(2):
        try:
            out = _requisitar(lote, de, para, timeout=timeout)
            if len(out) == len(lote):
                return [(tr or orig, bool(tr)) for orig, tr in zip(lote, out)]
        except Exception:  # noqa: BLE001
            pass
        if tentativa == 0:
            time.sleep(0.4)
    out = []
    for t in lote:
        try:
            r = _requisitar([t], de, para, timeout=timeout)
            if r and r[0]:
                out.append((r[0], True))
            else:
                out.append((t, False))
        except Exception:  # noqa: BLE001
            out.append((t, False))
    return out


def _traduzir_lote_rede(lote, de, para, timeout=12):
    """Tenta o lote inteiro; se falhar, tenta individualmente (compativel com mocks)."""
    return [tr for tr, _ok in _traduzir_lote_rede_status(lote, de, para, timeout=timeout)]


def traduzir_lote(textos, de="zh-CN", para="pt", timeout=12):
    """Traduz uma lista de textos preservando ordem. Usa cache por texto."""
    global _DIRTY
    if not isinstance(textos, list):
        textos = [textos]
    de = (de or "zh-CN").strip()
    para = (para or "pt").strip()
    textos = ["" if t is None else str(t) for t in textos]
    resultados = [None] * len(textos)

    with _LOCK:
        cache = _carregar()
        faltando_idx = []
        for i, t in enumerate(textos):
            if not t.strip():
                resultados[i] = t
                continue
            k = _chave(t, de, para)
            if k in cache:
                resultados[i] = cache[k]
            else:
                faltando_idx.append(i)

    # lotes respeitando quantidade e tamanho
    lotes = []
    atual, tam = [], 0
    for i in faltando_idx:
        t = textos[i][:MAX_TEXTO]
        if atual and (len(atual) >= MAX_LOTE or tam + len(t) > MAX_TOTAL):
            lotes.append(atual)
            atual, tam = [], 0
        atual.append((i, t))
        tam += len(t)
    if atual:
        lotes.append(atual)

    def _exec_lote(lote):
        originais = [t for _, t in lote]
        res = _traduzir_lote_rede(originais, de, para, timeout=timeout)
        pares = []
        for orig_t, item in zip(originais, res):
            if isinstance(item, tuple) and len(item) == 2:
                pares.append(item)
            else:
                val = str(item or "")
                pares.append((val or orig_t, bool(val) and val != orig_t))
        return lote, pares

    if len(lotes) > 1:
        with cf.ThreadPoolExecutor(max_workers=min(3, len(lotes))) as ex:
            concluidos = list(ex.map(_exec_lote, lotes))
    else:
        concluidos = [_exec_lote(lote) for lote in lotes]

    for lote, traduzidos in concluidos:
        for (i, orig_t), (tr, ok) in zip(lote, traduzidos):
            tr = _pos_processar(tr or orig_t, de, para) if ok else orig_t
            resultados[i] = tr
            if ok:
                with _LOCK:
                    cache[_chave(textos[i], de, para)] = tr
                    _DIRTY = True

    with _LOCK:
        if len(cache) > MAX_CACHE:
            for k in list(cache.keys())[: len(cache) - MAX_CACHE]:
                cache.pop(k, None)
        _salvar()

    return [r if r is not None else t for r, t in zip(resultados, textos)]


def traduzir(texto, de="zh-CN", para="pt", timeout=12):
    if not (texto or "").strip():
        return ""
    return traduzir_lote([texto], de, para, timeout=timeout)[0]


def limpar_cache():
    global _CACHE
    with _LOCK:
        _CACHE = {}
        try:
            CACHE_FILE.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
