"""Painel local da JUCEPI. Utiliza somente a amostra demonstrativa."""
import sqlite3
import re
from banco import BANCO, conectar
from acesso import instalar
from importacoes import rotas
from estrategia import rotas as rotas_estrategia
from mapa import rotas as rotas_mapa
from ranking import rotas as rotas_ranking
from perfil import rotas as rotas_perfil
from comparativos import rotas as rotas_comparativos
from relatorios import rotas as rotas_relatorios

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

app = Flask(__name__)
VERSAO = "1.0.0"
PORTA = 5006
app.jinja_env.globals["versao"] = VERSAO
app.json.ensure_ascii = False
app.config["BANCO"] = BANCO
instalar(app)
app.register_blueprint(rotas)
app.register_blueprint(rotas_estrategia)
app.register_blueprint(rotas_mapa)
app.register_blueprint(rotas_ranking)
app.register_blueprint(rotas_perfil)
app.register_blueprint(rotas_comparativos)
app.register_blueprint(rotas_relatorios)


def filtros():
    args = request.args
    if set(args) - {"ano", "mes"} or any(len(args.getlist(k)) != 1 for k in args):
        raise ValueError("Use apenas ano e mes, uma vez cada.")
    if "ano" in args and not re.fullmatch(r"[1-9][0-9]{3}", args["ano"]):
        raise ValueError("Informe o ano com quatro dígitos.")
    if "mes" in args and not re.fullmatch(r"0?[1-9]|1[0-2]", args["mes"]):
        raise ValueError("Informe um mês de 1 a 12 ou omita o parâmetro.")
    return args.get("ano", type=int), args.get("mes", type=int)


# A amostra foi gerada com setores disjuntos. Sem identificadores individuais
# não é possível comprovar exclusividade em uma fonte agregada de terceiros.
PERIODO = """
WITH periodo AS (
    SELECT * FROM movimentacao_empresarial
    WHERE ano=:ano AND (:mes IS NULL OR mes=:mes)
), posicoes AS (
    SELECT *, row_number() OVER (
        PARTITION BY municipio_id, setor_id ORDER BY mes DESC
    ) AS ordem FROM periodo
), finais AS (SELECT * FROM posicoes WHERE ordem=1)
"""


def indicadores(db, params):
    linha = db.execute(PERIODO + """
        , anterior AS (
            SELECT * FROM movimentacao_empresarial
            WHERE ano=:ano-1 AND (:mes IS NULL OR mes=:mes)
        )
        SELECT sum(p.aberturas) AS aberturas, sum(p.baixas) AS baixas,
               sum(p.aberturas)-sum(p.baixas) AS saldo,
               count(DISTINCT p.municipio_id) AS municipios, max(p.mes) AS ultimo_mes,
               (SELECT sum(ativas) FROM finais) AS ativas,
               (SELECT sum(aberturas) FROM anterior) AS antes,
               count(a.id)=count(*) AND count(*)=(SELECT count(*) FROM anterior) AS comparavel
        FROM periodo p LEFT JOIN anterior a USING (municipio_id, setor_id, mes)
    """, params).fetchone()
    dados = dict(linha)
    antes = dados.pop("antes")
    comparavel = dados.pop("comparavel")
    if not comparavel:
        variacao = dict(valor=None, motivo="Sem base comparável")
    elif not antes:
        variacao = dict(valor=None, motivo="Base anterior igual a zero")
    else:
        variacao = dict(valor=(dados["aberturas"] - antes) / antes, motivo=None)
    return dict(**dados, variacao=variacao)


