"""Autenticação real nos testes, exclusivamente com bases temporárias."""
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
import atexit
import secrets
from app import app
from acesso import migrar, criar_primeiro
from banco import BANCO, conectar
from importar import importar

senha=secrets.token_urlsafe(24)


def preparar():
    caminho=app.config["BANCO"]
    if caminho.resolve()==BANCO.resolve() or not caminho.resolve().is_relative_to(Path(gettempdir()).resolve()):
        raise RuntimeError("É necessário usar SQLite temporário para o teste.")
    migrar(caminho)
    with conectar(caminho) as db:
        if not db.execute("SELECT 1 FROM usuarios").fetchone():
            criar_primeiro(db,"Conta de teste","teste","teste@example.invalid",senha)


def autenticar(c,usuario="teste",segredo=None):
    c.get("/login")
    with c.session_transaction() as sessao:
        csrf=sessao["csrf"]
    res=c.post("/login",data=dict(usuario=usuario,senha=segredo or senha,csrf=csrf))
    assert res.status_code==302,res.status_code
    with c.session_transaction() as sessao:
        c.environ_base["HTTP_X_CSRF_TOKEN"]=sessao["csrf"]
    return c


def cliente():
    preparar()
    return autenticar(app.test_client())


def amostra():
    temp=TemporaryDirectory()
    atexit.register(temp.cleanup)
    app.config["BANCO"]=Path(temp.name)/"teste.db"
    importar(caminho=app.config["BANCO"])
    preparar()


def entrar(p,url):
    if app.config["BANCO"]==BANCO:
        amostra()
    preparar()
    p.goto(url+"/login")
    p.fill('[name="usuario"]',"teste")
    p.fill('[name="senha"]',senha)
    p.click('button:text("Entrar")')
    p.wait_for_url(url+"/")

