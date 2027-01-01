#!/usr/bin/env python3
"""
Busca produtos no Xianyu/Goofish a partir do Brasil, sem login.

Usa a busca publica do Hubbuy (agente de compras chines) que consulta o Xianyu
e devolve os anuncios com id do item, titulo (traduzido para pt), preco em CNY,
loja e imagem. Funciona de qualquer pais.

Uso:
  python3 buscar_goofish.py "iphone 15"
  python3 buscar_goofish.py "rtx 3060" --limite 30 --min 800 --max 2500
  python3 buscar_goofish.py "camera sony" --csv resultados.csv

  # "similares": busca varias versoes do termo (marca em chines, com/sem espaco,
  # com/sem armazenamento, sem codigo de modelo) e junta tudo sem repetir
  python3 buscar_goofish.py "honor magic 9 pro max 1 tb WKL-N59" --similares --min 4000

Observacoes:
- O Hubbuy nao tem secao de "similares" (Similar picks) para anuncios do
  Xianyu: a API dele devolve lista vazia. A busca por imagem tambem nao
  retornou resultados para o Xianyu nos testes. Por isso o modo --similares
  funciona expandindo o termo de busca (ex.: Honor -> 荣耀, Magic 9 -> Magic9,
  com/sem 1TB, sem o codigo WKL-N59) e reunindo os anuncios encontrados.
- A primeira busca de um termo novo pode demorar ~20-35s (o Hubbuy consulta o
  Xianyu na hora). O script tenta de novo automaticamente se estourar o tempo.
- "channel": 7 = Xianyu (Goofish). Use --canal para testar outro (ex.: 1=1688,
  2=Taobao, 9=Zhuanzhuan).
"""
import argparse
import concurrent.futures as cf
import csv
import hashlib
import json
import re
import sys
import time
import uuid

import requests

API_URL = "https://api.hubbuy.com/hubbuy_order/pub/get/goods/list"
RATE_URL = "https://api.hubbuy.com/hubbuy_wallet/pub/rate/list"
# Chave usada pelo proprio site do Hubbuy para assinar o header X-SIGNATURE.
SIGN_KEY = "x" * 46
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Apelidos de marca uteis para achar mais anuncios (vendedores usam chines/ingles).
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
    "meizu": ["魅族", "Meizu"],
    "google": ["谷歌", "Google", "Pixel"],
    "fujifilm": ["富士", "Fujifilm", "Fuji"],
    "fuji": ["富士", "Fujifilm", "Fuji"],
    "leica": ["徕卡", "Leica"],
    "ricoh": ["理光", "Ricoh"],
    "olympus": ["奥林巴斯", "Olympus"],
    "panasonic": ["松下", "Panasonic", "Lumix"],
    "lumix": ["松下", "Lumix", "Panasonic"],
    "sigma": ["适马", "Sigma"],
    "tamron": ["腾龙", "Tamron"],
    "gopro": ["GoPro", "gopro"],
    "insta360": ["影石", "Insta360"],
    "garmin": ["佳明", "Garmin"],
    "bose": ["博士", "Bose"],
    "sennheiser": ["森海塞尔", "Sennheiser"],
    "marshall": ["马歇尔", "Marshall"],
    "shure": ["舒尔", "Shure"],
    "logitech": ["罗技", "Logitech"],
    "razer": ["雷蛇", "Razer"],
    "anker": ["安克", "Anker"],
    "ugreen": ["绿联", "Ugreen"],
    "baseus": ["倍思", "Baseus"],
    "dyson": ["戴森", "Dyson"],
    "llano": ["绿巨能", "llano", "LLANO"],
    "绿巨能": ["绿巨能", "llano", "LLANO"],
    "roborock": ["石头", "Roborock"],
    "dreame": ["追觅", "Dreame"],
    "bambulab": ["拓竹", "Bambu Lab", "Bambu"],
    "bambu": ["拓竹", "Bambu Lab", "Bambu"],
    "nintendo": ["任天堂", "Nintendo"],
    "playstation": ["索尼", "PlayStation", "PS5"],
    "dell": ["戴尔", "Dell"],
    "hp": ["惠普", "HP"],
    "acer": ["宏碁", "Acer"],
    "alienware": ["外星人", "Alienware"],
    "nvidia": ["英伟达", "NVIDIA"],
    "intel": ["英特尔", "Intel"],
    "corsair": ["海盗船", "Corsair"],
    "steelseries": ["赛睿", "SteelSeries"],
    "seiko": ["精工", "Seiko"],
    "casio": ["卡西欧", "Casio"],
    "citizen": ["西铁城", "Citizen"],
    "rolex": ["劳力士", "Rolex"],
    "omega": ["欧米茄", "Omega"],
    "tissot": ["天梭", "Tissot"],
    "asics": ["亚瑟士", "ASICS"],
    "salomon": ["萨洛蒙", "Salomon"],
    "arcteryx": ["始祖鸟", "Arcteryx"],
    "patagonia": ["巴塔哥尼亚", "Patagonia"],
    "bandai": ["万代", "Bandai"],
    "pokemon": ["宝可梦", "Pokemon"],
    "lego": ["乐高", "LEGO"],
}

