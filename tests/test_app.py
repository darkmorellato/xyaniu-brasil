"""Testes offline (sem rede): python3 -m unittest discover -s tests"""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.environ["GOOFISH_COOKIES"] = "cna=teste"  # nunca usa cookies reais
os.environ.setdefault("GOOFISH_SEARCH_CACHE", "/tmp/goofish_br_test_search_cache.json")
os.environ.setdefault("GOOFISH_WATCHLIST", "/tmp/goofish_br_test_watchlist.json")
os.environ.setdefault("GOOFISH_WATCH_ALERTS", "/tmp/goofish_br_test_watch_alerts.json")
os.environ.setdefault("GOOFISH_SELLER_CATALOG", "/tmp/goofish_br_test_seller_catalog.json")
os.environ["GOOFISH_CSSBUY_SESSION"] = "/tmp/goofish_br_test_cssbuy_default.json"  # nunca lê a sessão real
os.environ["GOOFISH_CSSBUY_BROWSER"] = "0"
if os.path.exists("/tmp/goofish_br_test_cssbuy_default.json"):
    os.unlink("/tmp/goofish_br_test_cssbuy_default.json")
os.environ["GOOFISH_AI_AUTO_SEARCH"] = "0"  # testes nunca chamam IA de verdade
os.environ["GOOFISH_WATCH_BG"] = "0"
os.environ.pop("GOOFISH_FORCE_DIRECT", None)
os.environ.pop("GOOFISH_BROWSER", None)

import compra  # noqa: E402
import goofish_direct as gd  # noqa: E402
import server  # noqa: E402

COTACAO = {"cny_brl": 0.8, "usd_brl": 5.6, "fonte": "teste"}


def bruto(oid, titulo, preco):
    return {"offerId": oid, "title": titulo, "price": preco, "platform": "xianyu", "image": "", "storeName": "loja"}


ANUNCIOS = [
    bruto("1110000000001", "iPhone 15 港版 全新未拆 包邮", "4000"),
    bruto("1110000000002", "iPhone 15 国行 95新 无拆无修", "3000"),
    bruto("1110000000003", "iPhone 15 出租 租赁 日租", "20"),
    bruto("1110000000004", "iPhone 15 卡贴机 进水", "1500"),
]


def ids(obj):
    return [i["id"][-1] for i in obj["itens"]]


class Analise(unittest.TestCase):
    def alertas(self, titulo):
        return {a["id"] for a in compra.analisar(titulo)["alertas"]}

    def test_condicao(self):
        casos = {
            "iPhone 全新未拆": 100, "几乎全新 手机": 98, "99新 全新电池": 99, "95成新": 95, "9.5新": 95,
            "95新机": 95, "无拆修 未拆修": None, "2025新款": None, "只换了全新电池": None, "正常使用": None,
        }
        for titulo, nota in casos.items():
            self.assertEqual(compra.nota_condicao(titulo), nota, titulo)

    def test_negacao_nao_gera_alerta(self):
        for titulo in ("无拆无修无进水", "没有进过水 从未拆修", "非卡贴机 无ID锁 无监管锁", "屏幕无裂痕 支持回收旧机吗不支持", "送碎屏险"):
            self.assertEqual(self.alertas(titulo), set(), titulo)

    def test_alertas(self):
        self.assertIn("bloqueio_operadora", self.alertas("卡贴机 便宜出"))
        self.assertIn("agua", self.alertas("进水过的手机"))
        self.assertIn("reparo", self.alertas("换过屏 功能正常"))
        self.assertIn("aluguel", self.alertas("手机出租"))
        self.assertIn("procura", self.alertas("高价回收 苹果手机"))
        self.assertIn("isca", {a["id"] for a in compra.analisar("手机", 1)["alertas"]})

    def test_conserto_citado_no_anuncio(self):
        for titulo in ("屏幕换过外玻璃，后盖换过，主板无拆修", "拆屏的时候屏坏了", "换了电池", "拆过机"):
            self.assertIn("reparo", self.alertas(titulo), titulo)
            self.assertNotIn("Sem reparos", compra.analisar(titulo)["destaques"], titulo)
        for titulo in ("换了新手机所以出", "没换过任何零件 没拆过", "换过手机了闲置", "不是拆机件"):
            self.assertNotIn("reparo", self.alertas(titulo), titulo)

    def test_preco_fora_do_padrao(self):
        itens = [{"preco_cny": p, "alertas": []} for p in (8, 2000, 2100, 2200, 2300, 2400)]
        compra.marcar_precos_fora_do_padrao(itens)
        compra.marcar_precos_fora_do_padrao(itens)
        self.assertEqual([len(i["alertas"]) for i in itens], [1, 0, 0, 0, 0, 0])

    def test_versoes(self):
        v = compra.extrair_versoes("512：9999 1T：13749 颜色：苔青、银、黑", 9999, "荣耀 Magic9 Pro Max")
        self.assertEqual([(x["rotulo"], x["preco"]) for x in v], [("512GB", 9999.0), ("1TB", 13749.0)])
        v = compra.extrair_versoes("512GB～8899 1TB～11999", 8499, "HONOR Magic9 Pro Max")
        self.assertEqual([(x["rotulo"], x["preco"]) for x in v], [("512GB", 8899.0), ("1TB", 11999.0)])
        v = compra.extrair_versoes("标价是人民币哦 512GB 黑/绿/银 1TB ¥11500 綠/银", 7888, "Magic9 Pro Max 港版")
        self.assertEqual([(x["rotulo"], x["preco"]) for x in v], [("512GB", 7888.0), ("1TB", 11500.0)])
        self.assertEqual(compra.extrair_versoes("港行国际版 12+512G 双卡", 8288, "荣耀Magic9ProMax"), [])
        self.assertEqual(compra.extrair_versoes("手机 全新 无版本", 3000, "手机"), [])

    def test_do_item_versoes(self):
        oid = "1105366812504"
        server.ITEM_CACHE.pop(oid, None)
        server.ITEM_DETAIL_CACHE.pop(oid, None)
        det = {
            "titulo": "esim 全新国际版荣耀Magic9 Pro Max",
            "descricao": "512：9999 1T：13749 颜色：苔青、银、黑",
            "preco_cny": 9999.0, "imagens": ["u1"],
        }
        with mock.patch.object(server.gd, "detail_public", return_value=det), mock.patch.object(
            server, "get_rate", return_value={"cny_brl": 0.8}
        ):
            obj, st = server.do_item({"id": [oid]})
        self.assertEqual(st, 200)
        vs = obj["item"]["versoes"]
        self.assertEqual([(x["rotulo"], x["preco"]) for x in vs], [("512GB", 9999.0), ("1TB", 13749.0)])

    def test_daigou(self):
        a = compra.analisar("香港代购 护肤品 包邮 直邮")
        self.assertTrue(a["daigou"])
        self.assertEqual(a["daigou_origem"], "Hong Kong")
        b = compra.analisar("iPhone 15 国行 95新")
        self.assertFalse(b["daigou"])

    def test_global(self):
        casos = {"港版 全新": True, "国行 全新": False, "非国行 港版": True, "美版 国行对比": False, "相机": False}
        for titulo, esperado in casos.items():
            self.assertEqual(compra.is_global_item({"titulo": titulo}), esperado, titulo)


class Link(unittest.TestCase):
    def test_formatos(self):
        oid = "1110592704368"
        for texto in (
            oid,
            f"https://www.goofish.com/item?spm=a.b&id={oid}&categoryId=1",
            f"goofish.com/item?id={oid}",
            f"https://h5.m.goofish.com/item?id={oid}",
            f"https://www.cssbuy.com/item-xianyu-{oid}.html",
            f"https://www.cssbuy.com/shop/goodsDetail?type=xianyu&id={oid}",
            f"fleamarket://item?id={oid}",
            f"olha isso https://www.goofish.com/item?id={oid}，",
        ):
            self.assertEqual(compra.extrair_id(texto, resolver=False), oid, texto)

    def test_recusa(self):
        for texto in (
            "iphone 15", "https://exemplo.com/item?id=1110592704368",
            "https://goofish.com.exemplo.com/item?id=1110592704368",
            "https://www.cssbuy.com/shop/goodsDetail?type=taobao&id=1110592704368",
        ):
            self.assertIsNone(compra.extrair_id(texto, resolver=False), texto)

    def test_link_curto(self):
        resp = mock.Mock(headers={}, text="var url = 'https://h5.m.goofish.com/item?forceFlush=1&amp;id=1110592704368';")
        with mock.patch.object(compra.requests, "get", return_value=resp) as get:
            achado = compra.extrair_id("【闲鱼】https://m.tb.cn/h.abc123?tk=x CZ001 点击打开")
        self.assertEqual(achado, "1110592704368")
        self.assertTrue(get.call_args[0][0].startswith("https://m.tb.cn/"))
        self.assertFalse(get.call_args[1]["allow_redirects"])

    def test_link_curto_de_outro_host_nao_e_aberto(self):
        with mock.patch.object(compra.requests, "get") as get:
            self.assertIsNone(compra.extrair_id("https://exemplo.com/?u=m.tb.cn/h.abc"))
        get.assert_not_called()


class Cotacao(unittest.TestCase):
    def setUp(self):
        compra._COTACAO.update(ts=0.0, dados=None)

    tearDown = setUp

    def test_reserva_hubbuy_inverte_a_taxa(self):
        def falha():
            raise ValueError

        dados = compra.cotacao(lambda: 1.25, fontes=(falha,))
        self.assertAlmostEqual(dados["cny_brl"], 0.8)


class FiltrosDoSite(unittest.TestCase):
    def test_payload(self):
        f = gd.search_filters("price", 3, ["filterPersonal", "filterNew"], 100, None)
        self.assertEqual((f["sortField"], f["sortValue"], f["fromFilter"]), ("price", "asc", True))
        self.assertEqual(
            f["propValueStr"]["searchFilter"],
            "publishDays:3;priceRange:100,99999999;quickFilter:filterPersonal,filterNew;",
        )
        self.assertEqual(gd.search_filters()["fromFilter"], False)


