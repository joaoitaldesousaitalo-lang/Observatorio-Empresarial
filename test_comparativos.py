import unittest
import test_estrategia
from banco import conectar


class Comparativos(unittest.TestCase):
    def setUp(self):
        self.base=test_estrategia.Estrategia()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()

    def consultar(self,status=200,**extra):
        params=dict(municipio=[1,2],setor=[1,2],modo="municipios",tipo="acumulado",
                    inicio="2026-01",fim="2026-02",de="2025-01",ate="2025-02",indicador="aberturas")
        params.update(extra)
        res=self.base.c.get("/api/comparativos",query_string=params)
        self.assertEqual(res.status_code,status,res.json.get("erro"))
        return res.json.get("dados")

    def test_acumulado(self):
        d=self.consultar()
        self.assertEqual(d["totais"],[60,40])
        r=d["municipios"][0]
        self.assertEqual(r["atual"]["ativas"],286)
        self.assertEqual(r["atual"]["media"],15)
        self.assertEqual(r["atual"]["mensal"],-50)
        self.assertEqual(r["atual"]["posicao"],1)
        self.assertEqual(r["comparacoes"]["aberturas"]["periodo"]["variacao"],50)
        self.assertEqual(d["setores"][0]["atual"]["participacao"],50)
        self.assertEqual(r["tendencia"],"Redução")
        self.assertEqual(self.consultar(modo="setores",municipio=1,setor=1)["setores"][0]["atual"]["participacao"],100)

    def test_periodos(self):
        d=self.consultar(tipo="consecutivos",inicio="2026-02",de="2026-01",ate="2026-01")
        self.assertEqual(d["municipios"][0]["anterior"]["aberturas"],20)
        self.assertEqual(len(d["meses"]),12)
        d=self.consultar(tipo="mes",inicio="2026-02",de="2025-02")
        self.assertEqual(d["municipios"][0]["anterior"]["aberturas"],12)
        d=self.consultar(tipo="ano",fim="2026-12",ate="2025-12")
        self.assertIsNone(d["totais"][0])
        d=self.consultar(tipo="livre",de="2025-02")
        v=d["municipios"][0]["comparacoes"]["aberturas"]["periodo"]
        self.assertEqual(v["diferenca"],18)
        self.assertIsNone(v["variacao"])
        d=self.consultar(tipo="livre",inicio="2025-12")
        self.assertEqual(d["municipios"][0]["atual"]["aberturas"],46)

    def test_validacao(self):
        for params in [dict(municipio=1),dict(municipio=[1,1]),dict(municipio=[1,2,3,4,5,6]),
                       dict(setor=999),dict(fim="2026-13"),dict(inicio="2026-03"),dict(tipo="ano"),
                       dict(ate="2025-04"),dict(x=1),dict(indicador="id"),dict(tipo="livre",inicio="1900-01")]:
            self.consultar(400,**params)

    def test_zero(self):
        with conectar(self.base.db) as db:
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0 WHERE ano=2026 AND mes=1")
        r=self.consultar()["municipios"][0]
        self.assertIsNone(r["atual"]["mensal"])
        self.assertEqual(r["serie"][0],0)
        self.assertEqual(self.consultar(indicador="saldo")["municipios"][0]["serie"][0],-4)
        d=self.consultar(tipo="livre",inicio="2024-01",fim="2024-03")
        self.assertEqual(d["cobertura"][0],0)

    def test_importacao(self):
        self.base.test_importacao()
        d=self.consultar(tipo="mes",inicio="2026-03",fim="2026-03",de="2025-03",ate="2025-03",setor=1)
        self.assertEqual(d["municipios"][0]["atual"]["saldo"],7)
        self.assertIsNone(d["municipios"][1]["atual"]["saldo"])
        self.assertIsNone(d["municipios"][0]["atual"]["participacao"])
