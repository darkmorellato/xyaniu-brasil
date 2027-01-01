#!/usr/bin/env python3
"""
Apoio a compra: leitura dos anuncios em chines (condicao, alertas, destaques),
filtro de versoes internacionais/HK, conversao de link/codigo e cotacao.
"""
import re
import threading
import time
import urllib.parse

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# Condicao e sinais do anuncio
# ---------------------------------------------------------------------------
# "无拆修", "没有进过水", "非卡贴机": o termo aparece negado
_NEGADO = re.compile(r"(无|没有|没|非|未|不是|不带|冇|杜绝|拒绝)[^，,。.！!？?；;、/\s]{0,3}$")


def _afirmado(texto, padrao):
    """True se o padrao aparece pelo menos uma vez sem negacao antes."""
    for m in re.finditer(padrao, texto):
        if not _NEGADO.search(texto[max(0, m.start() - 6) : m.start()]):
            return True
    return False


def nota_condicao(titulo):
    """Nota 0-100 (100 = novo/lacrado) ou None se o anuncio nao informa."""
    t = titulo or ""
    if _afirmado(t, r"几乎全新|准新|仅拆|拆封未用|仅开封"):
        return 98
    m = re.search(r"(?<![\d.])(\d{1,2}(?:\.\d)?)\s*成新", t)
    if m:
        v = float(m.group(1))
        return int(v * 10) if v <= 10 else int(v)
    m = re.search(r"(?<![\d.])(9\.\d|[5-9]\d)\s*新(?![款品版])", t)
    if m:
        v = float(m.group(1))
        return int(v * 10) if v < 10 else int(v)
    novo_re = (
        r"(?<!送)(?<!附)(?<!配)(?<!带)(?<!赠)(?<!赠送)"
        r"全新(?!电池|屏|屏幕|后盖|外壳|原装屏|款|壳|手机壳|保护壳|套|皮套|贴膜|膜|包装|盒|配件|充电器|数据线|线|表带|更换|换)"
        r"|未拆封|未激活|未开封|未使用|未拆(?![修机])"
    )
    if _afirmado(t, novo_re) and not re.search(r"官翻|翻新", t):
        return 100
    return None


def rotulo_condicao(nota):
    if nota is None:
        return ""
    if nota >= 100:
        return "Novo"
    return f"{nota}新"


# (id, texto em pt, nivel, regex). nivel "nao_venda" = nao e o produto a venda.
_ALERTAS = (
    ("aluguel", "Aluguel, não venda", "nao_venda", r"出租|租赁|短租|日租|租期"),
    ("procura", "Anúncio de quem quer comprar", "nao_venda", None),
    ("replica", "Possível réplica", "nao_venda", r"高仿|仿品|复刻|山寨|精仿"),
    ("isca", "Isca / sorteio", "nao_venda", r"盲盒|福袋|抽奖|拼手气|盲拍|幸运盒|神秘盒|抽盲|福利墙"),
    ("bloqueio_operadora", "Bloqueado em operadora", "grave", r"卡贴|有锁|运营商锁|网络锁"),
    ("mdm", "Bloqueio de empresa (MDM)", "grave", r"监管机|监管锁|配置锁|MDM"),
    ("conta", "Trava de conta (ID)", "grave", r"ID锁|带ID|有ID|激活锁|账号锁"),
    ("defeito", "Com defeito / para peças", "grave", r"故障|不开机|尸体机|配件机|坏了|有问题|暗病"),
    ("agua", "Teve contato com água", "grave", r"进水|进过水|泡水"),
    ("quebrado", "Trincado / quebrado", "grave", r"碎屏(?!险)|屏碎|裂痕|开裂|屏裂"),
    ("reparo", "Já foi aberto ou consertado", "atencao", r"拆修|维修过|修过|拆过|拆屏|拆机(?!件)|换过(?!手机|新机|新手机)|更换过|换屏|换外屏|换后盖"
     r"|换了(?=屏|外屏|电池|后盖|外壳|主板|玻璃)|(?:屏|屏幕|外屏|电池|后盖|主板|玻璃)换(?:过|了)"),
    ("tela", "Tela não original", "atencao", r"后压屏|国产屏|组装屏|非原装屏"),
    ("expandido", "Memória modificada", "atencao", r"扩容"),
    ("mostruario", "Aparelho de mostruário", "atencao", r"展示机|样机|演示机"),
    ("recondicionado", "Recondicionado", "atencao", r"官翻|翻新"),
    ("sinal", "Preço pode ser só sinal", "atencao", r"定金|订金|预售|预定|勿直接拍|私聊改价|拍前联系|拍前咨询"),
)

