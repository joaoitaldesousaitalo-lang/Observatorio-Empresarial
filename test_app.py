"""Testes locais sem alterações na base demonstrativa."""
import json
import unittest
from unittest.mock import patch

import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path

from app import app
from apoio_testes import cliente
from banco import ARQUIVO, conectar, inicializar
from importar import importar, validar

ROTAS = ("empresas", "indicadores", "evolucao", "ranking", "setores")


class Painel(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.caminho = Path(tmp.name) / "teste.db"
        self.fonte = self.caminho.with_suffix(".json")
        self.addCleanup(app.config.update, BANCO=app.config["BANCO"])
        app.config["BANCO"] = self.caminho
        self.assertEqual(importar(caminho=self.caminho), (1440, 0))
        self.client = cliente()
        self.rows = json.loads(ARQUIVO.read_text(encoding="utf-8-sig"))["registros"]

    def get(self, url, status=200):
        res = self.client.get("/api/" + url)
        self.assertEqual(res.status_code, status)
        self.assertEqual(res.json["sucesso"], status == 200)
        self.assertTrue(res.json["meta"]["demonstrativo"])
        return res.json["dados"]

    def test_inicio(self):
        pagina = self.client.get("/")
        self.assertEqual(pagina.status_code, 200)
        for caminho in ("/static/css/style.css", "/static/js/chart.umd.js", "/static/js/script.js"):
            self.assertIn(caminho, pagina.text)
            with self.client.get(caminho) as recurso:
                self.assertEqual(recurso.status_code, 200)
        self.assertEqual(self.get("health")["anos"], [2026, 2025])
        self.assertEqual(self.get("empresas"), self.rows)
        self.assertEqual(len(self.get("empresas?mes=01")), 120)
        self.assertEqual(self.get("indicadores")["ativas"], 157208)
        self.assertEqual(self.get("indicadores?mes=1"), self.get("indicadores?ano=2026&mes=1"))
        self.assertEqual(self.client.post("/api/indicadores").status_code, 405)
        self.get("inexistente", 404)

    def test_filtros(self):
        for nome in ROTAS:
            for invalido in ("ano=x", "ano=", "ano=25", "mes=0", "mes=13", "mes=-1",
                             "mes=1.5", "mes=1&mes=2", "outro=3"):
                self.get(nome+"?"+invalido, 400)
            self.assertFalse(self.get(nome+"?ano=2024"))

    def test_painel(self):
        for ano in (2025, 2026):
            for mes in range(13):
                with self.subTest(ano=ano, mes=mes):
                    q = f"?ano={ano}" + (f"&mes={mes}" if mes else "")
                    registros = [r for r in self.rows if r["ano"] == ano and mes in (0, r["mes"])]
                    self.assertEqual(self.get("empresas"+q), registros)
                    fim = [r for r in registros if r["mes"] == (mes or 12)]
                    ativos = sum(r["ativas"] for r in fim)
                    a = sum(r["aberturas"] for r in registros)
                    b = sum(r["baixas"] for r in registros)
                    i = self.get("indicadores"+q)
                    self.assertEqual([i[k] for k in ("ativas","aberturas","baixas","saldo","municipios")],
                                     [ativos, a, b, a-b, 12])
                    anterior = sum(r["aberturas"] for r in self.rows
                                   if r["ano"] == ano-1 and mes in (0, r["mes"]))
                    if anterior:
                        self.assertAlmostEqual(i["variacao"]["valor"], a/anterior-1)
                    else:
                        self.assertIsNone(i["variacao"]["valor"])
                    serie = self.get("evolucao"+q)
                    self.assertEqual(len(serie), 1 if mes else 12)
                    self.assertEqual(sum(l["saldo"] for l in serie), a-b)
                    ranking = self.get("ranking"+q)
                    valores = [sum(r["aberturas"] for r in registros if r["municipio"] == nome)
                               for nome in {r["municipio"] for r in registros}]
                    self.assertEqual([c["aberturas"] for c in ranking["aberturas"]],
                                     sorted(valores, reverse=True)[:10])
                    self.assertEqual(sum(c["ativas"] for c in ranking["ativas"]), ativos)
                    setores = self.get("setores"+q)
                    self.assertAlmostEqual(sum(s["participacao"] for s in setores), 1)
                    for s in setores:
                        self.assertEqual(s["ativas"], sum(r["ativas"] for r in fim if r["setor"] == s["setor"]))

    def gravar(self, registros):
        self.fonte.write_text(json.dumps({"descricao": "Base demonstrativa", "registros": registros}),
                              encoding="utf8")

    def test_repeticao_e_rollback(self):
        self.assertEqual(importar(caminho=self.caminho), (0, 1440))
        r = self.rows[0]
        self.gravar([dict(r, municipio="Teste"), dict(r, ativas=r["ativas"]+1)])
        with self.assertRaisesRegex(ValueError, "divergentes"):
            importar(self.fonte, self.caminho)
        self.assertEqual(self.get("empresas"), self.rows)
        with conectar(self.caminho) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM municipios").fetchone()[0], 12)
            self.assertEqual(db.execute("SELECT count(*) FROM setores").fetchone()[0], 5)
            self.assertEqual(db.execute("SELECT resultado FROM historico_importacoes ORDER BY id DESC").fetchone()[0], "falha")
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_restricoes(self):
        with conectar(self.caminho) as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            sql = """INSERT INTO movimentacao_empresarial
                     (municipio_id,setor_id,ano,mes,ativas,aberturas,baixas) VALUES (?,?,?,?,?,?,?)"""
            for valores in [(1,1,2025,1,1,1,1), (1,1,2027,13,1,1,1), (99,1,2027,1,1,1,1),
                            (1,99,2027,1,1,1,1), (1,1,999,1,1,1,1), (1,1,2027,1,-1,1,1)]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql, valores)
        r = self.rows[0]
        for lote in ([r,r], [dict(r, mes=0)], [dict(r, baixas=-1)], [dict(r, aberturas=True)]):
            self.gravar(lote)
            with self.assertRaises(ValueError):
                validar(self.fonte.read_bytes())

    def test_excecoes(self):
        outro = self.caminho.with_name("outro.db")
        app.config["BANCO"] = outro
        with patch.object(app.logger, "exception"):
            self.get("health", 503)
        self.assertFalse(outro.exists())
        inicializar(outro)
        self.client = cliente()
        self.assertEqual(self.get("health")["anos"], [])
        self.assertIsNone(self.get("indicadores"))
        r = dict(self.rows[0], aberturas=0, ativas=0)
        self.gravar([dict(r, ano=2026), r])
        importar(self.fonte, outro)
        self.assertIsNone(self.get("indicadores")["variacao"]["valor"])
        self.assertIsNone(self.get("setores")[0]["participacao"])
        self.gravar([dict(r, ano=2026, mes=3, ativas=7)])
        importar(self.fonte, outro)
        dados = self.get("indicadores")
        self.assertEqual(dados["ativas"], 7)
        self.assertEqual(dados["variacao"]["motivo"], "Sem base comparável")


if __name__ == "__main__":
    unittest.main()
