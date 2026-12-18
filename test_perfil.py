import unittest
import test_estrategia
from banco import conectar
from mapa import catalogo


class Perfil(unittest.TestCase):
    def setUp(self):
        self.base=test_estrategia.Estrategia()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.c=self.base.c

    def dados(self,q=""):
        return self.c.get("/api/municipios/2208007/perfil?"+q).json["dados"]

    def test_rotas(self):
        for c in catalogo():
            self.assertEqual(self.c.get("/municipio/"+c).status_code,200)
        for c in ["abc","2200000"]:
            self.assertEqual(self.c.get("/municipio/"+c).status_code,404)
            self.assertEqual(self.c.get("/api/municipios/"+c+"/perfil").status_code,404)
        for q in ["municipio=3","ano=x","setor=55","mes=13","tema=x","tema=ativas&tema=ativas"]:
            self.assertEqual(self.c.get("/api/municipios/2208007/perfil?"+q).status_code,400)
        self.assertFalse(self.c.get("/api/municipios/2211001/perfil").json["dados"]["indicadores"]["registros"])
        self.assertFalse(self.dados("mes=3")["indicadores"]["registros"])

    def test_calculos(self):
        d=self.dados()
        i=d["indicadores"]
        self.assertEqual((i["ativas"],i["aberturas"],i["baixas"],i["saldo"]),(286,30,8,22))
        self.assertEqual((i["media"],i["mensal"],i["crescimento"],i["participacao"],i["posicao"]),(15,-50,50,50,1))
        self.assertEqual(len(i["lideres"]),2)
        self.assertEqual(d["medias"]["ativas"],dict(valor=286,n=2))
        self.assertEqual(d["setorial"]["linhas"][0]["parcela_base"],50)
        self.assertEqual(d["serie"][0]["variacao"],25)
        self.assertIsNone(d["serie"][2]["aberturas"])
        d=self.dados("ano=2026&mes=2&setor=1&tema=saldo")
        self.assertEqual(d["indicadores"]["ativas"],143)
        self.assertEqual(d["serie"][0]["comparado"],4)
        self.assertEqual(d["indicadores"]["lideres"],["Comércio"])

    def test_zero_e_parcial(self):
        with conectar(self.base.db) as db:
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0 WHERE ano=2026 AND mes=1")
        d=self.dados()
        self.assertIsNone(d["indicadores"]["mensal"])
        self.assertEqual(d["serie"][0]["saldo"],-4)
        self.assertEqual(d["serie"][0]["aberturas"],0)
        self.base.test_importacao()
        self.assertIsNone(self.dados()["indicadores"]["ativas"])
        self.assertEqual(self.dados("mes=3&setor=1")["indicadores"]["saldo"],7)