CODE_RE = re.compile(r"^[A-Za-z]{1,6}-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]+$")  # ex.: WKL-N59
STORAGE_RE = re.compile(r"^\d+(\+\d+)?(tb|gb|t|g)$", re.I)


def _headers():
    nonce = str(uuid.uuid4())
    sign = hashlib.md5((nonce + SIGN_KEY).encode()).hexdigest()
    return {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "language": "zh",
        "timezone": "Asia/Shanghai",
        "x-platform": "web",
        "x-version": "hubbuy-dev-web-1.0",
        "x-client-id": str(uuid.uuid4()),
        "x-nonce": nonce,
        "x-signature": sign,
        "x-token": "",
        "x-channel-id": "",
        "x-ttclid": "",
        "x-fbclid": "",
        "Origin": "https://www.hubbuy.com",
        "Referer": "https://www.hubbuy.com/",
        "User-Agent": USER_AGENT,
    }


def buscar_pagina(sessao, termo, pagina=1, canal=7, tentativas=5, timeout=70, silencioso=False):
    payload = {"keyWord": termo, "channel": canal, "pageId": pagina, "pageSize": 20}
    ultimo_erro = None
    for tentativa in range(1, tentativas + 1):
        try:
            r = sessao.post(API_URL, headers=_headers(), json=payload, timeout=timeout)
            dados = r.json()
            if dados.get("code") == 0:
                if isinstance(dados.get("data"), dict):
                    return dados["data"].get("list") or []
                if isinstance(dados.get("data"), list):
                    return dados["data"]
                if dados.get("data") in (None, ""):
                    return []
            ultimo_erro = f"codigo {dados.get('code')}: {dados.get('msg')}"
        except (requests.Timeout, requests.ConnectionError) as e:
            ultimo_erro = f"tempo esgotado/conexao ({e.__class__.__name__})"
        except ValueError:
            ultimo_erro = f"resposta invalida (HTTP {r.status_code})"
        if tentativa < tentativas:
            espera = min(3 * tentativa, 8)
            if not silencioso:
                print(
                    f"  tentativa {tentativa} falhou ({ultimo_erro}); tentando de novo em {espera}s...",
                    file=sys.stderr,
                )
            time.sleep(espera)
    raise RuntimeError(f"nao foi possivel buscar '{termo}': {ultimo_erro}")


def taxa_brl(sessao):
    try:
        r = sessao.get(RATE_URL, headers=_headers(), timeout=15)
        for linha in r.json().get("data", []):
            if linha.get("currency") == "BRL":
                return float(linha["rate"])
    except Exception:
        pass
    return None


def limpar_titulo(titulo):
    t = " ".join((titulo or "").split())
    # remove prefixos que a traducao do Hubbuy coloca: ###curto###, ### Resumo ###
    t = re.sub(r"^#+[^#]{0,24}?#+\s*", "", t)
    t = re.sub(r"^#+\s*", "", t)
    return t.strip()


