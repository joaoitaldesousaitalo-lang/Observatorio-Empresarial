import re
import secrets
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from app import app
from apoio_testes import cliente, autenticar, senha
from banco import conectar
from importar import importar
from acesso import migrar


def token(c):
    c.get("/login")
    with c.session_transaction() as s:
        return s["csrf"]


class Acesso(unittest.TestCase):
    def test_tamanho_senha(self):
        from acesso import forte
        for tamanho in (9,10,11,256,257):
            valor="".join(chr(65+i%26) for i in range(tamanho))
            with self.subTest(tamanho=tamanho):
                if 10<=tamanho<=256:
                    forte(valor,"teste")
                else:
                    with self.assertRaises(ValueError):
                        forte(valor,"teste")

    def setUp(self):
        pasta=TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.addCleanup(app.config.update,BANCO=app.config["BANCO"])
        self.db=Path(pasta.name)/"teste.db"
        app.config["BANCO"]=self.db
        importar(caminho=self.db)
        self.admin=cliente()
        self.usuario=dict(nome="Usuário Teste",usuario="conta",email="conta@example.invalid",perfil="GESTOR",ativo="1")

    def criar(self,perfil="GESTOR"):
        self.usuario["perfil"]=perfil
        r=self.admin.post("/admin/usuarios",data=self.usuario)
        self.assertEqual(r.status_code,200)
        return re.search(r'id="credencial">([^<]+)',r.text)[1]

    def trocar(self,c,atual):
        nova=secrets.token_urlsafe(30)
        self.assertEqual(c.post("/conta",data=dict(atual=atual,nova=nova,confirmacao=nova)).status_code,302)
        return nova

    def test_protecao(self):
        c=app.test_client()
        for rota in app.url_map.iter_rules():
            if rota.rule.startswith("/api/"):
                url=rota.rule.replace("<codigo>","2211001").replace("<formato>","pdf")
                self.assertEqual(c.open(url,method="GET" if "GET" in rota.methods else "POST").status_code,401,url)
        for url in ["/","/admin","/municipio/2211001","/conta","/static/geojson/piaui_municipios.geojson"]:
            self.assertEqual(c.get(url).status_code,302)
        self.assertEqual(c.post("/login").status_code,403)
        for url in ["/logout","/conta","/admin/usuarios","/api/importacoes/validar","/api/relatorios/gerar/pdf"]:
            self.assertEqual(self.admin.post(url,headers={"X-CSRF-Token":"incorreto"}).status_code,403)
        r=c.post("/login?destino=//example.org",data=dict(csrf=token(c),usuario="teste",senha=senha))
        self.assertEqual(r.location,"/")
        self.assertIn("HttpOnly",r.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax",r.headers["Set-Cookie"])
        self.assertEqual(self.admin.get("/logout").status_code,405)
        self.admin.post("/logout")
        self.assertEqual(self.admin.get("/api/health").status_code,401)

    def test_perfis(self):
        for perfil in ("GESTOR","CONSULTA"):
            if perfil=="GESTOR":
                temp=self.criar()
            else:
                self.usuario["perfil"]=perfil
                self.admin.post("/admin/usuarios/2",data=self.usuario)
                self.assertEqual(c.get("/api/health").status_code,401)
            if perfil=="GESTOR":
                c=autenticar(app.test_client(),"conta",temp)
                self.assertEqual(c.get("/api/health").status_code,403)
                novo=app.test_client()
                self.assertEqual(novo.post("/login",data=dict(csrf=token(novo),usuario="conta",senha=temp)).status_code,401)
                definitiva=self.trocar(c,temp)
                self.assertEqual(c.get("/api/health").status_code,401)
            c=autenticar(app.test_client(),"conta",definitiva)
            for url in ["/","/api/indicadores","/api/ranking/empresarial","/municipio/2211001","/api/mapa/indicadores"]:
                self.assertEqual(c.get(url).status_code,200)
            for url in ["/admin","/api/admin/usuarios","/api/admin/auditoria","/api/importacoes/modelo"]:
                self.assertEqual(c.get(url).status_code,403)
            for url in ["/api/importacoes/validar","/admin/usuarios","/admin/configuracoes"]:
                self.assertEqual(c.post(url).status_code,403)
            for url in ["/api/importacoes/historico","/api/relatorios/historico"]:
                self.assertEqual(c.get(url).status_code,200 if perfil=="GESTOR" else 403)
            self.assertEqual(c.post("/api/relatorios/gerar/pdf").status_code,400 if perfil=="GESTOR" else 403)

    def test_administracao(self):
        temp=self.criar()
        self.assertEqual(self.admin.post("/admin/usuarios",data=self.usuario).status_code,409)
        c=autenticar(app.test_client(),"conta",temp)
        r=self.admin.post("/admin/usuarios/2/redefinir")
        self.assertEqual(r.status_code,200)
        self.assertEqual(c.get("/api/health").status_code,401)
        temp2=re.search(r'id="credencial">([^<]+)',r.text)[1]
        c=autenticar(app.test_client(),"conta",temp2)
        definitiva=self.trocar(c,temp2)
        c=autenticar(app.test_client(),"conta",definitiva)
        for ativo in ("0","1"):
            self.assertEqual(self.admin.post("/admin/usuarios/2",data=dict(self.usuario,ativo=ativo)).status_code,302)
            self.assertEqual(c.get("/api/health").status_code,401)
        autenticar(app.test_client(),"conta",definitiva)
        self.assertEqual(self.admin.get("/admin").status_code,200)
        self.assertEqual(self.admin.post("/admin/configuracoes",data=dict(inatividade=10,duracao=4)).status_code,302)
        registros=self.admin.get("/api/admin/auditoria").text
        for dado in (temp,temp2,senha,definitiva,"argon2",self.admin.environ_base["HTTP_X_CSRF_TOKEN"]):
            self.assertNotIn(dado,registros)
        self.assertIn("Desativação",registros)
        self.assertNotIn("senha_hash",self.admin.get("/api/admin/usuarios").text)

    def test_ultimo(self):
        for ativo,perfil in [("0","ADMINISTRADOR"),("1","CONSULTA")]:
            r=self.admin.post("/admin/usuarios/1",data=dict(self.usuario,ativo=ativo,perfil=perfil))
            self.assertEqual(r.status_code,409)
        self.assertEqual(self.admin.get("/admin").status_code,200)

    def test_limite(self):
        c=app.test_client()
        csrf=token(c)
        for i in range(6):
            r=c.post("/login",data=dict(csrf=csrf,usuario="teste",senha="invalida"))
            self.assertEqual(r.status_code,429 if i==5 else 401)
        self.assertEqual(c.post("/login",data=dict(csrf=csrf,usuario="ausente",senha="invalida")).status_code,401)

    def test_expiracao(self):
        for campo in ("atividade","inicio"):
            c=autenticar(app.test_client())
            with conectar(self.db) as db:
                db.execute("UPDATE sessoes SET "+campo+"=0")
            self.assertEqual(c.get("/api/health").status_code,401)

    def test_migracao(self):
        backup=next((self.db.parent/"backups").glob("*.db"))
        self.assertIsNone(migrar(self.db))
        with conectar(self.db,leitura=True) as db,conectar(backup,leitura=True) as copia:
            for tabela in ("municipios","setores","movimentacao_empresarial","historico_importacoes"):
                sql="SELECT * FROM "+tabela+" ORDER BY id"
                self.assertEqual(db.execute(sql).fetchall(),copia.execute(sql).fetchall())
            self.assertTrue(db.execute("SELECT senha_hash FROM usuarios").fetchone()[0].startswith("$argon2id$"))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

