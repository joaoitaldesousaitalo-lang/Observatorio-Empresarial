"""Classificação municipal com empates por competição (1, 1, 3)."""
import sqlite3

from flask import Blueprint, current_app, jsonify, request

from banco import conectar
from mapa import calcular_mapa, chave

rotas = Blueprint("ranking", __name__)
TEMAS = ("ativas", "aberturas", "baixas", "saldo", "crescimento", "participacao")


def posicoes(linhas, tema):
    elegiveis = [r for r in linhas if r[tema] is not None]
    elegiveis.sort(key=lambda r: (-r[tema], chave(r["nome"]), r["codigo"]))
    resultado = {}
    ultimo = None
    for i, r in enumerate(elegiveis, 1):
        if r[tema] != ultimo:
            lugar, ultimo = i, r[tema]
        resultado[r["codigo"]] = lugar
    return resultado


def preparar(dados):
    for r in dados["municipios"]:
        # Estoque completo no mês de referência independe dos fluxos anteriores.
        if not r["completo"]:
            for k in ("aberturas", "baixas", "saldo"):
                r[k] = None
        r["ranking"] = {}
    return dados["municipios"]


def calcular_ranking(db, args):
    d = calcular_mapa(db, args)
    atual = preparar(d)
    anterior = []
    if d["ano"] and d["ano"] > 1000 and d["fim"]:
        base = args.copy()
        base["ano"] = str(d["ano"] - 1)
        anterior = preparar(calcular_mapa(db, base, fim_acumulado=d["fim"]))
    d["com_registros"] = sum(bool(r["registros"]) for r in atual)
    d["comparavel"] = {}
    for tema in TEMAS:
        hoje, antes = posicoes(atual, tema), posicoes(anterior, tema)
        comparar = bool(hoje) and hoje.keys() == antes.keys()
        d["comparavel"][tema] = comparar
        for r in atual:
            c = r["codigo"]
            if c in hoje:
                r["ranking"][tema] = dict(posicao=hoje[c],
                    anterior=antes[c] if comparar else None,
                    variacao=antes[c]-hoje[c] if comparar else None)
    return d


@rotas.get("/api/ranking/empresarial")
def empresarial():
    try:
        with conectar(current_app.config["BANCO"], leitura=True) as db:
            dados = calcular_ranking(db, request.args)
        return jsonify(sucesso=True, dados=dados, erro=None, meta={"demonstrativo": True})
    except ValueError as exc:
        return jsonify(sucesso=False, erro=str(exc)), 400
    except (sqlite3.Error, OSError):
        current_app.logger.exception("Falha na consulta do ranking")
        return jsonify(sucesso=False, erro="Ranking indisponível."), 503