def gerar_variantes(termo, max_variantes=6):
    """Cria variacoes do termo para achar anuncios 'semelhantes' no Xianyu."""
    t = termo.strip()
    # normaliza armazenamento: "1 tb" -> "1tb", "16 + 1 t" -> "16+1t"
    t = re.sub(
        r"(\d+)\s*\+\s*(\d+)\s*(tb|gb|t|g)\b",
        lambda m: f"{m.group(1)}+{m.group(2)}{m.group(3).lower()}",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\b(\d+)\s+(tb|gb)\b",
        lambda m: f"{m.group(1)}{m.group(2).lower()}",
        t,
        flags=re.I,
    )
    tokens = t.split()
    code_tokens = [x for x in tokens if CODE_RE.match(x)]
    storage_tokens = [x for x in tokens if STORAGE_RE.match(x)]
    core_tokens = [x for x in tokens if x not in code_tokens and x not in storage_tokens]
    if not core_tokens:
        return [termo.strip()]

    # variacoes de armazenamento (ex.: 1TB -> ["1TB", "16+1T", "1T"])
    storage_variants = []
    if storage_tokens:
        st = storage_tokens[0]
        m = re.match(r"^(\d+)\+(\d+)(tb|gb|t|g)$", st, re.I)
        m2 = re.match(r"^(\d+)(tb|gb|t|g)$", st, re.I)
        if m:
            a, b, u = m.group(1), m.group(2), m.group(3).upper()
            ub = u if u.endswith("B") else u + "B"
            storage_variants = [f"{a}+{b}{ub}", f"{a}+{b}{u}"]
        elif m2:
            n, u = m2.group(1), m2.group(2).upper()
            ub = u if u.endswith("B") else u + "B"
            storage_variants = [f"{n}{ub}"]
            if u in ("T", "TB"):
                if n == "1":
                    storage_variants.append("16+1T")
                if u == "T":
                    storage_variants.append(f"{n}{u}")
    if not storage_variants:
        storage_variants = [""]

    core = " ".join(core_tokens)
    # junta letra+numero: "Magic 9" -> "Magic9"
    rest_tokens = core_tokens[1:] if core_tokens[0].lower() in BRAND_ALIASES else core_tokens
    rest = " ".join(rest_tokens)
    rest = " ".join(w[:1].upper() + w[1:] if w[:1].isalpha() else w for w in rest.split())
    rest_joined = re.sub(r"\b([A-Za-z]+)\s+(\d+)\b", r"\1\2", rest)
    first = core_tokens[0]
    aliases = BRAND_ALIASES.get(first.lower(), [])
    zh = [a for a in aliases if any("\u4e00" <= ch <= "\u9fff" for ch in a)]
    en = []
    for a in aliases + [first]:
        if a not in zh and a.lower() not in {x.lower() for x in en}:
            en.append(a)

    cands = []

    def add(x):
        x = " ".join(x.split())
        if x and x.lower() not in {c.lower() for c in cands}:
            cands.append(x)

    st_main = storage_variants[0]
    st_extra = storage_variants[1:]

    # 1) marca em chines, sem espaco entre marca e modelo (ex.: 荣耀Magic9 Pro Max 1TB)
    for b in zh:
        if st_main:
            add(f"{b}{rest_joined} {st_main}")
    # 2) marca em chines com espaco + armazenamento alternativo (ex.: 荣耀 Magic9 Pro Max 16+1T)
    for b in zh:
        for st in st_extra[:1]:
            add(f"{b} {rest_joined} {st}")
    # 3) marca em chines sem armazenamento
    for b in zh:
        add(f"{b}{rest_joined}")
    # 4) marca em ingles + armazenamento principal
    for b in en:
        if st_main:
            add(f"{b} {rest_joined} {st_main}")
    # 5) marca em ingles sem armazenamento
    for b in en:
        add(f"{b} {rest_joined}")
    # 6) so o modelo (ex.: Magic9 Pro Max 1TB)
    if st_main:
        add(f"{rest_joined} {st_main}")
    # 7) termo sem codigo, com armazenamento, espacado como o usuario digitou
    add(" ".join(core_tokens + storage_tokens))
    # 8) termo original (util quando o codigo de modelo aparece nos titulos)
    add(termo.strip())

    # Hardware/RAM: "ddr5 4800 32 gb" -> DDR5 4800 32G, 32GB, 16*2, novos/usados/retirada
    m_ddr = re.search(r"\b(ddr[345])\b", t, re.I)
    if m_ddr:
        gen = m_ddr.group(1).upper()
        m_freq = re.search(r"\b(\d{4})\s*(?:mhz|mt/s|mts)?\b", t, re.I)
        freq = m_freq.group(1) if m_freq else ""
        m_cap = re.search(r"\b(\d{1,3})\s*(?:gb|g)\b", t, re.I)
        cap_n = int(m_cap.group(1)) if m_cap else 0
        base_ram = " ".join(x for x in (gen, freq) if x)
        ram_cands = []
        if cap_n:
            ram_cands += [f"{base_ram} {cap_n}G", f"{base_ram} {cap_n}GB"]
            if cap_n in (16, 32, 64):
                ram_cands.append(f"{base_ram} {cap_n // 2}*2")
            ram_cands += [f"{base_ram} {cap_n}G 拆机", f"{base_ram} {cap_n}G 全新"]
        else:
            ram_cands += [base_ram, f"{base_ram} 拆机", f"{base_ram} 全新"]
        ram_cands.extend(cands)
        cands = []
        for x in ram_cands:
            add(x)

    return cands[:max_variantes]


