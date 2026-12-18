import os
import secrets
import unittest
from unittest.mock import patch

from werkzeug.test import Client

from app import app
from banco import BANCO, conectar
from render_demo import criar
from test_relatorios import filtros


class RenderDemo(unittest.TestCase):
    def setUp(self):
        self.host = "teste.onrender.com"
        self.url = "https://" + self.host
        self.senha = secrets.token_urlsafe(24)
        self.usuario = secrets.token_hex(8)
        self.enterContext(patch.dict(os.environ, JUCEPI_AMBIENTE="render",
            JUCEPI_SECRET_KEY=secrets.token_urlsafe(48), RENDER_EXTERNAL_HOSTNAME=self.host,
            JUCEPI_DEMO_SENHA=self.senha, JUCEPI_DEMO_USUARIO=self.usuario))
        self.enterContext(patch.dict(app.config))
        self.enterContext(patch.dict(app.extensions))

    def iniciar(self):
        cliente = Client(criar())
        self.addCleanup(app.extensions["demo_render"].cleanup)
        self.assertFalse(app.debug)
        self.assertNotEqual(app.config["BANCO"], BANCO)
        with conectar(app.config["BANCO"], leitura=True) as db:
            self.assertEqual([r[0] for r in db.execute("SELECT perfil FROM usuarios")], ["GESTOR"])
            return cliente, db.execute("SELECT count(*) FROM movimentacao_empresarial").fetchone()[0]

    def test_reinicio(self):
        _, n = self.iniciar()
        self.assertGreater(n, 0)
        self.assertEqual(self.iniciar()[1], n)

    def test_segredos(self):
        for nome in ("JUCEPI_SECRET_KEY", "JUCEPI_DEMO_SENHA", "JUCEPI_DEMO_USUARIO"):
            with patch.dict(os.environ, {nome: ""}), self.assertRaises((ValueError, RuntimeError)):
                criar()

    def test_acesso(self):
        c, _ = self.iniciar()
        self.assertEqual(c.get("/login", base_url="https://outro.onrender.com").status_code, 403)
        self.assertEqual(c.get("/login", base_url="http://"+self.host).status_code, 403)
        self.assertEqual(c.get("/api/dashboard", base_url=self.url).status_code, 401)
        self.assertEqual(c.get("/login", base_url="http://"+self.host,
                               headers={"X-Forwarded-Proto":"https"}).status_code, 200)

        def csrf():
            cookie = c.get_cookie("__Host-jucepi", domain=self.host)
            self.assertTrue(cookie.secure)
            return app.session_interface.get_signing_serializer(app).loads(cookie.value)["csrf"]

        r = c.post("/login", base_url=self.url, headers={"Origin":self.url},
                   data=dict(usuario=self.usuario, senha=self.senha, csrf=csrf()))
        self.assertEqual(r.status_code, 302)
        h = {"Origin":self.url, "X-CSRF-Token":csrf()}
        for rota in ("/", "/api/dashboard", "/api/mapa/municipios", "/api/mapa/indicadores",
                     "/static/imagens/observatorio.svg", "/static/js/chart.umd.js"):
            with c.get(rota, base_url=self.url) as r:
                self.assertEqual(r.status_code, 200, rota)
        for rota in ("/admin", "/conta", "/api/admin/usuarios", "/api/importacoes/historico",
                     "/api/importacoes/modelo"):
            self.assertEqual(c.get(rota, base_url=self.url).status_code, 403, rota)
        for rota in ("/admin/configuracoes", "/admin/usuarios", "/conta",
                     "/api/importacoes/validar", "/api/importacoes/confirmar", "/api/importacoes/cancelar"):
            self.assertEqual(c.post(rota, base_url=self.url, headers=h).status_code, 403, rota)
        q = filtros("mensal")
        r = c.get("/api/relatorios/preview", base_url=self.url, query_string=q)
        self.assertEqual(r.status_code, 200)
        h["X-Previa"] = r.json["dados"]["revisao"]
        r = c.post("/api/relatorios/gerar/pdf", base_url=self.url, query_string=q, headers=h)
        self.assertTrue(r.data.startswith(b"%PDF"))
