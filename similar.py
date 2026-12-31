#!/usr/bin/env python3
"""
Sistema de itens similares ("相似宝贝") estilo Xianyu.

Como funciona (já que o endpoint de recomendação do Hubbuy volta vazio para o
Xianyu e o /goods/info responde 402):

1. Extrai a "identidade" do anúncio base a partir do título:
   marca (apelido em chinês), modelo/código (ex.: iPhone 15, A7, RTX 3060) e
   armazenamento, ignorando ruídos como "98新", "100%", "2430万像素".
2. Monta poucas consultas de busca no Xianyu (marca em chinês + modelo) e as
   executa em paralelo.
3. Reordena os candidatos por similaridade real com o anúncio base:
   - sobreposição de tokens do modelo,
   - bigramas de caracteres (para texto em chinês),
   - mesma marca,
   - proximidade de preço,
   - penalidade para acessórios/盲盒/etc.
"""
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

# ---------------------------------------------------------------------------
# Tabela de marcas (reaproveita os apelidos do buscar_goofish.py)
# ---------------------------------------------------------------------------
BRAND_ALIASES = {
    "honor": ["荣耀", "HONOR", "honor"],
    "huawei": ["华为", "HUAWEI", "huawei"],
    "xiaomi": ["小米", "Xiaomi", "xiaomi"],
    "redmi": ["红米", "Redmi", "redmi"],
    "apple": ["苹果", "Apple"],
    "iphone": ["苹果", "iPhone"],
    "samsung": ["三星", "Samsung"],
    "sony": ["索尼", "Sony"],
    "nike": ["耐克", "Nike"],
    "adidas": ["阿迪达斯", "Adidas"],
    "canon": ["佳能", "Canon"],
    "nikon": ["尼康", "Nikon"],
    "dji": ["大疆", "DJI"],
    "lenovo": ["联想", "Lenovo"],
    "asus": ["华硕", "ASUS"],
    "msi": ["微星", "MSI"],
    "oneplus": ["一加", "OnePlus"],
    "oppo": ["OPPO", "oppo"],
    "vivo": ["vivo", "VIVO"],
    "realme": ["真我", "realme"],
    "google": ["谷歌", "Google", "Pixel"],
}

# Termos em inglês que o buscador do Xianyu não acha -> equivalente em chinês
GENERIC_ALIAS = {
    "macbook": "苹果笔记本",
    "mac": "苹果电脑",
    "ipad": "苹果平板",
    "airpods": "苹果耳机",
    "applewatch": "苹果手表",
    "watch": "苹果手表",
}

BRAND_TABLE = []
for _canon, _aliases in BRAND_ALIASES.items():
    for _a in _aliases:
        BRAND_TABLE.append((_a.lower(), _canon))
BRAND_TABLE.sort(key=lambda x: -len(x[0]))

# tokens de marca que NAO devem entrar no "modelo" (ex.: apple, sony)
# exceto linhas de produto que sao uteis na busca (iphone, macbook...)
KEEP_BRAND_TOKENS = {
    "iphone", "ipad", "macbook", "mac", "airpods", "applewatch", "watch",
    "pixel", "galaxy", "switch",
}
BRAND_TOKEN_BLACKLIST = set()
for _canon, _aliases in BRAND_ALIASES.items():
    for _t in [_canon] + list(_aliases):
        _tl = str(_t).lower()
        if _tl not in KEEP_BRAND_TOKENS:
            BRAND_TOKEN_BLACKLIST.add(_tl)

# tokens alfanuméricos: iphone, 15, 256g, a7m1, rtx, 3060, 16+1t, switch...
TOKEN_RE = re.compile(r"[A-Za-z]+[0-9A-Za-z]*|[0-9]+(?:\+[0-9]+)?[A-Za-z]*", re.I)
STORAGE_RE = re.compile(r"^(?:\d+tb|\d+gb|\d+\+\d+[tg]|(?:\d+)(?:g|t))$", re.I)

# ruídos de anúncio que não fazem parte do modelo
NOISE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:新|%|％|万|像素|mah|次|mm|cm|寸|英寸|元|块|年|月|日|小时|天|kw|hz|w\b|v\b|尼|人|台|件|张|套|个|只|条)",
    re.I,
)
CONTEXT_NOISE_RE = re.compile(
    r"(?:电池|像素|循环|充电|成色|保修|效率|健康|面容|内存|存储)\s*[:：]?\s*\d+\s*(?:%|％|次|万|新)?",
    re.I,
)

GENERIC_MODEL_WORDS = {
    "wifi", "pro", "max", "plus", "mini", "ultra", "air", "promax", "gen",
    "oled", "led", "5g", "4g", "m1", "m2", "m3", "m4",
}

