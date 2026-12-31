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

    def test_pos_processar(self):
        self.assertEqual(self.at._pos_processar("99 novos iPhone", "zh-CN", "pt"), "99% novo(a) iPhone")
        self.assertIn("versão chinesa", self.at._pos_processar("Banco Nacional iPhone", "zh-CN", "pt"))
        self.assertEqual(self.at._pos_processar("olá", "pt", "zh-CN"), "olá")

    def test_lote_ordem_e_cache(self):
        resp = mock.Mock()
        resp.json.return_value = ["um", "dois"]
        with mock.patch.object(self.at.SESSION, "get", return_value=resp) as get:
            r1 = self.at.traduzir_lote(["a", "b"], "zh-CN", "pt")
            r2 = self.at.traduzir_lote(["a", "b"], "zh-CN", "pt")
        self.assertEqual(r1, ["um", "dois"])
        self.assertEqual(r2, ["um", "dois"])
        self.assertEqual(get.call_count, 1)

    def test_vazio_preservado(self):
        with mock.patch.object(self.at.SESSION, "get", side_effect=RuntimeError("sem rede")):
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
        try:
            with urllib.request.urlopen(self.url + path, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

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


if __name__ == "__main__":
    unittest.main()
