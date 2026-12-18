"""Base sintética mínima para verificar referências, cobertura e filtros."""
import io
import tempfile
import unittest
from pathlib import Path

from app import app
from apoio_testes import cliente
from banco import conectar, inicializar

URL = "/api/indicadores/estrategicos"


class Estrategia(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.db = Path(pasta.name) / "amostra.db"
        self.addCleanup(app.config.update, BANCO=app.config["BANCO"])
        app.config["BANCO"] = self.db
        inicializar(self.db)
        self.c = cliente()
        with conectar(self.db) as db:
            db.execute("INSERT INTO municipios(nome) VALUES ('Picos'),('Altos')")
            db.execute("INSERT INTO setores(nome) VALUES ('Comércio'),('Serviços')")
            for ano, mes, a, estoque in [(2025,1,4,100), (2025,2,6,120), (2025,12,8,130),
                                         (2026,1,10,140), (2026,2,5,143)]:
                for m in (1,2):
                    for s in (1,2):
                        db.execute("""INSERT INTO movimentacao_empresarial
                            (municipio_id,setor_id,ano,mes,ativas,aberturas,baixas)
                            VALUES (?,?,?,?,?,?,2)""", (m,s,ano,mes,estoque,a))

    def dados(self, params=""):
        r = self.c.get(URL + "?" + params)
        self.assertEqual(r.status_code, 200)
        return r.json["dados"]

    def test_estoque_e_acumulado(self):
        d = self.dados()
        i = d["indicadores"]
        self.assertEqual((i["aberturas"],i["baixas"],i["saldo"],i["media"],i["ativas"]),
                         (60,16,44,30,572))
        self.assertAlmostEqual(i["razao"],100*16/60)
        self.assertEqual(d["referencia"],"02/2026")
        c = d["comparativos"]
        self.assertEqual(c["mensal"]["percentual"], -50)
        self.assertEqual(c["acumulado"]["anterior"],40)
        self.assertEqual(c["acumulado"]["percentual"],50)
        self.assertEqual(c["acumulado"]["diferenca"],20)
        self.assertAlmostEqual(c["anual"]["percentual"],-100/6)
        self.assertEqual(self.dados("mes=2")["comparativos"], c)

    def test_virada_e_filtros(self):
        d = self.dados("ano=2026&mes=01&municipio=1&setor=2")
        self.assertEqual(d["indicadores"]["ativas"],140)
        self.assertEqual(d["comparativos"]["mensal"]["base"],"12/2025")
        self.assertEqual(d["comparativos"]["mensal"]["percentual"],25)
        self.assertEqual(d["comparativos"]["anual"]["percentual"],150)
        self.assertEqual(d["municipal"]["linhas"][0]["participacao"],100)
        self.assertEqual(d["setorial"]["lideres"],["Serviços"])
        for q in ("ano=x","mes=13","municipio=0","setor=99","mes=2&mes=1","extra=1"):
            self.assertEqual(self.c.get(URL+"?"+q).status_code,400)

    def test_empates_e_participacao(self):
        d = self.dados()
        self.assertEqual(d["municipal"]["lideres"],["Altos","Picos"])
        self.assertEqual(d["setorial"]["lideres"],["Comércio","Serviços"])
        for grupo in ("municipal","setorial"):
            self.assertEqual(d[grupo]["denominador"],60)
            self.assertEqual([r["participacao"] for r in d[grupo]["linhas"]],[50,50])

    def test_ausencia_e_defasagem(self):
        d = self.dados("ano=2024&mes=8")
        self.assertIsNone(d["indicadores"]["aberturas"])
        self.assertIsNone(d["faltas"][0]["ultima"])
        self.assertIsNone(self.dados("ano=2024")["referencia"])
        with conectar(self.db) as db:
            db.execute("""UPDATE movimentacao_empresarial SET mes=4
                       WHERE ano=2026 AND mes=2 AND municipio_id=2 AND setor_id=1""")
        d = self.dados("mes=2")
        self.assertEqual(d["faltas"][0]["ultima"],"01/2026")
        self.assertIsNone(d["indicadores"]["ativas"])
        self.assertIsNone(d["indicadores"]["media"])
        self.assertIsNone(d["comparativos"]["anual"]["percentual"])
        self.assertEqual(d["municipal"]["lideres"],[])
        self.assertIsNone(d["municipal"]["linhas"][0]["participacao"])
        self.assertIsNone(self.dados("municipio=1")["indicadores"]["ativas"])
        self.assertIsNone(self.dados()["comparativos"]["acumulado"]["atual"])

    def test_zero(self):
        with conectar(self.db) as db:
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0,ativas=0 WHERE ano=2026")
        d = self.dados()
        self.assertEqual(d["indicadores"]["ativas"],0)
        self.assertEqual(d["indicadores"]["saldo"],-16)
        self.assertIsNone(d["indicadores"]["razao"])
        self.assertIsNone(d["comparativos"]["mensal"]["percentual"])
        self.assertEqual(d["comparativos"]["mensal"]["diferenca"],0)
        self.assertEqual(d["comparativos"]["anual"]["percentual"],-100)
        self.assertEqual(d["setorial"]["lideres"],[])
        self.assertIsNone(d["setorial"]["linhas"][0]["participacao"])

    def test_visual(self):
        url = "/api/analise-visual"
        d = self.c.get(url+"?ano=2026&comparar=2025&mes=2&municipio=1&setor=2").json["dados"]
        self.assertEqual(len(d["serie"]), 12)
        self.assertEqual(d["equivalentes"], dict(meses=2, atual=15, outro=10))
        self.assertEqual(d["indicadores"]["aberturas"], 5)
        self.assertEqual([p["aberturas"] for p in d["serie"][:3]], [10,5,None])
        self.assertEqual([p["comparado"] for p in d["serie"][:3]], [4,6,None])
        self.assertEqual(d["serie"][1]["ativas"], 143)
        self.assertEqual(d["setorial"]["linhas"][0]["participacao"], 100)
        for q in ("ano=2026&comparar=2026","comparar=x","comparar=2024",
                  "comparar=2025&comparar=2025","mes=0","setor=99"):
            self.assertEqual(self.c.get(url+"?"+q).status_code, 400)
        self.assertFalse(self.c.get(url+"?ano=2023").json["dados"]["serie"])
        with conectar(self.db) as db:
            db.execute("UPDATE movimentacao_empresarial SET aberturas=0 WHERE ano=2026 AND mes=1")
            db.execute("UPDATE movimentacao_empresarial SET mes=3 WHERE ano=2026 AND mes=2 AND municipio_id=2")
        d = self.c.get(url).json["dados"]
        self.assertEqual(d["serie"][0]["saldo"], -8)
        self.assertEqual(d["equivalentes"], dict(meses=1, atual=0, outro=16))
        self.assertEqual(d["serie"][0]["aberturas"], 0)
        self.assertIsNone(d["serie"][1]["comparado"])
        self.assertIsNone(d["serie"][1]["ativas"])
        self.assertFalse(d["indicadores"]["completo"])

    def test_importacao(self):
        csv = "municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;150;9;2"
        d = self.c.post("/api/importacoes/validar",data={"arquivo":(io.BytesIO(csv.encode()),"a.csv")}).json["dados"]
        self.assertEqual(self.dados()["referencia"],"02/2026")
        self.assertEqual(self.c.post("/api/importacoes/confirmar",json={
            "token":d["token"],"sha256":d["sha256"],"confirmar":True}).status_code,200)
        self.assertEqual(self.dados()["referencia"],"03/2026")
        self.assertEqual(self.dados("municipio=1&setor=1")["indicadores"]["ativas"],150)
        self.assertIsNone(self.dados()["indicadores"]["ativas"])
        visual = self.c.get("/api/analise-visual?municipio=1&setor=1").json["dados"]
        self.assertEqual(visual["serie"][2]["saldo"],7)
