"""Autenticação local, autorização central e trilha administrativa."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime

import click
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from flask import (Blueprint, current_app, flash, jsonify, redirect, render_template,
                   request, session, url_for, g)
from flask_login import LoginManager, UserMixin, current_user, login_user, logout_user
from flask.sessions import SecureCookieSessionInterface

from banco import conectar

rotas = Blueprint("acesso", __name__)
login = LoginManager()
senhas = PasswordHasher()
FALSO = senhas.hash(secrets.token_urlsafe(40))
ADMIN = "ADMINISTRADOR"
PERFIS = (ADMIN, "GESTOR", "CONSULTA")
GESTAO = PERFIS[:2]
PUBLICOS = {"acesso.entrar"}
COMUNS = {"inicio","api","perfil.pagina","perfil.perfil","mapa.geografia","mapa.indicadores",
          "ranking.empresarial","estrategia.estrategicos","estrategia.visual","comparativos.consulta",
          "acesso.conta","acesso.sair"}
GESTORES = {"relatorios.gerar","relatorios.historico","importacoes.historico"}
ADMINISTRATIVOS = {"importacoes.validar","importacoes.concluir","importacoes.modelo_xlsx",
                   "acesso.admin","acesso.salvar","acesso.redefinir","acesso.configurar",
                   "acesso.auditoria","acesso.usuarios"}
ESQUEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS usuarios(
 id INTEGER PRIMARY KEY, nome TEXT NOT NULL CHECK(length(trim(nome)) BETWEEN 2 AND 100),
 usuario TEXT NOT NULL COLLATE NOCASE UNIQUE, email TEXT NOT NULL COLLATE NOCASE UNIQUE,
 senha_hash TEXT NOT NULL, perfil TEXT NOT NULL CHECK(perfil IN ('ADMINISTRADOR','GESTOR','CONSULTA')),
 ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0,1)), data_criacao TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 ultimo_acesso TEXT, alterar_senha_no_proximo_login INTEGER NOT NULL DEFAULT 0
 CHECK(alterar_senha_no_proximo_login IN (0,1)), temporaria_ate INTEGER
) STRICT;
CREATE TABLE IF NOT EXISTS sessoes(
 chave TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
 inicio INTEGER NOT NULL, atividade INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS idx_sessao_usuario ON sessoes(usuario_id);
CREATE TABLE IF NOT EXISTS auditoria_atividades(
 id INTEGER PRIMARY KEY, usuario_id INTEGER REFERENCES usuarios(id), alvo INTEGER REFERENCES usuarios(id),
 acao TEXT NOT NULL, data_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, resultado TEXT NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS tentativas_acesso(
 chave TEXT PRIMARY KEY, falhas INTEGER NOT NULL, ultima INTEGER NOT NULL, bloqueio INTEGER NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS configuracao_acesso(
 id INTEGER PRIMARY KEY CHECK(id=1), inatividade INTEGER NOT NULL CHECK(inatividade BETWEEN 5 AND 60),
 duracao INTEGER NOT NULL CHECK(duracao BETWEEN 1 AND 12)
) STRICT;
INSERT OR IGNORE INTO configuracao_acesso VALUES(1,30,8);
CREATE TRIGGER IF NOT EXISTS ultimo_administrador BEFORE UPDATE OF ativo,perfil ON usuarios
WHEN OLD.perfil='ADMINISTRADOR' AND OLD.ativo=1 AND (NEW.perfil!='ADMINISTRADOR' OR NEW.ativo=0)
AND NOT EXISTS(SELECT 1 FROM usuarios WHERE perfil='ADMINISTRADOR' AND ativo=1 AND id<>OLD.id)
BEGIN SELECT RAISE(ABORT,'ultimo administrador'); END;
CREATE TRIGGER IF NOT EXISTS manter_usuarios BEFORE DELETE ON usuarios
BEGIN SELECT RAISE(ABORT,'desative a conta'); END;
COMMIT;
"""