_DESTAQUES = (
    ("Lacrado", r"全新未拆|未拆封|未激活|未开封"),
    ("Sem reparos", r"无拆无修|无拆修|未拆修|无任何拆修"),
    ("Hong Kong", r"港版|港行|香港版"),
    ("Internacional", r"国际版|國際版|全球版|海外版|(?i:(?<![A-Za-z])global(?![A-Za-z]))"),
    ("Versão EUA", r"美版"),
    ("Versão Japão", r"日版"),
    ("Versão China", r"国行"),
    ("Com nota", r"带发票|有发票|发票齐"),
    ("Na garantia", r"在保|保修期内"),
)


_DAIGOU_RE = re.compile(r"代购|代买|代拍|代取|代下单|代付|代收|跑腿|人肉|背回|拼单|直邮|免税|海外购|全球购")
_DAIGOU_ORIGENS = (
    ("香港", "Hong Kong"), ("港代", "Hong Kong"), ("日本", "Japão"), ("日代", "Japão"),
    ("韩国", "Coreia"), ("韩代", "Coreia"), ("澳门", "Macau"), ("澳代", "Macau"),
    ("美国", "EUA"), ("美代", "EUA"), ("台湾", "Taiwan"), ("欧洲", "Europa"),
    ("英国", "Reino Unido"), ("法国", "França"), ("德国", "Alemanha"),
    ("澳洲", "Austrália"), ("加拿大", "Canadá"), ("免税", "Duty-free"), ("直邮", "Envio direto"),
)



def _cap_token(s):
    s = str(s or "").upper().replace(" ", "")
    return s.replace("TB", "T").replace("GB", "G")


def _caps_do_rotulo(rotulo):
    rot = str(rotulo or "")
    caps = [_cap_token(x) for x in re.findall(r"\d+\s*(?:TB|GB|T|G)", rot, re.I)]
    for parte in rot.split("+"):
        if re.search(r"\d", parte):
            caps.append(_cap_token(parte))
    return caps


def extrair_capacidades(texto):
    """Lista normalizada de capacidades citadas no texto (ex.: ['512GB', '1TB'])."""
    t = str(texto or "")
    caps = []
    for m in _CAP_UNIT_RE.finditer(t):
        ram, raw_cap = m.group(1), m.group(2)
        num_s = re.sub(r"[^0-9]", "", raw_cap)
        unit_s = re.sub(r"[^A-Za-z]", "", raw_cap)
        if not _cap_valida(ram, num_s, unit_s):
            continue
        rot = _norm_cap(num_s, unit_s)
        if rot not in caps:
            caps.append(rot)
    for m in _CAP_BARE_RE.finditer(t):
        num = int(m.group(1))
        rot = _norm_cap(num, "TB" if num == 1024 else "GB")
        if rot not in caps:
            caps.append(rot)
    caps.sort(key=_cap_order)
    return caps[:8]


def tem_versao(item, capacidade):
    """True se o item tem uma versao/capacidade (ex.: 1TB, 512GB) detectada."""
    alvo = _cap_token(capacidade)
    if not alvo:
        return True
    for rot in item.get("capacidades") or []:
        if alvo in _caps_do_rotulo(rot) or _cap_token(rot) == alvo:
            return True
    for v in item.get("versoes") or []:
        if alvo in _caps_do_rotulo(v.get("rotulo")):
            return True
    return False


def preco_versao(item, capacidade):
    """Preco da versao pedida (ex.: 1TB) ou None se nao houver preco dela."""
    alvo = _cap_token(capacidade)
    if not alvo:
        return None
    for v in item.get("versoes") or []:
        if alvo in _caps_do_rotulo(v.get("rotulo")) and v.get("preco") is not None:
            return float(v["preco"])
    return None

def daigou_info(titulo, loja=""):
    """Detecta anuncio de daigou (代购) e a origem quando citada."""
    texto = f"{titulo or ''} {loja or ''}"
    if not _DAIGOU_RE.search(texto):
        return {"daigou": False, "daigou_origem": ""}
    origem = ""
    for chave, nome in _DAIGOU_ORIGENS:
        if chave in texto:
            origem = nome
            break
    return {"daigou": True, "daigou_origem": origem}



# ---------------------------------------------------------------------------
# Versoes / capacidades citadas no anuncio (ex.: "512：9999 1T：13749")
# ---------------------------------------------------------------------------
_CAP_UNIT_RE = re.compile(
    r"(?<!\d)(?:(\d{1,2})\s*[+＋]\s*)?(\d{1,4}\s*(?:GB|TB|G|T))(?![A-Za-z])", re.I
)
_CAP_PRICE_RE = re.compile(
    r"(?<!\d)(?:(\d{1,2})\s*[+＋]\s*)?(\d{1,4}\s*(?:GB|TB|G|T))(?![A-Za-z])"
    r"[^\dA-Za-z]{0,6}?[¥￥]?\s*(\d{3,6}(?:\.\d+)?)(?![A-Za-z\d])",
    re.I,
)
_CAP_BARE_RE = re.compile(r"(?<!\d)(64|128|256|512|1024)\s*[:：]\s*[¥￥]?\s*(\d{3,6}(?:\.\d+)?)(?![A-Za-z\d])")
_CAP_VALUES = {64, 128, 256, 512, 1024}
_CAP_G_BARE_VALID = {6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 250, 256, 500, 512, 1000, 1024}