class Busca(unittest.TestCase):
    def setUp(self):
        server.PAGE_CACHE.clear()
        server.GOOFISH_HIT_CACHE.clear()
        for alvo, valor in (
            (mock.patch.object(server.compra, "cotacao", return_value=COTACAO), None),
            (mock.patch.object(server.bg, "buscar_pagina", side_effect=lambda *a, **k: list(ANUNCIOS)), None),
            (mock.patch.object(server.gd, "hitnum", return_value=123), None),
        ):
            alvo.start()
        self.addCleanup(mock.patch.stopall)

    def buscar(self, **extra):
        params = {"q": ["iphone 15"]}
        params.update({k.rstrip("_"): [str(v)] for k, v in extra.items()})
        obj, status = server.do_search(params)
        self.assertEqual(status, 200, obj)
        return obj

    def test_basico(self):
        r = self.buscar()
        self.assertEqual(ids(r), ["1", "2", "3", "4"])
        self.assertEqual(r["fonte"], "hubbuy")
        # a contagem oficial virou assincrona: pode ainda nao ter chegado na 1a resposta
        self.assertIn(r["goofish_total"], (None, 123))
        self.assertEqual(r["itens"][0]["preco_brl_aprox"], 3200.0)

    def test_iscas_alertas_preco_ordem(self):
        self.assertEqual(ids(self.buscar(ocultar_iscas=1)), ["1", "2", "4"])
        self.assertEqual(ids(self.buscar(sem_alertas=1)), ["1", "2"])
        self.assertEqual(ids(self.buscar(min=1000, max=3500, sort="price")), ["4", "2"])

    def test_global_aplica_os_mesmos_filtros(self):
        r = self.buscar(global_=1, ocultar_iscas=1)
        self.assertEqual(ids(r), ["1"])
        self.assertTrue(r["filtro_global"])

    def test_filtros_que_exigem_login(self):
        r = self.buscar(quick="filterPersonal,filterFreePostage", publicado=3, sort="reduce")
        self.assertEqual(ids(r), ["1"])
        self.assertEqual(sorted(r["filtros_ignorados"]), ["filterPersonal", "publicado", "reduce"])

    def test_hubbuy_fora_do_ar_vira_erro(self):
        with mock.patch.object(server.bg, "buscar_pagina", side_effect=RuntimeError("fora do ar")), mock.patch.object(
            server.time, "sleep"
        ):
            obj, status = server.do_search({"q": ["iphone"]})
        self.assertEqual(status, 502)
        self.assertIn("fora do ar", obj["error"])

    def test_direto_recebe_os_filtros(self):
        item = gd._base_item("1110000000009", "iPhone 15 港版", 10, "", "v", "", None)
        with mock.patch.object(server.gd, "available", return_value=True), mock.patch.object(
            server.gd, "search", return_value=[item]
        ) as busca:
            r = self.buscar(sort="reduce", publicado=7, quick="filterPersonal", min=5)
        self.assertEqual(r["fonte"], "goofish")
        self.assertEqual(r["filtros_ignorados"], [])
        kw = busca.call_args[1]
        self.assertEqual((kw["sort"], kw["publish_days"], kw["quick_filters"], kw["price_min"]), ("reduce", 7, ["filterPersonal"], 5.0))

    def test_direto_falhou_cai_no_hubbuy(self):
        with mock.patch.object(server.gd, "available", return_value=True), mock.patch.object(
            server.gd, "search", side_effect=gd.GoofishLoginRequired()
        ):
            r = self.buscar()
        self.assertEqual(r["fonte"], "hubbuy")
        self.assertTrue(r["goofish_erro"])

    def test_so_daigou(self):
        itens = [
            bruto("1110000000005", "香港代购 香水 直邮", "300"),
            bruto("1110000000006", "iPhone 15 国行 95新", "3000"),
        ]
        with mock.patch.object(server.bg, "buscar_pagina", return_value=itens):
            r = self.buscar(so_daigou=1)
        self.assertEqual(ids(r), ["5"])
        self.assertTrue(r["itens"][0]["daigou"])
        self.assertEqual(r["itens"][0]["daigou_origem"], "Hong Kong")

    def test_candidatos_sem_duplicar_token(self):
        cands = server._candidatos_busca("日本 代购", "日本 代购", ["日本 日本 代购"], limite=3)
        self.assertNotIn("日本 日本 代购", cands)

    def test_llano_v12_usa_sugestao_do_goofish(self):
        def fake_hubbuy(sessao, termo, *a, **k):
            if termo == "llano散热器v12":
                return [bruto("1110000000010", "绿巨能llano V12 压风式笔记本散热器", "200")]
            return []

        def fake_sug(termo, timeout=5):
            return [{"text": "llano散热器v12"}] if termo == "llano v12" else []

        with mock.patch.object(server.bg, "buscar_pagina", side_effect=fake_hubbuy), mock.patch.object(
            server.gd, "suggest", side_effect=fake_sug
        ), mock.patch.object(server.autotr, "traduzir", return_value="普通 v12") as trmock:
            obj, st = server.do_search({"q": ["llano v12"], "ocultar_iscas": ["0"]})
        self.assertEqual(st, 200, obj)
        self.assertEqual(obj["consulta_usada"], "llano散热器v12")
        self.assertEqual(obj["consulta_traduzida"], "llano散热器v12")
        self.assertEqual([i["id"] for i in obj["itens"]], ["1110000000010"])
        self.assertEqual(trmock.call_count, 0)  # marca llano resolvida no dicionario local

    def test_similares(self):
        obj, status = server.do_similar({"id": ["1"], "title": ["iPhone 15 港版"], "price": ["4000"]})
        self.assertEqual(status, 200)
        self.assertTrue(obj["itens"])
        self.assertIn("alertas", obj["itens"][0])


class Tradutor(unittest.TestCase):
    def setUp(self):
        import auto_tradutor

        self.at = auto_tradutor
        self.tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tr_cache_teste.json")
        self._old_cache_file = auto_tradutor.CACHE_FILE
        auto_tradutor.CACHE_FILE = __import__("pathlib").Path(self.tmp)
        auto_tradutor._CACHE = None
        auto_tradutor._DIRTY = False

    def tearDown(self):
        self.at.CACHE_FILE.unlink(missing_ok=True)
        self.at.CACHE_FILE = self._old_cache_file
        self.at._CACHE = None
        self.at._DIRTY = False

    def test_llano_marca_e_contexto(self):
        import translate as trmod

        self.assertEqual(trmod.traduzir("llano v12")[0], "绿巨能 v12")
        self.assertEqual(trmod.traduzir("cooler de notebook")[0], "笔记本散热器")
        cands, _ = trmod.candidatos("llano v12")
        self.assertIn("llano v12 散热器", cands)
        self.assertIn("绿巨能 v12 散热器", cands)
        self.assertFalse(trmod.precisa_traducao_remota("llano v12", "绿巨能 v12"))

    def test_pos_processar(self):
        self.assertEqual(self.at._pos_processar("99 novos iPhone", "zh-CN", "pt"), "99% novo(a) iPhone")
        self.assertIn("versão chinesa", self.at._pos_processar("Banco Nacional iPhone", "zh-CN", "pt"))
        self.assertEqual(self.at._pos_processar("olá", "pt", "zh-CN"), "olá")

    def test_lote_ordem_e_cache(self):
        resp = mock.Mock()
        resp.json.return_value = ["um", "dois"]
        with mock.patch.object(self.at.SESSION, "post", return_value=resp) as post:
            r1 = self.at.traduzir_lote(["a", "b"], "zh-CN", "pt")
            r2 = self.at.traduzir_lote(["a", "b"], "zh-CN", "pt")
        self.assertEqual(r1, ["um", "dois"])
        self.assertEqual(r2, ["um", "dois"])
        self.assertEqual(post.call_count, 1)

    def test_falha_nao_e_cacheada(self):
        with mock.patch.object(self.at.SESSION, "post", side_effect=RuntimeError("offline")):
            r1 = self.at.traduzir_lote(["你好"], "zh-CN", "pt")
        self.assertEqual(r1, ["你好"])
        self.assertEqual(self.at._CACHE, {})

    def test_vazio_preservado(self):
        with mock.patch.object(self.at.SESSION, "post", side_effect=RuntimeError("sem rede")):
            self.assertEqual(self.at.traduzir_lote(["", "  "], "zh-CN", "pt"), ["", "  "])

    def test_do_translate_get_e_post(self):
        with mock.patch.object(server.autotr, "traduzir_lote", return_value=["olá"]) as tr:
            obj, st = server.do_translate({"texto": ["你好"], "de": ["zh-CN"], "para": ["pt"]})
            self.assertEqual((st, obj["traducoes"]), (200, ["olá"]))
            obj2, st2 = server.do_translate(payload={"textos": ["你好", "世界"], "de": "pt", "para": "zh-CN"})
            self.assertEqual(st2, 200)
            self.assertEqual(tr.call_args[0][0], ["你好", "世界"])
        obj3, st3 = server.do_translate({"texto": [""]})
        self.assertEqual(st3, 400)


class DetalhePublico(unittest.TestCase):
    def test_galeria_publica(self):
        fake = {
            "itemDO": {"title": "iPhone 15", "desc": "desc completa", "soldPrice": "2286",
                       "imageInfos": [{"url": "http://img.alicdn.com/a.jpg"}, {"url": "http://img.alicdn.com/b.jpg"}]},
            "sellerDO": {"sellerId": "123", "nick": "x***y", "city": "SP"},
            "flowData": {"floating": {"components": [{"data": {"nick": "Vendedor Completo"}}]}},
        }
        with mock.patch.object(gd, "_api_data", return_value=fake):
            d = gd.detail_public("1107541899394")
        self.assertEqual(d["imagens"], ["https://img.alicdn.com/a.jpg", "https://img.alicdn.com/b.jpg"])
        self.assertEqual(d["seller_id"], "123")
        self.assertEqual(d["loja"], "Vendedor Completo")
        self.assertEqual(d["preco_cny"], 2286.0)

    def test_galeria_b2c(self):
        fake = {
            "itemDO": {"imageInfos": [{"url": "https://img.alicdn.com/1.jpg"}]},
            "b2cDetailImageInfos": [{"url": "https://img.alicdn.com/1.jpg"}, {"url": "https://img.alicdn.com/2.jpg"}],
            "b2cItemDO": {"title": "iPhone B2C", "soldPrice": 100},
            "b2cSellerDO": {"sellerId": "999", "nick": "Loja"},
        }
        with mock.patch.object(gd, "_api_data", return_value=fake):
            d = gd.detail_public("1072742447188")
        self.assertEqual(len(d["imagens"]), 2)
        self.assertEqual((d["loja"], d["seller_id"], d["preco_cny"]), ("Loja", "999", 100.0))



    def test_fallback_item_info_quando_awesome_bloqueia(self):
        def fake_api(api, payload, **kw):
            if api == gd.API_AWESOME_DETAIL:
                raise gd.GoofishLoginRequired("RGV587")
            return {
                "title": "iPhone 15", "description": "descricao", "reservePrice": "2286",
                "imageInfos": [{"url": "http://img.alicdn.com/x.jpg"}, {"url": "http://img.alicdn.com/y.jpg"}],
                "sellerId": "0", "city": "Jinhua",
            }

        gd._AWESOME_BLOCK_UNTIL = 0.0
        try:
            with mock.patch.object(gd, "_api_data", side_effect=fake_api):
                d = gd.detail_public("1107541899394")
        finally:
            gd._AWESOME_BLOCK_UNTIL = 0.0
        self.assertEqual(len(d["imagens"]), 2)
        self.assertEqual(d["preco_cny"], 2286.0)
        self.assertEqual(d["loja"], "")

    def test_do_item_mescla_cache(self):
        server.ITEM_CACHE["1107541899394"] = {
            "id": "1107541899394", "titulo": "iPhone", "loja": "Loja Original",
            "preco_cny": 100, "imagem": "x", "alertas": [{"id": "a"}],
        }
        server.ITEM_DETAIL_CACHE.pop("1107541899394", None)
        with mock.patch.object(server.gd, "detail_public", return_value={"imagens": ["u1", "u2"], "loja": "", "seller_id": "", "descricao": "desc"}), mock.patch.object(server, "get_rate", return_value={"cny_brl": 0.8}):
            obj, st = server.do_item({"id": ["1107541899394"]})
        self.assertEqual(st, 200)
        it = obj["item"]
        self.assertEqual(it["loja"], "Loja Original")
        self.assertEqual(len(it["imagens"]), 2)
        self.assertEqual(it["alertas"], [{"id": "a"}])


class Capacidade(unittest.TestCase):
    def setUp(self):
        server.PAGE_CACHE.clear()
        server.GOOFISH_HIT_CACHE.clear()
        self.itens = [
            bruto("1110000000011", "Honor Magic9 Pro Max 港版 512GB ¥7000 1TB ¥9000", "7000"),
            bruto("1110000000012", "Honor Magic9 Pro Max 港版 1TB ¥8500", "8500"),
            bruto("1110000000013", "Honor Magic9 Pro Max 512GB ¥6000", "6000"),
        ]
        for alvo in (
            mock.patch.object(server.compra, "cotacao", return_value={"cny_brl": 0.8}),
            mock.patch.object(server.bg, "buscar_pagina", side_effect=lambda *a, **k: list(self.itens)),
            mock.patch.object(server.gd, "hitnum", return_value=10),
        ):
            alvo.start()
        self.addCleanup(mock.patch.stopall)

    def buscar(self, **extra):
        params = {"q": ["honor magic9"], "ocultar_iscas": ["1"], "limit": ["10"]}
        params.update({k: [str(v)] for k, v in extra.items()})
        obj, st = server.do_search(params)
        self.assertEqual(st, 200, obj)
        return obj

    def test_filtra_capacidade(self):
        r = self.buscar(capacidade="1TB")
        self.assertEqual(sorted(ids(r)), ["1", "2"])
        self.assertEqual(r["ocultados"]["capacidade"], 1)  # item 3 nao tem 1TB
        r2 = self.buscar(capacidade="1TB", min=100)
        self.assertEqual(sorted(ids(r2)), ["1", "2"])

    def test_ordena_por_preco_da_versao(self):
        r = self.buscar(capacidade="1TB", sort="price")
        self.assertEqual(ids(r), ["2", "1"])  # 1TB: 8500 < 9000 (base do item 1 era 7000)

    def test_oportunidades(self):
        r = self.buscar(sort="deal")
        self.assertEqual(len(r["itens"]), 3)


