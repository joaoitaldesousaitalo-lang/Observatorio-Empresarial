from io import BytesIO, StringIO
import csv
import unittest
from unittest.mock import patch
from openpyxl import load_workbook
from app import app
from relatorios import TIPOS, FORMATOS
import test_estrategia

URL="/api/relatorios/"


def filtros(tipo,**extra):
    q=dict(tipo=tipo,inicio="2026-01",fim="2026-12",criterio="ativas",indicador="aberturas",orientacao="retrato")
    if tipo=="mensal":
        q["fim"]=q["inicio"]
    if tipo=="municipal":
        q["municipio"]=1
    if tipo=="comparativo":
        q["municipio"]=[1,2]
    q.update(extra)
    return q


class Relatorios(unittest.TestCase):
    def setUp(self):
        self.base=test_estrategia.Estrategia()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.c=self.base.c

    def previa(self,q):
        resposta=self.c.get(URL+"preview",query_string=q)
        self.assertEqual(resposta.status_code,200,resposta.json.get("erro"))
        return resposta.json["dados"]

    def gerar(self,q,fmt,d):
        return self.c.post(URL+"gerar/"+fmt,query_string=q,headers={"X-Previa":d["revisao"]})

    def test_formatos(self):
        for tipo in TIPOS:
            q=filtros(tipo)
            d=self.previa(q)
            for fmt in FORMATOS:
                resp=self.gerar(q,fmt,d)
                self.assertEqual(resp.status_code,200)
                self.assertIn("attachment",resp.headers["Content-Disposition"])
                if fmt=="pdf":
                    self.assertTrue(resp.data.startswith(b"%PDF"))
                elif fmt=="xlsx":
                    wb=load_workbook(BytesIO(resp.data))
                    self.assertIn("Histórico Empresarial",wb.sheetnames)
                    self.assertEqual(wb["Indicadores"].freeze_panes,"B5")
                    self.assertIsNotNone(wb["Indicadores"].auto_filter.ref)
                    if tipo=="ranking":
                        self.assertEqual(wb["Ranking Municipal"].max_row,228)
                    wb.close()
                else:
                    linhas=list(csv.reader(StringIO(resp.data.decode("utf-8-sig")),delimiter=";"))
                    self.assertIn("Piauí",linhas[1][0])
                    self.assertTrue(all(len(l)==11 for l in linhas))
        h=self.c.get(URL+"historico").json["dados"]
        self.assertEqual(len(h),21)
        self.assertEqual(h[0]["status"],"Gerado")

    def test_dashboard(self):
        q=filtros("executivo",fim="2026-02")
        d=self.previa(q)
        i=self.c.get("/api/indicadores?ano=2026").json["dados"]
        dados=d["secoes"][0]["linhas"][0]
        self.assertEqual(dados[:4],[i[k] for k in ("ativas","aberturas","baixas","saldo")])
        wb=load_workbook(BytesIO(self.gerar(q,"xlsx",d).data))
        self.assertEqual(wb["Indicadores"]["E5"].value,.5)
        self.assertEqual(wb["Indicadores"]["E5"].number_format,"0.00%")
        self.assertEqual(wb["Indicadores"]["A5"].data_type,"n")
        self.assertEqual(wb["Indicadores"]["A5"].value,572)
        wb.close()
        q=filtros("municipal",fim="2026-02",setor=1)
        self.assertEqual(self.previa(q)["secoes"][0]["linhas"][0][:4],[143,15,4,11])

    def test_validacao(self):
        d=self.previa(filtros("comparativo",inicio="2026-02",fim="2026-02",de="2026-01",ate="2026-01"))
        self.assertEqual(d["secoes"][1]["linhas"][0][1:5],[10,20,-10,-50])
        for q in [filtros("anual",fim="2026-11"),filtros("mensal",fim="2026-02"),filtros("inexistente"),
                  filtros("ranking",setor=900),filtros("municipal",municipio=[1,2]),filtros("ranking",x="abc"),
                  filtros("ranking",inicio="2000-01"),filtros("ranking",municipio=[1,1])]:
            self.assertEqual(self.c.get(URL+"preview",query_string=q).status_code,400)
        q=filtros("mensal",inicio="2026-03",fim="2026-03")
        d=self.previa(q)
        self.assertIn("Não existem dados",d["resumo"])
        self.base.test_importacao()
        self.assertEqual(self.gerar(q,"pdf",d).status_code,409)
        self.assertEqual(self.c.get(URL+"historico").json["dados"],[])

    def test_falha_e_texto(self):
        from banco import conectar
        with conectar(self.base.db) as db:
            db.execute("UPDATE municipios SET nome='=1+2' WHERE id=1")
        q=filtros("mensal")
        d=self.previa(q)
        self.assertIn("'=1+2",self.gerar(q,"csv",d).data.decode("utf-8-sig"))
        wb=load_workbook(BytesIO(self.gerar(q,"xlsx",d).data))
        self.assertEqual(wb["Ranking Municipal"]["B5"].data_type,"s")
        wb.close()
        with patch.dict(FORMATOS,{"pdf":(lambda d:1/0,"application/pdf")}),self.assertLogs(app.logger,level="ERROR"):
            self.assertEqual(self.gerar(q,"pdf",d).status_code,500)
        self.assertEqual(self.c.get(URL+"historico").json["dados"][0]["status"],"Falha")
