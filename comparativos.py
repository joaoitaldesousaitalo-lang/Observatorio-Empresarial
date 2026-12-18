"""Comparações sobre uma leitura consistente da amostra municipal."""
from collections import defaultdict
from functools import lru_cache
import re
import sqlite3

from flask import Blueprint, current_app, jsonify, request
from banco import conectar
from estrategia import percentual

rotas = Blueprint("comparativos", __name__)
CAMPOS = ("ativas", "aberturas", "baixas", "saldo", "mensal", "anual", "media", "participacao", "posicao")
MODOS = ("municipios", "periodos", "setores")
TIPOS = ("consecutivos", "mes", "ano", "acumulado", "livre")


def data(valor):
    if not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", valor):
        raise ValueError("Informe ano e mês válidos.")
    return int(valor[:4])*12 + int(valor[5:])-1


def texto(m):
    return f"{m//12:04}-{m%12+1:02}"


def opcoes(db):
    def lista(sql):
        return [dict(r) for r in db.execute(sql)]
    fim = db.execute("SELECT max(ano*12+mes-1) FROM movimentacao_empresarial").fetchone()[0]
    return dict(municipios=lista("SELECT id,nome FROM municipios ORDER BY nome"),
                setores=lista("SELECT id,nome FROM setores ORDER BY nome"), fim=texto(fim) if fim else None)


def validar(args, catalogo):
    unicos = {"inicio","fim","de","ate","modo","tipo","indicador"}
    if set(args)-unicos-{"municipio","setor"} or any(len(args.getlist(k))!=1 for k in unicos):
        raise ValueError("Filtros incompletos, desconhecidos ou repetidos.")
    modo, tipo, indicador = (args[k] for k in ("modo","tipo","indicador"))
    if modo not in MODOS or tipo not in TIPOS or indicador not in CAMPOS[:-1]:
        raise ValueError("Modalidade ou indicador inválido.")

    def ids(k):
        valores = args.getlist(k)
        aceitos = {str(r["id"]) for r in catalogo["setores" if k=="setor" else "municipios"]}
        if not valores or len(set(valores))!=len(valores) or not set(valores)<=aceitos:
            raise ValueError("Seleção inválida de "+k+".")
        return tuple(map(int,valores))
    cidades, setores = ids("municipio"), ids("setor")
    if not (2 if modo=="municipios" else 1)<=len(cidades)<=5:
        raise ValueError("Confira a quantidade de municípios.")
    a,b,c,d = [data(args[k]) for k in ("inicio","fim","de","ate")]
    if not (0<=b-a<120 and 0<=d-c<120):
        raise ValueError("Use intervalos em ordem cronológica de até 120 meses.")
    regras = dict(consecutivos=a==b and c==d==a-1,
                  mes=a==b and c==d and a%12==c%12 and c<a,
                  ano=a%12==c%12==0 and b-a==d-c==11 and c<a,
                  acumulado=a%12==c%12==0 and b-a==d-c and b-a<12 and c<a,
                  livre=(a,b)!=(c,d))
    if not regras[tipo]:
        raise ValueError("As datas não correspondem ao tipo de comparação.")
    return cidades,setores,a,b,c,d


def diferenca(atual, base, permitir=True):
    delta = None if atual is None or base is None else atual-base
    return dict(atual=atual, base=base, diferenca=delta,
                variacao=percentual(delta,base) if permitir and base and base>0 else None)


