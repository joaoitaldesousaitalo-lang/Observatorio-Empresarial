import secrets
import tempfile
import unittest
from pathlib import Path
from app import app
from nuvem import preparar, configurar


class Nuvem(unittest.TestCase):
    def setUp(self):
        config=app.config.copy()
        self.addCleanup(app.config.update,config)
        self.addCleanup(app.config.pop,"JUCEPI_DOMINIO",None)
        self.addCleanup(setattr,app,"wsgi_app",app.wsgi_app)
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta=Path(temp.name)
        preparar(self.pasta)
        self.host="demonstracao.example.org"
        self.url="https://"+self.host

    def test_acesso(self):
        with self.assertRaises(RuntimeError):
            configurar(app,self.pasta,self.host)
        app.config["BANCO"]=self.pasta/"observatorio.db"
        senha=secrets.token_urlsafe(32)
        r=app.test_cli_runner().invoke(args=["criar-admin"],
            input="\n".join(["Teste","teste","teste@example.org",senha,senha,""]))
        self.assertEqual(r.exit_code,0)
        chave=(self.pasta/"sessao.key").read_bytes()
        preparar(self.pasta)
        self.assertEqual(chave,(self.pasta/"sessao.key").read_bytes())
        app.wsgi_app=configurar(app,self.pasta,self.host)
        c=app.test_client()
        self.assertEqual(c.get("/login",base_url="http://"+self.host).status_code,403)
        self.assertEqual(c.get("/login",base_url="https://outro.example.org").status_code,403)
        self.assertEqual(c.get("/login",base_url="http://"+self.host,
            headers={"X-Forwarded-Proto":"https"}).status_code,200)
        self.assertEqual(c.get("/api/dashboard",base_url=self.url).status_code,401)
        r=c.get("/login",base_url=self.url)
        with c.session_transaction(base_url=self.url) as s:
            csrf=s["csrf"]
        dados=dict(usuario="teste",senha=senha,csrf=csrf)
        self.assertEqual(c.post("/login",base_url=self.url,data=dados,
                         headers={"Origin":"https://outro.example.org"}).status_code,403)
        r=c.post("/login",base_url=self.url,data=dados,headers={"Origin":self.url})
        self.assertEqual(r.status_code,302)
        self.assertIn("Secure",r.headers["Set-Cookie"])
        for rota in ("/","/api/dashboard?ano=2026&mes=1","/api/importacoes/modelo","/api/filtros/opcoes"):
            with c.get(rota,base_url=self.url,environ_overrides={"REMOTE_ADDR":"192.0.2.10"}) as res:
                self.assertEqual(res.status_code,200,rota)