class Watchlist(unittest.TestCase):
    def setUp(self):
        for f in (server.WATCH_FILE, server.WATCH_ALERTS_FILE):
            try:
                os.unlink(f)
            except OSError:
                pass
        self.det_baixou = {"id": "1110000000020", "titulo": "iPhone 15", "preco_cny": 2000.0, "versoes": [{"rotulo": "1TB", "preco": 2000.0}], "imagens": ["u1"]}
        self.patches = [
            mock.patch.object(server.gd, "detail_public", return_value=self.det_baixou),
            mock.patch.object(server, "get_rate", return_value={"cny_brl": 0.8}),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(mock.patch.stopall)

    def test_salva_verifica_e_alerta(self):
        itens = [{"id": "1110000000020", "titulo": "iPhone 15", "rotulo": "1TB", "preco": 2300.0, "versoes": []}]
        obj, st = server.do_watchlist(payload={"itens": itens})
        self.assertEqual(st, 200)
        self.assertEqual(len(obj["itens"]), 1)
        obj2, st2 = server.do_watchlist(payload={"acao": "check"})
        self.assertEqual(st2, 200)
        res = obj2["resultados"][0]
        self.assertEqual(res["tipo"], "baixou")
        self.assertEqual(res["preco"], 2000.0)
        self.assertTrue(obj2["alertas"])
        self.assertIn("Baixou", obj2["alertas"][0]["texto"])
        obj3, _ = server.do_watchlist()
        self.assertEqual(len(obj3["alertas"]), 1)
        obj4, _ = server.do_watchlist(payload={"acao": "ler"})
        self.assertEqual(obj4["alertas"], [])


class Vendedor(unittest.TestCase):
    def test_parse_awesome_vendedor(self):
        fake = {
            "itemDO": {"title": "iPhone 15", "desc": "desc", "soldPrice": "2286", "imageInfos": [{"url": "http://img.alicdn.com/a.jpg"}]},
            "sellerDO": {
                "sellerId": "123", "nick": "Loja", "city": "SP", "itemCount": 68, "hasSoldNumInteger": 66,
                "replyIn24hRatioDouble": 0.96, "signature": "assinatura",
                "identityTags": [{"text": "实人认证已通过"}],
                "sellerItems": [{"itemId": "999", "title": "Outro item", "iconUrl": "http://img.alicdn.com/b.jpg", "text": "¥ 1299"}],
            },
        }
        gd._AWESOME_BLOCK_UNTIL = 0.0
        try:
            with mock.patch.object(gd, "_api_data", return_value=fake):
                d = gd.detail_public("1107541899394")
        finally:
            gd._AWESOME_BLOCK_UNTIL = 0.0
        self.assertEqual(len(d["vendedor_itens"]), 1)
        self.assertEqual(d["vendedor_itens"][0]["id"], "999")
        self.assertEqual(d["vendedor_itens"][0]["preco_cny"], 1299.0)
        self.assertEqual(d["vendedor_info"]["total_itens"], 68)
        self.assertEqual(d["vendedor_info"]["resposta"], 96)
        self.assertIn("实人认证已通过", d["vendedor_info"]["tags"])


class BuscaImagem(unittest.TestCase):
    def test_vazio_devolve_aviso(self):
        resp = mock.Mock()
        resp.json.return_value = {"code": 0, "msg": "OK", "data": {"list": []}}
        with mock.patch.object(server.HTTP_SESSION, "post", return_value=resp):
            obj, st = server.do_image_search({"imageBase64": "abc"})
        self.assertEqual(st, 200)
        self.assertEqual(obj["itens"], [])
        self.assertTrue(obj["aviso"])

    def test_valida(self):
        obj, st = server.do_image_search({})
        self.assertEqual(st, 400)
        obj2, st2 = server.do_image_search({"imageUrl": "ftp://x"})
        self.assertEqual(st2, 400)


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.log = mock.patch.object(server.Handler, "log_message")
        cls.log.start()

    @classmethod
    def tearDownClass(cls):
        cls.log.stop()
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(self.url + path, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def post(self, path, body=b"{}", headers=None):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            self.url + path,
            data=body,
            headers={"Content-Type": "application/json", **(headers or {})},
            method="POST",
        )
        try:
            with opener.open(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_post_csrf_e_tamanho(self):
        status, _ = self.post("/api/watchlist", b"{}", headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status2, _ = self.post("/api/watchlist", b"{}", headers={"Origin": "http://127.0.0.1:9999"})
        self.assertEqual(status2, 400)  # origem loopback aceita; falta campo itens
        status3, _ = self.post("/api/translate", b"{}", headers={"Content-Length": str(10 * 1024 * 1024)})
        self.assertEqual(status3, 413)

    def test_arquivos(self):
        for path in ("/", "/app.js", "/styles.css", "/?q=iphone"):
            self.assertEqual(self.get(path)[0], 200, path)
        for path in ("/../server.py", "/%2e%2e/server.py", "/nada"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_link(self):
        status, body = self.get("/api/link?texto=1110592704368")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["url_cssbuy"], "https://www.cssbuy.com/item-xianyu-1110592704368.html")
        self.assertEqual(self.get("/api/link?texto=abc")[0], 404)
        self.assertEqual(self.get("/api/link")[0], 400)


class BuscaMultilingueEAmpliacao(unittest.TestCase):
    def setUp(self):
        server.PAGE_CACHE.clear()
        server.GOOFISH_HIT_CACHE.clear()
        for alvo in (
            mock.patch.object(server.compra, "cotacao", return_value=COTACAO),
            mock.patch.object(server.gd, "hitnum", return_value=500),
        ):
            alvo.start()
        self.addCleanup(mock.patch.stopall)

    def test_dicionario_pt_en_e_marcas(self):
        import translate as tr

        self.assertEqual(tr.traduzir("teclado mecanico")[0], "机械键盘")
        self.assertEqual(tr.traduzir("mechanical keyboard")[0], "机械键盘")
        self.assertEqual(tr.traduzir("fone sem fio")[0], "蓝牙耳机")
        self.assertEqual(tr.traduzir("wireless mouse")[0], "无线鼠标")
        self.assertEqual(tr.traduzir("fujifilm x100v")[0], "富士 x100v")
        self.assertFalse(tr.precisa_traducao_remota("fujifilm x100v", "富士 x100v"))
        self.assertFalse(tr.precisa_traducao_remota("荣耀Magic9 Pro", "荣耀Magic9 Pro"))
        self.assertTrue(tr.precisa_traducao_remota("cadeira confortavel", "椅子 confortavel"))
        self.assertTrue(tr.parece_portugues("fone sem fio"))
        self.assertFalse(tr.parece_portugues("无线耳机"))

    def test_candidatos_ampliados_remoto_e_en(self):
        import translate as tr

        def fake_tr(txt, de, para):
            if para == "zh-CN":
                return "人体工学办公椅"
            if para == "en":
                return "ergonomic desk chair"
            return txt

        r = tr.candidatos_ampliados("cadeira confortavel", tradutor_fn=fake_tr, ampliar=True)
        self.assertTrue(r["traducao_remota"])
        self.assertEqual(r["cands"][0], "人体工学办公椅")
        self.assertIn("ergonomic desk chair", r["cands"])
        self.assertEqual(r["traducao_en"], "ergonomic desk chair")

        # Se o tradutor falhar, cai no dicionario local sem erro
        def falha(*_a, **_k):
            raise RuntimeError("sem rede")

        r2 = tr.candidatos_ampliados("cadeira confortavel", tradutor_fn=falha, ampliar=True)
        self.assertFalse(r2["traducao_remota"])
        self.assertTrue(r2["cands"])

    def test_ampliar_busca_mescla_variacoes_e_usar_original(self):
        def fake_hubbuy(_s, termo, pagina=1, **_k):
            if "人体工学" in termo:
                return [bruto("1110000000101", "人体工学椅 A", "500")]
            if "ergonomic" in termo.lower():
                return [bruto("1110000000102", "ergonomic chair B", "600")]
            return [bruto("1110000000103", "cadeira C", "400")]

        def fake_tr(_txt, de="auto", para="zh-CN", **_k):
            return "人体工学椅" if para == "zh-CN" else "ergonomic chair"

        with mock.patch.object(server.bg, "buscar_pagina", side_effect=fake_hubbuy), mock.patch.object(
            server.autotr, "traduzir", side_effect=fake_tr
        ):
            obj, st = server.do_search({"q": ["cadeira confortavel"], "ampliar": ["1"], "limit": ["24"]})
        self.assertEqual(st, 200, obj)
        self.assertTrue(obj["traducao_remota"])
        self.assertTrue(obj["usou_similares"])
        self.assertGreaterEqual(len(obj["consultas_buscadas"]), 2)
        self.assertIn("1110000000101", [i["id"] for i in obj["itens"]])
        self.assertIn("1110000000102", [i["id"] for i in obj["itens"]])

        # usar_original ignora traducao
        server.PAGE_CACHE.clear()
        with mock.patch.object(server.bg, "buscar_pagina", side_effect=fake_hubbuy) as bh:
            obj2, st2 = server.do_search({"q": ["cadeira confortavel"], "usar_original": ["1"]})
        self.assertEqual(st2, 200)
        self.assertTrue(obj2["usar_original"])
        self.assertIsNone(obj2["consulta_traduzida"])
        self.assertEqual(bh.call_args[0][1], "cadeira confortavel")

    def test_limit_maior_que_10_busca_paginas_extras_hubbuy(self):
        paginas = []

        def fake_hubbuy(_s, termo, pagina=1, **_k):
            paginas.append(pagina)
            base = (pagina - 1) * 10
            return [bruto(f"111000000{base + i:04d}", f"iPhone 15 #{base + i}", "3000") for i in range(10)]

        with mock.patch.object(server.bg, "buscar_pagina", side_effect=fake_hubbuy), mock.patch.object(
            server, "_prefetch_pagina"
        ):
            obj, st = server.do_search({"q": ["iphone 15"], "limit": ["24"]})
        self.assertEqual(st, 200)
        self.assertEqual(sorted(set(paginas)), [1, 2, 3])
        self.assertEqual(len(obj["itens"]), 24)
        self.assertTrue(obj["has_more"])

    def test_ram_ddr5_4800_32gb_variantes_e_condicao_usado(self):
        import translate as tr

        self.assertEqual(tr.traduzir("memoria ddr5 4800 32 gb")[0], "DDR5 4800 32G")
        cands, _ = tr.candidatos("memoria ddr5 4800 32 gb")
        self.assertEqual(cands[0], "DDR5 4800 32G")
        self.assertIn("DDR5 4800 32GB", cands)
        self.assertIn("DDR5 4800 16*2", cands)
        self.assertIn("DDR5 4800 32G 拆机", cands)
        self.assertIn("DDR5 4800 32G 全新", cands)

        picked = server._candidatos_busca("memoria ddr5 4800 32 gb", cands[0], cands[1:], limite=5)
        self.assertEqual(
            picked,
            ["DDR5 4800 32G", "DDR5 4800 32GB", "DDR5 4800 16*2", "DDR5 4800 32G 拆机", "DDR5 4800 32G 全新"],
        )

    def test_gpu_laptop_rtx4090_variantes(self):
        import translate as tr

        self.assertEqual(tr.traduzir("laptop rtx4090")[0], "4090 笔记本")
        cands, _ = tr.candidatos("laptop rtx4090")
        self.assertEqual(cands[:4], ["4090 笔记本", "4090 游戏本", "RTX4090 笔记本", "RTX4090 游戏本"])

        self.assertTrue(compra.combina_condicao(compra.enriquecer({"titulo": "DDR5 4800 32G 拆机内存", "preco_cny": 1000}), "usado"))
        self.assertTrue(compra.combina_condicao(compra.enriquecer({"titulo": "DDR5 4800 32G 95新", "preco_cny": 1000}), "usado"))
        self.assertFalse(compra.combina_condicao(compra.enriquecer({"titulo": "DDR5 4800 32G 全新未拆", "preco_cny": 1500}), "usado"))

    def test_buscar_pagina_data_none_retorna_vazio(self):
        import buscar_goofish as bg

        resp = mock.Mock()
        resp.json.return_value = {"code": 0, "msg": "OK", "data": None}
        sess = mock.Mock()
        sess.post.return_value = resp
        self.assertEqual(bg.buscar_pagina(sess, "teste", tentativas=1, silencioso=True), [])

    def test_reputacao_vendedor_e_endpoint_sellers(self):
        conf_alta = compra.avaliar_vendedor({
            "identidade_verificada": True,
            "zhima_auth": True,
            "zhima_nivel": "Crédito excelente",
            "zhima_codigo": "A",
            "avaliacao_pct": 100,
            "av_boas": 94,
            "av_ruins": 0,
            "vendidos": 391,
            "dias_conta": 1960,
            "resposta": 95,
        })
        self.assertEqual(conf_alta["nivel"], "muito_confiavel")
        self.assertGreaterEqual(conf_alta["score"], 90)

        conf_risco = compra.avaliar_vendedor({
            "avaliacao_pct": 65,
            "av_boas": 13,
            "av_ruins": 7,
            "vendidos": 0,
            "dias_conta": 20,
            "resposta": 20,
        })
        self.assertEqual(conf_risco["nivel"], "risco")
        self.assertEqual(compra.avaliar_vendedor({})["nivel"], "desconhecido")

        fake = {
            "itemDO": {"title": "DDR5 4800 32G", "soldPrice": "1200", "imageInfos": [{"url": "https://img.alicdn.com/a.jpg"}]},
            "sellerDO": {
                "sellerId": "456", "nick": "Loja RAM", "city": "许昌",
                "userRegDay": 1960, "hasSoldNumInteger": 391, "itemCount": 549,
                "newGoodRatioRate": "100%",
                "remarkDO": {"sellerGoodRemarkCnt": 94, "sellerBadRemarkCnt": 0, "sellerDefaultRemarkCnt": 161},
                "zhimaAuth": True, "zhimaLevelInfo": {"levelCode": "A", "levelName": "信用极好"},
                "idleFishCreditTag": {"trackParams": {"sellerLevel": "5"}},
                "replyRatio24h": "53%", "replyInterval": "3小时", "lastVisitTime": "10小时前来过",
                "identityTags": [{"text": "实人认证已通过"}],
                "yxpPro": False,
            },
        }
        gd._AWESOME_BLOCK_UNTIL = 0.0
        try:
            with mock.patch.object(gd, "_api_data", return_value=fake):
                det = gd.detail_public("1108827327693")
        finally:
            gd._AWESOME_BLOCK_UNTIL = 0.0
        vi = det["vendedor_info"]
        self.assertEqual(vi["vendidos"], 391)
        self.assertEqual(vi["avaliacao_pct"], 100)
        self.assertEqual(vi["av_boas"], 94)
        self.assertEqual(vi["av_ruins"], 0)
        self.assertEqual(vi["resposta"], 53)
        self.assertEqual(vi["nivel_vendedor"], 5)
        self.assertTrue(vi["identidade_verificada"])
        self.assertEqual(vi["zhima_nivel"], "Crédito excelente")
        self.assertEqual(vi["confiabilidade"]["nivel"], "muito_confiavel")

        server.ITEM_DETAIL_CACHE.pop("1108827327693", None)
        with mock.patch.object(server.gd, "detail_public", autospec=True, return_value=det) as dp:
            obj1, st1 = server.do_sellers({"ids": ["1108827327693"]})
            obj2, st2 = server.do_sellers({"ids": ["1108827327693"]})
        self.assertEqual((st1, st2), (200, 200))
        self.assertEqual(dp.call_count, 1)  # 2a chamada veio do cache
        self.assertEqual(obj1["vendedores"]["1108827327693"]["vendedor_info"]["vendidos"], 391)
        self.assertEqual(obj2["vendedores"]["1108827327693"]["vendedor_info"]["confiabilidade"]["nivel"], "muito_confiavel")
        self.assertEqual(server.do_sellers({"ids": "invalido"})[1], 400)

    def test_suggest_traduz_pt_en(self):
        def fake_sug(termo):
            if termo == "蓝牙耳机":
                return [{"text": "蓝牙耳机 降噪"}]
            return [{"text": "fone bluetooth sony"}]

        with mock.patch.object(server.gd, "suggest", side_effect=fake_sug):
            obj, st = server.do_suggest({"q": ["fone bluetooth"]})
        self.assertEqual(st, 200)
        self.assertEqual(obj["consulta_traduzida"], "蓝牙耳机")
        self.assertEqual(obj["sugestoes"][0], {"text": "蓝牙耳机", "origem": "traducao"})
        self.assertIn("蓝牙耳机 降噪", [s["text"] for s in obj["sugestoes"]])

    def test_auto_tradutor_fallback_preserva_item_individual(self):
        import auto_tradutor

        old_file = auto_tradutor.CACHE_FILE
        tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tr_fb_teste.json")
        auto_tradutor.CACHE_FILE = __import__("pathlib").Path(tmp)
        auto_tradutor._CACHE = None
        auto_tradutor._DIRTY = False
        try:
            with mock.patch.object(auto_tradutor, "_traduzir_lote_rede", return_value=["", ""]):
                res = auto_tradutor.traduzir_lote(["primeiro", "segundo"], "pt", "zh-CN")
            self.assertEqual(res, ["primeiro", "segundo"])
        finally:
            auto_tradutor.CACHE_FILE.unlink(missing_ok=True)
            auto_tradutor.CACHE_FILE = old_file
            auto_tradutor._CACHE = None
            auto_tradutor._DIRTY = False


class CompraSeguraNovos(unittest.TestCase):
    def test_sub_condicao_e_filtro_lacrado(self):
        lac = compra.enriquecer({"titulo": "DDR5 4800 32G 全新未拆 原封 带发票 在保", "preco_cny": 1200})
        abe = compra.enriquecer({"titulo": "DDR5 4800 32G 仅拆封 拆封未用", "preco_cny": 1100})
        tro = compra.enriquecer({"titulo": "iPhone 15 官换 全新", "preco_cny": 3000})
        self.assertEqual(lac["sub_condicao"], "lacrado")
        self.assertEqual(abe["sub_condicao"], "aberto_sem_uso")
        self.assertNotIn("Lacrado", abe["destaques"])
        self.assertIn("Aberto sem uso", abe["destaques"])
        self.assertEqual(tro["sub_condicao"], "troca_garantia")
        self.assertTrue(compra.combina_condicao(lac, "lacrado"))
        self.assertFalse(compra.combina_condicao(abe, "lacrado"))
        self.assertFalse(compra.combina_condicao(tro, "lacrado"))

    def test_specs_hardware_ram_e_ecc_negado(self):
        self.assertEqual(
            compra.extrair_specs_hardware("三星DDR5 16*2 4800MHz 台式机 无ECC 内存条"),
            ["2×16 GB", "Desktop (UDIMM)"],
        )
        self.assertEqual(
            compra.extrair_specs_hardware("海力士 DDR5 4800 单条32G 笔记本内存"),
            ["1×32 GB", "Notebook (SO-DIMM)"],
        )
        self.assertIn("ECC / Servidor", compra.extrair_specs_hardware("DDR5 4800 32G 服务器内存 RDIMM ECC"))

    def test_medianas_separadas_e_score_compra_best(self):
        itens = [
            compra.enriquecer({"id": "1", "titulo": "DDR5 4800 32G 全新未拆 带发票 在保 包邮", "preco_cny": 1000}),
            compra.enriquecer({"id": "2", "titulo": "DDR5 4800 32G 全新", "preco_cny": 1200}),
            compra.enriquecer({"id": "3", "titulo": "DDR5 4800 32G 全新 定金 勿直接拍", "preco_cny": 100}),
            compra.enriquecer({"id": "4", "titulo": "DDR5 4800 32G 拆机 95新", "preco_cny": 700}),
            compra.enriquecer({"id": "5", "titulo": "DDR5 4800 32G 二手 90新", "preco_cny": 600}),
        ]
        itens[0]["vendedor_info"] = {"confiabilidade": {"score": 98, "nivel": "muito_confiavel"}}
        itens[1]["vendedor_info"] = {"confiabilidade": {"score": 45, "nivel": "atencao"}}
        meds = compra.calcular_medianas(itens)
        self.assertEqual(meds["novos"], 1100.0)  # ignora item 3 (sinal)
        self.assertEqual(meds["usados"], 650.0)

        sc1 = compra.avaliar_compra(itens[0], meds["novos"])
        sc2 = compra.avaliar_compra(itens[1], meds["novos"])
        sc3 = compra.avaliar_compra(itens[2], meds["novos"])
        self.assertEqual(sc1["nivel"], "otima")
        self.assertGreater(sc1["score"], sc2["score"])
        self.assertEqual(sc3["nivel"], "cuidado")

        params = server._ler_params({"q": ["ddr5 4800 32g"], "sort": ["best"], "condicao": ["novo"]})
        filtrados, _occ, _m = server.filtrar(itens, params, direto=False)
        self.assertEqual(filtrados[0]["id"], "1")

    def test_watchlist_alertas_de_busca(self):
        old_w, old_a = server.WATCH_FILE, server.WATCH_ALERTS_FILE
        try:
            for f in (old_w, old_a):
                if os.path.exists(f):
                    os.unlink(f)
            obj, st = server.do_watchlist(payload={
                "acao": "save-search", "q": "memoria ddr5 4800 32 gb", "cond": "lacrado", "max_cny": 1300, "min_score": 80
            })
            self.assertEqual(st, 200)
            self.assertEqual(len(obj["buscas"]), 1)
            bid = obj["buscas"][0]["id"]
            self.assertEqual(obj["buscas"][0]["cond"], "lacrado")
            obj2, st2 = server.do_watchlist(payload={"acao": "remove-search", "id": bid})
            self.assertEqual(st2, 200)
            self.assertEqual(obj2["buscas"], [])
        finally:
            for f in (old_w, old_a):
                if os.path.exists(f):
                    os.unlink(f)

    def test_cache_antigo_nunca_sobrescrito_e_resgate_quando_hubbuy_falha(self):
        server.PAGE_CACHE.clear()
        saved_item = bruto("1110000000999", "联想拯救者 4090 笔记本 全新未拆", "18999")
        server.PAGE_CACHE[("4090 笔记本", 1)] = (server.time.time() - 3600, [saved_item])
        # vazio transitorio nao deve apagar o cache bom
        with mock.patch.object(server.bg, "buscar_pagina", return_value=[]):
            res = server._hubbuy_raw("4090 笔记本", page=1, zero_retries=0)
        self.assertEqual(res, [])
        self.assertEqual(len(server.PAGE_CACHE[("4090 笔记本", 1)][1]), 1)

        # quando Hubbuy devolve vazio ou erro, do_search resgata o cache antigo
        with mock.patch.object(server.compra, "cotacao", return_value=COTACAO), mock.patch.object(
            server.gd, "hitnum", return_value=18372
        ), mock.patch.object(
            server.bg, "buscar_pagina", side_effect=RuntimeError("timeout")
        ), mock.patch.object(server, "_refresh_page_bg"):
            # forca expirar alem do stale-while-revalidate de 1h para testar o caminho de fallback
            server.PAGE_CACHE[("4090 笔记本", 1)] = (server.time.time() - 7200, [saved_item])
            obj, st = server.do_search({"q": ["laptop rtx4090"]})
        self.assertEqual(st, 200)
        self.assertTrue(obj["em_cache_antigo"])
        self.assertEqual(obj["itens"][0]["id"], "1110000000999")
        self.assertIn("4090 笔记本", obj["consultas_sugeridas"])
        self.assertIn("4090 游戏本", obj["consultas_sugeridas"])

    def test_capacidades_ignoram_5g_e_pesos(self):
        self.assertEqual(compra.extrair_capacidades("iPhone 15 5G 256GB 4999"), ["256GB"])
        self.assertEqual(compra.extrair_versoes("iPhone 15 5G 256GB 4999", 4999), [])
        self.assertEqual(compra.extrair_capacidades("咖啡豆 1200g 4G 128GB"), ["128GB"])
        v = compra.extrair_versoes("4+64G 500 8+256G 999", 500)
        self.assertEqual([x["rotulo"] for x in v], ["4+64GB", "8+256GB"])
        self.assertEqual(v[0]["preco"], 500.0)
        self.assertEqual(v[1]["preco"], 999.0)

    def test_condicao_negacao_e_brinde_novo(self):
        a1 = compra.analisar("非全新未拆 实拍", 1000)
        self.assertNotEqual(a1["sub_condicao"], "lacrado")
        self.assertIsNone(a1["nota_condicao"])
        a2 = compra.analisar("自用iPhone 15 送全新手机壳 3000", 3000)
        self.assertNotEqual(a2["nota_condicao"], 100)
        self.assertNotEqual(a2["sub_condicao"], "novo")
        a3 = compra.analisar("官翻全新 iPhone 15 256GB", 3500)
        self.assertNotEqual(a3["sub_condicao"], "lacrado")
        self.assertNotEqual(a3["sub_condicao"], "novo")
        self.assertTrue(any(x["id"] == "recondicionado" for x in a3["alertas"]))

    def test_do_item_reanalisa_descricao_completa(self):
        server.ITEM_CACHE.clear()
        server.ITEM_DETAIL_CACHE.clear()
        server.ITEM_CACHE["999000111222"] = {
            "id": "999000111222",
            "titulo": "iPhone 15 Pro",
            "preco_cny": 200.0,
            "alertas": [],
        }
        fake_det = {
            "id": "999000111222",
            "titulo": "iPhone 15 Pro",
            "descricao": "iPhone 15 Pro 定金 勿直接拍 曾进水",
            "preco_cny": 200.0,
            "imagens": ["https://img.alicdn.com/a.jpg"],
        }
        with mock.patch.object(server.gd, "detail_public", return_value=fake_det), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ):
            obj, st = server.do_item({"id": ["999000111222"], "refresh": ["1"]})
        self.assertEqual(st, 200)
        ids = {a["id"] for a in obj["item"]["alertas"]}
        self.assertIn("sinal", ids)
        self.assertIn("agua", ids)

    def test_do_sellers_para_ao_receber_risco(self):
        server.ITEM_DETAIL_CACHE.clear()
        chamadas = []

        def fake_det(oid, taxa=None):
            chamadas.append(oid)
            raise gd.GoofishRiskError("RGV587")

        with mock.patch.object(server.gd, "detail_public", side_effect=fake_det), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ):
            obj, st = server.do_sellers({"ids": ["100001", "100002", "100003", "100004", "100005", "100006"]})
        self.assertEqual(st, 200)
        self.assertEqual(obj["vendedores"], {})
        self.assertLess(len(chamadas), 6)

    def test_goofish_direct_erros_separados_e_webhook_sanitizado(self):
        s = gd._new_session({})
        resp_risk = mock.Mock()
        resp_risk.json.return_value = {"ret": ["RGV587_ERROR::SM::哎哟喂"]}
        with mock.patch.object(s, "post", return_value=resp_risk):
            with self.assertRaises(gd.GoofishRiskError):
                gd._request(s, gd.API_AWESOME_DETAIL, {"itemId": "1"}, retries_token=0)
        resp_sess = mock.Mock()
        resp_sess.json.return_value = {"ret": ["FAIL_SYS_SESSION_EXPIRED::Session"]}
        with mock.patch.object(s, "post", return_value=resp_sess):
            with self.assertRaises(gd.GoofishLoginRequired):
                gd._request(s, gd.API_SEARCH, {"keyword": "x"}, retries_token=0)

        old_w, old_a = server.WATCH_FILE, server.WATCH_ALERTS_FILE
        try:
            obj, st = server.do_watchlist(payload={"itens": [], "webhook": "file:///etc/passwd"})
            self.assertEqual(st, 200)
            self.assertEqual(server._watch_load().get("webhook"), "")
            server._alerts_save([{"ts": 100, "texto": "antigo"}, {"ts": 200, "texto": "novo"}])
            al = server._alerts_load()
            self.assertEqual([x["ts"] for x in al], [200, 100])
        finally:
            for f in (old_w, old_a):
                if os.path.exists(f):
                    os.unlink(f)


class VendedoresCatalogo(unittest.TestCase):
    """Vendedores do Goofish (sem login) + catálogo local, tudo com mocks offline."""

    def setUp(self):
        self.tmp = "/tmp/goofish_br_test_seller_catalog.json"
        if os.path.exists(self.tmp):
            os.unlink(self.tmp)
        self._old_file = server.SELLER_CATALOG_FILE
        server.SELLER_CATALOG_FILE = self.tmp
        server._catalog_reset_cache()
        server._SELLER_PROFILE_CACHE.clear()
        server._SELLER_GROUPS.clear()

    def tearDown(self):
        server.SELLER_CATALOG_FILE = self._old_file
        server._catalog_reset_cache()
        server._SELLER_PROFILE_CACHE.clear()
        server._SELLER_GROUPS.clear()
        if os.path.exists(self.tmp):
            os.unlink(self.tmp)

    def _perfil(self, uid="900001"):
        return {
            "seller_id": uid,
            "nick": "Loja Teste",
            "avatar": "https://img.alicdn.com/a.jpg",
            "bio": "loja de teste",
            "tags": ["卖家信用极好"],
            "level": "L5",
            "praise_pct": 99,
            "reviews": 100,
            "followers": 50,
            "items_total": 120,
            "verified": True,
            "url_goofish": f"https://www.goofish.com/personal?userId={uid}",
            "vendedor_info": {"total_itens": 120, "avaliacao_pct": 99, "confiabilidade": {"score": 95, "nivel": "otima"}},
        }

    def _card(self, oid, title, price, extra_tag=None):
        card_data = {
            "detailParams": {
                "itemId": oid, "title": title, "soldPrice": str(price),
                "picUrl": "https://img.alicdn.com/x.jpg",
            }
        }
        if extra_tag:
            card_data["itemLabelDataVO"] = {"r2": {"tagList": [{"text": extra_tag}]}}
        return {"cardType": 1, "cardData": card_data}

    def test_parse_seller_profile_anonimo(self):
        data = {
            "baseInfo": {"kcUserId": "900001", "userType": 1, "tags": {"real_name_certification_77": True}},
            "module": {
                "base": {"displayName": "Loja Teste", "avatar": {"avatar": "http://img.alicdn.com/a.jpg"},
                         "introduction": "  <b>loja</b>  teste ", "ylzTags": [{"text": "卖家信用极好"}]},
                "shop": {"level": "L5", "praiseRatio": 99, "reviewNum": 100, "score": 500},
                "social": {"followers": "50", "following": "3"},
                "tabs": {"item": {"number": 120}, "rate": {"number": "100"}},
            },
        }
        p = gd._parse_seller_profile(data, "900001")
        self.assertEqual(p["nick"], "Loja Teste")
        self.assertEqual(p["avatar"], "https://img.alicdn.com/a.jpg")
        self.assertEqual(p["bio"], "loja teste")
        self.assertEqual(p["followers"], 50)
        self.assertEqual(p["following"], 3)
        self.assertEqual(p["items_total"], 120)
        self.assertEqual(p["praise_pct"], 99)
        self.assertTrue(p["verified"])
        self.assertEqual(p["url_goofish"], "https://www.goofish.com/personal?userId=900001")
        self.assertIn("confiabilidade", p["vendedor_info"])

    def test_seller_items_paginacao_grupos_e_campos(self):
        resp = {
            "cardList": [self._card("101", "iPhone 15 全新", 4000, extra_tag="包邮")],
            "nextPage": True,
            "itemGroupList": [
                {"groupId": 1, "groupName": "全部", "itemNumber": 500, "defaultGroup": True},
                {"groupId": 2, "groupName": "手机", "itemNumber": 20, "defaultGroup": False},
            ],
        }
        with mock.patch.object(gd, "_api_data", return_value=resp) as m:
            out = gd.seller_items("900001", page=1, page_size=99, seller={"nick": "Loja Teste", "avatar": "https://x/a.jpg"})
        self.assertEqual(len(out["itens"]), 1)
        it = out["itens"][0]
        self.assertEqual(it["id"], "101")
        self.assertEqual(it["seller_id"], "900001")
        self.assertEqual(it["loja"], "Loja Teste")
        self.assertEqual(it["avatar_vendedor"], "https://x/a.jpg")
        self.assertIn("包邮", it["tags"])
        self.assertTrue(out["has_more"])
        self.assertEqual(out["total"], 500)
        self.assertEqual([g["group_name"] for g in out["groups"]], ["全部", "手机"])
        # payload limitado a 20 por pagina e maximo de 50 paginas
        payload = m.call_args[0][1]
        self.assertEqual(payload["pageSize"], 20)
        with mock.patch.object(gd, "_api_data", return_value={"cardList": [], "nextPage": True}):
            out2 = gd.seller_items("900001", page=999)
        self.assertEqual(out2["page"], 50)
        self.assertFalse(out2["has_more"])

    def test_suggest_le_campo_suggest(self):
        resp = {"items": [{"suggest": "iphone15", "bucketNum": 30}, {"suggest": "iphone 15 pro"}]}
        with mock.patch.object(gd, "_api_data", return_value=resp):
            out = gd.suggest("iphone")
        self.assertEqual([x["text"] for x in out], ["iphone15", "iphone 15 pro"])

    def test_extrair_seller_id(self):
        self.assertEqual(server._extrair_seller_id("2221403668794"), "2221403668794")
        self.assertEqual(server._extrair_seller_id("https://www.goofish.com/personal?userId=2221403668794&x=1"), "2221403668794")
        self.assertEqual(server._extrair_seller_id("https://www.goofish.com/person?userId=123456"), "123456")
        self.assertEqual(server._extrair_seller_id("texto qualquer"), "")
        # link de anuncio resolve o vendedor pelo detalhe publico
        with mock.patch.object(server.gd, "detail_public", return_value={"seller_id": "777777"}):
            self.assertEqual(server._extrair_seller_id("https://www.goofish.com/item?id=1110592704368"), "777777")

    def test_do_seller_anonimo(self):
        resp = {
            "cardList": [self._card("201", "Notebook usado", 1500)],
            "nextPage": True,
            "itemGroupList": [{"groupId": 9, "groupName": "全部", "itemNumber": 1, "defaultGroup": True}],
        }
        with mock.patch.object(server.gd, "seller_profile", return_value=self._perfil()), mock.patch.object(
            server.gd, "seller_items", return_value={
                "itens": [gd._parse_card(resp["cardList"][0], None)],
                "has_more": True, "groups": [{"group_id": 9, "group_name": "全部", "item_count": 1, "default": True}],
                "total": 120, "page": 1,
            },
        ) as msi, mock.patch.object(server, "get_rate", return_value=COTACAO):
            obj, st = server.do_seller({"id": ["900001"], "page": ["1"]})
        self.assertEqual(st, 200)
        self.assertEqual(obj["seller"]["nick"], "Loja Teste")
        self.assertEqual(obj["itens"][0]["id"], "201")
        self.assertEqual(obj["itens"][0]["seller_id"], "900001")
        self.assertTrue(obj["login_required"] is False)
        self.assertEqual(obj["fonte"], "goofish")
        self.assertFalse(obj["catalogo"]["importado"])
        self.assertEqual(msi.call_args.kwargs["seller"]["nick"], "Loja Teste")

    def test_import_sync_catalogo_busca_remove(self):
        pages = {
            1: {"itens": [gd._parse_card(self._card("301", "Sony 相机 A7", 5200), None),
                          gd._parse_card(self._card("302", "Sony 镜头 50mm", 1200), None)],
                "has_more": True, "groups": [], "total": 80, "page": 1},
            2: {"itens": [gd._parse_card(self._card("303", "Canon 相机 R6", 8000), None)],
                "has_more": False, "groups": [], "total": 80, "page": 2},
        }

        def fake_items(uid, page=1, **kw):
            itens = pages.get(page, {"itens": [], "has_more": False, "groups": [], "total": 80, "page": page})["itens"]
            for it in itens:
                it["seller_id"] = uid
                it["loja"] = "Loja Teste"
            return {**pages.get(page, {"has_more": False, "groups": [], "total": 80, "page": page}),
                    "itens": [dict(x) for x in itens]}

        with mock.patch.object(server.gd, "seller_profile", return_value=self._perfil()), mock.patch.object(
            server.gd, "seller_items", side_effect=fake_items
        ), mock.patch.object(server, "get_rate", return_value=COTACAO), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ):
            obj, st = server.do_catalog_import({"texto": "https://www.goofish.com/personal?userId=900001", "pages": 1})
            self.assertEqual(st, 200)
            self.assertTrue(obj["ok"])
            self.assertEqual(obj["adicionados"][0]["seller_id"], "900001")
            self.assertEqual(obj["adicionados"][0]["added"], 2)

            ls, st = server.do_catalog_sellers()
            self.assertEqual(ls["total_vendedores"], 1)
            self.assertEqual(ls["total_itens"], 2)
            self.assertEqual(ls["vendedores"][0]["cached_items"], 2)

            sr, st = server.do_seller_sync({"id": "900001", "pages": 2})
            self.assertEqual(st, 200)
            self.assertTrue(sr["ok"])
            self.assertEqual(sr["resultado"]["adicionados"], 1)
            self.assertEqual(sr["catalogo"]["itens_no_catalogo"], 3)
            self.assertFalse(sr["resultado"]["has_more"])

            cs, st = server.do_catalog_search({"q": ["sony"]})
            self.assertEqual(st, 200)
            self.assertEqual(cs["total"], 2)
            self.assertTrue(all("sony" in (x["titulo"] + " " + x.get("descricao", "")).lower() for x in cs["itens"]))
            cs2, _ = server.do_catalog_search({"q": ["相机"], "min": ["2000"]})
            self.assertEqual([x["id"] for x in cs2["itens"]][0], "303")
            cs3, _ = server.do_catalog_search({"seller": ["900001"], "sort": ["price"]})
            self.assertEqual([x["id"] for x in cs3["itens"]], ["302", "301", "303"])

            rm, st = server.do_catalog_remove({"id": "900001"})
            self.assertEqual(st, 200)
            self.assertEqual(rm["itens_removidos"], 3)
            ls2, _ = server.do_catalog_sellers()
            self.assertEqual(ls2["total_vendedores"], 0)

    def test_import_entrada_invalida(self):
        with mock.patch.object(server.gd, "seller_profile", return_value=self._perfil()), mock.patch.object(
            server.gd, "seller_items", return_value={"itens": [], "has_more": False, "groups": [], "page": 1}
        ), mock.patch.object(server, "get_rate", return_value=COTACAO):
            obj, st = server.do_catalog_import({"texto": "texto-sem-id"})
        self.assertEqual(st, 200)
        self.assertFalse(obj["ok"])
        self.assertEqual(len(obj["erros"]), 1)
        obj2, st2 = server.do_catalog_import({})
        self.assertEqual(st2, 400)