def migrar(caminho):
    if not caminho.is_file():
        raise RuntimeError("Banco inexistente. Inicialize a base do projeto primeiro.")
    with conectar(caminho, leitura=True) as origem:
        if origem.execute("SELECT 1 FROM sqlite_master WHERE name='usuarios'").fetchone():
            return
        pasta=caminho.parent/"backups"
        pasta.mkdir(exist_ok=True)
        destino=pasta/("antes_acesso_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f")+".db")
        with closing(sqlite3.connect(destino)) as copia:
            origem.backup(copia)
            if copia.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise RuntimeError("Falha na verificação do backup.")
    with conectar(caminho) as db:
        db.executescript(ESQUEMA)
    return destino


def banco():
    return current_app.config["BANCO"]


def registrar(db,uid,acao,resultado="Sucesso",alvo=None):
    db.execute("INSERT INTO auditoria_atividades(usuario_id,acao,resultado,alvo) VALUES(?,?,?,?)",
               (uid,acao,resultado,alvo))


def identidade(nome,usuario,email,perfil):
    nome,usuario,email=nome.strip(),usuario.strip().lower(),email.strip().lower()
    if not 2<=len(nome)<=100 or not nome.isprintable() or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,49}",usuario):
        raise ValueError("Confira o nome e o usuário (3 a 50 letras, números, ponto, hífen ou sublinhado).")
    if len(email)>254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",email) or perfil not in PERFIS:
        raise ValueError("Confira o e-mail e o perfil.")
    return nome,usuario,email,perfil


def forte(s,usuario):
    if not 10<=len(s)<=256 or len(set(s))<6 or usuario.casefold()==s.strip().casefold() or not s.strip():
        raise ValueError("Use de 10 a 256 caracteres, com pelo menos 6 caracteres diferentes.")
    if s.casefold() in {"123456789012345","1234567890123456","abcdefghijklmnopqrstuvwxyz","password123456789"}:
        raise ValueError("Escolha uma frase-senha menos previsível.")


def criar_primeiro(db,nome,usuario,email,senha):
    if db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
        raise ValueError("Primeiro administrador já cadastrado.")
    dados=identidade(nome,usuario,email,ADMIN)
    forte(senha,dados[1])
    uid=db.execute("INSERT INTO usuarios(nome,usuario,email,perfil,senha_hash) VALUES(?,?,?,?,?)",
                   (*dados,senhas.hash(senha))).lastrowid
    registrar(db,uid,"Criação do primeiro administrador",alvo=uid)


def hash_id(valor):
    return hashlib.sha256(valor.encode()).hexdigest()


class Usuario(UserMixin):
    def __init__(self,r,token):
        self.id=r["id"]
        self.nome=r["nome"]
        self.usuario=r["usuario"]
        self.perfil=r["perfil"]
        self.trocar=bool(r["alterar_senha_no_proximo_login"])
        self.token=token

    def get_id(self):
        return self.token


class Cookies(SecureCookieSessionInterface):
    def get_cookie_secure(self,app):
        return request.is_secure or super().get_cookie_secure(app)


@login.user_loader
def carregar(token):
    agora=int(time.time())
    with conectar(banco(),leitura=True) as db:
        r=db.execute("""SELECT u.id,u.nome,u.usuario,u.perfil,u.alterar_senha_no_proximo_login,s.atividade
            FROM sessoes s JOIN usuarios u ON u.id=s.usuario_id
            CROSS JOIN configuracao_acesso c WHERE s.chave=? AND u.ativo=1
            AND s.atividade+c.inatividade*60>? AND s.inicio+c.duracao*3600>?""",
            (hash_id(token),agora,agora)).fetchone()
    if not r:
        return None
    if agora>r["atividade"]:
        with conectar(banco()) as db:
            db.execute("UPDATE sessoes SET atividade=max(atividade,?) WHERE chave=?",(agora,hash_id(token)))
    return Usuario(r,token)


def csrf():
    if "csrf" not in session:
        session["csrf"]=secrets.token_urlsafe(32)
    return session["csrf"]


