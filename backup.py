"""Backup e restauração local em arquivo novo, sem sobrescrever destinos."""
import argparse
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

from banco import BANCO


def validar(db):
    if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
        raise ValueError("Falha de integridade no SQLite.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Há referências inconsistentes.")
    tabelas={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"municipios","setores","movimentacao_empresarial","usuarios","sessoes"} <= tabelas:
        raise ValueError("Esta base não está na versão esperada.")
    if db.execute("""SELECT 1 FROM movimentacao_empresarial
        GROUP BY municipio_id,setor_id,ano,mes HAVING count(*)>1""").fetchone():
        raise ValueError("Há registros empresariais duplicados.")
    return tabelas


def copiar(origem,destino,restaurar=False):
    origem,destino=Path(origem).resolve(),Path(destino).resolve()
    with closing(sqlite3.connect(origem.as_uri()+"?mode=ro",uri=True)) as banco:
        banco.execute("BEGIN")
        tabelas=validar(banco)
        destino.parent.mkdir(exist_ok=True,parents=True)
        destino.touch(mode=0o600,exist_ok=False)
        with closing(sqlite3.connect(destino)) as copia:
            banco.backup(copia)
            # O cabeçalho físico pode mudar. Compare os dados sem carregar a base inteira.
            if validar(copia)!=tabelas or any(a!=b for a,b in zip(banco.iterdump(),copia.iterdump(),strict=True)):
                raise ValueError("A cópia diverge da origem.")
            if restaurar:
                with copia:
                    copia.execute("DELETE FROM sessoes")
                    copia.execute("UPDATE usuarios SET temporaria_ate=NULL WHERE alterar_senha_no_proximo_login=1")
                validar(copia)
    return destino


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restaurar",type=Path,metavar="BACKUP")
    parser.add_argument("--destino",type=Path,help="Arquivo novo para restauração")
    args=parser.parse_args()
    if bool(args.restaurar)!=bool(args.destino):
        parser.error("Informe --restaurar e --destino juntos.")
    try:
        if args.restaurar:
            print("Restauração verificada:",copiar(args.restaurar,args.destino,True))
        else:
            nome=datetime.now().strftime("observatorio_%Y%m%d_%H%M%S_%f.db")
            print("Backup verificado:",copiar(BANCO,BANCO.parent/"backups"/nome))
    except (OSError,sqlite3.Error,ValueError) as e:
        parser.exit(1,f"Operação interrompida. Não use uma cópia incompleta. {e}\n")