class AssistenteIA(unittest.TestCase):
    """Configuração da chave no servidor + cliente OpenAI-compatible, tudo offline."""

    def setUp(self):
        import ai_assist

        self.ia = ai_assist
        self.tmp = "/tmp/goofish_br_test_ai.json"
        if os.path.exists(self.tmp):
            os.unlink(self.tmp)
        self._old_file = ai_assist.AI_CONFIG_FILE
        self._old_usage = ai_assist.AI_USAGE_FILE
        self.usage_tmp = "/tmp/goofish_br_test_ai_usage.json"
        if os.path.exists(self.usage_tmp):
            os.unlink(self.usage_tmp)
        ai_assist.AI_CONFIG_FILE = self.tmp
        ai_assist.AI_USAGE_FILE = __import__("pathlib").Path(self.usage_tmp)
        ai_assist._CACHE.clear()
        self._envs = {k: os.environ.get(k) for k in list(ai_assist.ENV_KEYS) + ["GOOFISH_AI_BASE_URL", "GOOFISH_AI_MODEL"]}
        for k in ai_assist.ENV_KEYS:
            os.environ.pop(k, None)

    def tearDown(self):
        self.ia.AI_CONFIG_FILE = self._old_file
        self.ia.AI_USAGE_FILE = self._old_usage
        self.ia._CACHE.clear()
        for f in (self.usage_tmp,):
            if os.path.exists(f):
                os.unlink(f)
        for k, v in self._envs.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if os.path.exists(self.tmp):
            os.unlink(self.tmp)

    def test_config_salva_mascara_e_remove(self):
        c0 = self.ia.public_config()
        self.assertFalse(c0["has_key"])
        self.assertEqual(c0["model"], "deepseek-v4.1-flash")
        self.assertEqual(c0["base_url"], "https://opencode.ai/inference/go/openai/v1")
        c1 = self.ia.save_config({"api_key": "sk-teste-segredo-1234", "base_url": "https://api.exemplo.ai/v1/", "model": "deepseek-v4.1-flash-1214"})
        self.assertTrue(c1["has_key"])
        self.assertIn("1234", c1["key_hint"])
        self.assertNotIn("sk-teste-segredo", str(c1))
        self.assertEqual(c1["base_url"], "https://api.exemplo.ai/v1")
        self.assertEqual(oct(os.stat(self.tmp).st_mode & 0o777), "0o600")
        # chave em branco ou mascarada mantém a atual
        self.ia.save_config({"api_key": "", "model": "outro-modelo"})
        loaded = self.ia.load_config()
        self.assertEqual(loaded["api_key"], "sk-teste-segredo-1234")
        self.assertEqual(loaded["model"], "outro-modelo")
        self.ia.save_config({"api_key": c1["key_hint"]})
        self.assertEqual(self.ia.load_config()["api_key"], "sk-teste-segredo-1234")
        # clear_key remove
        c2 = self.ia.save_config({"clear_key": True})
        self.assertFalse(c2["has_key"])
        with self.assertRaises(ValueError):
            self.ia.save_config({"base_url": "ftp://x"})

    def test_env_key_fallback(self):
        os.environ["OPENCODE_GO_API_KEY"] = "sk-env-9999"
        c = self.ia.public_config()
        self.assertTrue(c["has_key"])
        self.assertEqual(c["key_hint"][-4:], "9999")
        self.assertEqual(self.ia.load_config()["api_key"], "sk-env-9999")
        # sem arquivo, chave só da Experiential Labs usa o provedor/modelo dela
        os.environ.pop("OPENCODE_GO_API_KEY")
        os.environ["EXPLABS_API_KEY"] = "sk-exp-1111"
        cfg = self.ia.load_config()
        self.assertEqual(cfg["base_url"], "https://api.experientiallabs.ai/v1")
        self.assertEqual(cfg["model"], "deepseek-v4.1-flash-1214")

    def _resp(self, content, status=200):
        r = mock.Mock()
        r.status_code = status
        r.text = str(content)
        r.json.return_value = {"choices": [{"message": {"content": content}}]}
        return r

    def test_testar_conexao_e_json(self):
        self.ia.save_config({"api_key": "sk-x", "base_url": "https://api.exemplo.ai/v1", "model": "m1"})
        with mock.patch.object(self.ia.requests, "post", return_value=self._resp("OK")) as post:
            res = self.ia.testar()
        self.assertEqual(res["model"], "m1")
        self.assertEqual(res["resposta"], "OK")
        body = post.call_args.kwargs
        self.assertEqual(post.call_args.args[0], "https://api.exemplo.ai/v1/chat/completions")
        self.assertEqual(body["headers"]["Authorization"], "Bearer sk-x")
        self.assertNotIn("x-opencode-session", body["headers"])
        # em endpoint opencode.ai envia o header de sessão exigido pelo Go
        self.ia.save_config({"base_url": "https://opencode.ai/inference/go/openai/v1", "model": "deepseek-v4.1-flash"})
        with mock.patch.object(self.ia.requests, "post", return_value=self._resp("OK")) as post2:
            self.ia.testar()
        self.assertTrue(post2.call_args.kwargs["headers"].get("x-opencode-session", "").startswith("ses_"))
        # resposta JSON entre markdown é aceita
        parsed = self.ia._extrair_json('```json\n{"consultas": ["a"]}\n```')
        self.assertEqual(parsed, {"consultas": ["a"]})
        # erro HTTP vira AIError sem vazar a chave
        r = mock.Mock(status_code=401, text="Unauthorized")
        r.json.return_value = {"error": {"message": "Invalid API key"}}
        with mock.patch.object(self.ia.requests, "post", return_value=r), mock.patch.object(self.ia, "_cache_get", return_value=None):
            with self.assertRaises(self.ia.AIError) as ctx:
                self.ia.testar()
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("sk-x", str(ctx.exception))

    def test_sem_chave_erro(self):
        with self.assertRaises(self.ia.AIError):
            self.ia.testar()

    def test_reescrever_e_rerank_validam(self):
        self.ia.save_config({"api_key": "sk-x"})
        fake_rewrite = {"consultas": ["llano散热器v12", "绿巨能 V12 笔记本散热器"], "excluir": ["配件", "支架"], "categoria": "cooler", "explicacao": "termo ajustado"}
        with mock.patch.object(self.ia, "_chat", return_value=(fake_rewrite, 0.1)):
            r = self.ia.reescrever_busca("llano v12")
        self.assertEqual(r["consultas"][0], "llano散热器v12")
        fake_rerank = {
            "avaliacoes": [
                {"id": "2", "relevancia": 30, "produto_principal": False, "risco": "alto", "motivo": "acessório", "riscos": ["não é o cooler"]},
                {"id": "1", "relevancia": 95, "produto_principal": True, "risco": "baixo", "motivo": "é o V12", "riscos": []},
                {"id": "999", "relevancia": 80},
            ],
            "resumo": "melhor é o 1",
        }
        itens = [
            {"id": "1", "titulo": "绿巨能 llano V12 散热器", "preco_cny": 168},
            {"id": "2", "titulo": "支架 para notebook", "preco_cny": 20},
        ]
        with mock.patch.object(self.ia, "_chat", return_value=(fake_rerank, 0.2)):
            r = self.ia.rerank("llano v12", itens)
        self.assertEqual([a["id"] for a in r["avaliacoes"]], ["1", "2"])
        self.assertEqual(r["avaliacoes"][0]["relevancia"], 95)
        self.assertFalse(r["avaliacoes"][1]["produto_principal"])
        self.assertEqual(r["resumo"], "melhor é o 1")

        fake_analise = {
            "resumo": "Cooler V12 usado", "produto_principal": True, "pontos_positivos": ["preço bom"],
            "riscos": ["usado"], "perguntas_vendedor": ["电池?"], "recomendacao": "avaliar", "justificativa": "confira estado",
        }
        with mock.patch.object(self.ia, "_chat", return_value=(fake_analise, 0.2)):
            a = self.ia.analisar({"id": "1", "titulo": "cooler", "preco_cny": 150})
        self.assertEqual(a["recomendacao"], "avaliar")
        self.assertEqual(a["perguntas_vendedor"], ["电池?"])

    def test_endpoints_servidor_ia(self):
        obj, st = server.do_ai_config_get()
        self.assertEqual(st, 200)
        self.assertFalse(obj["has_key"])
        obj, st = server.do_ai_config_post({"api_key": "sk-servidor-4321", "model": "deepseek-v4.1-flash-1214"})
        self.assertEqual(st, 200)
        self.assertTrue(obj["ok"])
        self.assertTrue(obj["config"]["has_key"])
        obj, st = server.do_ai_config_post({"base_url": "ftp://ruim"})
        self.assertEqual(st, 400)
        with mock.patch.object(server.ia, "testar", return_value={"model": "m", "resposta": "OK", "ms": 10}):
            obj, st = server.do_ai_test({})
        self.assertEqual((st, obj["ok"]), (200, True))
        with mock.patch.object(server.ia, "melhorar", return_value={
            "consultas": ["llano散热器v12"], "excluir": [], "categoria": "", "explicacao": "",
            "avaliacoes": [{"id": "1", "relevancia": 90}], "resumo": "ok", "erros": [],
        }):
            obj, st = server.do_ai_melhorar({"q": "llano v12", "itens": [{"id": "1", "titulo": "x"}]})
        self.assertEqual(st, 200)
        self.assertEqual(obj["avaliacoes"][0]["relevancia"], 90)
        with mock.patch.object(server.ia, "analisar", return_value={"resumo": "ok", "recomendacao": "avaliar"}):
            obj, st = server.do_ai_analisar({"item": {"id": "1", "titulo": "x"}})
        self.assertEqual((st, obj["analise"]["resumo"]), (200, "ok"))
        obj, st = server.do_ai_melhorar({"q": "", "itens": []})
        self.assertEqual(st, 400)


