"""Mapa local do Piauí. Os IDs da amostra nunca são tratados como códigos IBGE."""
from collections import defaultdict
from functools import lru_cache
import json
import re
import sqlite3
import unicodedata

from flask import Blueprint, current_app, jsonify, request, send_file

from banco import RAIZ, conectar
from estrategia import filtros, comparar, percentual, resumo

rotas = Blueprint("mapa", __name__, url_prefix="/api/mapa")
MALHA = RAIZ / "static/geojson/piaui_municipios.geojson"


def chave(nome):
    texto = unicodedata.normalize("NFD", nome.casefold())
    return "".join(c for c in texto if c.isalnum())


@lru_cache(maxsize=1)
def catalogo():
    itens = [f["properties"] for f in json.loads(MALHA.read_text(encoding="utf8"))["features"]]
    cidades = {p["codigo"]: p["nome"] for p in itens}
    if len(cidades) != 224 or len(itens) != 224 or not all(re.fullmatch("22[0-9]{5}", c) for c in cidades):
        raise ValueError("Malha inválida")
    return cidades


def associar(db):
    oficiais, locais = defaultdict(list), defaultdict(list)
    for codigo, nome in catalogo().items():
        oficiais[chave(nome)].append(codigo)
    for ident, nome in db.execute("SELECT id,nome FROM municipios"):
        locais[chave(nome)].append((ident, nome))
    ids, avisos = {}, []
    for k, grupo in locais.items():
        if len(oficiais[k]) == len(grupo) == 1:
            ids[oficiais[k][0]] = grupo[0][0]
        else:
            motivo = "ambígua" if oficiais[k] else "não encontrada"
            avisos.extend(f"{n} ({motivo})" for _, n in grupo)
    return ids, avisos


def calcular_mapa(db, args, *, fim_acumulado=None, associacoes=None):
    setores = dict(db.execute("SELECT id,nome FROM setores ORDER BY nome"))
    if set(args) - {"ano", "mes", "setor"}:
        raise ValueError("Use ano, mes ou setor.")
    f = filtros(args, {"setor": setores})
    ids, avisos = associacoes if associacoes is not None else associar(db)
    anos = dict(db.execute("SELECT ano,max(mes) FROM movimentacao_empresarial GROUP BY ano ORDER BY ano DESC"))
    ano = f.get("ano", next(iter(anos), None))
    fim = f.get("mes", fim_acumulado or anos.get(ano))
    inicio = f.get("mes", 1)
    setor = f.get("setor")
    n = 1 if setor else len(setores)
    esperados = n * (fim-inicio+1) if fim else 0
    grupos = defaultdict(list)
    if ano and fim:
        for r in db.execute("""
            SELECT municipio_id, setor_id, ano, mes, ativas, aberturas, baixas
            FROM movimentacao_empresarial WHERE ano IN (?,?) AND mes BETWEEN ? AND ?
            AND (? IS NULL OR setor_id=?)""", (ano, ano-1, inicio, fim, setor, setor)):
            grupos[r["municipio_id"], r["ano"]].append(r)
    linhas = []
    for codigo, nome in catalogo().items():
        ident = ids.get(codigo)
        atual = grupos.get((ident, ano), [])
        anterior = grupos.get((ident, ano-1), []) if ano else []
        dados = resumo(atual, esperados, n, fim)
        antes = resumo(anterior, esperados, n, fim)
        lideres = []
        if dados["completo"] and dados["aberturas"]:
            totais = defaultdict(int)
            for r in atual:
                totais[r["setor_id"]] += r["aberturas"]
            maior = max(totais.values())
            lideres = [nome_s for s, nome_s in setores.items() if totais[s] == maior]
        # A evolução anual usa apenas períodos equivalentes e completos.
        crescimento = comparar(dados["aberturas"] if dados["completo"] else None,
                               antes["aberturas"] if antes["completo"] else None,
                               ano, ano-1 if ano else None)["percentual"]
        linhas.append(dict(codigo=codigo, nome=nome, **dados, crescimento=crescimento, lideres=lideres))
    # Mesmo denominador da Etapa 07, incluindo registros sem associação.
    registros = [r for (_, a), grupo in grupos.items() if a == ano for r in grupo]
    tamanho = db.execute("SELECT count(*) FROM municipios").fetchone()[0]
    total = sum(r["aberturas"] for r in registros) if len(registros) == tamanho*esperados else None
    for linha in linhas:
        linha["participacao"] = percentual(linha["aberturas"], total)
    return dict(anos=list(anos), ano=ano, inicio=inicio, fim=fim, setores=setores,
                avisos=avisos, associados=len(ids), municipios=linhas, total=total)


@rotas.get("/municipios")
def geografia():
    if request.args:
        return jsonify(sucesso=False, erro="Sem parâmetros."), 400
    return send_file(MALHA, mimetype="application/geo+json", conditional=True)


@rotas.get("/indicadores")
def indicadores():
    try:
        catalogo()
    except (OSError, ValueError, KeyError, TypeError):
        return jsonify(sucesso=False, erro="Malha municipal indisponível."), 503
    try:
        with conectar(current_app.config["BANCO"], leitura=True) as db:
            dados = calcular_mapa(db, request.args)
        return jsonify(sucesso=True, dados=dados, erro=None, meta={"demonstrativo": True})
    except ValueError as exc:
        return jsonify(sucesso=False, erro=str(exc)), 400
    except sqlite3.Error:
        current_app.logger.exception("Falha no mapa")
        return jsonify(sucesso=False, erro="Base indisponível."), 503