def _cap_valida(ram, num_s, unit_s):
    """Ignora geracoes de rede (2G/3G/4G/5G) e pesos em gramas (ex.: 1200g)."""
    try:
        n = int(num_s)
    except (TypeError, ValueError):
        return False
    u = (unit_s or "").upper().replace(" ", "")
    if n <= 0:
        return False
    if u in ("T", "TB"):
        return n <= 20
    if u == "G" and not ram:
        return n in _CAP_G_BARE_VALID
    if u == "GB":
        return 1 <= n <= 2048
    return n in _CAP_G_BARE_VALID or (bool(ram) and n in (4, 6, 8, 12, 16, 24, 32, 64, 128, 256, 512, 1024))


def _norm_cap(num, unit):
    n = int(num)
    u = unit.upper().replace(" ", "")
    if u in ("T", "TB") or n == 1024:
        tb = n if u in ("T", "TB") else 1
        return f"{tb}TB"
    return f"{n}GB"


def _cap_order(rotulo):
    ms = re.findall(r"(\d+)\s*(TB|GB|T|G)", rotulo, re.I)
    if ms:
        n, u = int(ms[-1][0]), ms[-1][1].upper()
        return n * 1024 if u.startswith("T") else n
    nums = re.findall(r"\d+", rotulo)
    return int(nums[-1]) if nums else 0


def extrair_versoes(texto, preco_base=None, titulo=None):
    """Extrai capacidades/versoes e precos citados no texto do anuncio.

    Devolve lista ordenada [{'rotulo': '512GB', 'preco': 8899.0}, {'rotulo': '1TB', 'preco': 11999.0}].
    Retorna [] quando so ha uma capacidade sem opcao de escolha.
    """
    t = str(texto or "")
    encontrados = {}  # rotulo -> preco ou None
    ordem = []

    def add(rotulo, preco=None):
        if not rotulo:
            return
        if rotulo not in encontrados:
            encontrados[rotulo] = preco
            ordem.append(rotulo)
        elif preco is not None and encontrados[rotulo] is None:
            encontrados[rotulo] = preco

    # pares capacidade + preco (ex.: "1TB ¥11500", "512GB～8899", "12+512G 8450")
    for m in _CAP_PRICE_RE.finditer(t):
        ram, cap, pr = m.group(1), m.group(2), m.group(3)
        num_s = re.sub(r"[^0-9]", "", cap)
        unit_s = re.sub(r"[^A-Za-z]", "", cap)
        if not _cap_valida(ram, num_s, unit_s):
            continue
        rot = _norm_cap(num_s, unit_s)
        if ram:
            rot = f"{ram}+{rot}"
        add(rot, float(pr))
    # capacidades sem unidade no formato "512：9999"
    for m in _CAP_BARE_RE.finditer(t):
        num, pr = int(m.group(1)), float(m.group(2))
        rot = _norm_cap(num, "TB" if num == 1024 else "GB")
        add(rot, pr)
    # demais capacidades citadas sem preco (ex.: "1TB" no meio da descricao)
    for m in _CAP_UNIT_RE.finditer(t):
        ram, cap = m.group(1), m.group(2)
        num_s = re.sub(r"[^0-9]", "", cap)
        unit_s = re.sub(r"[^A-Za-z]", "", cap)
        if not _cap_valida(ram, num_s, unit_s):
            continue
        rot = _norm_cap(num_s, unit_s)
        if ram:
            rot = f"{ram}+{rot}"
        add(rot, None)

    # associa o preco base do anuncio a primeira capacidade sem preco
    try:
        base = float(preco_base) if preco_base else None
    except (TypeError, ValueError):
        base = None
    if base and base > 1:
        for rot in ordem:
            if encontrados[rot] is None:
                encontrados[rot] = base
                break

    itens = [{"rotulo": r, "preco": encontrados[r]} for r in ordem]
    itens.sort(key=lambda x: _cap_order(x["rotulo"]))
    # so interessa quando ha mais de uma versao OU uma versao com preco diferente
    if len(itens) < 2:
        if len(itens) == 1 and itens[0]["preco"] is not None and base and abs(itens[0]["preco"] - base) > 0.01:
            return itens
        return []
    return itens[:6]

