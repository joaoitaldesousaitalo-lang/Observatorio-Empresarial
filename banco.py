"""SQLite local. Os IDs são internos, sem correspondência a códigos oficiais."""
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BANCO = RAIZ / "database" / "observatorio.db"
ARQUIVO = RAIZ / "dados" / "empresas.json"

ESQUEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS municipios (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE CHECK(length(trim(nome)) > 0)
) STRICT;
CREATE TABLE IF NOT EXISTS setores (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE CHECK(length(trim(nome)) > 0)
) STRICT;
CREATE TABLE IF NOT EXISTS movimentacao_empresarial (
    id INTEGER PRIMARY KEY,
    municipio_id INTEGER NOT NULL REFERENCES municipios(id),
    setor_id INTEGER NOT NULL REFERENCES setores(id),
    ano INTEGER NOT NULL CHECK(ano BETWEEN 1000 AND 9999),
    mes INTEGER NOT NULL CHECK(mes BETWEEN 1 AND 12),
    ativas INTEGER NOT NULL CHECK(ativas >= 0),
    aberturas INTEGER NOT NULL CHECK(aberturas >= 0),
    baixas INTEGER NOT NULL CHECK(baixas >= 0),
    demonstrativo INTEGER NOT NULL DEFAULT 1 CHECK(demonstrativo = 1),
    UNIQUE(municipio_id, setor_id, ano, mes)
) STRICT;
CREATE INDEX IF NOT EXISTS idx_periodo ON movimentacao_empresarial(ano, mes);
CREATE INDEX IF NOT EXISTS idx_setor ON movimentacao_empresarial(setor_id);
CREATE TABLE IF NOT EXISTS historico_importacoes (
    id INTEGER PRIMARY KEY,
    data_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    origem TEXT NOT NULL,
    sha256 TEXT,
    demonstrativo INTEGER NOT NULL DEFAULT 1 CHECK(demonstrativo = 1),
    resultado TEXT NOT NULL CHECK(resultado IN ('sucesso','falha')),
    inseridos INTEGER NOT NULL CHECK(inseridos >= 0),
    repetidos INTEGER NOT NULL CHECK(repetidos >= 0),
    erro TEXT
) STRICT;
COMMIT;
"""


@contextmanager
def conectar(caminho=BANCO, *, leitura=False):
    alvo = caminho.resolve().as_uri() + "?mode=ro" if leitura else caminho
    with closing(sqlite3.connect(alvo, uri=leitura, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("BEGIN" if leitura else "BEGIN IMMEDIATE")
            yield db


def inicializar(caminho=BANCO):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with conectar(caminho) as db:
        db.executescript(ESQUEMA)
        db.execute("BEGIN IMMEDIATE")
        existentes = {r["name"] for r in db.execute("PRAGMA table_info(historico_importacoes)")}
        for campo in ("validos", "rejeitados", "conflitos"):
            if campo not in existentes:
                db.execute(f"ALTER TABLE historico_importacoes ADD COLUMN {campo} INTEGER CHECK({campo} >= 0)")


if __name__ == "__main__":
    inicializar()
    print("Estrutura disponível em", BANCO)