def erro(codigo,msg):
    if request.path.startswith("/api/"):
        return jsonify(sucesso=False,erro=msg,dados=None,meta={"demonstrativo":True}),codigo
    return render_template("acesso.html",tela="erro",erro=msg),codigo


def proteger():
    ep=request.endpoint
    dominio=current_app.config.get("JUCEPI_DOMINIO")
    if dominio:
        if request.host.lower()!=dominio or not request.is_secure:
            return erro(403,"Endereço ou conexão não permitidos.")
    elif not re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?",request.host):
        return erro(403,"Host não permitido.")
    if not request.is_secure and (current_app.config["SESSION_COOKIE_SECURE"] or request.remote_addr not in ("127.0.0.1","::1")):
        return erro(403,"Conexão não permitida.")
    if ep is None:
        return
    if ep=="static" and request.view_args["filename"] in (
            "css/acesso.css","js/acesso.js","imagens/observatorio.svg"):
        return
    if ep not in PUBLICOS:
        if not current_user.is_authenticated:
            if request.path.startswith("/api/"):
                return erro(401,"Entre novamente para continuar.")
            return redirect(url_for("acesso.entrar",destino=request.path))
        if current_user.trocar and ep not in ("acesso.conta","acesso.sair"):
            if request.path.startswith("/api/"):
                return erro(403,"Troca de senha obrigatória.")
            return redirect("/conta")
        if current_app.config.get("DEMO_RENDER") and (
                ep in ADMINISTRATIVOS or ep.startswith("importacoes.") or ep=="acesso.conta"):
            return erro(403,"Operação indisponível na demonstração online.")
        permitido=(ep in COMUNS or ep=="static" or ep in GESTORES and current_user.perfil in GESTAO
                   or ep in ADMINISTRATIVOS and current_user.perfil==ADMIN)
        if not permitido:
            return erro(403,"Acesso não permitido para este perfil.")
    if request.method not in ("GET","HEAD","OPTIONS"):
        if ep.startswith("acesso."):
            request.max_content_length=16384
        valor=request.headers.get("X-CSRF-Token","")
        if not valor and ep.startswith("acesso."):
            valor=request.form.get("csrf","")
        if (not valor or not hmac.compare_digest(valor.encode(),session.get("csrf","").encode())
                or request.headers.get("Origin",request.host_url.rstrip("/"))!=request.host_url.rstrip("/")
                or request.headers.get("Sec-Fetch-Site")=="cross-site"):
            return erro(403,"Validação de segurança expirada. Recarregue a página.")
        if ep in ("importacoes.validar","importacoes.concluir","relatorios.gerar"):
            acao=request.path.rsplit("/",1)[-1]
            g.evento=(current_user.id,acao if acao in ("validar","confirmar","cancelar","pdf","xlsx","csv") else "formato inválido",
                      "Importação" if ep.startswith("importacoes") else "Relatório")


def finalizar(resp):
    if hasattr(g,"evento"):
        uid,acao,grupo=g.evento
        with conectar(banco()) as db:
            registrar(db,uid,grupo+" · "+acao,"Sucesso" if resp.status_code<400 else "Falha")
    if request.endpoint=="mapa.geografia" and resp.status_code in (200,304):
        resp.headers["Cache-Control"]="private, no-cache"
    elif request.endpoint!="static":
        resp.headers["Cache-Control"]="no-store"
    resp.headers["X-Content-Type-Options"]="nosniff"
    resp.headers["X-Frame-Options"]="DENY"
    resp.headers["Referrer-Policy"]="same-origin"
    resp.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return resp


def confere(hash_senha,senha):
    try:
        return senhas.verify(hash_senha,senha)
    except (VerificationError,ValueError):
        return False


def iniciar(db,r):
    session.clear()
    token=secrets.token_urlsafe(32)
    agora=int(time.time())
    db.execute("DELETE FROM sessoes WHERE inicio<=?",(agora-43200,))
    db.execute("INSERT INTO sessoes VALUES(?,?,?,?)",(hash_id(token),r["id"],agora,agora))
    login_user(Usuario(r,token),remember=False)
    csrf()


