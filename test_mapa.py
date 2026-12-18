import json
import unittest

import test_estrategia


class Mapa(unittest.TestCase):
    def setUp(self):
        self.base = test_estrategia.Estrategia()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.c = self.base.c

    def dados(self, filtros=""):
        return self.c.get("/api/mapa/indicadores?"+filtros).json["dados"]

    def test_malha(self):
        with self.c.get("/api/mapa/municipios") as r:
            itens = json.loads(r.data)["features"]
        self.assertEqual(len(itens), 224)
        codigos = {i["properties"]["codigo"] for i in itens}
        self.assertEqual(len(codigos), 224)
        self.assertEqual(codigos, {i["codigo"] for i in self.dados()["municipios"]})
        for f in itens:
            self.assertIn(f["geometry"]["type"], ("Polygon","MultiPolygon"))
            self.assertRegex(f["properties"]["codigo"], r"^22[0-9]{5}$")

    def test_picos(self):
        d = self.dados("ano=2026&setor=1")
        self.assertEqual(d["associados"], 2)
        self.assertFalse(d["avisos"])
        p = next(r for r in d["municipios"] if r["nome"] == "Picos")
        self.assertEqual(p["codigo"], "2208007")
        self.assertEqual((p["ativas"],p["aberturas"],p["baixas"],p["saldo"]), (143,15,4,11))
        self.assertEqual((p["crescimento"],p["participacao"]), (50,50))
        self.assertEqual(p["lideres"], ["Comércio"])
        self.assertEqual(sum(r["ativas"] is None for r in d["municipios"]), 222)
        self.assertTrue(all(r["saldo"] is None for r in self.dados("ano=2026&mes=6")["municipios"]))

    def test_filtros(self):
        for f in ("ano=1","mes=13","mes=1&mes=2","setor=99","municipio=1","ano=2025 OR 1"):
            self.assertEqual(self.c.get("/api/mapa/indicadores?"+f).status_code,400)

    def test_associacao(self):
        from banco import conectar
        with conectar(self.base.db) as db:
            db.execute("INSERT INTO municipios(nome) VALUES ('PICOS'),('Sem correspondência'),('Parnaiba')")
        d = self.dados()
        self.assertEqual(len(d["avisos"]), 3)
        self.assertEqual(d["associados"], 2)

    def test_importacao(self):
        self.base.test_importacao()
        d = self.dados("setor=1&mes=3")
        p = next(r for r in d["municipios"] if r["nome"] == "Picos")
        self.assertEqual(p["saldo"], 7)
        self.assertIsNone(p["participacao"])
        self.assertIsNone(p["crescimento"])
