"""Indicadores da amostra. Percentuais são expressos em pontos de 0 a 100 ou mais."""
from collections import defaultdict
import re
import sqlite3

from flask import Blueprint, current_app, jsonify, request

from banco import conectar

rotas = Blueprint("estrategia", __name__)


def percentual(n, d):
    return None if n is None or not d else 100 * n / d


def comparar(atual, anterior, referencia, base):
    delta = None if atual is None or anterior is None else atual - anterior
    return dict(atual=atual, anterior=anterior, referencia=referencia, base=base,
                diferenca=delta, percentual=percentual(delta, anterior))


def filtros(args, catalogo):
    regras = {"ano": r"[1-9][0-9]{3}", "mes": r"0?[1-9]|1[0-2]",
              "municipio": r"[1-9][0-9]{0,9}", "setor": r"[1-9][0-9]{0,9}"}
    resultado = {}
    for k, v in args.items():
        if k not in regras or len(args.getlist(k)) != 1 or not re.fullmatch(regras[k], v):
            raise ValueError("Filtro inválido. Use ano, mes, municipio e setor uma única vez.")
        if k in catalogo and int(v) not in catalogo[k]:
            raise ValueError("Município ou setor inexistente na amostra.")
        resultado[k] = int(v)
    return resultado


def resumo(linhas, esperado, pares, fim):
    # Nenhum estoque de um mês diferente entra na referência.
    estoque = [r["ativas"] for r in linhas if r["mes"] == fim]
    a = sum(r["aberturas"] for r in linhas) if linhas else None
    b = sum(r["baixas"] for r in linhas) if linhas else None
    return dict(aberturas=a, baixas=b, saldo=a-b if linhas else None,
                ativas=sum(estoque) if pares and len(estoque) == pares else None,
                registros=len(linhas), esperados=esperado, estoques=len(estoque),
                completo=bool(esperado and len(linhas) == esperado))


def tabela(dimensao, catalogo, linhas, fim, meses, total):
    grupos = defaultdict(list)
    for r in linhas:
        grupos[r[dimensao]].append(r)
    tamanho = len(catalogo["setor" if dimensao == "municipio" else "municipio"])
    dados = []
    for codigo, nome in catalogo[dimensao].items():
        item = resumo(grupos[codigo], tamanho*meses, tamanho, fim)
        dados.append(dict(nome=nome, **item, participacao=percentual(item["aberturas"], total)))
    dados.sort(key=lambda r: (r["aberturas"] is None, -(r["aberturas"] or 0), r["nome"]))
    lideres = [r["nome"] for r in dados if r["aberturas"] == dados[0]["aberturas"]] if total else []
    return dict(linhas=dados, lideres=lideres, denominador=total)


def calcular(db, args):
    opcoes = {
        "municipio": dict(db.execute("SELECT id,nome FROM municipios ORDER BY nome")),
        "setor": dict(db.execute("SELECT id,nome FROM setores ORDER BY nome")),
    }
    anos = [r[0] for r in db.execute("SELECT DISTINCT ano FROM movimentacao_empresarial ORDER BY ano DESC")]
    f = filtros(args, opcoes)
    ano = f.get("ano", anos[0] if anos else None)
    catalogo = {k: {f[k]: v[f[k]]} if k in f else v for k, v in opcoes.items()}
    resultado = dict(anos=anos, opcoes={k: [dict(id=i, nome=n) for i,n in v.items()]
                                       for k,v in opcoes.items()}, ano=ano)
    if ano is None:
        return dict(resultado, referencia=None)
    # O mês final é o da base inteira, mesmo quando o filtro local está defasado.
    fim = f.get("mes") or db.execute(
        "SELECT max(mes) FROM movimentacao_empresarial WHERE ano=?", (ano,)).fetchone()[0]
    if not fim:
        return dict(resultado, referencia=None)
    inicio = fim if "mes" in f else 1
    pares = len(catalogo["municipio"])*len(catalogo["setor"])
    params = dict(ano=ano, fim=fim, municipio=f.get("municipio"), setor=f.get("setor"))
    condicao = """(:municipio IS NULL OR municipio_id=:municipio)
              AND (:setor IS NULL OR setor_id=:setor)"""
    series = db.execute("""
        SELECT municipio_id AS municipio, setor_id AS setor, ano, mes, ativas, aberturas, baixas
        FROM movimentacao_empresarial WHERE ano BETWEEN :ano-1 AND :ano AND """ + condicao,
        params).fetchall()
    ultimas = {(r[0],r[1]):r[2] for r in db.execute("""
        SELECT municipio_id, setor_id, max(ano*100+mes) FROM movimentacao_empresarial
        WHERE ano*100+mes<=:ano*100+:fim AND """ + condicao +
        " GROUP BY municipio_id,setor_id", params)}
    faltas = []
    for m, cidade in catalogo["municipio"].items():
        for s, setor in catalogo["setor"].items():
            ultima = ultimas.get((m,s))
            if ultima != ano*100+fim:
                faltas.append(dict(municipio=cidade, setor=setor,
                                   ultima=f"{ultima%100:02}/{ultima//100}" if ultima else None))

    def periodo(a, de, ate):
        return [r for r in series if r["ano"] == a and de <= r["mes"] <= ate]

    def aberturas(a, de, ate):
        itens = periodo(a, de, ate)
        if not pares or len(itens) != pares*(ate-de+1):
            return None
        return sum(r["aberturas"] for r in itens)

    linhas = periodo(ano, inicio, fim)
    meses = fim-inicio+1
    geral = resumo(linhas, pares*meses, pares, fim)
    total = geral["aberturas"] if geral["completo"] else None
    geral.update(media=total/meses if total is not None else None,
                 razao=percentual(geral["baixas"], total))
    ant_ano, ant_mes = (ano, fim-1) if fim > 1 else (ano-1, 12)
    atual = aberturas(ano, fim, fim)
    ref = f"{fim:02}/{ano}"
    comparativos = {
        "mensal": comparar(atual, aberturas(ant_ano, ant_mes, ant_mes), ref, f"{ant_mes:02}/{ant_ano}"),
        "anual": comparar(atual, aberturas(ano-1, fim, fim), ref, f"{fim:02}/{ano-1}"),
        "acumulado": comparar(aberturas(ano, 1, fim), aberturas(ano-1, 1, fim),
                              f"01–{fim:02}/{ano}", f"01–{fim:02}/{ano-1}")
    }
    return dict(resultado, referencia=ref, inicio=inicio, fim=fim, pares=pares, faltas=faltas,
                indicadores=geral, comparativos=comparativos,
                municipal=tabela("municipio", catalogo, linhas, fim, meses, total),
                setorial=tabela("setor", catalogo, linhas, fim, meses, total))