def consultar(db, recurso, ano, mes):
    if recurso == "health":
        anos = db.execute("SELECT ano, count(*) FROM movimentacao_empresarial GROUP BY ano ORDER BY ano DESC").fetchall()
        return resposta(dict(status="ok", anos=[r[0] for r in anos], registros=sum(r[1] for r in anos)))
    if ano is None and recurso != "empresas":
        ano = db.execute("SELECT max(ano) FROM movimentacao_empresarial").fetchone()[0]
    params = {"ano": ano, "mes": mes}

    def lista(sql):
        return [dict(r) for r in db.execute(sql, params)]

    if recurso == "empresas":
        dados = lista("""
            SELECT m.nome AS municipio, p.ano, p.mes, s.nome AS setor, p.ativas, p.aberturas, p.baixas
            FROM movimentacao_empresarial p JOIN municipios m ON m.id=p.municipio_id
            JOIN setores s ON s.id=p.setor_id
            WHERE (:ano IS NULL OR p.ano=:ano) AND (:mes IS NULL OR p.mes=:mes)
            ORDER BY p.id
        """)
        return resposta(dados, registros=len(dados), **params)

    n = db.execute("SELECT count(*) FROM movimentacao_empresarial WHERE ano=:ano AND (:mes IS NULL OR mes=:mes)", params).fetchone()[0]
    if recurso == "dashboard":
        dados = {k: componente(db, k, params, n) for k in ("indicadores","evolucao","ranking","setores")}
    else:
        dados = componente(db, recurso, params, n)
    return resposta(dados, registros=n, **params)


def componente(db, recurso, params, n):
    def lista(sql):
        return [dict(r) for r in db.execute(sql, params)]

    if not n:
        dados = None if recurso == "indicadores" else []
    elif recurso == "indicadores":
        dados = indicadores(db, params)
    elif recurso == "evolucao":
        dados = lista(PERIODO + """
            SELECT mes, sum(aberturas) AS aberturas, sum(baixas) AS baixas,
                   sum(aberturas)-sum(baixas) AS saldo FROM periodo GROUP BY mes ORDER BY mes
        """)
    elif recurso == "ranking":
        dados = dict(
            aberturas=lista(PERIODO + """
                SELECT m.nome AS municipio, sum(p.aberturas) AS aberturas
                FROM periodo p JOIN municipios m ON m.id=p.municipio_id
                GROUP BY m.id ORDER BY aberturas DESC, municipio COLLATE NOCASE LIMIT 10
            """),
            ativas=lista(PERIODO + """
                SELECT m.nome AS municipio, sum(f.ativas) AS ativas
                FROM finais f JOIN municipios m ON m.id=f.municipio_id
                GROUP BY m.id ORDER BY ativas DESC, municipio COLLATE NOCASE
            """))
    else:
        dados = lista(PERIODO + """
            SELECT s.nome AS setor, sum(f.ativas) AS ativas,
                   1.0*sum(f.ativas)/nullif((SELECT sum(ativas) FROM finais),0) AS participacao
            FROM finais f JOIN setores s ON s.id=f.setor_id
            GROUP BY s.id ORDER BY ativas DESC, setor COLLATE NOCASE
        """)
    return dados


def resposta(dados=None, erro=None, status=200, **meta):
    return jsonify(sucesso=erro is None, dados=dados, erro=erro,
                   meta=dict(demonstrativo=True, **meta)), status


@app.errorhandler(HTTPException)
def erro_http(exc):
    if not request.path.startswith("/api/"):
        return exc
    return resposta(erro={404: "Rota inexistente.", 405: "Método não permitido."}.get(
        exc.code, "Limite de envio excedido (2 MiB)." if exc.code == 413 else "Falha na requisição."), status=exc.code)


@app.get("/")
def inicio():
    return render_template("index.html")


@app.get("/api/health")
@app.get("/api/dashboard")
@app.get("/api/empresas")
@app.get("/api/indicadores")
@app.get("/api/evolucao")
@app.get("/api/ranking")
@app.get("/api/setores")
def api():
    recurso = request.path.split("/")[-1]
    try:
        ano, mes = filtros()
    except ValueError as exc:
        return resposta(erro=str(exc), status=400)
    try:
        with conectar(app.config["BANCO"], leitura=True) as db:
            return consultar(db, recurso, ano, mes)
    except sqlite3.Error:
        app.logger.exception("Falha na consulta SQLite")
        return resposta(erro="Base demonstrativa indisponível ou inválida.", status=503)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORTA, debug=False, use_reloader=False)