@rotas.route("/login",methods=["GET","POST"])
def entrar():
    if current_user.is_authenticated:
        return redirect("/conta" if current_user.trocar else "/")
    if request.method=="GET":
        return render_template("acesso.html",tela="login")
    usuario=request.form.get("usuario","").strip().lower()[:100]
    senha=request.form.get("senha","")
    agora=int(time.time())
    origem=request.remote_addr or ""
    chaves=[hash_id(origem+"|"+usuario),hash_id("ip:"+origem)]
    with conectar(banco()) as db:
        db.execute("DELETE FROM tentativas_acesso WHERE ultima<?",(agora-1800,))
        tentativas={r["chave"]:r for r in db.execute("SELECT * FROM tentativas_acesso WHERE chave IN (?,?)",chaves)}
        if any(r["bloqueio"]>agora for r in tentativas.values()):
            registrar(db,None,"Login","Limitado")
            return render_template("acesso.html",tela="login",erro="Muitas tentativas. Aguarde alguns instantes."),429
        r=db.execute("SELECT * FROM usuarios WHERE usuario=?",(usuario,)).fetchone()
        ok=confere(r["senha_hash"] if r else FALSO,senha[:257])
        if not ok or not r or not r["ativo"] or (r["alterar_senha_no_proximo_login"] and (r["temporaria_ate"] or 0)<=agora):
            for chave,limite in zip(chaves,(5,30)):
                n=tentativas[chave]["falhas"]+1 if chave in tentativas else 1
                bloqueio=min(300,15*2**min(5,n-limite)) if n>=limite else 0
                db.execute("INSERT OR REPLACE INTO tentativas_acesso VALUES(?,?,?,?)",(chave,n,agora,agora+bloqueio))
            registrar(db,r["id"] if r else None,"Login","Falha")
            return render_template("acesso.html",tela="login",erro="Usuário ou senha inválidos."),401
        db.execute("DELETE FROM tentativas_acesso WHERE chave=?",(chaves[0],))
        db.execute("UPDATE usuarios SET ultimo_acesso=CURRENT_TIMESTAMP,temporaria_ate=NULL WHERE id=?",(r["id"],))
        iniciar(db,r)
        registrar(db,r["id"],"Login")
    destino=request.args.get("destino","/")
    if not re.fullmatch(r"/(?:admin|conta|municipio/22[0-9]{5})?",destino):
        destino="/"
    return redirect("/conta" if current_user.trocar else destino)


@rotas.post("/logout")
def sair():
    with conectar(banco()) as db:
        db.execute("DELETE FROM sessoes WHERE chave=?",(hash_id(current_user.token),))
        registrar(db,current_user.id,"Logout")
    logout_user()
    session.clear()
    return redirect("/login")


@rotas.route("/conta",methods=["GET","POST"])
def conta():
    if request.method=="POST":
        try:
            nova=request.form.get("nova","")
            atual=request.form.get("atual","")
            forte(nova,current_user.usuario)
            if nova!=request.form.get("confirmacao") or nova==atual:
                raise ValueError("Use uma nova senha e confirme os dois campos.")
            with conectar(banco()) as db:
                r=db.execute("SELECT * FROM usuarios WHERE id=?",(current_user.id,)).fetchone()
                if not confere(r["senha_hash"],atual):
                    registrar(db,r["id"],"Alteração de senha","Falha")
                    return render_template("acesso.html",tela="conta",erro="Senha atual inválida."),400
                db.execute("UPDATE usuarios SET senha_hash=?,alterar_senha_no_proximo_login=0,temporaria_ate=NULL WHERE id=?",
                           (senhas.hash(nova),r["id"]))
                db.execute("DELETE FROM sessoes WHERE usuario_id=?",(r["id"],))
                registrar(db,r["id"],"Alteração de senha")
            logout_user()
            session.clear()
            flash("Senha atualizada. Entre com a nova senha.")
            return redirect("/login")
        except ValueError as exc:
            return render_template("acesso.html",tela="conta",erro=str(exc)),400
    return render_template("acesso.html",tela="conta")


