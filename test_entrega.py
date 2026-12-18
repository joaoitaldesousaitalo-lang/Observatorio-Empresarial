"""Validações de regressão da entrega local. Não usam a base de trabalho."""
from pathlib import Path
import unittest
import io

from acesso import ADMIN
from apoio_testes import autenticar,cliente
from backup import copiar
from banco import conectar
from app import app, PORTA, VERSAO
from importar import importar
from tempfile import TemporaryDirectory


class Entrega(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(app.config.update,BANCO=app.config["BANCO"])
        self.db=Path(tmp.name)/"local.db"
        app.config["BANCO"]=self.db
        importar(caminho=self.db)
        self.c=cliente()

    def test_versao(self):
        self.assertEqual((VERSAO,PORTA),("1.0.0",5006))
        for url in ["/","/admin","/municipio/2211001"]:
            self.assertIn(VERSAO,self.c.get(url).text)
        self.assertIn(VERSAO,app.test_client().get("/login").text)

    def test_dashboard(self):
        for q in ["?ano=2026","?ano=2025&mes=3","?ano=2024"]:
            d=self.c.get("/api/dashboard"+q).json["dados"]
            self.assertEqual(set(d),{"indicadores","evolucao","ranking","setores"})
            for chave,v in d.items():
                self.assertEqual(v,self.c.get("/api/"+chave+q).json["dados"])
        self.assertEqual(self.c.get("/api/dashboard?mes=13").status_code,400)

    def test_restauracao(self):
        b=copiar(self.db,self.db.with_suffix(".bak"))
        r=copiar(b,self.db.with_name("restaurado.db"),True)
        with self.assertRaises(FileExistsError):
            copiar(b,self.db,True)
        with conectar(r,leitura=True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM movimentacao_empresarial").fetchone()[0],1440)
            self.assertEqual(db.execute("SELECT count(*) FROM sessoes").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT perfil FROM usuarios").fetchone()[0],ADMIN)
        self.assertEqual(self.c.get("/api/health").status_code,200)

    def test_cache_malha(self):
        with self.c.get("/api/mapa/municipios") as r:
            self.assertTrue(r.cache_control.private)
            etag=r.headers["ETag"]
        with self.c.get("/api/mapa/municipios",headers={"If-None-Match":etag}) as r:
            self.assertEqual(r.status_code,304)
        self.assertEqual(app.test_client().get("/api/mapa/municipios",headers={"If-None-Match":etag}).status_code,401)

    def test_nao_reativar(self):
        outra=autenticar(app.test_client())
        with conectar(self.db) as db:
            db.execute("UPDATE sessoes SET atividade=atividade-2100 WHERE rowid=(SELECT max(rowid) FROM sessoes)")
        self.assertEqual(self.c.post("/admin/configuracoes",data=dict(inatividade=60,duracao=12)).status_code,302)
        self.assertEqual(outra.get("/api/health").status_code,401)

    def test_isolamento_previa(self):
        csv="municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2027;1;10;5;2"
        d=self.c.post("/api/importacoes/validar",data={"arquivo":(io.BytesIO(csv.encode()),"teste.csv")}).json["dados"]
        self.assertTrue(d["token"])
        outra=autenticar(app.test_client())
        q={"token":d["token"],"sha256":d["sha256"],"confirmar":True}
        self.assertEqual(outra.post("/api/importacoes/confirmar",json=q).status_code,410)
        self.assertEqual(self.c.post("/api/importacoes/cancelar",json=q).status_code,200)

    def test_escapar(self):
        with conectar(self.db) as db:
            db.execute("UPDATE usuarios SET nome=? WHERE id=1",("<b>Exemplo</b>",))
        for url in ["/","/admin","/conta"]:
            r=self.c.get(url)
            self.assertNotIn("<b>Exemplo</b>",r.text)
            self.assertIn("&lt;b&gt;Exemplo",r.text)
            self.assertIn("frame-ancestors 'none'",r.headers["Content-Security-Policy"])
            self.assertTrue(r.cache_control.no_store)