def sub_condicao(titulo, nota=None):
    """Distingue lacrado de fabrica, aberto sem uso, troca de garantia, novo e usado."""
    t = titulo or ""
    if nota is None:
        nota = nota_condicao(t)
    # evita falso positivo de "lacrado" quando o proprio titulo cita官换/官翻/拆封未用/仅拆
    if re.search(r"官换|售后换新|换新机", t):
        return "troca_garantia"
    if _afirmado(t, r"拆封未用|仅拆封|仅开封|仅拆|几乎全新|准新"):
        return "aberto_sem_uso"
    if _afirmado(t, r"全新未拆|未拆封|未开封|未激活|原封|塑封未拆"):
        if not re.search(r"官翻|翻新", t):
            return "lacrado"
    if nota is not None and nota >= 100 and not re.search(r"官翻|翻新", t):
        return "novo"
    if (nota is not None and nota < 100) or re.search(r"二手|拆机|自用|闲置|成色|微瑕|使用痕迹|轻微划痕", t):
        return "usado"
    return ""


def extrair_specs_hardware(titulo):
    """Selos tecnicos curtos para anuncios de memoria RAM (kit, formato, ECC)."""
    t = titulo or ""
    if not re.search(r"ddr[345]|so-?dimm|u-?dimm|r-?dimm|lrdimm|内存条|pc[45]-\d{4,5}", t, re.I):
        return []
    specs = []
    # kit (ex.: 16*2, 16G*2, 2x16G, 2*16, 单条32G)
    m_kit1 = re.search(r"(?<!\d)(8|16|32|64)\s*[gG]?[bB]?\s*[\*xX×]\s*2(?!\d)", t)
    m_kit2 = re.search(r"(?<!\d)2\s*[\*xX×]\s*(8|16|32|64)\s*[gG]?[bB]?(?!\d)", t)
    m_single = re.search(r"单条\s*(8|16|32|64)\s*[gG]|[（(]?(8|16|32|64)\s*[gG][bB]?\s*单条", t, re.I)
    if m_kit1:
        specs.append(f"2×{m_kit1.group(1)} GB")
    elif m_kit2:
        specs.append(f"2×{m_kit2.group(1)} GB")
    elif m_single:
        cap = m_single.group(1) or m_single.group(2)
        specs.append(f"1×{cap} GB")
    # formato
    is_note = bool(re.search(r"笔记本|so-?dimm|sodimm", t, re.I))
    is_desk = bool(re.search(r"台式机|台式|u-?dimm|udimm", t, re.I))
    if is_note and not is_desk:
        specs.append("Notebook (SO-DIMM)")
    elif is_desk and not is_note:
        specs.append("Desktop (UDIMM)")
    # ECC / servidor (ignora negacoes como 无ECC / 非ECC)
    if _afirmado(t, r"(?i:\becc\b)|r-?dimm|lrdimm|服务器内存|工作站内存|纯ecc|reg\s*ecc"):
        specs.append("ECC / Servidor")
    return specs[:4]


def analisar(titulo, preco_cny=None, loja=""):
    """Devolve condicao, alertas, destaques, frete_gratis, daigou, sub_condicao e specs."""
    t = titulo or ""
    cabeca = t[:24]
    alertas = []
    for ident, texto, nivel, padrao in _ALERTAS:
        if ident == "procura":
            achou = bool(re.search(r"求购|收购|高价收|(?<!支持)(?<!可)回收|收一个|求一个|蹲一个|仅求|求收", cabeca))
        else:
            achou = _afirmado(t, padrao)
        if achou:
            alertas.append({"id": ident, "texto": texto, "nivel": nivel})
    try:
        preco = float(preco_cny or 0)
    except (TypeError, ValueError):
        preco = 0.0
    if 0 < preco <= 1.0 and not any(a["id"] == "isca" for a in alertas):
        alertas.append({"id": "isca", "texto": "Preço simbólico", "nivel": "nao_venda"})

    nota = nota_condicao(t)
    sub = sub_condicao(t, nota)
    destaques = [nome for nome, padrao in _DESTAQUES if _afirmado(t, padrao)]
    # evita rotular "Lacrado" quando e aberto sem uso, troca de garantia ou recondicionado
    if sub in ("aberto_sem_uso", "troca_garantia") and "Lacrado" in destaques:
        destaques.remove("Lacrado")
    if sub == "aberto_sem_uso" and "Aberto sem uso" not in destaques:
        destaques.insert(0, "Aberto sem uso")
    if sub == "troca_garantia" and "Troca de garantia" not in destaques:
        destaques.insert(0, "Troca de garantia")
    # nao tranquiliza o comprador quando o proprio anuncio cita conserto
    if any(a["id"] in ("reparo", "tela") for a in alertas) and "Sem reparos" in destaques:
        destaques.remove("Sem reparos")
    dg = daigou_info(t, loja)
    return {
        "nota_condicao": nota,
        "sub_condicao": sub,
        "condicao": rotulo_condicao(nota),
        "specs": extrair_specs_hardware(t),
        "alertas": alertas,
        "destaques": destaques,
        "frete_gratis": _afirmado(t, r"包邮"),
        "daigou": dg["daigou"],
        "daigou_origem": dg["daigou_origem"],
        "versoes": extrair_versoes(t, preco_cny, titulo),
        "capacidades": extrair_capacidades(t),
    }