class Fase3Melhorias(unittest.TestCase):
    def setUp(self):
        import ai_assist

        self.ia = ai_assist
        self.cat_tmp = "/tmp/goofish_br_test_fase3_catalog.json"
        if os.path.exists(self.cat_tmp):
            os.unlink(self.cat_tmp)
        self._old_cat = server.SELLER_CATALOG_FILE
        server.SELLER_CATALOG_FILE = self.cat_tmp
        server._catalog_reset_cache()
        server._SELLER_PROFILE_CACHE.clear()
        server._SELLER_GROUPS.clear()
        for h in server.PROVIDER_HEALTH.values():
            h.update({"ok": True, "fails": 0, "circuit_until": 0, "motivo": ""})
        self._old_cache = ai_assist.AI_CONFIG_FILE
        self._old_usage = ai_assist.AI_USAGE_FILE
        self.ai_tmp = "/tmp/goofish_br_test_fase3_ai.json"
        self.usage_tmp2 = "/tmp/goofish_br_test_fase3_usage.json"
        for f in (self.ai_tmp, self.usage_tmp2):
            if os.path.exists(f):
                os.unlink(f)
        ai_assist.AI_CONFIG_FILE = __import__("pathlib").Path(self.ai_tmp)
        ai_assist.AI_USAGE_FILE = __import__("pathlib").Path(self.usage_tmp2)
        ai_assist._CACHE.clear()

    def tearDown(self):
        server.SELLER_CATALOG_FILE = self._old_cat
        server._catalog_reset_cache()
        server._SELLER_PROFILE_CACHE.clear()
        server._SELLER_GROUPS.clear()
        self.ia.AI_CONFIG_FILE = self._old_cache
        self.ia.AI_USAGE_FILE = self._old_usage
        self.ia._CACHE.clear()
        for f in (self.cat_tmp, self.ai_tmp, self.usage_tmp2):
            if os.path.exists(f):
                os.unlink(f)
        for h in server.PROVIDER_HEALTH.values():
            h.update({"ok": True, "fails": 0, "circuit_until": 0, "motivo": ""})

    def test_comparar_e_vendedor_ia(self):
        self.ia.save_config({"api_key": "sk-x"})
        fake_cmp = {
            "melhor_id": "1",
            "resumo": "O 1 é melhor",
            "ranking": [{"id": "2", "posicao": 2, "motivo": "caro"}, {"id": "1", "posicao": 1, "motivo": "bom"}],
            "pros_contras": [{"id": "1", "pros": ["barato"], "contras": []}, {"id": "999", "pros": ["x"]}],
            "alerta": "",
        }
        itens = [{"id": "1", "titulo": "Llano V12", "preco_cny": 168}, {"id": "2", "titulo": "Llano V12 novo", "preco_cny": 250}]
        with mock.patch.object(self.ia, "_chat", return_value=(fake_cmp, 0.1)):
            r = self.ia.comparar(itens, "llano v12")
        self.assertEqual(r["melhor_id"], "1")
        self.assertEqual([x["id"] for x in r["ranking"]], ["1", "2"])
        self.assertEqual(len(r["pros_contras"]), 1)
        fake_v = {
            "resumo": "Loja ok", "pontos_fortes": ["muitas vendas"], "riscos": [],
            "faixa_preco": "¥150-260", "recomendacao": "confiar", "justificativa": "boa reputação",
        }
        with mock.patch.object(self.ia, "_chat", return_value=(fake_v, 0.1)):
            v = self.ia.analisar_vendedor({"seller_id": "1", "nick": "Loja", "praise_pct": 99}, [{"titulo": "x", "preco_cny": 100}])
        self.assertEqual(v["recomendacao"], "confiar")
        with self.assertRaises(self.ia.AIError):
            self.ia.comparar(itens[:1])

    def test_limite_diario_uso(self):
        self.ia.save_config({"api_key": "sk-x"})
        old_limit = self.ia.DAILY_LIMIT
        self.ia.DAILY_LIMIT = 2
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"choices": [{"message": {"content": '{"ok": true}'}}]}
        try:
            with mock.patch.object(self.ia.requests, "post", return_value=resp):
                self.ia._chat([{"role": "user", "content": "a"}])
                self.ia._chat([{"role": "user", "content": "b"}])
                with self.assertRaises(self.ia.AIError) as ctx:
                    self.ia._chat([{"role": "user", "content": "c"}])
            self.assertIn("Limite diário", str(ctx.exception))
            self.assertEqual(self.ia._uso_hoje(), 2)
        finally:
            self.ia.DAILY_LIMIT = old_limit

    def test_do_search_auto_ia_fallback(self):
        self.ia.save_config({"api_key": "sk-x", "base_url": "https://api.exemplo.ai/v1", "model": "m"})
        item = gd._base_item("1110000000099", "绿巨能llano V12 散热器", 168, "", "Loja", "SP", None)
        with mock.patch.dict(os.environ, {"GOOFISH_AI_AUTO_SEARCH": "1"}), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ), mock.patch.object(server.gd, "suggest", return_value=[]), mock.patch.object(server.bg, "buscar_pagina", return_value=[]), mock.patch.object(
            server, "_fetch_hubbuy", side_effect=lambda termo, *a, **k: [{"offerId": "1110000000099", "title": "绿巨能llano V12 散热器", "price": "168", "platform": "xianyu"}] if termo == "llano散热器v12" else []
        ), mock.patch.object(server.ia, "reescrever_busca", return_value={"consultas": ["llano散热器v12"], "excluir": ["配件"]}), mock.patch.object(
            server, "do_catalog_search", return_value=({"itens": []}, 200)
        ), mock.patch.object(server.gd, "hitnum", return_value=10):
            server.PAGE_CACHE.clear()
            obj, st = server.do_search({"q": ["llano v12"], "ocultar_iscas": ["0"]})
        self.assertEqual(st, 200, obj)
        self.assertTrue(obj["ia_usada"])
        self.assertEqual(obj["consulta_usada"], "llano散热器v12")
        self.assertEqual(obj["itens"][0]["id"], "1110000000099")
        self.assertIn("ia", obj["fontes_usadas"])
        self.assertIn("llano散热器v12", obj["consultas_ia"])

    def test_do_search_catalogo_local_fallback(self):
        item = {"id": "555", "titulo": "Llano V12 散热器", "preco_cny": 160.0, "loja": "Loja", "alertas": [], "tags": []}
        with mock.patch.object(server.compra, "cotacao", return_value=COTACAO), mock.patch.object(
            server.gd, "suggest", return_value=[]
        ), mock.patch.object(
            server.bg, "buscar_pagina", return_value=[]
        ), mock.patch.object(server, "_fetch_hubbuy", return_value=[]), mock.patch.object(
            server, "do_catalog_search", return_value=({"itens": [dict(item)]}, 200)
        ), mock.patch.object(server.gd, "hitnum", return_value=1):
            server.PAGE_CACHE.clear()
            obj, st = server.do_search({"q": ["llano v12"], "ocultar_iscas": ["0"]})
        self.assertEqual(st, 200, obj)
        self.assertEqual(obj["fonte"], "catalogo")
        self.assertEqual(obj["itens"][0]["id"], "555")
        self.assertEqual(obj["fontes_usadas"], ["catalogo"])

    def test_provider_circuit_breaker(self):
        for i in range(3):
            server._provider_fail("hubbuy", "timeout")
        self.assertFalse(server._provider_disponivel("hubbuy"))
        server._provider_ok("hubbuy")
        self.assertTrue(server._provider_disponivel("hubbuy"))

    def test_monitor_vendedor_digest_e_watch(self):
        # cria vendedor no catálogo local
        with server.SELLER_LOCK:
            cat = server._catalog_load()
            cat["sellers"]["900001"] = {"seller_id": "900001", "nick": "Loja Teste", "added_at": 1.0, "profile_at": 1.0, "monitorar": True}
            cat["items"]["700"] = {
                "id": "700", "titulo": "绿巨能 llano V12 散热器", "preco_cny": 150.0, "loja": "Loja Teste",
                "seller_id": "900001", "alertas": [], "tags": [], "fonte": "goofish", "_first_seen": 1.0,
                "compra": {"score": 88, "nivel": "otima", "rotulo": "Ótima compra", "motivos": []},
            }
            server._catalog_save()
        # watch toggle
        obj, st = server.do_catalog_watch({"id": "900001", "monitorar": False})
        self.assertEqual((st, obj["monitorar"]), (200, False))
        with server.SELLER_LOCK:
            self.assertFalse(server._catalog_load()["sellers"]["900001"]["monitorar"])
            server._catalog_load()["sellers"]["900001"]["monitorar"] = True
            server._catalog_save()
        fake_new = {"adicionados": 1, "itens_novos": [{"id": "701", "titulo": "Cooler novo", "preco_cny": 99.0, "loja": "Loja Teste"}], "erro": None}
        with mock.patch.object(server, "_sync_seller", return_value=fake_new), mock.patch.object(
            server, "_seller_profile", return_value={"seller_id": "900001", "nick": "Loja Teste"}
        ), mock.patch.object(server, "_alerts_load", return_value=[]), mock.patch.object(server, "_alerts_save") as sal:
            alertas = server._check_seller_monitors()
        self.assertEqual(len(alertas), 1)
        self.assertEqual(alertas[0]["tipo"], "vendedor")
        self.assertIn("701", alertas[0]["texto"])
        self.assertTrue(sal.called)
        # digest usa itens do catálogo local
        res = server._gerar_digest({})
        self.assertTrue(res["ok"])
        self.assertIn("Resumo Goofish BR", res["texto"])
        self.assertIn("700", res["texto"])
        self.assertFalse(res["enviado"])

    def test_endpoints_ia_comparar_e_vendedor(self):
        self.ia.save_config({"api_key": "sk-servidor-1"})
        with mock.patch.object(server.ia, "comparar", return_value={"melhor_id": "1", "resumo": "ok", "ranking": [], "pros_contras": [], "alerta": ""}):
            obj, st = server.do_ai_comparar({"q": "x", "itens": [{"id": "1"}, {"id": "2"}]})
        self.assertEqual((st, obj["ok"]), (200, True))
        obj, st = server.do_ai_comparar({"q": "x", "itens": [{"id": "1"}]})
        self.assertEqual(st, 400)
        with mock.patch.object(server, "_seller_profile", return_value={"seller_id": "900001", "nick": "Loja Teste"}), mock.patch.object(
            server.ia, "analisar_vendedor", return_value={"resumo": "ok", "recomendacao": "confiar"}
        ):
            obj, st = server.do_ai_vendedor({"id": "900001"})
        self.assertEqual((st, obj["analise"]["recomendacao"]), (200, "confiar"))