def lista(db):
    return [dict(r) for r in db.execute("""SELECT id,nome,usuario,email,perfil,ativo,data_criacao,
        ultimo_acesso,alterar_senha_no_proximo_login FROM usuarios ORDER BY nome COLLATE NOCASE""")]


def eventos(db):
    return [dict(r) for r in db.execute("""SELECT a.id,a.data_utc,a.usuario_id,u.usuario,a.acao,a.alvo,a.resultado
        FROM auditoria_atividades a LEFT JOIN usuarios u ON u.id=a.usuario_id ORDER BY a.id DESC LIMIT 200""")]


@rotas.get("/api/admin/usuarios")
def usuarios():
    with conectar(banco(),leitura=True) as db:
        return jsonify(sucesso=True,dados=lista(db))


@rotas.get("/api/admin/auditoria")
def auditoria():
    with conectar(banco(),leitura=True) as db:
        return jsonify(sucesso=True,dados=eventos(db))


@rotas.get("/admin")
def admin():
    with conectar(banco(),leitura=True) as db:
        contas=lista(db)
        config=db.execute("SELECT * FROM configuracao_acesso").fetchone()
        ativos=sum(r["ativo"] for r in contas)
        totais={"Total":len(contas),"Ativos":ativos,"Inativos":len(contas)-ativos}
        totais.update({k.title():sum(r["perfil"]==k for r in contas) for k in PERFIS})
        return render_template("admin.html",contas=contas,perfis=PERFIS,totais=totais,
                               eventos=eventos(db),config=config)


def autorizado(db):
    return db.execute("""SELECT 1 FROM sessoes s JOIN usuarios u ON u.id=s.usuario_id
        WHERE s.chave=? AND u.perfil='ADMINISTRADOR' AND u.ativo=1 AND u.alterar_senha_no_proximo_login=0""",
        (hash_id(current_user.token),)).fetchone()


def temporaria(db,uid):
    senha=secrets.token_urlsafe(20)
    db.execute("""UPDATE usuarios SET senha_hash=?,alterar_senha_no_proximo_login=1,
        temporaria_ate=? WHERE id=?""",(senhas.hash(senha),int(time.time())+1800,uid))
    db.execute("DELETE FROM sessoes WHERE usuario_id=?",(uid,))
    return render_template("acesso.html",tela="temporaria",credencial=senha)


@rotas.post("/admin/usuarios")
@rotas.post("/admin/usuarios/<int:uid>")
def salvar(uid=None):
    try:
        dados=identidade(*(request.form.get(k,"") for k in ("nome","usuario","email","perfil")))
        ativo=int(request.form.get("ativo")=="1")
        if uid is not None and (uid>2**63-1 or request.form.get("ativo") not in ("0","1")):
            raise ValueError("Dados inválidos.")
        with conectar(banco()) as db:
            if not autorizado(db):
                return erro(403,"Sessão inválida.")
            if uid is None:
                uid=db.execute("INSERT INTO usuarios(nome,usuario,email,perfil,senha_hash) VALUES(?,?,?,?,?)",
                               (*dados,FALSO)).lastrowid
                registrar(db,current_user.id,"Cadastro de usuário",alvo=uid)
                return temporaria(db,uid)
            antes=db.execute("SELECT * FROM usuarios WHERE id=?",(uid,)).fetchone()
            if not antes:
                return erro(404,"Conta não encontrada.")
            db.execute("UPDATE usuarios SET nome=?,usuario=?,email=?,perfil=?,ativo=? WHERE id=?",(*dados,ativo,uid))
            registrar(db,current_user.id,"Edição de conta",alvo=uid)
            if dados[3]!=antes["perfil"]:
                registrar(db,current_user.id,"Perfil alterado para "+dados[3],alvo=uid)
            if ativo!=antes["ativo"]:
                registrar(db,current_user.id,"Ativação" if ativo else "Desativação",alvo=uid)
            db.execute("DELETE FROM sessoes WHERE usuario_id=?",(uid,))
        return redirect("/login" if uid==current_user.id else "/admin")
    except ValueError as exc:
        return erro(400,str(exc))
    except sqlite3.IntegrityError as exc:
        with conectar(banco()) as db:
            registrar(db,current_user.id,"Gravação de conta","Recusada")
        return erro(409,"Mantenha pelo menos um administrador ativo." if "ultimo administrador" in str(exc)
                    else "Usuário ou e-mail em uso. Confira os dados.")


