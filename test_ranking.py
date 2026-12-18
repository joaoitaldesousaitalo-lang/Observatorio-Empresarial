import unittest
import test_estrategia
from banco import conectar

URL = "/api/ranking/empresarial"


class Ranking(unittest.TestCase):
    def setUp(self):
        self.base = test_estrategia.Estrategia()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.c = self.base.c

    def consulta(self, q=""):
        return self.c.get(URL+"?"+q).json["dados"]

    def picos(self, q=""):
        return next(r for r in self.consulta(q)["municipios"] if r["nome"] == "Picos")

    def test_empates(self):
        r = self.picos()
        self.assertEqual(r["ativas"],286)
        self.assertEqual(len(r["ranking"]),6)
        for k, v in r["ranking"].items():
            self.assertEqual(v["posicao"],1)
            self.assertEqual(v["variacao"], None if k=="crescimento" else 0)
        self.assertEqual(r["participacao"],50)
        self.assertEqual(r["crescimento"],50)
        self.assertEqual(self.consulta()["com_registros"],2)

    def test_evolucao(self):
        with conectar(self.base.db) as db:
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0 WHERE ano=2025 AND municipio_id=1")
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0 WHERE ano=2026 AND municipio_id=2")
        d = self.consulta("setor=1&mes=1")
        p, a = [next(r for r in d["municipios"] if r["nome"]==n) for n in ("Picos","Altos")]
        self.assertNotIn("crescimento",p["ranking"])
        self.assertEqual(p["ranking"]["aberturas"]["variacao"],1)
        self.assertEqual(a["ranking"]["aberturas"]["variacao"],-1)
        self.assertEqual(a["ranking"]["participacao"]["posicao"],2)
        self.assertEqual((a["aberturas"],a["saldo"],a["crescimento"]),(0,-2,-100))

    def test_cobertura(self):
        self.assertFalse(self.picos("mes=5")["ranking"])
        self.assertEqual(self.consulta("ano=2020")["com_registros"],0)
        self.base.test_importacao()
        r = self.picos("setor=1")
        self.assertEqual(r["aberturas"],24)
        self.assertIsNone(r["ranking"]["aberturas"]["variacao"])
        self.assertNotIn("aberturas",self.picos()["ranking"])

    def test_filtros(self):
        for q in ["ano=x","ano=2025&ano=2026","mes=13","setor=999","municipio=1","tema=xyz"]:
            self.assertEqual(self.c.get(URL+"?"+q).status_code,400)
        self.assertIn("ativas", self.c.get("/api/ranking").json["dados"])