def montar_item(it, taxa, filtros):
    oid = str(it.get("offerId") or "")
    if not oid:
        return None
    try:
        preco = float(it.get("price") or 0)
    except (TypeError, ValueError):
        preco = 0.0
    if filtros.min is not None and preco < filtros.min:
        return None
    if filtros.max is not None and preco > filtros.max:
        return None
    return {
        "id": oid,
        "titulo": limpar_titulo(it.get("title")),
        "preco_cny": preco,
        "preco_brl_aprox": round(preco / taxa, 2) if taxa else None,
        "loja": it.get("storeName") or "",
        "imagem": it.get("image") or "",
        "url_goofish": f"https://www.goofish.com/item?id={oid}",
        "url_cssbuy": f"https://www.cssbuy.com/item-xianyu-{oid}.html",
    }


def buscar_variantes(termo, args):
    variantes = gerar_variantes(termo, args.max_variantes)
    print(
        "Buscando variacoes (similares): " + " | ".join(variantes),
        file=sys.stderr,
    )
    itens, vistos = [], set()
    erros = []

    def tarefa(v):
        sessao = requests.Session()
        try:
            return v, buscar_pagina(
                sessao, v, pagina=1, canal=args.canal, tentativas=1, timeout=50, silencioso=True
            )
        except Exception as e:
            return v, e

    pendentes = list(variantes)
    for rodada in range(1, 3):
        restantes = []
        with cf.ThreadPoolExecutor(max_workers=min(args.paralelo, len(pendentes) or 1)) as ex:
            for v, resultado in ex.map(tarefa, pendentes):
                if isinstance(resultado, Exception):
                    restantes.append(v)
                    erros.append(str(resultado))
                    print(f"  [{v}] falhou (rodada {rodada})", file=sys.stderr)
                    continue
                n = 0
                for it in resultado:
                    if it.get("platform") not in (None, "xianyu"):
                        continue
                    item = montar_item(it, taxa_global, args)
                    if not item or item["id"] in vistos:
                        continue
                    vistos.add(item["id"])
                    itens.append(item)
                    n += 1
                print(
                    f"  [{v}] {len(resultado)} retornados, {n} novos (rodada {rodada})",
                    file=sys.stderr,
                )
        pendentes = restantes
        if not pendentes:
            break
        if rodada == 1:
            print(
                f"{len(pendentes)} variacao(oes) falharam; tentando de novo...",
                file=sys.stderr,
            )
            time.sleep(2)
    if not itens and erros:
        raise RuntimeError("todas as variacoes falharam: " + erros[0])
    if args.ordenar == "preco":
        itens.sort(key=lambda x: (x["preco_cny"], x["id"]))
    elif args.ordenar == "-preco":
        itens.sort(key=lambda x: (-x["preco_cny"], x["id"]))
    return itens


taxa_global = None