def calcular(db, args):
    catalogo=opcoes(db)
    cidades,setores,a,b,c,d=validar(args,catalogo)
    nomes={r["id"]:r["nome"] for r in catalogo["municipios"]}
    atividades={r["id"]:r["nome"] for r in catalogo["setores"]}
    # Os dois intervalos podem estar distantes. Não carregar os anos intermediários.
    dados=defaultdict(dict)
    sql="""SELECT municipio_id,setor_id,ano*12+mes-1 AS t,ativas,aberturas,baixas
           FROM movimentacao_empresarial
           WHERE (ano*12+mes-1 BETWEEN ? AND ? OR ano*12+mes-1 BETWEEN ? AND ?)
           AND setor_id IN (""" + ",".join("?" for _ in setores) + ")"
    inicio_serie=b-11 if a==b else a
    for m,s,t,x,y,z in db.execute(sql,(inicio_serie-12,b,c-12,d,*setores)):
        dados[m,s][t]=(x,y,z)

    @lru_cache(None)
    def fluxo(m,ss,i,j):
        linhas=[dados[m,s][t] for s in ss for t in range(i,j+1) if t in dados[m,s]]
        if len(linhas)!=(j-i+1)*len(ss):
            return None,None,len(linhas)
        return sum(r[1] for r in linhas),sum(r[2] for r in linhas),len(linhas)

    @lru_cache(None)
    def base(i,j):
        valores=[fluxo(m,setores,i,j)[0] for m in nomes]
        return (sum(valores) if None not in valores else None, sum(v is not None for v in valores))

    @lru_cache(None)
    def medidas(m,ss,i,j):
        abertas,baixas,n=fluxo(m,ss,i,j)
        estoque=[dados[m,s][j][0] for s in ss if j in dados[m,s]]
        total=base(i,j)[0] if ss==setores else fluxo(m,setores,i,j)[0]
        return dict(ativas=sum(estoque) if len(estoque)==len(ss) else None,
                    aberturas=abertas,baixas=baixas,saldo=abertas-baixas if abertas is not None else None,
                    media=abertas/(j-i+1) if abertas is not None else None,
                    mensal=diferenca(fluxo(m,ss,j,j)[0],fluxo(m,ss,j-1,j-1)[0])["variacao"],
                    anual=diferenca(abertas,fluxo(m,ss,i-12,j-12)[0])["variacao"],
                    participacao=percentual(abertas,total),denominador=total,
                    registros=n,esperados=len(ss)*(j-i+1))

    k=args["indicador"]
    def municipio(m,i,j):
        r=medidas(m,setores,i,j).copy()
        valores=[medidas(outro,setores,i,j)[k] for outro in nomes]
        r["posicao"]=1+sum(v is not None and v>r[k] for v in valores) if r[k] is not None else None
        r["elegiveis"]=sum(v is not None for v in valores)
        return r

    def montar(m,s=None):
        def obter(i,j):
            if s is None:
                return municipio(m,i,j)
            r=medidas(m,(s,),i,j).copy()
            r["denominador"]=fluxo(m,setores,i,j)[0]
            r["participacao"]=percentual(r["aberturas"],r["denominador"])
            return r
        atual,anterior=obter(a,b),obter(c,d)
        return dict(id=m,nome=nomes[m],setor=atividades.get(s),atual=atual,anterior=anterior)

    grupos=[montar(m) for m in cidades]
    setores_grupos=[montar(m,s) for m in cidades for s in setores]
    for grupo in [grupos,setores_grupos]:
        for r in grupo:
            # Referência espacial: primeira cidade ou primeiro setor da própria cidade.
            ref=grupos[0] if not r["setor"] else next(x for x in grupo if x["id"]==r["id"])
            r["referencia"]=ref["setor"] or ref["nome"]
            r["comparacoes"]={}
            for campo in CAMPOS:
                if campo=="posicao" and r["setor"]:
                    continue
                relativo=campo not in ("mensal","anual","participacao","posicao")
                x=r["atual"][campo]
                r["comparacoes"][campo]=dict(
                    periodo=diferenca(x,r["anterior"][campo],relativo and b-a==d-c),
                    grupo=diferenca(x,ref["atual"][campo],relativo))
                if r["setor"] and len(cidades)>1:
                    primeira=next(item for item in grupo if item["setor"]==r["setor"])
                    r["comparacoes"][campo]["cidade"]=diferenca(x,primeira["atual"][campo],relativo)
    for r in grupos:
        serie=[medidas(r["id"],setores,t,t)[k] for t in range(inicio_serie,b+1)]
        validos=[v for v in serie if v is not None]
        tendencia="Série insuficiente"
        if len(validos)==len(serie)>1:
            tendencia="Crescimento" if serie[-1]>serie[0] else "Redução" if serie[-1]<serie[0] else "Estabilidade"
        r.update(serie=serie,tendencia=tendencia,menor=min(validos,default=None),maior=max(validos,default=None))
    return dict(municipios=grupos,setores=setores_grupos,meses=[texto(t) for t in range(inicio_serie,b+1)],
                duracoes=[b-a+1,d-c+1],cobertura=[base(a,b)[1],base(c,d)[1]],cadastrados=len(nomes),
                totais=[base(a,b)[0],base(c,d)[0]],atividades=[atividades[s] for s in setores])


@rotas.get("/api/filtros/opcoes")
@rotas.get("/api/comparativos")
def consulta():
    try:
        with conectar(current_app.config["BANCO"],leitura=True) as db:
            if request.path.endswith("opcoes"):
                if request.args:
                    raise ValueError("Esta rota não aceita filtros.")
                resultado=opcoes(db)
            else:
                resultado=calcular(db,request.args)
        return jsonify(sucesso=True,dados=resultado,erro=None,meta={"demonstrativo":True})
    except ValueError as exc:
        return jsonify(sucesso=False,erro=str(exc)),400
    except sqlite3.Error:
        current_app.logger.exception("Falha nos comparativos")
        return jsonify(sucesso=False,erro="Base indisponível."),503