@rotas.get("/api/indicadores/estrategicos")
def estrategicos():
    # Uma única transação mantém cartões, comparações e tabelas sincronizados.
    try:
        with conectar(current_app.config["BANCO"], leitura=True) as db:
            dados = calcular(db, request.args)
        return jsonify(sucesso=True, dados=dados, erro=None, meta={"demonstrativo": True})
    except ValueError as exc:
        erro, status = str(exc), 400
    except sqlite3.Error:
        current_app.logger.exception("Erro na consulta de indicadores")
        erro, status = "Não foi possível consultar a amostra.", 503
    return jsonify(sucesso=False, dados=None, erro=erro, meta={"demonstrativo": True}), status


def dados_visuais(db, parametros):
    args = parametros.copy()
    comparacao = args.poplist("comparar")
    if comparacao and (len(comparacao) != 1 or not re.fullmatch(r"[1-9][0-9]{3}", comparacao[0])):
        raise ValueError("Ano de comparação inválido.")
    dados = calcular(db, args)
    ano = dados["ano"]
    outro = int(comparacao[0]) if comparacao else next((a for a in dados["anos"] if a != ano), None)
    if outro is not None and (outro == ano or outro not in dados["anos"]):
        raise ValueError("Escolha outro ano disponível na amostra.")
    dados.update(comparar=outro, mes=args.get("mes", type=int), serie=[])
    if not dados["referencia"]:
        return dados

    # Não filtrar o mês aqui: as séries conservam o contexto dos dois anos.
    linhas = db.execute("""
        SELECT ano, mes, count(*) AS n, sum(aberturas) AS aberturas,
               sum(baixas) AS baixas, sum(aberturas)-sum(baixas) AS saldo, sum(ativas) AS ativas
        FROM movimentacao_empresarial WHERE ano IN (:ano,:outro)
        AND (:municipio IS NULL OR municipio_id=:municipio)
        AND (:setor IS NULL OR setor_id=:setor)
        GROUP BY ano,mes
    """, dict(ano=ano, outro=outro, municipio=args.get("municipio", type=int),
              setor=args.get("setor", type=int)))
    por_mes = {(r["ano"], r["mes"]): r for r in linhas}
    for mes in range(1, 13):
        atual = por_mes.get((ano, mes))
        anterior = por_mes.get((outro, mes))
        completo = atual is not None and atual["n"] == dados["pares"]
        par = completo and anterior is not None and anterior["n"] == dados["pares"]
        ponto = {k: atual[k] if completo else None for k in ("aberturas","baixas","saldo","ativas")}
        ponto.update(mes=mes, registros=atual["n"] if atual else 0,
                     comparado=anterior["aberturas"] if par else None)
        dados["serie"].append(ponto)
    # O destaque mensal não reduz o universo do gráfico anual.
    equivalentes = [p for p in dados["serie"] if p["comparado"] is not None]
    dados["equivalentes"] = dict(
        meses=len(equivalentes),
        atual=sum(p["aberturas"] for p in equivalentes) if equivalentes else None,
        outro=sum(p["comparado"] for p in equivalentes) if equivalentes else None,
    )
    return dados


@rotas.get("/api/analise-visual")
def visual():
    try:
        with conectar(current_app.config["BANCO"], leitura=True) as db:
            dados = dados_visuais(db, request.args)
        return jsonify(sucesso=True, dados=dados, erro=None, meta={"demonstrativo": True})
    except ValueError as exc:
        erro, status = str(exc), 400
    except sqlite3.Error:
        current_app.logger.exception("Falha na análise visual")
        erro, status = "Não foi possível consultar a amostra.", 503
    return jsonify(sucesso=False, dados=None, erro=erro, meta={"demonstrativo": True}), status