def enriquecer(item):
    """Anexa a analise ao item (modifica e devolve o proprio dict)."""
    texto = item.get("descricao") or item.get("titulo") or ""
    analise = analisar(texto, item.get("preco_cny"), item.get("loja") or "")
    tags = item.get("tags") or []
    if "包邮" in tags:
        analise["frete_gratis"] = True
    item.update(analise)
    return item


def marcar_precos_fora_do_padrao(itens, minimo=6, fracao=0.25):
    """Alerta anuncios muito mais baratos que a mediana (acessorio, caixa ou golpe)."""
    precos = sorted(float(i.get("preco_cny") or 0) for i in itens if (i.get("preco_cny") or 0) > 1)
    if len(precos) < minimo:
        return
    mediana = precos[len(precos) // 2]
    for item in itens:
        if 0 < float(item.get("preco_cny") or 0) < mediana * fracao:
            alertas = item.setdefault("alertas", [])
            if not any(a["id"] == "barato" for a in alertas):
                alertas.insert(0, {"id": "barato", "texto": "Muito abaixo da média", "nivel": "atencao"})


def nao_e_venda(item):
    return any(a["nivel"] == "nao_venda" for a in item.get("alertas") or [])


def combina_condicao(item, cond):
    if not cond:
        return True
    nota = item.get("nota_condicao")
    sub = item.get("sub_condicao") or sub_condicao(f"{item.get('titulo') or ''} {item.get('descricao') or ''}", nota)
    if cond == "lacrado":
        return sub == "lacrado"
    if cond == "usado":
        texto = f"{item.get('titulo') or ''} {item.get('descricao') or ''}"
        if nota is not None and nota < 100:
            return True
        if nota is not None and nota >= 100:
            return False
        return bool(re.search(r"二手|拆机|自用|闲置|成色|微瑕|使用痕迹|轻微划痕", texto))
    if nota is None:
        return False
    return nota >= {"novo": 100, "99": 97, "95": 92}.get(cond, 0)


def _mediana_lista(vals):
    v = sorted(x for x in vals if x > 1)
    if len(v) < 2:
        return 0.0
    m = len(v) // 2
    return float(v[m]) if len(v) % 2 else float((v[m - 1] + v[m]) / 2.0)


def calcular_medianas(itens, preco_fn=None):
    """Calcula medianas separadas para novos e usados, ignorando iscas/sinais."""
    geral, novos, usados = [], [], []
    for it in itens or []:
        alertas = it.get("alertas") or []
        if any(a.get("nivel") == "nao_venda" or a.get("id") in ("sinal", "isca") for a in alertas):
            continue
        p = float(preco_fn(it) if preco_fn else (it.get("preco_cny") or 0))
        if p <= 1:
            continue
        geral.append(p)
        sub = it.get("sub_condicao") or ""
        nota = it.get("nota_condicao")
        if sub in ("lacrado", "novo") or (nota is not None and nota >= 100):
            novos.append(p)
        elif sub == "usado" or (nota is not None and nota < 100):
            usados.append(p)
    return {
        "geral": round(_mediana_lista(geral), 2),
        "novos": round(_mediana_lista(novos), 2),
        "usados": round(_mediana_lista(usados), 2),
    }


def avaliar_compra(item, mediana_ref=None, preco_override=None):
    """
    Score transparente (0-100) de custo-beneficio para compra, cruzando:
    preco vs mediana (separada novos/usados), reputacao do vendedor, condicao/lacrado e alertas.
    """
    score = 50
    motivos = []
    delta_pct = None
    alertas = item.get("alertas") or []
    destaques = set(item.get("destaques") or [])
    sub = item.get("sub_condicao") or ""
    preco = float(preco_override if preco_override is not None else (item.get("preco_cny") or 0))

    if any(a.get("nivel") == "nao_venda" for a in alertas):
        return {
            "score": 8,
            "nivel": "cuidado",
            "rotulo": "Evitar / isca",
            "delta_pct": None,
            "motivos": ["⚠ Não parece venda direta (isca/aluguel/procura)"],
        }

    # 1) Preco vs mediana da mesma faixa (novo vs novo, usado vs usado)
    if mediana_ref and mediana_ref > 0 and preco > 1:
        ratio = preco / mediana_ref
        delta_pct = int(round((ratio - 1.0) * 100))
        if ratio < 0.50:
            score -= 25
            motivos.append(f"⚠ Preço suspeito ({delta_pct}% vs mediana)")
        elif ratio <= 0.75:
            score += 18
            motivos.append(f"Ótimo preço ({delta_pct}% vs mediana)")
        elif ratio <= 0.90:
            score += 12
            motivos.append(f"Bom preço ({delta_pct}% vs mediana)")
        elif ratio <= 1.05:
            score += 4
        elif ratio <= 1.20:
            score -= 6
        else:
            score -= 15
            motivos.append(f"Acima da mediana (+{delta_pct}%)")

    # 2) Reputacao do vendedor (quando ja carregada)
    vinfo = item.get("vendedor_info") or {}
    vscore = (vinfo.get("confiabilidade") or {}).get("score")
    if isinstance(vscore, (int, float)):
        if vscore >= 90:
            score += 18
            motivos.append(f"Vendedor excelente ({int(vscore)}/100)")
        elif vscore >= 80:
            score += 13
            motivos.append(f"Vendedor confiável ({int(vscore)}/100)")
        elif vscore >= 60:
            score += 6
        elif vscore >= 40:
            score -= 10
            motivos.append(f"⚠ Vendedor requer atenção ({int(vscore)}/100)")
        else:
            score -= 22
            motivos.append(f"⚠ Vendedor de risco ({int(vscore)}/100)")

    # 3) Qualidade de item novo / selos
    if sub == "lacrado" or "Lacrado" in destaques:
        score += 12
        motivos.append("Lacrado de fábrica")
    elif sub == "novo":
        score += 6
        motivos.append("Anunciado como novo")
    elif sub == "aberto_sem_uso":
        score += 2
        motivos.append("Aberto sem uso")
    elif sub == "troca_garantia":
        score -= 4
        motivos.append("⚠ Troca de garantia (官换)")
    if "Com nota" in destaques:
        score += 5
        motivos.append("Com nota fiscal")
    if "Na garantia" in destaques:
        score += 5
        motivos.append("Na garantia")
    if "Sem reparos" in destaques:
        score += 3
    if item.get("frete_gratis"):
        score += 3

    # 4) Alertas
    ids_alerta = {a.get("id") for a in alertas}
    if any(a.get("nivel") == "grave" for a in alertas):
        score -= 35
        motivos.append("⚠ Alerta grave no anúncio")
    if "sinal" in ids_alerta:
        score -= 28
        motivos.append("⚠ Preço pode ser só sinal (定金)")
    if "recondicionado" in ids_alerta:
        score -= 18
        motivos.append("⚠ Recondicionado / 官翻")
    if "mostruario" in ids_alerta:
        score -= 16
        motivos.append("⚠ Aparelho de mostruário")
    if "barato" in ids_alerta and (delta_pct is None or delta_pct > -50):
        score -= 20
        motivos.append("⚠ Muito abaixo da média")
    if ids_alerta & {"reparo", "tela", "expandido"}:
        score -= 12

    score = max(0, min(100, int(round(score))))
    if score >= 80:
        nivel, rotulo = "otima", "Ótima compra"
    elif score >= 65:
        nivel, rotulo = "boa", "Boa opção"
    elif score >= 45:
        nivel, rotulo = "avaliar", "Avaliar"
    else:
        nivel, rotulo = "cuidado", "Cuidado"
    return {"score": score, "nivel": nivel, "rotulo": rotulo, "delta_pct": delta_pct, "motivos": motivos[:6]}


def avaliar_vendedor(info):
    """Calcula nota transparente (0-100) e selo de confiabilidade a partir de dados reais do vendedor."""
    if not isinstance(info, dict) or not info:
        return {"score": None, "nivel": "desconhecido", "rotulo": "Pouco histórico", "motivos": []}

    sinais = 0
    score = 40
    motivos = []

    if info.get("identidade_verificada"):
        sinais += 1
        score += 10
        motivos.append("Identidade verificada (实人认证)")

    zhima_nome = str(info.get("zhima_nivel") or "")
    zhima_cod = str(info.get("zhima_codigo") or "").upper()
    if zhima_nome or zhima_cod or info.get("zhima_auth"):
        sinais += 1
        if "excelente" in zhima_nome.lower() or "极好" in zhima_nome or zhima_cod == "A":
            score += 15
            motivos.append(f"Crédito Zhima excelente")
        elif "ótimo" in zhima_nome.lower() or "优秀" in zhima_nome or zhima_cod == "B":
            score += 10
            motivos.append(f"Crédito Zhima ótimo")
        elif "bom" in zhima_nome.lower() or "良好" in zhima_nome:
            score += 6
            motivos.append(f"Crédito Zhima bom")
        else:
            score += 4
            motivos.append("Crédito Zhima verificado")

    boas = info.get("av_boas")
    ruins = info.get("av_ruins")
    pct = info.get("avaliacao_pct")
    if isinstance(pct, (int, float)) or isinstance(boas, int) or isinstance(ruins, int):
        sinais += 1
        b = int(boas) if isinstance(boas, int) else 0
        r = int(ruins) if isinstance(ruins, int) else 0
        total_av = b + r
        if not isinstance(pct, (int, float)) and total_av > 0:
            pct = round(100 * b / total_av)
        if isinstance(pct, (int, float)):
            if pct >= 98:
                score += 15
            elif pct >= 95:
                score += 10
            elif pct >= 90:
                score += 4
            elif pct < 80:
                score -= 25
            else:
                score -= 15
            detalhe = f" ({b} boas, {r} ruins)" if total_av else ""
            prefix = "⚠ " if pct < 92 else ""
            motivos.append(f"{prefix}{round(pct)}% positivo{detalhe}")
        if r >= 10 or (total_av >= 5 and r / total_av > 0.10):
            score -= 15
            motivos.append(f"⚠ {r} avaliação(ões) negativa(s)")
        elif r >= 3 and (total_av == 0 or r / total_av > 0.03):
            score -= 8
            motivos.append(f"⚠ {r} avaliação(ões) negativa(s)")
        if b >= 50:
            score += 8
        elif b >= 20:
            score += 5

    vendidos = info.get("vendidos")
    if isinstance(vendidos, int):
        sinais += 1
        if vendidos >= 200:
            score += 12
            motivos.append(f"{vendidos} vendidos (alto volume)")
        elif vendidos >= 50:
            score += 9
            motivos.append(f"{vendidos} vendidos")
        elif vendidos >= 10:
            score += 5
            motivos.append(f"{vendidos} vendidos")
        elif vendidos >= 1:
            score += 2
            motivos.append(f"{vendidos} vendido(s)")
        else:
            score -= 5
            motivos.append("⚠ Nenhuma venda registrada")

    dias = info.get("dias_conta")
    if isinstance(dias, int) and dias >= 0:
        sinais += 1
        if dias >= 1095:
            score += 8
            motivos.append(f"{dias / 365:.1f}".replace(".", ",") + " anos de conta")
        elif dias >= 365:
            score += 5
            motivos.append(f"{dias / 365:.1f}".replace(".", ",") + " ano(s) de conta")
        elif dias >= 180:
            score += 2
            motivos.append(f"{dias // 30} meses de conta")
        elif dias < 90:
            score -= 8
            motivos.append(f"⚠ Conta recente ({dias} dias)")

    resp = info.get("resposta")
    if isinstance(resp, (int, float)):
        sinais += 1
        if resp >= 85:
            score += 3
        elif resp < 40:
            score -= 3
            motivos.append(f"⚠ Baixa taxa de resposta ({round(resp)}%)")

    if sinais == 0:
        return {"score": None, "nivel": "desconhecido", "rotulo": "Pouco histórico", "motivos": []}

    score = max(0, min(100, int(round(score))))
    if score >= 80:
        nivel, rotulo = "muito_confiavel", "Muito confiável"
    elif score >= 60:
        nivel, rotulo = "confiavel", "Confiável"
    elif score >= 40:
        nivel, rotulo = "atencao", "Atenção"
    else:
        nivel, rotulo = "risco", "Risco / revisar"
    return {"score": score, "nivel": nivel, "rotulo": rotulo, "motivos": motivos[:8]}


# ---------------------------------------------------------------------------
# Filtro "Global / Hong Kong": somente versoes internacionais, sem modelo chines
# ---------------------------------------------------------------------------
GLOBAL_STRONG_CN = (
    "港版", "港行", "香港版", "港澳版", "国际版", "國際版", "全球版", "海外版",
    "外版", "港水", "国际型号", "國際型號",
)
GLOBAL_WEAK_CN = (
    "香港", "亚太版", "亞太版", "台版", "美版", "日版", "韩版", "韓版", "欧版",
    "歐版", "英版", "澳版", "加版", "新加坡版", "马来版", "馬來版",
)
GLOBAL_STRONG_RE = re.compile(r"(?i)(?<![A-Za-z])(global|hk|hong\s*kong|international)(?![A-Za-z])")
GLOBAL_EXCLUDE_CN = (
    "国行", "国内版", "国內版", "中国版", "中國版", "大陆版", "大陸版", "国版",
)
GLOBAL_EXCLUDE_RE = re.compile(r"(?i)(china\s+version|chinese\s+version|cn\s+version|mainland\s+version)")
GLOBAL_NEGATION_RE = re.compile(r"(非国行|不是国行|非国内版|非中国大陆版|无国行|冇国行|不是国内版)")


def pede_versao_global(q):
    q = q or ""
    return any(t in q for t in GLOBAL_STRONG_CN + GLOBAL_WEAK_CN) or bool(GLOBAL_STRONG_RE.search(q))


def is_global_item(it):
    """True se o anuncio e de versao internacional/HK e nao de modelo chines (国行)."""
    partes = [it.get("titulo") or "", it.get("descricao") or ""]
    tags = it.get("tags") or []
    if isinstance(tags, list):
        partes.append(" ".join(str(t) for t in tags))
    texto = " ".join(partes)
    # remove negacoes antes de procurar termos de versao chinesa (ex.: "非国行")
    texto_cn = GLOBAL_NEGATION_RE.sub(" ", texto)
    if any(t in texto for t in GLOBAL_STRONG_CN) or GLOBAL_STRONG_RE.search(texto):
        return True
    if not any(t in texto for t in GLOBAL_WEAK_CN):
        return False
    return not (any(t in texto_cn for t in GLOBAL_EXCLUDE_CN) or GLOBAL_EXCLUDE_RE.search(texto_cn))


# ---------------------------------------------------------------------------
# Link / codigo do anuncio
# ---------------------------------------------------------------------------
_URL_RE = re.compile(
    r"(?:https?://|fleamarket://|(?<![\w./])(?:www\.|h5\.m\.|m\.)?(?:goofish\.com|cssbuy\.com|tb\.cn)/)"
    r"[^\s'\"<>，。」】）]+"
)
_HOSTS_CURTOS = ("m.tb.cn", "tb.cn")


def _host_em(host, *dominios):
    return any(host == d or host.endswith("." + d) for d in dominios)


def _id_de_url(url):
    if "://" not in url:
        url = "https://" + url
    try:
        p = urllib.parse.urlparse(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return None
    qs = urllib.parse.parse_qs(p.query)
    achado = None
    if p.scheme == "fleamarket" or _host_em(host, "goofish.com", "2.taobao.com"):
        achado = (qs.get("id") or qs.get("itemId") or [""])[0]
    elif _host_em(host, "cssbuy.com"):
        m = re.search(r"item-xianyu-(\d+)", p.path)
        if m:
            achado = m.group(1)
        elif (qs.get("type") or [""])[0] == "xianyu":
            achado = (qs.get("id") or [""])[0]
    return achado if achado and re.fullmatch(r"\d{6,20}", achado) else None


def _resolver_link_curto(url, timeout=10):
    """Abre um link de compartilhamento m.tb.cn e le o id do anuncio."""
    p = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    host = (p.hostname or "").lower()
    if host not in _HOSTS_CURTOS:
        return None
    # monta a URL so com host permitido + caminho (sem usuario/porta do texto colado)
    alvo = urllib.parse.urlunparse(("https", host, p.path, "", p.query, ""))
    r = requests.get(alvo, headers={"User-Agent": USER_AGENT}, timeout=timeout, allow_redirects=False)
    destino = r.headers.get("Location") or ""
    if destino:
        return _id_de_url(destino)
    for u in _URL_RE.findall(r.text[:200_000]):
        achado = _id_de_url(u.replace("&amp;", "&"))
        if achado:
            return achado
    return None


def extrair_id(texto, resolver=True):
    """Aceita codigo, link do Goofish/CSSBuy ou texto de compartilhamento do app."""
    texto = (texto or "").strip()
    if re.fullmatch(r"\d{9,20}", texto):
        return texto
    curtos = []
    for url in _URL_RE.findall(texto):
        achado = _id_de_url(url)
        if achado:
            return achado
        if any(h in url for h in _HOSTS_CURTOS):
            curtos.append(url)
    if resolver:
        for url in curtos[:2]:
            try:
                achado = _resolver_link_curto(url)
            except requests.RequestException:
                continue
            if achado:
                return achado
    return None


# ---------------------------------------------------------------------------
# Cotacao
# ---------------------------------------------------------------------------
_COTACAO = {"ts": 0.0, "dados": None}
_COTACAO_LOCK = threading.Lock()


def _awesomeapi():
    d = requests.get("https://economia.awesomeapi.com.br/json/last/CNY-BRL,USD-BRL", timeout=8).json()
    return {
        "cny_brl": float(d["CNYBRL"]["bid"]),
        "usd_brl": float(d["USDBRL"]["bid"]),
        "fonte": "AwesomeAPI (mercado)",
    }


def _er_api():
    r = requests.get("https://open.er-api.com/v6/latest/CNY", timeout=8).json()["rates"]
    return {
        "cny_brl": float(r["BRL"]),
        "usd_brl": float(r["BRL"]) / float(r["USD"]),
        "fonte": "open.er-api.com (mercado)",
    }


def cotacao(taxa_hubbuy=None, fontes=None):
    """
    {cny_brl: reais por yuan, usd_brl, fonte}. `taxa_hubbuy` e uma funcao de
    reserva que devolve yuans por real (formato do Hubbuy, com agio).
    """
    with _COTACAO_LOCK:
        if _COTACAO["dados"] and time.time() - _COTACAO["ts"] < 3600:
            return _COTACAO["dados"]
        dados = None
        for fonte in fontes or (_awesomeapi, _er_api):
            try:
                dados = fonte()
                break
            except (requests.RequestException, ValueError, KeyError, TypeError, ZeroDivisionError):
                continue
        if dados is None and taxa_hubbuy:
            yuans = taxa_hubbuy()
            if yuans:
                dados = {"cny_brl": 1.0 / yuans, "usd_brl": None, "fonte": "Hubbuy (com ágio)"}
        if dados is None:
            return _COTACAO["dados"] or {"cny_brl": None, "usd_brl": None, "fonte": None}
        _COTACAO.update(ts=time.time(), dados=dados)
        return dados
