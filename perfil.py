"""Perfil municipal. Todos os dados empresariais pertencem à mesma leitura SQLite."""
from collections import defaultdict
import sqlite3

from flask import Blueprint, current_app, jsonify, render_template, request

from banco import conectar
from estrategia import comparar, percentual
from mapa import associar, calcular_mapa, catalogo
from ranking import posicoes, preparar, TEMAS

rotas = Blueprint("perfil", __name__)


@rotas.get("/municipio/<codigo>")
def pagina(codigo):
    nome = catalogo().get(codigo)
    return render_template("perfil.html", nome=nome, codigo=codigo,
                           cidades=sorted(catalogo().items(), key=lambda p: p[1])), 200 if nome else 404


def serie_mensal(db, ident, ano, setor, n):
    meses = {}
    if ident and ano:
        for r in db.execute("""
            SELECT ano, mes, sum(ativas) ativas, sum(aberturas) aberturas,
                   sum(baixas) baixas, sum(aberturas)-sum(baixas) saldo
            FROM movimentacao_empresarial
            WHERE municipio_id=? AND ano IN (?,?) AND (? IS NULL OR setor_id=?)
            GROUP BY ano,mes HAVING count(*)=?""", (ident, ano-1, ano, setor, setor, n)):
            meses[r["ano"], r["mes"]] = dict(r)
    serie = []
    for m in range(1, 13):
        atual = meses.get((ano, m), {})
        ant = meses.get((ano-1, 12) if m == 1 else (ano, m-1), {})
        anual = meses.get((ano-1, m), {})
        variacao = comparar(atual.get("aberturas"), ant.get("aberturas"), m, m-1)
        serie.append(dict(ano=ano, mes=m, variacao=variacao["percentual"],
                          comparado=anual.get("aberturas") if atual else None,
                          **{k: atual.get(k) for k in ("ativas","aberturas","baixas","saldo")}))
    return serie


def distribuicao(db, d, setor, ids, cidade, completos):
    valores = defaultdict(dict)
    for r in db.execute("""
        SELECT municipio_id,setor_id,sum(aberturas) a,sum(baixas) b
        FROM movimentacao_empresarial WHERE ano=? AND mes BETWEEN ? AND ?
        AND (? IS NULL OR setor_id=?) GROUP BY municipio_id,setor_id""",
        (d["ano"], d["inicio"], d["fim"], setor, setor)):
        valores[r["setor_id"]][r["municipio_id"]] = r
    linhas = []
    for s, nome in d["setores"].items():
        if setor and s != setor:
            continue
        grupo = valores[s]
        local = grupo[ids[cidade["codigo"]]] if cidade["completo"] else None
        estadual = sum(grupo[ids[r["codigo"]]]["a"] for r in completos) if completos else None
        linhas.append(dict(nome=nome, aberturas=local["a"] if local else None,
                           baixas=local["b"] if local else None, estadual=estadual,
                           participacao=percentual(local["a"], cidade["aberturas"]) if local else None,
                           parcela_base=percentual(estadual, d["total"])))
    return linhas


def calcular_perfil(db, codigo, args):
    params = args.copy()
    temas = params.poplist("tema") or ["ativas"]
    if len(temas) != 1 or temas[0] not in TEMAS:
        raise ValueError("Indicador de ranking inválido.")
    tema = temas[0]
    associacoes = associar(db)
    d = calcular_mapa(db, params, associacoes=associacoes)
    linhas = preparar(d)
    cidade = next(r for r in linhas if r["codigo"] == codigo)
    completos = [r for r in linhas if r["completo"]]
    ids, _ = associacoes
    setor = params.get("setor", type=int)
    ano = d["ano"]
    n = 1 if setor else len(d["setores"])
    serie = serie_mensal(db, ids.get(codigo), ano or 0, setor, n)
    lugares = posicoes(linhas, tema)
    medias = {}
    for k in ("ativas", "aberturas", "baixas", "saldo"):
        valores = [r[k] for r in linhas if r[k] is not None]
        medias[k] = dict(valor=sum(valores)/len(valores) if valores else None, n=len(valores))
    fim = d["fim"]
    cidade.update(mensal=serie[fim-1]["variacao"] if fim else None,
                  media=cidade["aberturas"]/(fim-d["inicio"]+1) if cidade["completo"] else None,
                  posicao=lugares.get(codigo))
    setores = distribuicao(db, d, setor, ids, cidade, completos)
    return dict(ano=ano, anos=d["anos"], mes=params.get("mes", type=int), fim=fim,
                comparar=ano-1 if ano else None, tema=tema, elegiveis=len(lugares),
                cobertura=len(completos), registros=sum(bool(r["registros"]) for r in linhas),
                total=d["total"], medias=medias, indicadores=cidade, serie=serie,
                setores=d["setores"], setorial={"linhas": setores}, avisos=d["avisos"])


@rotas.get("/api/municipios/<codigo>/perfil")
def perfil(codigo):
    if codigo not in catalogo():
        return jsonify(sucesso=False, erro="Município não encontrado."), 404
    try:
        with conectar(current_app.config["BANCO"], leitura=True) as db:
            dados = calcular_perfil(db, codigo, request.args)
        return jsonify(sucesso=True, dados=dados, erro=None, meta={"demonstrativo": True})
    except ValueError as exc:
        return jsonify(sucesso=False, erro=str(exc)), 400
    except sqlite3.Error:
        current_app.logger.exception("Falha no perfil")
        return jsonify(sucesso=False, erro="Base indisponível."), 503
