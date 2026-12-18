"""Testes do módulo de planilhas em cópias descartáveis da amostra."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from openpyxl import Workbook
from app import app
from apoio_testes import cliente
from banco import conectar
from importar import importar
from importacoes import pendentes, retirar
from planilha import TAMANHO, COLUNAS

API = "/api/importacoes/"
CAB = ";".join(COLUNAS) + "\n"
LINHA = "Teresina;Serviços;2027;1;30000;40;11\n"


class Importacoes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "base.db"
        importar(caminho=self.db)
        self.addCleanup(app.config.update, BANCO=app.config["BANCO"])
        app.config["BANCO"] = self.db
        self.c = cliente()

    def tearDown(self):
        for token in list(pendentes):
            retirar(token)[-1].cancel()

    def enviar(self, conteudo, nome="amostra.csv", status=200):
        if isinstance(conteudo, str):
            conteudo = conteudo.encode()
        r = self.c.post(API+"validar", data={"arquivo": (io.BytesIO(conteudo), nome)})
        r.request.input_stream.close()
        self.assertEqual(r.status_code, status, r.json)
        return r.json["dados"]

    def confirmar(self, d, status=200, **extras):
        dados = dict(token=d["token"], sha256=d["sha256"], confirmar=True)
        dados.update(extras)
        r = self.c.post(API+"confirmar", json=dados)
        self.assertEqual(r.status_code, status, r.json)
        return r.json["dados"]

    def total(self):
        return self.c.get("/api/health").json["dados"]["registros"]

    def test_modelo_e_cancelamento(self):
        modelo = self.c.get(API+"modelo")
        d = self.enviar(modelo.data, "modelo.xlsx")
        self.assertEqual(d["totais"]["duplicados"], 1)
        self.assertEqual(self.total(), 1440)
        self.confirmar(d, 400, confirmar=False)
        self.assertEqual(self.c.post(API+"cancelar", json={"token": d["token"]}).status_code, 200)
        self.confirmar(d, 410)
        self.assertEqual(self.total(), 1440)
        self.confirmar(self.enviar(modelo.data, "modelo.xlsx"))
        self.assertEqual(self.total(), 1441)

    def test_csv_historico_e_indicadores(self):
        texto = (CAB+LINHA+LINHA).replace(";", ",").encode("cp1252")
        d = self.enviar(texto)
        self.assertEqual(d["totais"]["duplicados"], 1)
        self.assertEqual(self.total(), 1440)
        self.assertEqual(self.confirmar(d)["importados"], 1)
        self.confirmar(d, 410)
        self.assertEqual(self.c.get("/api/indicadores?ano=2027").json["dados"]["saldo"], 29)
        self.assertEqual(self.enviar(CAB+LINHA)["totais"]["duplicados"], 1)
        h = self.c.get(API+"historico?arquivo=amostra&status=sucesso").json["dados"]
        self.assertEqual(h["total"], 1)
        self.assertEqual(h["registros"][0]["inseridos"], 1)

    def test_linhas_invalidas(self):
        linhas = ["X;Y;2026;13;-1;2.5;", "Teresina;Serviços;2025;1;0;1;1",
                  LINHA.strip(), LINHA.replace("30000", "30001").strip()]
        d = self.enviar(CAB+"\n".join(linhas))
        self.assertIsNone(d["token"])
        self.assertEqual(d["totais"], dict(validos=1, conflitos=2, invalidos=1, duplicados=0))
        self.assertEqual(d["linhas"][0]["linha"], 2)
        self.assertIn("aberturas", d["linhas"][0]["descricao"])
        self.assertEqual(self.total(), 1440)

    def test_limites_e_formatos(self):
        for blob, nome in [(b"", "a.csv"), (CAB, "a.csv"), (CAB+LINHA,"a.xlsm"),
                           (b"arquivo", "a.xlsx"), ("municipio\nA", "a.csv"),
                           (CAB+LINHA*2001,"a.csv"), (b"a\x00b","a.csv")]:
            self.enviar(blob, nome, 422)
        self.enviar(b"x"*(TAMANHO+1), status=413)
        self.enviar(b"x"*(TAMANHO+100000), status=413)
        for nome in ("xl/vbaProject.bin", "xl/sharedStrings.xml"):
            arquivo = io.BytesIO()
            with ZipFile(arquivo, "w", ZIP_DEFLATED) as z:
                z.writestr(nome, "a"*100000 if "xml" in nome else "x")
            self.enviar(arquivo.getvalue(), "a.xlsx", 422)
        arquivo = io.BytesIO()
        wb = Workbook()
        wb.active.append(COLUNAS)
        wb.active.append(["Teresina","Serviços",2027,1,"=1+1",0,0])
        wb.save(arquivo)
        self.enviar(arquivo.getvalue(), "a.xlsx", 422)

    def test_local_expiracao_vinculo(self):
        self.assertEqual(self.c.get(API+"modelo", environ_base={"REMOTE_ADDR":"192.0.2.1"}).status_code,403)
        self.assertEqual(self.c.get(API+"historico", headers={"Origin":"https://example.org"}).status_code,403)
        self.confirmar(self.enviar(CAB+LINHA), 409, sha256="outro")
        with patch("importacoes.PRAZO",0):
            d = self.enviar(CAB+LINHA)
        self.confirmar(d, 410)
        self.assertEqual(self.total(), 1440)

    def test_concorrencia(self):
        d = self.enviar(CAB+LINHA)
        self.confirmar(self.enviar(CAB+LINHA.replace("30000","32000")))
        self.confirmar(d,409)
        self.assertEqual(self.c.get("/api/indicadores?ano=2027").json["dados"]["ativas"],32000)

    def test_paginas(self):
        for i in range(11):
            self.enviar("sem cabeçalho", f"vazio{i}.csv", 422)
        rota = API+"historico?status=falha&arquivo=vazio&pagina="
        self.assertEqual(len(self.c.get(rota+"1").json["dados"]["registros"]), 10)
        self.assertEqual(len(self.c.get(rota+"2").json["dados"]["registros"]), 1)
        self.assertEqual(self.c.get(rota+"x").status_code, 400)
        self.assertEqual(self.total(), 1440)

    def test_rollback(self):
        d = self.enviar(CAB+LINHA+LINHA.replace(";1;",";2;"))
        with conectar(self.db) as db:
            db.execute("""CREATE TRIGGER simular BEFORE INSERT ON movimentacao_empresarial
                WHEN NEW.mes=2 BEGIN SELECT RAISE(ABORT,'teste'); END""")
        self.confirmar(d,503)
        self.assertEqual(self.total(),1440)
        self.assertEqual(self.c.get(API+"historico?status=falha").json["dados"]["total"],1)