JUNK_WORDS = (
    "盲盒", "福袋", "抽奖", "福利", "壳", "贴膜", "保护套", "数据线", "充电器",
    "支架", "模型", "手办", "贴纸", "维修", "配件", "租赁", "出租", "液晶屏",
    "屏幕总成", "主板", "拆机件", "电池盖", "后盖", "外壳", "表带", "键盘膜",
    "内胆包", "转接环", "镜头盖", "收纳", "屏幕", "改装", "套件", "卡带",
    "切换器", "读取", "卡槽", "排线", "总成", "单屏", "配件", "扩容",
)

DEMAND_WORDS = ("求购", "回收", "高价收", "上门回收", "收一个", "求一个", "蹲一个", "仅求", "求收")

COLOR_MAP = {
    "黑": "黑", "白": "白", "蓝": "蓝", "粉": "粉", "绿": "绿", "紫": "紫",
    "金": "金", "银": "银", "灰": "灰", "红": "红", "黄": "黄", "橙": "橙",
    "棕": "棕", "咖": "棕", "米": "米", "透明": "透明",
}
STORAGE_FIND_RE = re.compile(r"(\d+\+\d+|\d+)\s*(tb|gb|t|g)\b", re.I)
COND_RE = re.compile(r"(\d{2,3})\s*新")


def _attrs(title):
    t = title or ""
    storage = None
    m = STORAGE_FIND_RE.search(t)
    if m:
        storage = (m.group(1) + m.group(2).lower()).replace("tb", "t").replace("gb", "g")
    cond = None
    m = COND_RE.search(t)
    if m:
        cond = int(m.group(1))
    elif "全新" in t or "未拆" in t or "未激活" in t:
        cond = 100
    colors = {COLOR_MAP[c] for c in COLOR_MAP if c in t}
    return {"storage": storage, "cond": cond, "colors": colors}


def tokens(text):
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


def detect_brand(title):
    low = (title or "").lower()
    best = None
    for alias, canon in BRAND_TABLE:
        i = low.find(alias)
        if i >= 0:
            if best is None or len(alias) > len(best[0]):
                best = (alias, canon, i)
    return best


def _clean_for_tokens(title):
    t = title or ""
    t = CONTEXT_NOISE_RE.sub(" ", t)
    t = NOISE_RE.sub(" ", t)
    return t


def extract(title):
    """Extrai marca/modelo/consultas do título do anúncio base."""
    title = " ".join((title or "").split())
    brand = detect_brand(title)
    clean = _clean_for_tokens(title)
    # usa o "cabeçalho" do título (antes de pontuação) para não pegar ruído da descrição
    head = re.split(r"[，,。.！!？?\n【】\[\]()（）]", clean)[0][:34]
    toks = tokens(head) or tokens(clean)

    model = []
    for t in toks:
        if STORAGE_RE.match(t) or t in BRAND_TOKEN_BLACKLIST:
            continue
        if t in GENERIC_MODEL_WORDS:
            model.append(t)
            continue
        if len(t) >= 2 and not t.isdigit():
            model.append(t)
            continue
        if t.isdigit() and 1 <= len(t) <= 4:
            model.append(t)
    # dedup mantendo a ordem
    seen = set()
    model = [t for t in model if not (t in seen or seen.add(t))]
    model = model[:4]

    zh = None
    if brand:
        zh_alias = [
            a
            for a in BRAND_ALIASES.get(brand[1], [])
            if any("\u4e00" <= ch <= "\u9fff" for ch in a)
        ]
        zh = zh_alias[0] if zh_alias else brand[0]

    core = " ".join(model)
    zh_chunk = "".join(re.findall(r"[\u4e00-\u9fff]+", title))[:8]

    queries = []

    def add(q):
        q = " ".join(str(q).split())
        if q and q.lower() not in {x.lower() for x in queries}:
            queries.append(q)

    if model:
        if zh:
            add(f"{zh}{core.replace(' ', '')}")
            add(f"{zh} {core}")
        # termo curto e generico (ex.: "a7") sem marca vira ruido quando ha marca
        if not zh or len(model) > 1 or len(core) > 4:
            add(core)
        # fallback para termos que o Xianyu não indexa em inglês (macbook etc.)
        for en, zh2 in GENERIC_ALIAS.items():
            if en in model:
                alt = [zh2] + [t for t in model if t != en]
                add(" ".join(alt))
                if len(alt) > 2:
                    add(f"{zh2} {alt[-1]}")
    if not queries and zh_chunk:
        add(zh_chunk)
    if not queries:
        add(title[:14])

    return {
        "brand": brand[1] if brand else None,
        "zh": zh,
        "core": core,
        "tokens": set(toks),
        "queries": queries[:4],
        "attrs": _attrs(title),
    }


def _grams(s):
    s = re.sub(r"\s+", "", (s or "").lower())
    return {s[i : i + 2] for i in range(len(s) - 1)}


