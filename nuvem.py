"""Entrada WSGI para um único processo atrás de um proxy HTTPS confiável."""
import os
import re
import secrets
from pathlib import Path
from werkzeug.middleware.proxy_fix import ProxyFix


def preparar(pasta):
    from importar import importar
    from acesso import migrar
    pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
    chave = pasta / "sessao.key"
    if not chave.exists():
        with os.fdopen(os.open(chave, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(48))
    banco = pasta / "observatorio.db"
    if not banco.exists():
        importar(caminho=banco)
    migrar(banco)


def configurar(app, pasta, dominio):
    from banco import BANCO, conectar
    dominio = dominio.strip().lower()
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", dominio):
        raise RuntimeError("Informe somente o domínio HTTPS da aplicação.")
    banco = (pasta / "observatorio.db").resolve()
    if banco == BANCO.resolve() or not banco.is_file():
        raise RuntimeError("Prepare uma base separada para a nuvem.")
    with conectar(banco, leitura=True) as db:
        if not db.execute("SELECT 1 FROM usuarios WHERE ativo=1 AND perfil='ADMINISTRADOR'").fetchone():
            raise RuntimeError("Crie o primeiro administrador pelo console privado.")
    chave = (pasta / "sessao.key").read_text().strip()
    if len(chave)<43 or len(set(chave))<16:
        raise RuntimeError("Chave de sessão inválida.")
    app.config.update(BANCO=banco, JUCEPI_DOMINIO=dominio, SECRET_KEY=chave,
                      SESSION_COOKIE_SECURE=True, SESSION_COOKIE_NAME="__Host-jucepi",
                      PREFERRED_URL_SCHEME="https", DEBUG=False)
    # Somente no WSGI privado. O proxy deve controlar o último IP e protocolo.
    return ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)


def criar(dominio, pasta=None):
    from app import app
    return configurar(app, pasta or Path.home()/".jucepi", dominio)


if __name__ == "__main__":
    import argparse
    from app import app
    from banco import BANCO
    parser=argparse.ArgumentParser()
    parser.add_argument("acao", choices=["preparar","criar-admin"])
    parser.add_argument("--pasta",type=Path,default=Path.home()/".jucepi")
    args=parser.parse_args()
    pasta=args.pasta.resolve()
    if (pasta/"observatorio.db").resolve()==BANCO.resolve():
        parser.error("Use uma pasta exclusiva da nuvem.")
    if args.acao=="preparar":
        preparar(pasta)
        print("Base da demonstração preparada.")
    else:
        app.config["BANCO"]=pasta/"observatorio.db"
        with app.app_context():
            app.cli.main(args=["criar-admin"],prog_name="nuvem")
