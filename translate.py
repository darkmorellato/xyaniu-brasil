#!/usr/bin/env python3
"""
Tradução de termos de busca (PT/EN -> ZH) para o buscador do Xianyu.

O buscador do Xianyu (via Hubbuy) responde mal a termos em inglês/português
(ex.: "fone bluetooth" 0 resultados, "camera sony" 0), mas funciona com o
equivalente em chinês ("蓝牙耳机", "索尼相机"). Aqui mapeamos categorias e
geramos algumas ordens alternativas (marca antes/depois) como candidatas.
"""
import re
import unicodedata


def normalizar(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.lower().strip()


# frases de várias palavras (chaves já normalizadas, sem acento)
PHRASES = {
    "placa de video": "显卡",
    "video card": "显卡",
    "fone de ouvido": "耳机",
    "fones de ouvido": "耳机",
    "fone bluetooth": "蓝牙耳机",
    "fones bluetooth": "蓝牙耳机",
    "headphone bluetooth": "蓝牙耳机",
    "caixa de som": "音箱",
    "air fryer": "空气炸锅",
    "apple watch": "苹果手表",
    "nintendo switch": "switch 游戏机",
    "mac book": "苹果笔记本",
    "computador portatil": "笔记本",
    "maquina de lavar": "洗衣机",
    "maquina fotografica": "相机",
    "action figure": "手办",
    "video game": "游戏机",
    "patinete eletrico": "电动滑板车",
    "bicicleta eletrica": "电动车",
    "personal shopper": "代购 现货",
    "escova de dentes": "牙刷",
    "corte de cabelo": "理发器",
    "purificador de ar": "空气净化器",
    "cafeteira expresso": "咖啡机",
    "mesa de som": "音箱",
}

# palavras soltas (chaves normalizadas)
WORDS = {
    # eletrônicos
    "celular": "手机", "telefone": "手机", "smartphone": "手机", "telemovel": "手机",
    "notebook": "笔记本", "laptop": "笔记本", "computador": "电脑", "pc": "电脑",
    "gpu": "显卡", "processador": "处理器", "cpu": "处理器", "memoria": "内存",
    "monitor": "显示器", "teclado": "键盘", "mouse": "鼠标", "mousepad": "鼠标垫",
    "fone": "耳机", "fones": "耳机", "headphone": "耳机", "headphones": "耳机",
    "earphone": "耳机", "earphones": "耳机", "earbuds": "耳机", "auricular": "耳机",
    "speaker": "音箱", "microfone": "麦克风", "webcam": "摄像头",
    "camera": "相机", "camara": "相机", "lente": "镜头", "lentes": "镜头",
    "drone": "无人机", "tablet": "平板", "kindle": "kindle",
    "console": "游戏机", "videogame": "游戏机", "controle": "手柄",
    "controller": "手柄", "joystick": "手柄", "jogo": "游戏", "jogos": "游戏",
    "game": "游戏", "games": "游戏",
    "carregador": "充电器", "bateria": "电池", "capa": "保护壳", "capinha": "保护壳",
    "pelicula": "贴膜", "suporte": "支架", "adaptador": "转接头",
    "smartwatch": "智能手表", "relogio": "手表", "watch": "手表",
    "oculos": "眼镜", "sunglasses": "太阳镜", "fone sem fio": "蓝牙耳机",
    # moda
    "tenis": "运动鞋", "sapato": "鞋", "sapatos": "鞋", "shoe": "鞋", "shoes": "鞋",
    "sneaker": "运动鞋", "sneakers": "运动鞋", "sandalia": "凉鞋", "bota": "靴子",
    "camiseta": "短袖", "camisa": "衬衫", "jaqueta": "外套", "casaco": "外套",
    "moletom": "卫衣", "calca": "裤子", "bermuda": "短裤", "vestido": "连衣裙",
    "mochila": "双肩包", "backpack": "双肩包", "bolsa": "包", "bag": "包",
    "carteira": "钱包", "cinto": "腰带", "bone": "帽子", "chapeu": "帽子",
    "meia": "袜子", "cueca": "内裤", "terno": "西装",
    # casa / ferramentas
    "cadeira": "椅子", "mesa": "桌子", "sofa": "沙发", "cama": "床",
    "armario": "柜子", "estante": "置物架", "luminaria": "台灯", "tapete": "地毯",
    "geladeira": "冰箱", "microondas": "微波炉", "televisao": "电视", "tv": "电视",
    "aspirador": "吸尘器", "cafeteira": "咖啡机", "fritadeira": "空气炸锅",
    "liquidificador": "搅拌机", "ventilador": "风扇", "ar condicionado": "空调",
    "ferramenta": "工具", "furadeira": "电钻", "parafusadeira": "电动螺丝刀",
    "panela": "锅", "faca": "刀", "prato": "盘子", "caneca": "杯子",
    # esporte / lazer
    "bicicleta": "自行车", "bike": "自行车", "skate": "滑板", "patinete": "滑板车",
    "bola": "球", "raquete": "球拍", "halter": "哑铃", "academia": "健身",
    "barraca": "帐篷", "pesca": "钓鱼", "violao": "吉他", "guitarra": "吉他",
    "teclado musical": "电子琴", "livro": "书", "livros": "书", "book": "书",
    "brinquedo": "玩具", "toy": "玩具", "boneco": "手办", "figura": "手办",
    "lego": "乐高",
    # beleza / diversos
    "perfume": "香水", "maquiagem": "化妆品", "cosmetico": "化妆品",
    "shampoo": "洗发水", "secador": "吹风机", "cabelo": "头发",
    "mala": "行李箱", "malas": "行李箱", "guarda chuva": "雨伞",
    "oculos de sol": "太阳镜", "joia": "首饰", "anel": "戒指", "colar": "项链",
    "daigou": "代购 现货",
    # marcas / linhas de produto
    "macbook": "苹果笔记本", "mac": "苹果电脑", "imac": "苹果电脑",
    "airpods": "苹果耳机", "ipad": "苹果平板",
    "samsung": "三星", "galaxy": "三星", "xiaomi": "小米", "redmi": "红米",
    "huawei": "华为", "lenovo": "联想", "thinkpad": "联想", "asus": "华硕",
    "msi": "微星", "canon": "佳能", "nikon": "尼康", "dji": "大疆",
    "dyson": "戴森", "logitech": "罗技", "razer": "雷蛇", "microsoft": "微软",
    "google": "谷歌", "pixel": "谷歌", "nintendo": "任天堂", "xbox": "xbox",
    "playstation": "游戏机", "iphone": "iphone", "sony": "索尼",
    "oneplus": "一加", "oppo": "oppo", "vivo": "vivo", "realme": "真我",
}

ZH_BRANDS = {
    "索尼", "三星", "小米", "华为", "联想", "华硕", "微星", "佳能", "尼康",
    "大疆", "苹果", "戴森", "罗技", "雷蛇", "微软", "谷歌", "一加", "红米",
    "任天堂", "真我", "oppo", "vivo",
}


STOPWORDS = {
    "de", "da", "do", "das", "dos", "com", "para", "pra", "pro", "em", "no", "na",
    "e", "ou", "um", "uma", "uns", "umas", "o", "a", "os", "as", "the", "and",
    "for", "with", "of", "in", "on", "to",
}


def _aplicar_phrases(texto):
    for ph in sorted(PHRASES.keys(), key=len, reverse=True):
        padrao = r"(?<![a-z0-9])" + re.escape(ph) + r"(?![a-z0-9])"
        texto = re.sub(padrao, " " + PHRASES[ph] + " ", texto)
    return texto


def traduzir(q):
    """Retorna (consulta_traduzida, termos_para_destaque)."""
    original = (q or "").strip()
    norm = normalizar(original)
    # tons/acentos removidos podem quebrar correspondência; trabalha no normalizado
    subst = _aplicar_phrases(norm)
    palavras = subst.split()

    saida = []
    termos = []
    for w in palavras:
        if w in STOPWORDS:
            continue
        zh = WORDS.get(w)
        if zh:
            saida.append(zh)
            if any("\u4e00" <= c <= "\u9fff" for c in zh):
                termos.append(zh)
        else:
            saida.append(w)
            if len(w) >= 2:
                termos.append(w)

    # mantém também tokens do original normalizado (para destaque no frontend)
    for t in re.findall(r"[a-z0-9]+", norm):
        if len(t) >= 2 and t not in STOPWORDS and t not in termos:
            termos.append(t)

    consulta = " ".join(saida)
    # remove duplicadas preservando ordem
    vistos = set()
    termos = [t for t in termos if not (t in vistos or vistos.add(t))]
    return consulta, termos


def candidatos(q):
    """Consultas candidatas em ordem de preferência (traduzida + alternativas)."""
    original = (q or "").strip()
    traduzida, termos = traduzir(original)

    cands = []

    def add(x):
        x = " ".join((x or "").split())
        if x and x.lower() not in {c.lower() for c in cands}:
            cands.append(x)

    add(traduzida)
    if traduzida.lower() != original.lower():
        add(original)

    # se a traduzida tem marca chinesa + produto, tenta marca na frente/colada
    toks = traduzida.split()
    for i, t in enumerate(toks):
        if t in ZH_BRANDS and len(toks) > 1:
            resto = toks[:i] + toks[i + 1 :]
            add(" ".join([t] + resto))
            add(t + "".join(resto))
            break

    add(original)
    return cands, termos