def score(item, base, p0, aliases=None):
    title = item.get("title") or ""
    ct = set(tokens(title))
    core = set(base["core"].split())
    overlap = len(core & ct) / max(1, len(core)) if core else 0.0

    g_core = _grams(base["core"])
    g_title = _grams(title[:80])
    bigram = len(g_core & g_title) / max(1, len(g_core)) if g_core else 0.0

    s = 0.45 * overlap + 0.15 * bigram

    # marca
    if base["brand"]:
        names = [base["brand"]] + (aliases or BRAND_ALIASES.get(base["brand"], []))
        low = title.lower()
        if any(str(n).lower() in low for n in names):
            s += 0.20
        else:
            # anuncio de outra categoria que so coincide com o codigo (ex.: "A7" caderno)
            s -= 0.30

    # preço
    try:
        p = float(item.get("price") or 0)
    except (TypeError, ValueError):
        p = 0.0
    if p > 0 and p0 and p0 > 0:
        ratio = p / p0
        s += 0.18 * math.exp(-abs(math.log(ratio)))
        if ratio < 0.4 or ratio > 2.5:
            s -= 0.18

    # atributos (armazenamento, condicao, cor) como no Goofish
    ba = base.get("attrs") or {}
    ca = _attrs(title)
    if ba.get("storage") and ca.get("storage"):
        s += 0.06 if ba["storage"] == ca["storage"] else -0.04
    if ba.get("cond") is not None and ca.get("cond") is not None:
        d = abs(ba["cond"] - ca["cond"])
        if d <= 2:
            s += 0.03
        elif d >= 6:
            s -= 0.03
    if ba.get("colors") and ca.get("colors"):
        if ba["colors"] & ca["colors"]:
            s += 0.03

    head = re.split(r"[，,。.！!？?\n【】\[\]()（）]", title)[0][:36]
    # anuncios de "procuro/compro" nao sao itens a venda
    if any(j in head for j in DEMAND_WORDS):
        s -= 0.30
    # acessorios / lixo
    if any(j in head for j in JUNK_WORDS):
        s -= 0.35
    return s


def _fetch(termo, pagina=1):
    session = requests.Session()
    for tentativa in range(2):
        try:
            raw = bg_buscar_pagina(
                session, termo, pagina=pagina, canal=7, tentativas=1, timeout=35, silencioso=True
            )
            if raw:
                return raw
        except Exception:  # noqa: BLE001
            pass
        if tentativa == 0:
            time.sleep(0.8)
    return []


# preenchidos por configure() para evitar import circular com o server
bg_buscar_pagina = None


def configure(buscar_pagina_fn):
    global bg_buscar_pagina
    bg_buscar_pagina = buscar_pagina_fn


def candidate_queries(title, max_queries=3):
    base = extract(title)
    qs = base["queries"][:max_queries]
    return base, qs


def find_similar(offer_id, title, price, limit=24, taxa=None, montar_item=None, preco_min=None, preco_max=None):
    """Retorna (itens_similares, info_base)."""
    from types import SimpleNamespace

    base, queries = candidate_queries(title, max_queries=5)
    raw_all = []

    if queries:
        import concurrent.futures as cf

        # Busca mais variacoes e a 2a pagina das principais para ampliar o pool
        # de candidatos; coleta o que chegar dentro da janela de tempo.
        tarefas = []
        for i, q in enumerate(queries):
            tarefas.append((q, 1))
            if i < 2:
                tarefas.append((q, 2))

        ex = ThreadPoolExecutor(max_workers=min(4, len(tarefas)))
        try:
            futs = [ex.submit(_fetch, q, p) for q, p in tarefas]
            done, pending = cf.wait(futs, timeout=35)
            for f in done:
                try:
                    raw_all.extend(f.result() or [])
                except Exception:  # noqa: BLE001
                    pass
            if not raw_all and pending:
                done2, _ = cf.wait(pending, timeout=15)
                for f in done2:
                    try:
                        raw_all.extend(f.result() or [])
                    except Exception:  # noqa: BLE001
                        pass
            for f in futs:
                f.cancel()
        finally:
            ex.shutdown(wait=False, cancel_futures=True)

    seen = set()
    cands = []
    for it in raw_all:
        oid = str(it.get("offerId") or "")
        if not oid or oid == str(offer_id) or oid in seen:
            continue
        if it.get("platform") not in (None, "xianyu"):
            continue
        seen.add(oid)
        sc = score(it, base, float(price or 0))
        if sc < 0.36:
            continue
        cands.append((sc, it))

    cands.sort(key=lambda x: -x[0])

    itens = []
    if montar_item is not None:
        filtros = SimpleNamespace(min=preco_min, max=preco_max)
        for sc, it in cands:
            item = montar_item(it, taxa, filtros)
            if not item:
                continue
            item["similaridade"] = round(sc, 3)
            itens.append(item)
            if len(itens) >= limit:
                break

    info = {
        "brand": base["brand"],
        "zh": base["zh"],
        "core": base["core"],
        "queries": queries,
    }
    return itens, info
