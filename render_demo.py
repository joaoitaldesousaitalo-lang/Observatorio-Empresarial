"""Entrada exclusiva da demonstração efêmera do Render (um worker)."""
import hashlib
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from werkzeug.middleware.proxy_fix import ProxyFix

AMOSTRA = "ac050a946bf39d05fbeae457fe55eca23b62acebb2c3e8dcd871e63274d655a7"


def criar():
    if os.getenv("JUCEPI_AMBIENTE") != "render":
        raise RuntimeError("Defina JUCEPI_AMBIENTE=render.")
    host = os.environ["RENDER_EXTERNAL_HOSTNAME"].lower()
    if not re.fullmatch(r"[a-z0-9-]+[.]onrender[.]com", host):
        raise RuntimeError("Domínio do Render inválido.")
    chave = os.environ["JUCEPI_SECRET_KEY"]
    senha = os.environ["JUCEPI_DEMO_SENHA"]
    if len(chave) < 43 or len(set(chave)) < 16 or senha == chave:
        raise RuntimeError("Defina uma chave aleatória independente da senha.")
    if sqlite3.sqlite_version_info < (3, 37):
        raise RuntimeError("É necessário SQLite 3.37 ou superior.")

    from acesso import forte, identidade, migrar, senhas
    from banco import ARQUIVO, conectar
    from importar import importar
    from app import app

    dados = identidade("Demonstração", os.environ["JUCEPI_DEMO_USUARIO"],
                       "demo@example.invalid", "GESTOR")
    forte(senha, dados[1])
    if len(senha) < 16:
        raise ValueError("Use uma senha aleatória com pelo menos 16 caracteres.")
    if hashlib.sha256(ARQUIVO.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != AMOSTRA:
        raise RuntimeError("A amostra não corresponde à versão 1.0.0.")

    # Só disponibilizar o banco após concluir a preparação em pasta privada.
    pasta = tempfile.TemporaryDirectory(prefix="jucepi-demo-")
    banco = Path(pasta.name) / "demo.db"
    importar(caminho=banco)
    migrar(banco)
    with conectar(banco) as db:
        db.execute("INSERT INTO usuarios(nome,usuario,email,perfil,senha_hash) VALUES(?,?,?,?,?)",
                   (*dados, senhas.hash(senha)))

    app.extensions["demo_render"] = pasta
    app.config.update(BANCO=banco, DEMO_RENDER=True, JUCEPI_DOMINIO=host,
                      SECRET_KEY=chave, DEBUG=False, SESSION_COOKIE_SECURE=True,
                      SESSION_COOKIE_NAME="__Host-jucepi", PREFERRED_URL_SCHEME="https")
    return ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0, x_port=0, x_prefix=0)