@rotas.post("/admin/usuarios/<int:uid>/redefinir")
def redefinir(uid):
    if uid==current_user.id or uid>2**63-1:
        return erro(400,"Para sua própria senha, utilize Minha Conta.")
    with conectar(banco()) as db:
        if not autorizado(db):
            return erro(403,"Sessão inválida.")
        if not db.execute("SELECT 1 FROM usuarios WHERE id=? AND ativo=1",(uid,)).fetchone():
            return erro(404,"Conta ativa não encontrada.")
        registrar(db,current_user.id,"Redefinição administrativa de senha",alvo=uid)
        return temporaria(db,uid)


@rotas.post("/admin/configuracoes")
def configurar():
    minutos=request.form.get("inatividade",type=int)
    horas=request.form.get("duracao",type=int)
    if not minutos or not horas or not 5<=minutos<=60 or not 1<=horas<=12:
        return erro(400,"Confira os limites de sessão.")
    with conectar(banco()) as db:
        if not autorizado(db):
            return erro(403,"Sessão inválida.")
        # Uma ampliação do prazo nunca deve reativar sessões já vencidas.
        antigo=db.execute("SELECT inatividade,duracao FROM configuracao_acesso").fetchone()
        agora=int(time.time())
        db.execute("DELETE FROM sessoes WHERE atividade<=? OR inicio<=?",
                   (agora-60*min(minutos,antigo[0]),agora-3600*min(horas,antigo[1])))
        db.execute("UPDATE configuracao_acesso SET inatividade=?,duracao=?",(minutos,horas))
        registrar(db,current_user.id,f"Sessões: {minutos} min de inatividade e {horas} h de duração")
    return redirect("/admin")


def instalar(app):
    if os.getenv("RENDER") or os.getenv("JUCEPI_AMBIENTE")=="render":
        chave=os.getenv("JUCEPI_SECRET_KEY","")
    else:
        chave=os.environ.setdefault("JUCEPI_SECRET_KEY",secrets.token_urlsafe(48))
    if len(chave)<43 or len(set(chave))<16:
        raise RuntimeError("Defina JUCEPI_SECRET_KEY com pelo menos 32 bytes aleatórios em Base64.")
    seguro=os.getenv("JUCEPI_HTTPS")=="1" or os.getenv("JUCEPI_AMBIENTE","local")!="local"
    app.config.update(SECRET_KEY=chave,SESSION_COOKIE_NAME="jucepi_sessao",SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=seguro,DEBUG=False)
    app.session_interface=Cookies()
    login.init_app(app)
    app.register_blueprint(rotas)
    app.jinja_env.globals["csrf"]=csrf
    app.before_request(proteger)
    app.after_request(finalizar)

    @app.errorhandler(sqlite3.Error)
    def indisponivel(exc):
        return jsonify(sucesso=False,erro="Base indisponível.",dados=None,meta={"demonstrativo":True}),503

    @app.cli.command("migrar-acesso")
    def migracao():
        arquivo=migrar(banco())
        click.echo(f"Backup verificado: {arquivo}" if arquivo else "Estrutura já instalada.")

    @app.cli.command("criar-admin")
    def primeiro():
        migrar(banco())
        with conectar(banco(),leitura=True) as db:
            if db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
                raise click.ClickException("Primeiro administrador já cadastrado.")
        nome=click.prompt("Nome")
        usuario=click.prompt("Usuário")
        email=click.prompt("E-mail")
        senha=click.prompt("Frase-senha (10 a 256 caracteres)",hide_input=True,confirmation_prompt=True)
        try:
            with conectar(banco()) as db:
                criar_primeiro(db,nome,usuario,email,senha)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo("Administrador criado.")


