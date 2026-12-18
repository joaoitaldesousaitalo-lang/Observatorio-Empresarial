"""Importação exclusiva da amostra JSON. Conflitos rejeitam todo o lote."""
import hashlib
import json
import sqlite3

from banco import ARQUIVO, BANCO, conectar, inicializar


def validar(conteudo):
    base = json.loads(conteudo.decode("utf-8-sig"))
    if not isinstance(base, dict) or "demonstrativa" not in str(base.get("descricao")).lower():
        raise ValueError("A origem deve estar identificada como demonstrativa.")
    registros = base.get("registros")
    if not isinstance(registros, list) or not registros:
        raise ValueError("Lista de registros ausente ou vazia.")
    vistos = set()
    for i, r in enumerate(registros, 1):
        if not isinstance(r, dict):
            raise ValueError(f"Registro inválido na posição {i}.")
        for campo in ("municipio", "setor"):
            v = r.get(campo)
            if not isinstance(v, str) or not v.strip() or v != v.strip() or any(c in v for c in "<>\0"):
                raise ValueError(f"{campo} inválido na posição {i}.")
        for campo in ("ano", "mes", "ativas", "aberturas", "baixas"):
            v = r.get(campo)
            if type(v) is not int or not 0 <= v < 2**63:
                raise ValueError(f"{campo} inválido na posição {i}.")
        if not 1000 <= r["ano"] <= 9999 or not 1 <= r["mes"] <= 12:
            raise ValueError(f"Período inválido na posição {i}.")
        chave = (r["municipio"], r["setor"], r["ano"], r["mes"])
        if chave in vistos:
            raise ValueError(f"Chave duplicada na posição {i}.")
        vistos.add(chave)
    return registros


def inserir(db, registros):
    repetidos = 0
    for i, r in enumerate(registros, 1):
        db.execute("INSERT INTO municipios(nome) VALUES (:municipio) ON CONFLICT(nome) DO NOTHING", r)
        db.execute("INSERT INTO setores(nome) VALUES (:setor) ON CONFLICT(nome) DO NOTHING", r)
        ids = db.execute("""SELECT m.id, s.id FROM municipios m CROSS JOIN setores s
                            WHERE m.nome=:municipio AND s.nome=:setor""", r).fetchone()
        chave = (*ids, r["ano"], r["mes"])
        valores = (r["ativas"], r["aberturas"], r["baixas"])
        anterior = db.execute("""SELECT ativas, aberturas, baixas FROM movimentacao_empresarial
            WHERE municipio_id=? AND setor_id=? AND ano=? AND mes=?""", chave).fetchone()
        if anterior is None:
            db.execute("""INSERT INTO movimentacao_empresarial
                (municipio_id, setor_id, ano, mes, ativas, aberturas, baixas)
                VALUES (?, ?, ?, ?, ?, ?, ?)""", chave + valores)
        elif tuple(anterior) == valores:
            repetidos += 1
        else:
            raise ValueError(f"Valores divergentes na posição {i}. Lote cancelado.")
    return len(registros) - repetidos, repetidos


def historico(db, origem, resumo, inseridos=0, repetidos=0, erro=None):
    db.execute("""INSERT INTO historico_importacoes
        (origem, sha256, resultado, inseridos, repetidos, erro) VALUES (?, ?, ?, ?, ?, ?)""",
        (origem.name, resumo, "falha" if erro else "sucesso", inseridos, repetidos, erro))


def importar(origem=ARQUIVO, caminho=BANCO):
    inicializar(caminho)
    resumo = None
    try:
        conteudo = origem.read_bytes()
        resumo = hashlib.sha256(conteudo).hexdigest()
        registros = validar(conteudo)
        with conectar(caminho) as db:
            novos, iguais = inserir(db, registros)
            historico(db, origem, resumo, novos, iguais)
        return novos, iguais
    except (ValueError, OSError, sqlite3.Error) as exc:
        # O lote já foi revertido. A falha permanece em outra transação.
        with conectar(caminho) as db:
            historico(db, origem, resumo, erro=str(exc))
        raise


if __name__ == "__main__":
    try:
        novos, iguais = importar()
        print(f"Inseridos: {novos}. Já existentes e idênticos: {iguais}.")
    except (ValueError, OSError, sqlite3.Error) as erro:
        raise SystemExit(f"Importação interrompida: {erro}")
