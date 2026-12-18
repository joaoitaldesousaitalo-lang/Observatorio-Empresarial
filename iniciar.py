"""Entrada local para Windows. Não instala pacotes nem altera dados."""
import argparse
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import socket
import sqlite3
import sys


def verificar():
    raiz=Path(__file__).resolve().parent
    if sys.version_info < (3,11):
        raise ValueError("Use Python 3.11 ou posterior.")
    if sqlite3.sqlite_version_info < (3,37):
        raise ValueError("SQLite 3.37 ou posterior e necessario.")
    if Path(sys.prefix).resolve()!=(raiz/".venv").resolve():
        raise ValueError("Execute pelo Python de .venv.")
    for linha in (raiz/"requirements.txt").read_text(encoding="utf8").splitlines():
        if not linha or linha.startswith("#"):
            continue
        pacote,versao=linha.split("==")
        try:
            if version(pacote)==versao:
                continue
        except PackageNotFoundError:
            pass
        raise ValueError(f"Requisito ausente ou diferente: {linha}. Consulte README.md.")
    from app import app, PORTA, VERSAO
    from banco import BANCO,conectar
    from mapa import catalogo
    if not BANCO.is_file():
        raise ValueError("Banco ausente. Consulte a inicializacao no README.md.")
    with conectar(BANCO,leitura=True) as db:
        tabelas={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        obrigatorias={"movimentacao_empresarial","municipios","setores","historico_importacoes",
                      "usuarios","sessoes","configuracao_acesso","auditoria_atividades","tentativas_acesso"}
        if obrigatorias-tabelas:
            raise ValueError("Base incompleta. Confira a migracao de acesso no README.md.")
        if not db.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone():
            raise ValueError(r"Crie o primeiro administrador: .\.venv\Scripts\python.exe -m flask --app app criar-admin")
    if app.config["SESSION_COOKIE_SECURE"]:
        raise ValueError("Configuracao HTTPS ativa. Este iniciador e exclusivo para HTTP local.")
    catalogo()
    for item in ("templates/index.html","templates/acesso.html","static/js/chart.umd.js",
                 "static/leaflet/leaflet.js","static/css/style.css","static/js/script.js"):
        if not (raiz/item).is_file():
            raise ValueError("Arquivo ausente: "+item)
    print(f"Observatorio Empresarial do Piaui - JUCEPI {VERSAO}",flush=True)
    return app,PORTA


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--verificar",action="store_true")
    args=parser.parse_args()
    try:
        app,porta=verificar()
        host="127.0.0.1"
        print(f"Acesso local: http://{host}:{porta}/login",flush=True)
        if args.verificar:
            return 0
        with socket.socket() as s:
            if s.connect_ex((host,porta))==0:
                raise ValueError(f"Porta {porta} em uso. Confira se o Observatorio ja esta aberto.")
        print("Mantenha esta janela aberta. Para encerrar, pressione Ctrl+C.",flush=True)
        app.run(host=host,port=porta,debug=False,use_reloader=False)
        return 0
    except (OSError,ImportError,ValueError,RuntimeError,sqlite3.Error) as exc:
        print("Falha ao iniciar:",exc,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
