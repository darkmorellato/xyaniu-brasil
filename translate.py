#!/usr/bin/env python3
"""
Tradução de termos de busca (PT/EN -> ZH, e expansão EN) para o buscador do Xianyu.

O buscador do Xianyu (via Hubbuy) responde mal a termos em inglês/português
(ex.: "fone bluetooth" 0 resultados, "camera sony" 0), mas funciona com o
equivalente em chinês ("蓝牙耳机", "索尼相机"). Aqui mapeamos categorias em
português e inglês, usamos tradução remota (com cache) como fallback para
qualquer termo fora do dicionário e geramos variações alternativas.
"""
import re
import unicodedata


def normalizar(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.lower().strip()


def tem_chines(s):
    return any("\u4e00" <= c <= "\u9fff" for c in (s or ""))


# frases de várias palavras (chaves já normalizadas, sem acento)
PHRASES = {
    "placa de video": "显卡",
    "video card": "显卡",
    "graphics card": "显卡",
    "placa mae": "主板",
    "mother board": "主板",
    "fonte de alimentacao": "电源",
    "power supply": "电源",
    "gabinete pc": "机箱",
    "pc case": "机箱",
    "water cooler": "水冷",
    "memoria ram": "内存条",
    "disco rigido": "硬盘",
    "hard drive": "硬盘",
    "ssd nvme": "固态硬盘",
    "cartao sd": "内存卡",
    "sd card": "内存卡",
    "cartao de memoria": "内存卡",
    "hub usb": "拓展坞",
    "teclado mecanico": "机械键盘",
    "mechanical keyboard": "机械键盘",
    "mouse sem fio": "无线鼠标",
    "wireless mouse": "无线鼠标",
    "fone de ouvido": "耳机",
    "fones de ouvido": "耳机",
    "fone sem fio": "蓝牙耳机",
    "fones sem fio": "蓝牙耳机",
    "fone bluetooth": "蓝牙耳机",
    "fones bluetooth": "蓝牙耳机",
    "headphone bluetooth": "蓝牙耳机",
    "wireless headphones": "蓝牙耳机",
    "wireless earbuds": "蓝牙耳机",
    "bluetooth earbuds": "蓝牙耳机",
    "fone gamer": "游戏耳机",
    "gaming headset": "游戏耳机",
    "cancelamento de ruido": "降噪",
    "noise cancelling": "降噪",
    "noise canceling": "降噪",
    "caixa de som": "音箱",
    "caixa bluetooth": "蓝牙音箱",
    "bluetooth speaker": "蓝牙音箱",
    "barra de som": "回音壁",
    "placa de som": "声卡",
    "audio interface": "声卡",
    "mesa de som": "调音台",
    "mesa digitalizadora": "数位板",
    "drawing tablet": "数位板",
    "carregador sem fio": "无线充电器",
    "wireless charger": "无线充电器",
    "carregador portatil": "充电宝",
    "power bank": "充电宝",
    "impressora 3d": "3D打印机",
    "3d printer": "3D打印机",
    "notebook gamer": "游戏本",
    "gaming laptop": "游戏本",
    "cooler de notebook": "笔记本散热器",
    "cooler para notebook": "笔记本散热器",
    "cooler notebook": "笔记本散热器",
    "laptop cooler": "笔记本散热器",
    "notebook cooler": "笔记本散热器",
    "cooling pad": "笔记本散热器",
    "base para notebook": "笔记本散热器",
    "base de notebook": "笔记本散热器",
    "suporte para notebook": "笔记本支架",
    "suporte de notebook": "笔记本支架",
    "pasta termica": "硅脂",
    "thermal paste": "硅脂",
    "cadeira gamer": "电竞椅",
    "gaming chair": "电竞椅",
    "cadeira ergonomica": "人体工学椅",
    "ergonomic chair": "人体工学椅",
    "cadeira de escritorio": "办公椅",
    "office chair": "办公椅",
    "monitor gamer": "电竞显示器",
    "gaming monitor": "电竞显示器",
    "air fryer": "空气炸锅",
    "apple watch": "苹果手表",
    "nintendo switch": "switch 游戏机",
    "steam deck": "steam deck",
    "rog ally": "rog 掌机",
    "legion go": "拯救者 掌机",
    "mac book": "苹果笔记本",
    "mac mini": "mac mini",
    "mac studio": "mac studio",
    "ipad pro": "ipad pro",
    "ipad air": "ipad air",
    "computador portatil": "笔记本",
    "console portatil": "掌机",
    "handheld console": "掌机",
    "maquina de lavar": "洗衣机",
    "maquina fotografica": "相机",
    "camera mirrorless": "微单",
    "camera digital": "数码相机",
    "digital camera": "数码相机",
    "camera instantanea": "拍立得",
    "instant camera": "拍立得",
    "camera de acao": "运动相机",
    "action camera": "运动相机",
    "action figure": "手办",
    "video game": "游戏机",
    "patinete eletrico": "电动滑板车",
    "electric scooter": "电动滑板车",
    "bicicleta eletrica": "电动车",
    "electric bike": "电动车",
    "road bike": "公路车",
    "mountain bike": "山地车",
    "personal shopper": "代购 现货",
    "escova de dentes": "牙刷",
    "corte de cabelo": "理发器",
    "secador de cabelo": "吹风机",
    "hair dryer": "吹风机",
    "purificador de ar": "空气净化器",
    "air purifier": "空气净化器",
    "robo aspirador": "扫地机器人",
    "robot vacuum": "扫地机器人",
    "aspirador sem fio": "无线吸尘器",
    "cordless vacuum": "无线吸尘器",
    "cafeteira expresso": "咖啡机",
    "espresso machine": "咖啡机",
    "coffee maker": "咖啡机",
    "maquina de cafe": "咖啡机",
    "ar condicionado": "空调",
    "guarda chuva": "雨伞",
    "oculos de sol": "太阳镜",
    "teclado musical": "电子琴",
    "guitarra eletrica": "电吉他",
    "electric guitar": "电吉他",
    "piano digital": "电钢琴",
    "digital piano": "电钢琴",
    "jaqueta de couro": "皮衣",
    "leather jacket": "皮衣",
    "bolsa de couro": "皮包",
    "leather bag": "皮包",
    "tenis de corrida": "跑鞋",
    "running shoes": "跑鞋",
    "relogio automatico": "机械表",
    "automatic watch": "机械表",
    "relogio mecanico": "机械表",
    "mechanical watch": "机械表",
    "relogio inteligente": "智能手表",
    "smart watch": "智能手表",
    "pulseira inteligente": "手环",
    "smart band": "手环",
    "anel inteligente": "智能戒指",
    "smart ring": "智能戒指",
    "celular dobravel": "折叠屏",
    "foldable phone": "折叠屏",
    "versao global": "国际版",
    "global version": "国际版",
    "versao chinesa": "国行",
    "garrafa termica": "保温杯",
    "new balance": "新百伦",
    "north face": "北面",
    "louis vuitton": "路易威登",
    "bambu lab": "拓竹",
    "meta quest": "quest vr",
    "sem fio": "无线",
    "com fio": "有线",
    "novo lacrado": "全新未拆",
    "brand new": "全新",
}

# palavras soltas (chaves normalizadas)
WORDS = {
    # eletrônicos / informática
    "celular": "手机", "telefone": "手机", "smartphone": "手机", "phone": "手机", "telemovel": "手机",
    "dobravel": "折叠屏", "foldable": "折叠屏",
    "notebook": "笔记本", "laptop": "笔记本", "computador": "电脑", "computer": "电脑", "pc": "电脑",
    "gpu": "显卡", "processador": "处理器", "cpu": "处理器", "memoria": "内存", "ram": "内存",
    "motherboard": "主板", "ssd": "固态硬盘", "nvme": "固态硬盘",
    "cooler": "散热器", "fonte": "电源", "gabinete": "机箱",
    "monitor": "显示器", "teclado": "键盘", "keyboard": "键盘", "mouse": "鼠标", "mousepad": "鼠标垫",
    "roteador": "路由器", "router": "路由器", "projetor": "投影仪", "projector": "投影仪",
    "impressora": "打印机", "printer": "打印机", "pendrive": "u盘",
    "fone": "耳机", "fones": "耳机", "headphone": "耳机", "headphones": "耳机", "headset": "耳机",
    "earphone": "耳机", "earphones": "耳机", "earbuds": "耳机", "earbud": "耳机", "auricular": "耳机",
    "speaker": "音箱", "soundbar": "回音壁", "microfone": "麦克风", "microphone": "麦克风", "mic": "麦克风",
    "webcam": "摄像头", "amplificador": "功放", "amplifier": "功放", "vitrola": "黑胶唱片机", "turntable": "黑胶唱片机",
    "camera": "相机", "camara": "相机", "mirrorless": "微单", "lente": "镜头", "lentes": "镜头", "lens": "镜头",
    "tripe": "三脚架", "tripod": "三脚架", "gimbal": "稳定器", "estabilizador": "稳定器",
    "drone": "无人机", "tablet": "平板", "kindle": "kindle",
    "console": "游戏机", "videogame": "游戏机", "controle": "手柄",
    "controller": "手柄", "joystick": "手柄", "jogo": "游戏", "jogos": "游戏",
    "game": "游戏", "games": "游戏",
    "carregador": "充电器", "charger": "充电器", "bateria": "电池", "battery": "电池",
    "cabo": "数据线", "cable": "数据线",
    "capa": "保护壳", "capinha": "保护壳", "pelicula": "贴膜", "suporte": "支架",
    "adaptador": "转接头", "adapter": "转接头",
    "smartwatch": "智能手表", "relogio": "手表", "watch": "手表",
    "oculos": "眼镜", "glasses": "眼镜", "sunglasses": "太阳镜",
    # qualificadores úteis
    "wireless": "无线", "portatil": "便携", "portable": "便携",
    "mecanico": "机械", "mecanica": "机械", "mechanical": "机械",
    "ergonomico": "人体工学", "ergonomica": "人体工学", "ergonomic": "人体工学",
    "lacrado": "全新未拆", "sealed": "未拆封", "desbloqueado": "无锁", "unlocked": "无锁",
    "novo": "全新", "usado": "二手", "used": "二手", "seminovo": "二手",
    "internacional": "国际版", "international": "国际版",
    "couro": "真皮", "leather": "真皮", "titanio": "钛金属", "titanium": "钛金属",
    # moda
    "tenis": "运动鞋", "sapato": "鞋", "sapatos": "鞋", "shoe": "鞋", "shoes": "鞋",
    "sneaker": "运动鞋", "sneakers": "运动鞋", "sandalia": "凉鞋", "bota": "靴子", "boots": "靴子",
    "camiseta": "短袖", "tshirt": "短袖", "shirt": "衬衫", "camisa": "衬衫",
    "jaqueta": "外套", "jacket": "外套", "casaco": "外套", "coat": "外套",
    "moletom": "卫衣", "hoodie": "卫衣", "sweater": "毛衣", "sueter": "毛衣",
    "calca": "裤子", "pants": "裤子", "jeans": "牛仔裤", "bermuda": "短裤", "shorts": "短裤",
    "vestido": "连衣裙", "dress": "连衣裙",
    "mochila": "双肩包", "backpack": "双肩包", "bolsa": "包", "bag": "包",
    "carteira": "钱包", "wallet": "钱包", "cinto": "腰带", "belt": "腰带",
    "bone": "帽子", "chapeu": "帽子", "cap": "帽子", "hat": "帽子",
    "meia": "袜子", "cueca": "内裤", "terno": "西装", "capacete": "头盔", "helmet": "头盔",
    # casa / ferramentas
    "cadeira": "椅子", "chair": "椅子", "mesa": "桌子", "desk": "桌子", "table": "桌子",
    "sofa": "沙发", "cama": "床", "bed": "床",
    "armario": "柜子", "estante": "置物架", "luminaria": "台灯", "lamp": "台灯", "tapete": "地毯",
    "geladeira": "冰箱", "fridge": "冰箱", "microondas": "微波炉", "televisao": "电视", "tv": "电视",
    "aspirador": "吸尘器", "vacuum": "吸尘器", "umidificador": "加湿器", "humidifier": "加湿器",
    "cafeteira": "咖啡机", "fritadeira": "空气炸锅",
    "liquidificador": "搅拌机", "ventilador": "风扇", "fan": "风扇",
    "ferramenta": "工具", "tool": "工具", "furadeira": "电钻", "drill": "电钻",
    "parafusadeira": "电动螺丝刀", "panela": "锅", "faca": "刀", "knife": "刀",
    "prato": "盘子", "caneca": "杯子", "mug": "杯子",
    # esporte / lazer / música
    "bicicleta": "自行车", "bike": "自行车", "skate": "滑板", "skateboard": "滑板",
    "patinete": "滑板车", "scooter": "滑板车",
    "bola": "球", "raquete": "球拍", "halter": "哑铃", "academia": "健身",
    "barraca": "帐篷", "tent": "帐篷", "pesca": "钓鱼", "fishing": "钓鱼",
    "violao": "吉他", "guitarra": "吉他", "guitar": "吉他", "sintetizador": "合成器", "synthesizer": "合成器",
    "vinil": "黑胶唱片", "vinyl": "黑胶唱片",
    "livro": "书", "livros": "书", "book": "书", "books": "书",
    "brinquedo": "玩具", "toy": "玩具", "toys": "玩具",
    "boneco": "手办", "figura": "手办", "figure": "手办", "miniatura": "模型", "diecast": "合金模型",
    "lego": "乐高", "pokemon": "宝可梦", "gundam": "高达",
    # beleza / diversos
    "perfume": "香水", "fragrance": "香水", "maquiagem": "化妆品", "cosmetico": "化妆品",
    "shampoo": "洗发水", "secador": "吹风机", "barbeador": "剃须刀", "shaver": "剃须刀",
    "cabelo": "头发", "mala": "行李箱", "malas": "行李箱", "luggage": "行李箱", "suitcase": "行李箱",
    "joia": "首饰", "jewelry": "首饰", "anel": "戒指", "ring": "戒指", "colar": "项链", "necklace": "项链",
    "daigou": "代购 现货",
    # marcas / linhas de produto
    "macbook": "苹果笔记本", "mac": "苹果电脑", "imac": "苹果电脑",
    "airpods": "苹果耳机", "ipad": "苹果平板", "apple": "苹果",
    "samsung": "三星", "galaxy": "三星", "xiaomi": "小米", "redmi": "红米",
    "huawei": "华为", "honor": "荣耀", "lenovo": "联想", "thinkpad": "联想",
    "asus": "华硕", "msi": "微星", "acer": "宏碁", "dell": "戴尔", "hp": "惠普",
    "alienware": "外星人", "nvidia": "英伟达", "geforce": "英伟达", "intel": "英特尔",
    "corsair": "海盗船", "steelseries": "赛睿",
    "canon": "佳能", "nikon": "尼康", "sony": "索尼",
    "fujifilm": "富士", "fuji": "富士", "leica": "徕卡", "ricoh": "理光",
    "olympus": "奥林巴斯", "panasonic": "松下", "lumix": "松下", "sigma": "适马", "tamron": "腾龙",
    "dji": "大疆", "insta360": "影石", "garmin": "佳明",
    "dyson": "戴森", "roborock": "石头", "dreame": "追觅", "bambulab": "拓竹", "bambu": "拓竹",
    "logitech": "罗技", "razer": "雷蛇", "anker": "安克", "ugreen": "绿联", "baseus": "倍思",
    "llano": "绿巨能", "绿巨能": "绿巨能",
    "bose": "博士", "sennheiser": "森海塞尔", "marshall": "马歇尔", "shure": "舒尔",
    "microsoft": "微软", "google": "谷歌", "pixel": "谷歌",
    "nintendo": "任天堂", "xbox": "xbox", "playstation": "游戏机", "iphone": "iphone",
    "oneplus": "一加", "oppo": "oppo", "vivo": "vivo", "realme": "真我", "meizu": "魅族",
    "seiko": "精工", "casio": "卡西欧", "citizen": "西铁城",
    "rolex": "劳力士", "omega": "欧米茄", "tissot": "天梭",
    "nike": "耐克", "adidas": "阿迪达斯", "asics": "亚瑟士", "salomon": "萨洛蒙",
    "puma": "彪马", "vans": "万斯", "converse": "匡威",
    "patagonia": "巴塔哥尼亚", "arcteryx": "始祖鸟", "uniqlo": "优衣库",
    "coach": "蔻驰", "gucci": "古驰", "prada": "普拉达", "hermes": "爱马仕", "chanel": "香奈儿",
    "bandai": "万代",
}

ZH_BRANDS = {
    "索尼", "三星", "小米", "华为", "荣耀", "联想", "华硕", "微星", "宏碁", "戴尔", "惠普",
    "外星人", "英伟达", "英特尔", "海盗船", "赛睿", "佳能", "尼康", "富士", "徕卡", "理光",
    "奥林巴斯", "松下", "适马", "腾龙", "大疆", "影石", "佳明", "苹果", "戴森", "石头",
    "追觅", "拓竹", "罗技", "雷蛇", "安克", "绿联", "倍思", "博士", "森海塞尔", "马歇尔",
    "舒尔", "微软", "谷歌", "一加", "红米", "魅族", "任天堂", "真我", "精工", "卡西欧",
    "西铁城", "劳力士", "欧米茄", "天梭", "耐克", "阿迪达斯", "新百伦", "亚瑟士", "萨洛蒙",
    "彪马", "万斯", "匡威", "巴塔哥尼亚", "始祖鸟", "北面", "优衣库", "蔻驰", "古驰",
    "路易威登", "普拉达", "爱马仕", "香奈儿", "万代", "oppo", "vivo", "绿巨能",
}

# Quando o usuario busca só marca + modelo (ex.: "llano v12"), o Xianyu costuma
# indexar o titulo com o tipo do produto junto ("绿巨能llano V12 散热器").
# Estas pistas adicionam o tipo do produto aos candidatos de busca.
BRAND_CONTEXT = {
    "绿巨能": "散热器",
    "llano": "散热器",
    "戴森": "吸尘器",
    "dyson": "吸尘器",
    "dreame": "吸尘器",
    "roborock": "扫地机器人",
    "bambulab": "3d打印机",
    "bambu": "3d打印机",
    "拓竹": "3d打印机",
}

# tokens em letras latinas que já são entendidos pelo Xianyu e NÃO devem disparar tradução remota
KEEP_LATIN = {
    "rtx", "gtx", "rx", "ssd", "nvme", "hdd", "ddr", "ram", "usb", "hdmi", "wifi", "nfc",
    "gps", "esim", "oled", "amoled", "lcd", "ips", "hdr", "anc", "tws", "dac", "amp", "fps",
    "pro", "max", "ultra", "plus", "mini", "air", "lite", "se", "fe", "ti", "super", "oc",
    "xl", "xxl", "ps", "xbox", "switch", "steam", "deck", "rog", "ally", "legion",
    "iphone", "ipad", "mac", "imac", "macbook", "airpods", "pixel", "galaxy", "magic",
    "mate", "pura", "fold", "flip", "note", "tab", "pad", "dunk", "jordan", "yeezy",
    "kindle", "gopro", "jbl", "bose", "shure", "keychron", "iqoo", "poco", "nothing",
    "oppo", "vivo", "asus", "msi", "acer", "dell", "hp", "amd", "intel", "nvidia",
    "corsair", "sony", "nike", "adidas", "lego", "canon", "nikon", "fuji", "leica",
    "dji", "dyson", "zara", "oem", "diy", "rgb", "itx", "atx", "matx", "pc", "tv",
    "cd", "lp", "uk", "us", "eu", "hk", "jp", "cn", "global", "studio", "core", "ryzen",
    "snapdragon", "dimensity", "go", "vr", "ar", "raw", "pdf", "usb", "type", "esim",
    "g-shock", "gshock", "airmax", "ultraboost", "samba", "gazelle", "stan", "smith",
    "vaporfly", "thinkpad", "ideapad", "yoga", "zenbook", "vivobook", "tuf", "strix",
    "omen", "xps", "latitude", "precision", "surface", "quest", "pico", "steamdeck",
    "playstation", "dualshock", "dualsense", "joycon", "wii", "nds", "psp", "psv",
    "kindle", "boox", "remarkable", "wacom", "huion", "xp", "pen", "bambu",
    "honor", "xiaomi", "redmi", "huawei", "samsung", "oneplus", "realme", "meizu",
    "daigou", "edp", "edt", "spf",
}

STOPWORDS = {
    "de", "da", "do", "das", "dos", "com", "para", "pra", "pro", "em", "no", "na",
    "e", "ou", "um", "uma", "uns", "umas", "o", "a", "os", "as", "the", "and",
    "for", "with", "of", "in", "on", "to", "by", "from", "at", "sem",
}

PT_MARKERS = {
    "de", "da", "do", "das", "dos", "com", "sem", "para", "pra", "pro", "em", "no", "na",
    "um", "uma", "uns", "umas", "ou", "novo", "nova", "usado", "usada", "seminovo",
    "lacrado", "preto", "preta", "branco", "branca", "azul", "verde", "vermelho",
    "placa", "fone", "fones", "celular", "relogio", "oculos", "tenis", "cadeira",
    "mesa", "teclado", "camera", "maquina", "bolsa", "mochila", "jaqueta", "casaco",
    "sapato", "sapatos", "brinquedo", "carregador", "controle", "jogo", "jogos",
    "livro", "livros", "lente", "bicicleta", "patinete", "cafeteira", "aspirador",
    "geladeira", "impressora", "projetor", "roteador", "gabinete", "fonte", "memoria",
    "processador", "bateria", "capa", "capinha", "pelicula", "suporte", "adaptador",
    "mecanico", "ergonomico", "portatil", "dobravel", "desbloqueado", "couro",
    "eletrico", "eletrica", "sem fio", "com fio", "versao", "original", "barato",
}


def _aplicar_phrases(texto):
    for ph in sorted(PHRASES.keys(), key=len, reverse=True):
        padrao = r"(?<![a-z0-9])" + re.escape(ph) + r"(?![a-z0-9])"
        texto = re.sub(padrao, " " + PHRASES[ph] + " ", texto)
    return texto


def _extrair_termos(original, traduzida):
    norm = normalizar(original)
    termos = []
    for tok in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", (traduzida or "").lower()):
        if (tem_chines(tok) or len(tok) >= 2) and tok not in STOPWORDS:
            termos.append(tok)
    for t in re.findall(r"[a-z0-9]+", norm):
        if len(t) >= 2 and t not in STOPWORDS and t not in termos:
            termos.append(t)
    vistos = set()
    return [t for t in termos if not (t in vistos or vistos.add(t))]


def parece_portugues(q):
    """Heurística simples para saber se vale gerar variante em inglês ao ampliar."""
    raw = q or ""
    if tem_chines(raw):
        return False
    if any(ch in "áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ" for ch in raw):
        return True
    norm = normalizar(raw)
    toks = set(re.findall(r"[a-z]+", norm))
    return bool(toks & PT_MARKERS)


def precisa_traducao_remota(original, traduzida):
    """True quando sobraram palavras latinas comuns fora do dicionário e de KEEP_LATIN."""
    if not (original or "").strip() or tem_chines(original):
        return False
    for tok in re.findall(r"[a-z]+", normalizar(traduzida)):
        if len(tok) < 3:
            continue
        if tok in STOPWORDS or tok in KEEP_LATIN:
            continue
        # ignora prefixos/palavras já convertidas ou que existem apenas junto de dígitos no original
        if re.search(rf"\b{re.escape(tok)}\d|\d{re.escape(tok)}\b", normalizar(original)):
            continue
        return True
    return False


def _normalizar_unidades(texto):
    """Normaliza '32 gb' -> '32G', '1 tb' -> '1TB', '4800 mhz' -> '4800'."""
    t = re.sub(
        r"\b(\d+)\s*\+\s*(\d+)\s*(tb|gb|t|g)\b",
        lambda m: f"{m.group(1)}+{m.group(2)}{m.group(3).upper()}",
        texto or "",
        flags=re.I,
    )
    t = re.sub(
        r"\b(\d{1,4})\s+(tb|gb)\b",
        lambda m: f"{m.group(1)}{m.group(2).upper()}",
        t,
        flags=re.I,
    )
    t = re.sub(r"\b(\d{4})\s*(?:mhz|mt/s|mts)\b", r"\1", t, flags=re.I)
    return t


def _ram_variantes(original):
    """Para buscas de memoria RAM (DDR3/4/5), gera termos que realmente retornam no Xianyu."""
    norm = _normalizar_unidades(normalizar(original))
    m_ddr = re.search(r"\b(ddr[345])\b", norm, re.I)
    if not m_ddr:
        return []
    gen = m_ddr.group(1).upper()
    m_freq = re.search(r"\b(\d{4})\b", norm)
    freq = m_freq.group(1) if m_freq else ""
    m_cap = re.search(r"\b(\d{1,3})\s*(?:gb|g)\b", norm, re.I)
    cap_n = int(m_cap.group(1)) if m_cap else 0
    base = " ".join(x for x in (gen, freq) if x)
    out = []
    if cap_n:
        _add_unico(out, f"{base} {cap_n}G")
        _add_unico(out, f"{base} {cap_n}GB")
        if cap_n in (16, 32, 64):
            _add_unico(out, f"{base} {cap_n // 2}*2")
        _add_unico(out, f"{base} {cap_n}G 拆机")
        _add_unico(out, f"{base} {cap_n}G 全新")
        _add_unico(out, f"{base} {cap_n}G 台式机")
        _add_unico(out, f"{base} {cap_n}G 笔记本")
    else:
        _add_unico(out, base)
        _add_unico(out, f"{base} 拆机")
        _add_unico(out, f"{base} 全新")
    return out


def _gpu_laptop_variantes(original):
    """Para buscas de notebook/laptop com GPU (ex.: 'laptop rtx4090'), prioriza os formatos
    com mais anuncios no Xianyu ('4090 笔记本' tem >2x mais que '笔记本 rtx4090')."""
    norm = _normalizar_unidades(normalizar(original))
    if not re.search(r"\b(?:laptop|notebook|gaming\s*laptop|笔记本|游戏本)\b", norm, re.I):
        return []
    m_gpu = re.search(r"\b(rtx|gtx)?\s*([2345]0[56789]0(?:\s*ti)?)\b", norm, re.I)
    if not m_gpu:
        return []
    prefixo = (m_gpu.group(1) or "rtx").upper()
    modelo = re.sub(r"\s+", "", m_gpu.group(2)).upper()
    out = []
    _add_unico(out, f"{modelo} 笔记本")
    _add_unico(out, f"{modelo} 游戏本")
    _add_unico(out, f"{prefixo}{modelo} 笔记本")
    _add_unico(out, f"{prefixo}{modelo} 游戏本")
    _add_unico(out, f"{prefixo} {modelo} 笔记本")
    return out


def traduzir(q):
    """Retorna (consulta_traduzida, termos_para_destaque) — offline/instantâneo."""
    original = (q or "").strip()
    norm = _normalizar_unidades(normalizar(original))
    ram_vars = _ram_variantes(original)
    if ram_vars:
        # No Xianyu/Hubbuy, "内存 ddr5 4800 32 gb" zera; "DDR5 4800 32G" retorna dezenas de milhares
        return ram_vars[0], _extrair_termos(original, ram_vars[0])
    gpu_vars = _gpu_laptop_variantes(original)
    if gpu_vars:
        return gpu_vars[0], _extrair_termos(original, " ".join(gpu_vars[:3]))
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
            if tem_chines(zh):
                termos.append(zh)
        else:
            saida.append(w)
            if len(w) >= 2:
                termos.append(w)

    for t in re.findall(r"[a-z0-9]+", norm):
        if len(t) >= 2 and t not in STOPWORDS and t not in termos:
            termos.append(t)

    consulta = " ".join(saida)
    vistos = set()
    termos = [t for t in termos if not (t in vistos or vistos.add(t))]
    return consulta, termos


def _add_unico(lista, valor):
    x = " ".join((valor or "").split())
    if x and x.lower() not in {c.lower() for c in lista}:
        lista.append(x)


def candidatos(q):
    """Consultas candidatas offline em ordem de preferência (traduzida + alternativas)."""
    original = (q or "").strip()
    ram_vars = _ram_variantes(original)
    if ram_vars:
        termos = _extrair_termos(original, " ".join(ram_vars[:3]))
        cands = list(ram_vars)
        _add_unico(cands, original)
        return cands, termos
    gpu_vars = _gpu_laptop_variantes(original)
    if gpu_vars:
        termos = _extrair_termos(original, " ".join(gpu_vars[:3]))
        cands = list(gpu_vars)
        _add_unico(cands, original)
        return cands, termos

    traduzida, termos = traduzir(original)

    cands = []
    _add_unico(cands, traduzida)
    if traduzida.lower() != original.lower():
        _add_unico(cands, original)

    toks = traduzida.split()
    for i, t in enumerate(toks):
        if t in ZH_BRANDS and len(toks) > 1:
            resto = toks[:i] + toks[i + 1 :]
            _add_unico(cands, " ".join([t] + resto))
            _add_unico(cands, t + "".join(resto))
            ctx = BRAND_CONTEXT.get(t) or BRAND_CONTEXT.get(t.lower())
            if ctx and ctx not in traduzida:
                _add_unico(cands, f"{t}{''.join(resto)} {ctx}")
                _add_unico(cands, f"{t} {''.join(resto)} {ctx}")
                _add_unico(cands, f"{original} {ctx}")
            break

    _add_unico(cands, original)
    # marca em latin + contexto chines (ex.: "llano v12" -> "llano v12 散热器")
    orig_norm = normalizar(original)
    for w in re.findall(r"[a-z0-9]+", orig_norm):
        ctx = BRAND_CONTEXT.get(w)
        if ctx and not tem_chines(original) and ctx not in original:
            _add_unico(cands, f"{original} {ctx}")
            break
    return cands, termos


def candidatos_ampliados(q, tradutor_fn=None, ampliar=False, idioma="auto"):
    """
    Expande consultas para PT/EN/ZH.
    Quando `tradutor_fn(texto, de, para)` é fornecido:
      - traduz para zh-CN se o dicionário local deixou palavras sem tradução
        (ou se `idioma` for explicitamente "pt" ou "en");
      - quando `ampliar=True` e o termo parece português, também gera variante em inglês
        (útil para anúncios chineses que misturam inglês, como "leather jacket", "wireless mouse").
    Retorna dict: {cands, termos, traducao_remota, traducao_en, traduzida_zh}.
    """
    original = (q or "").strip()
    ram_vars = _ram_variantes(original)
    if ram_vars:
        return {
            "cands": ram_vars + ([original] if original.lower() not in {c.lower() for c in ram_vars} else []),
            "termos": _extrair_termos(original, " ".join(ram_vars[:3])),
            "traducao_remota": False,
            "traducao_en": None,
            "traduzida_zh": ram_vars[0] if ram_vars[0].lower() != original.lower() else None,
        }
    gpu_vars = _gpu_laptop_variantes(original)
    if gpu_vars:
        return {
            "cands": gpu_vars + ([original] if original.lower() not in {c.lower() for c in gpu_vars} else []),
            "termos": _extrair_termos(original, " ".join(gpu_vars[:3])),
            "traducao_remota": False,
            "traducao_en": None,
            "traduzida_zh": gpu_vars[0] if gpu_vars[0].lower() != original.lower() else None,
        }
    dict_cands, termos = candidatos(original)
    dict_primaria = dict_cands[0] if dict_cands else original

    remota_zh = None
    traducao_en = None
    traducao_remota = False

    if tradutor_fn and original and not tem_chines(original):
        forcar = idioma in ("pt", "en")
        de_zh = idioma if forcar else "auto"
        if forcar or precisa_traducao_remota(original, dict_primaria):
            try:
                res = (tradutor_fn(original, de_zh, "zh-CN") or "").strip()
                if res and tem_chines(res) and res.lower() != original.lower():
                    remota_zh = res
                    traducao_remota = True
            except Exception:  # noqa: BLE001
                pass

        if ampliar and (idioma == "pt" or (idioma == "auto" and parece_portugues(original))):
            try:
                res_en = (tradutor_fn(original, "pt", "en") or "").strip()
                if res_en and res_en.lower() != original.lower() and not tem_chines(res_en):
                    traducao_en = res_en
            except Exception:  # noqa: BLE001
                pass

    cands = []
    # Se o dicionário local traduziu tudo (sem palavras sobrando), ele costuma ter
    # jargão mais exato do Xianyu ("蓝牙耳机", "显卡"); caso contrário, a tradução
    # remota vem primeiro para não mandar palavras soltas em PT/EN ao Hubbuy.
    if remota_zh and precisa_traducao_remota(original, dict_primaria):
        _add_unico(cands, remota_zh)
        for c in dict_cands:
            _add_unico(cands, c)
    else:
        for c in dict_cands:
            _add_unico(cands, c)
        if remota_zh:
            _add_unico(cands, remota_zh)

    if traducao_en:
        _add_unico(cands, traducao_en)
    _add_unico(cands, original)

    for extra_txt in (remota_zh, traducao_en):
        if extra_txt:
            for t in _extrair_termos(original, extra_txt):
                if t not in termos:
                    termos.append(t)

    return {
        "cands": cands,
        "termos": termos,
        "traducao_remota": traducao_remota,
        "traducao_en": traducao_en,
        "traduzida_zh": remota_zh if (remota_zh and cands and cands[0] == remota_zh) else (
            dict_primaria if dict_primaria.lower() != original.lower() else remota_zh
        ),
    }