def main():
    global taxa_global
    ap = argparse.ArgumentParser(
        description="Busca no Xianyu/Goofish via Hubbuy (funciona do Brasil, sem login)."
    )
    ap.add_argument("termo", nargs="+", help="palavra-chave (ex.: iphone 15, rtx 3060, 显卡)")
    ap.add_argument("--paginas", type=int, default=1, help="quantas paginas buscar (padrao 1)")
    ap.add_argument("--limite", type=int, default=20, help="maximo de itens para mostrar")
    ap.add_argument("--min", type=float, default=None, help="preco minimo em CNY")
    ap.add_argument("--max", type=float, default=None, help="preco maximo em CNY")
    ap.add_argument("--canal", type=int, default=7, help="canal Hubbuy (7 = Xianyu)")
    ap.add_argument("--brl", action="store_true", help="mostrar tambem preco aproximado em reais")
    ap.add_argument("--json", action="store_true", help="imprimir JSON em vez de tabela")
    ap.add_argument("--csv", metavar="ARQUIVO", help="salvar resultados em CSV")
    ap.add_argument(
        "--similares",
        action="store_true",
        help="buscar variacoes do termo (marca em chines, com/sem espaco, com/sem armazenamento, sem codigo) e juntar sem repetir",
    )
    ap.add_argument(
        "--max-variantes", type=int, default=6, help="quantas variacoes usar com --similares (padrao 6)"
    )
    ap.add_argument(
        "--paralelo", type=int, default=3, help="quantas buscas simultaneas com --similares (padrao 3)"
    )
    ap.add_argument(
        "--ordenar",
        choices=["relevancia", "preco", "-preco"],
        default=None,
        help="ordenar resultados (padrao: relevancia; com --similares: preco)",
    )
    ap.add_argument(
        "--link",
        action="store_true",
        help="em vez de buscar, o argumento e uma URL/id do Goofish: imprime a URL pronta do CSSBuy",
    )
    args = ap.parse_args()
    if args.link:
        texto = " ".join(args.termo)
        m = re.search(r"(?:id=|/item/|-)(\d{6,})", texto)
        oid = m.group(1) if m else (texto.strip() if texto.strip().isdigit() else None)
        if not oid:
            print("Informe uma URL do Goofish (ex.: https://www.goofish.com/item?id=123456789) ou o id numerico.", file=sys.stderr)
            sys.exit(1)
        print(f"Goofish: https://www.goofish.com/item?id={oid}")
        print(f"CSSBuy:  https://www.cssbuy.com/item-xianyu-{oid}.html")
        return
    if args.similares and args.ordenar is None:
        args.ordenar = "preco"
    elif args.ordenar is None:
        args.ordenar = "relevancia"

    termo = " ".join(args.termo)
    sessao = requests.Session()
    taxa = taxa_brl(sessao) if args.brl else None
    taxa_global = taxa

    if args.similares:
        itens = buscar_variantes(termo, args)
    else:
        itens, vistos = [], set()
        for pagina in range(1, args.paginas + 1):
            print(f"Buscando '{termo}' (pagina {pagina})...", file=sys.stderr)
            if pagina > 1:
                time.sleep(2)
            for it in buscar_pagina(sessao, termo, pagina=pagina, canal=args.canal):
                if it.get("platform") not in (None, "xianyu"):
                    continue
                item = montar_item(it, taxa, args)
                if not item or item["id"] in vistos:
                    continue
                vistos.add(item["id"])
                itens.append(item)
                if len(itens) >= args.limite:
                    break
            if len(itens) >= args.limite:
                break
        if not itens:
            # Busca em ingles/portugues as vezes retorna 0; tenta variacoes com marca em chines.
            print(
                "Nada encontrado com o termo exato; tentando variacoes (marca em chines)...",
                file=sys.stderr,
            )
            itens = buscar_variantes(termo, args)
        if args.ordenar == "preco":
            itens.sort(key=lambda x: (x["preco_cny"], x["id"]))
        elif args.ordenar == "-preco":
            itens.sort(key=lambda x: (-x["preco_cny"], x["id"]))

    itens = itens[: args.limite]

    if args.csv:
        campos = ["id", "titulo", "preco_cny", "preco_brl_aprox", "loja", "url_goofish", "url_cssbuy", "imagem"]
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
            w.writeheader()
            w.writerows(itens)
        print(f"{len(itens)} itens salvos em {args.csv}", file=sys.stderr)

    if args.json:
        print(json.dumps(itens, ensure_ascii=False, indent=2))
    else:
        if not itens:
            print("Nenhum anuncio encontrado. Tente --similares, menos palavras ou o termo em chines.")
            return
        print(f"\n{len(itens)} anuncio(s) para '{termo}':\n")
        for i, it in enumerate(itens, 1):
            preco = f"CNY {it['preco_cny']:,.2f}"
            if args.brl and it["preco_brl_aprox"] is not None:
                preco += f" (~R$ {it['preco_brl_aprox']:,.2f})"
            titulo = it["titulo"]
            if len(titulo) > 82:
                titulo = titulo[:79] + "..."
            print(f"{i:>2}. {preco}")
            print(f"    {titulo}")
            print(f"    id: {it['id']}  |  {it['url_goofish']}")
            print(f"    CSSBuy: {it['url_cssbuy']}")
            if it["loja"]:
                print(f"    loja: {it['loja']}")
            print()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print(f"Erro: {e}", file=sys.stderr)
        sys.exit(1)