class CSSBuyProvedor(unittest.TestCase):
    def setUp(self):
        import cssbuy_provider as cbp

        self.cbp = cbp
        self.tmp = "/tmp/goofish_br_test_cssbuy_session.json"
        if os.path.exists(self.tmp):
            os.unlink(self.tmp)
        self._old = cbp.SESSION_FILE
        cbp.SESSION_FILE = __import__("pathlib").Path(self.tmp)
        cbp._CACHE.clear()
        self._old_settings = server._CSSBUY_SETTINGS_FILE
        self.settings_tmp = "/tmp/goofish_br_test_cssbuy_settings.json"
        if os.path.exists(self.settings_tmp):
            os.unlink(self.settings_tmp)
        server._CSSBUY_SETTINGS_FILE = self.settings_tmp
        for h in server.PROVIDER_HEALTH.values():
            h.update({"ok": True, "fails": 0, "circuit_until": 0, "motivo": ""})

    def tearDown(self):
        self.cbp.SESSION_FILE = self._old
        self.cbp._CACHE.clear()
        server._CSSBUY_SETTINGS_FILE = self._old_settings
        for f in (self.tmp, self.settings_tmp):
            if os.path.exists(f):
                os.unlink(f)
        for h in server.PROVIDER_HEALTH.values():
            h.update({"ok": True, "fails": 0, "circuit_until": 0, "motivo": ""})

    def test_status_e_sessao(self):
        self.assertFalse(self.cbp.has_session())
        st = self.cbp.public_status()
        self.assertFalse(st["conectado"])
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "abc123456789xyz", "device_id": "dev1", "userinfo": {"nickName": "dark"}, "cookies": []}), encoding="utf-8")
        st = self.cbp.public_status()
        self.assertTrue(st["conectado"])
        self.assertEqual(st["usuario"], "dark")
        self.assertIn("xyz", st["token_hint"])
        self.assertNotIn("abc123456789", str(st))
        self.cbp.logout()
        self.assertFalse(self.cbp.has_session())

    def _resp(self, obj, status=200):
        r = mock.Mock()
        r.status_code = status
        r.text = json.dumps(obj)
        r.json.return_value = obj
        return r

    def test_login_obrigatorio(self):
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "tok", "cookies": []}), encoding="utf-8")
        with mock.patch.object(self.cbp.requests, "get", return_value=self._resp({"code": 9999, "msg": "login request"})):
            with self.assertRaises(self.cbp.CSSBuyLoginRequired):
                self.cbp.search("llano v12")
        with mock.patch.object(self.cbp.requests, "get", return_value=self._resp({"code": 401, "msg": "x"}, status=401)):
            with self.assertRaises(self.cbp.CSSBuyLoginRequired):
                self.cbp.search("llano v12")
        # sem token nem tenta rede
        self.cbp.logout()
        with mock.patch.object(self.cbp.requests, "get") as g:
            with self.assertRaises(self.cbp.CSSBuyLoginRequired):
                self.cbp.search("x")
            self.assertEqual(g.call_count, 0)

    def test_search_task_e_parse(self):
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "tok-123", "device_id": "dev1", "cookies": [{"name": "cf_clearance", "value": "ok"}]}), encoding="utf-8")
        task = self._resp({"code": 0, "data": "task-abc"})
        result = self._resp({"code": 0, "data": {"searchTaskResultVOList": [
            {"itemId": "978585976963", "itemName": "绿巨能 Llano V12 散热器", "itemPrice": "168.00",
             "itemImage": "http://img.alicdn.com/a.jpg", "itemUrl": "https://www.goofish.com/item?id=978585976963",
             "sellerName": "Loja X", "area": "SP"},
            {"itemName": "sem id", "itemUrl": "https://www.goofish.com/item?id=111222333444", "itemPrice": 99},
        ]}})
        with mock.patch.object(self.cbp.requests, "get", side_effect=[task, result]) as g:
            out = self.cbp.search("llano v12", page=1)
            self.assertGreaterEqual(g.call_count, 2)
        first_call = g.call_args_list[0]
        self.assertEqual(first_call.args[0], "https://www.cssbuy.com/api/v3/search/keyword")
        self.assertEqual(first_call.kwargs["params"]["source"], 11)
        self.assertEqual(first_call.kwargs["params"]["keyword"], "llano v12")
        self.assertEqual(first_call.kwargs["headers"]["Authorization"], "Bearer tok-123")
        self.assertEqual(first_call.kwargs["cookies"].get("cf_clearance"), "ok")
        self.assertEqual(g.call_args_list[1].args[0], "https://www.cssbuy.com/api/v3/search/result")
        self.assertEqual(g.call_args_list[1].kwargs["params"]["taskId"], "task-abc")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["offerId"], "978585976963")
        self.assertEqual(out[0]["price"], "168.00")
        self.assertEqual(out[0]["storeName"], "Loja X")
        self.assertEqual(out[1]["offerId"], "111222333444")
        self.assertEqual(out[0]["platform"], "xianyu")

    def test_fallback_cssbuy_no_do_search(self):
        raw = [{"offerId": "1110000000777", "title": "绿巨能 Llano V12 散热器 CSSBuy", "price": "168", "platform": "xianyu", "image": "", "storeName": "Loja CSSBuy"}]
        with mock.patch.dict(os.environ, {"GOOFISH_AI_AUTO_SEARCH": "0"}), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ), mock.patch.object(server.gd, "suggest", return_value=[]), mock.patch.object(
            server.gd, "hitnum", return_value=1
        ), mock.patch.object(server.bg, "buscar_pagina", return_value=[]), mock.patch.object(
            server, "_fetch_hubbuy", return_value=[]
        ), mock.patch.object(server, "_fetch_cssbuy", return_value=raw) as fcb, mock.patch.object(
            server, "do_catalog_search", return_value=({"itens": []}, 200)
        ), mock.patch.object(server.cbp, "has_session", return_value=True):
            server.PAGE_CACHE.clear()
            obj, st = server.do_search({"q": ["llano v12"], "ocultar_iscas": ["0"]})
        self.assertEqual(st, 200, obj)
        self.assertEqual(obj["fonte"], "cssbuy")
        self.assertEqual(obj["fontes_usadas"], ["cssbuy"])
        self.assertEqual(obj["itens"][0]["id"], "1110000000777")
        self.assertTrue(fcb.called)

    def test_ampliar_soma_cssbuy_ao_hubbuy(self):
        hb = [{"offerId": "1110000000888", "title": "Llano V12 Hubbuy", "price": "170", "platform": "xianyu", "image": "", "storeName": "Loja H"}]
        cb = [{"offerId": "1110000000999", "title": "Llano V12 CSSBuy", "price": "160", "platform": "xianyu", "image": "", "storeName": "Loja C"}]
        def fake_hubbuy(termo, *a, **k):
            return list(hb)
        with mock.patch.dict(os.environ, {"GOOFISH_AI_AUTO_SEARCH": "0"}), mock.patch.object(
            server.compra, "cotacao", return_value=COTACAO
        ), mock.patch.object(server.gd, "suggest", return_value=[]), mock.patch.object(
            server.gd, "hitnum", return_value=1
        ), mock.patch.object(server, "_fetch_hubbuy", side_effect=fake_hubbuy), mock.patch.object(
            server, "_fetch_cssbuy", return_value=cb
        ), mock.patch.object(server.cbp, "has_session", return_value=True):
            server.PAGE_CACHE.clear()
            obj, st = server.do_search({"q": ["llano v12"], "ocultar_iscas": ["0"], "similares": ["1"]})
        self.assertEqual(st, 200, obj)
        ids_res = {x["id"] for x in obj["itens"]}
        self.assertIn("1110000000888", ids_res)
        self.assertIn("1110000000999", ids_res)
        self.assertIn("cssbuy", obj["fontes_usadas"])
        self.assertIn("hubbuy", obj["fontes_usadas"])

    def test_cssbuy_cloudflare_usa_navegador_assistido(self):
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "tok", "cookies": []}), encoding="utf-8")
        server._CSSBUY_BROWSER_CACHE.clear()
        brutos = [{"itemId": "978585976963", "itemName": "Llano V12 via navegador", "itemPrice": "168",
                   "itemImage": "", "itemUrl": "https://www.goofish.com/item?id=978585976963", "sellerName": "Loja"}]
        esperado = [{"offerId": "978585976963", "title": "Llano V12 via navegador", "price": "168",
                     "platform": "xianyu", "image": "", "storeName": "Loja", "city": "", "source": "cssbuy"}]
        fake_proc = mock.Mock()
        fake_proc.poll.return_value = None

        def fake_popen(args, **kwargs):
            # simula a extensão entregando o resultado no /api/cssbuy/ingest
            n = server._cssbuy_ingest({"itens": brutos})
            self.assertEqual(n, 1)
            return fake_proc

        with mock.patch.dict(os.environ, {"GOOFISH_CSSBUY_BROWSER": "1"}), mock.patch.object(
            server, "_cssbuy_profile_ready", return_value=True
        ), mock.patch.object(server, "_cssbuy_chromium_exe", return_value="/usr/bin/chromium"), mock.patch.object(
            server.subprocess, "Popen", side_effect=fake_popen
        ) as popen, mock.patch.object(
            server.cbp, "search", side_effect=self.cbp.CSSBuyError("CSSBuy respondeu: Cloudflare verification failed")
        ):
            out = server._fetch_cssbuy("llano散热器v12", 1, timeout=30, force_browser=True)
        self.assertEqual(out, esperado)
        args = popen.call_args.args[0]
        self.assertTrue(any("--load-extension=" in a and "cssbuy_ext" in a for a in args))
        self.assertTrue(any("shopSearch?search=" in a for a in args))
        self.assertTrue(fake_proc.terminate.called)
        # segunda chamada usa cache do modo assistido (não abre navegador de novo)
        with mock.patch.dict(os.environ, {"GOOFISH_CSSBUY_BROWSER": "1"}), mock.patch.object(
            server, "_cssbuy_profile_ready", return_value=True
        ), mock.patch.object(server, "_cssbuy_chromium_exe", return_value="/usr/bin/chromium"), mock.patch.object(
            server.subprocess, "Popen", side_effect=fake_popen
        ) as popen2, mock.patch.object(
            server.cbp, "search", side_effect=self.cbp.CSSBuyError("Cloudflare verification failed")
        ):
            out2 = server._fetch_cssbuy("llano散热器v12", 1, timeout=30, force_browser=True)
        self.assertEqual(out2, esperado)
        self.assertFalse(popen2.called)

    def test_cssbuy_sem_auto_nao_abre_navegador(self):
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "tok", "cookies": []}), encoding="utf-8")
        server._CSSBUY_BROWSER_CACHE.clear()
        with mock.patch.dict(os.environ, {"GOOFISH_CSSBUY_BROWSER": "1"}), mock.patch.object(
            server.cbp, "search", side_effect=self.cbp.CSSBuyError("Cloudflare verification failed")
        ), mock.patch.object(server, "_fetch_cssbuy_browser") as nav:
            out = server._fetch_cssbuy("llano散热器v12", 1, timeout=30)
        self.assertEqual(out, [])
        self.assertFalse(nav.called)
        self.assertIn("Buscar no CSSBuy", server.PROVIDER_HEALTH["cssbuy"]["motivo"])
        # ligando auto_browser nas configurações, passa a abrir
        obj, st = server.do_cssbuy_settings({"auto_browser": True})
        self.assertEqual((st, obj["settings"]["auto_browser"]), (200, True))
        server._CSSBUY_BROWSER_CACHE.clear()
        with mock.patch.dict(os.environ, {"GOOFISH_CSSBUY_BROWSER": "1"}), mock.patch.object(
            server.cbp, "search", side_effect=self.cbp.CSSBuyError("Cloudflare verification failed")
        ), mock.patch.object(server, "_fetch_cssbuy_browser", return_value=[{"offerId": "1"}]) as nav2:
            out2 = server._fetch_cssbuy("llano散热器v12", 1, timeout=30)
        self.assertEqual(out2, [{"offerId": "1"}])
        self.assertTrue(nav2.called)

    def test_endpoint_cssbuy_search_explicito(self):
        self.cbp.SESSION_FILE.write_text(json.dumps({"token": "tok", "cookies": []}), encoding="utf-8")
        raw = [{"offerId": "1110000000123", "title": "Llano V12 CSSBuy", "price": "168", "platform": "xianyu", "image": "", "storeName": "Loja"}]
        with mock.patch.object(server, "_fetch_cssbuy", return_value=raw) as fc, mock.patch.object(
            server, "get_rate", return_value=COTACAO
        ):
            obj, st = server.do_cssbuy_search({"q": "llano v12"})
        self.assertEqual(st, 200, obj)
        self.assertTrue(obj["ok"])
        self.assertEqual(obj["itens"][0]["id"], "1110000000123")
        self.assertEqual(fc.call_args.kwargs.get("force_browser"), True)
        self.assertEqual(server.do_cssbuy_search({"q": ""})[1], 400)

    def test_endpoints_cssbuy_status_e_logout(self):
        with mock.patch.object(server.cbp, "public_status", return_value={"conectado": False, "token_hint": "", "usuario": ""}):
            obj, st = server.do_cssbuy_status()
        self.assertEqual((st, obj["conectado"]), (200, False))
        with mock.patch.object(server.cbp, "logout") as lo:
            obj, st = server.do_cssbuy_logout()
        self.assertEqual((st, obj["ok"]), (200, True))
        self.assertTrue(lo.called)


if __name__ == "__main__":
    unittest.main()
