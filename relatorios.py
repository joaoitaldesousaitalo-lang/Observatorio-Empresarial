"""Modelo comum da prévia e das exportações locais."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from io import BytesIO
import json
import re
import sqlite3
from threading import BoundedSemaphore

from flask import Blueprint, current_app, jsonify, request, send_file
from banco import conectar
from comparativos import data, diferenca
from estrategia import resumo, percentual
from mapa import associar, catalogo
from ranking import posicoes
from exportar import pdf, excel, csv_relatorio, formatar

rotas = Blueprint("relatorios", __name__, url_prefix="/api/relatorios")
TIPOS = dict(executivo="Relatório Executivo Estadual", municipal="Relatório Empresarial Municipal",
             ranking="Ranking Empresarial", setor="Relatório por Setor Econômico",
             comparativo="Relatório Comparativo", mensal="Relatório Mensal", anual="Relatório Anual")
CAMPOS = dict(ativas="Ativas", aberturas="Aberturas", baixas="Baixas", saldo="Saldo",
              crescimento="Crescimento anual", participacao="Participação")
FORMATOS = {"pdf":(pdf,"application/pdf"),"xlsx":(excel,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "csv":(csv_relatorio,"text/csv; charset=utf-8")}
LIMITE = 120000
vagas = BoundedSemaphore(2)
DDL = """CREATE TABLE IF NOT EXISTS historico_relatorios (
    id INTEGER PRIMARY KEY, tipo TEXT NOT NULL, periodo TEXT NOT NULL,
    formato TEXT NOT NULL, gerado TEXT NOT NULL, status TEXT NOT NULL)"""


def agora():
    return datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M:%S")


def periodo(a,b):
    def rotulo(t):
        return f"{t%12+1:02}/{t//12}"
    return rotulo(a) if a==b else rotulo(a)+" a "+rotulo(b)


def tabela(nome,colunas,linhas,pct=()):
    return dict(nome=nome,colunas=colunas,linhas=linhas,pct=list(pct))


def montar(db,q):
    unicos={"tipo","inicio","fim","indicador","criterio","orientacao"}
    if set(q)-unicos-{"municipio","setor","de","ate"} or any(len(q.getlist(k))!=1 for k in unicos):
        raise ValueError("Informe os filtros obrigatórios uma única vez.")
    tipo,k,crit=q["tipo"],q["indicador"],q["criterio"]
    if tipo not in TIPOS or k not in CAMPOS or crit not in CAMPOS or q["orientacao"] not in ("retrato","paisagem"):
        raise ValueError("Tipo, indicador, classificação ou orientação inválida.")
    a,b=data(q["inicio"]),data(q["fim"])
    n=b-a+1
    de,ate=a-12,b-12
    if "de" in q or "ate" in q:
        if tipo not in ("municipal","comparativo") or len(q.getlist("de"))!=1 or len(q.getlist("ate"))!=1:
            raise ValueError("Referência inválida.")
        de,ate=data(q["de"]),data(q["ate"])
        if not 0<=ate-de<120 or (a,b)==(de,ate):
            raise ValueError("Confira as datas da referência.")
    if not 1<=n<=120 or (tipo=="mensal" and n!=1) or (tipo=="anual" and (n!=12 or a%12)):
        raise ValueError("Período incompatível. Use até 120 meses, um mês no mensal ou janeiro a dezembro no anual.")
    cidades=dict(db.execute("SELECT id,nome FROM municipios ORDER BY nome"))
    setores=dict(db.execute("SELECT id,nome FROM setores ORDER BY nome"))
    def selecao(nome,opcoes):
        valores=q.getlist(nome)
        if len(set(valores))!=len(valores) or not set(valores)<=set(map(str,opcoes)):
            raise ValueError("Seleção inválida de "+nome+".")
        return list(map(int,valores)) if valores else list(opcoes)
    ms,ss=selecao("municipio",cidades),selecao("setor",setores)
    if not ms or not ss or len(ms)>224 or len(ss)>100:
        raise ValueError("Confira as opções municipais e setoriais disponíveis.")
    if tipo=="municipal" and len(ms)!=1 or tipo=="comparativo" and not 2<=len(ms)<=5:
        raise ValueError("Selecione um município para o municipal ou dois a cinco para o comparativo.")
    if tipo=="executivo" and set(ms)!=set(cidades):
        raise ValueError("O executivo estadual exige toda a amostra municipal.")
    if max(n,ate-de+1)*len(ms)*len(ss)>LIMITE:
        raise ValueError("Reduza o período ou a seleção de municípios e setores.")
    def marcas(itens):
        return ",".join("?" for _ in itens)
    sql=f"""SELECT municipio_id, setor_id, ano*12+mes-1 AS mes, ativas, aberturas, baixas
            FROM movimentacao_empresarial WHERE municipio_id IN ({marcas(ms)})
            AND setor_id IN ({marcas(ss)}) AND (ano*12+mes-1 BETWEEN ? AND ? OR ano*12+mes-1 BETWEEN ? AND ?) LIMIT ?"""
    grupos=defaultdict(list)
    for i,r in enumerate(db.execute(sql,(*ms,*ss,a-12,b,de,ate,LIMITE+1))):
        if i>=LIMITE:
            raise ValueError("Limite de registros excedido. Reduza a seleção.")
        for chave in [("total",0),("m",r[0]),("s",r[1]),("t",r[2])]:
            grupos[chave].append(r)

    def agregar(chave,pares,inicio=a,fim=b):
        linhas=grupos[chave]
        atual=[r for r in linhas if inicio<=r["mes"]<=fim]
        anterior=[r for r in linhas if inicio-12<=r["mes"]<=fim-12]
        esperado=pares*(fim-inicio+1)
        item=resumo(atual,esperado,pares,fim)
        # Fluxos parciais não são tratados como totais de intervalos completos.
        if not item["completo"]:
            item.update(aberturas=None,baixas=None,saldo=None)
        antes=sum(r["aberturas"] for r in anterior) if len(anterior)==esperado else None
        item.update(antes=antes,crescimento=diferenca(item["aberturas"],antes)["variacao"])
        return item

    pares=len(ms)*len(ss)
    total=agregar(("total",0),pares)
    def linha(nome,chave,quantidade):
        r=agregar(chave,quantidade)
        return dict(nome=nome,**r,participacao=percentual(r["aberturas"],total["aberturas"]))
    ids,avisos=associar(db)
    codigos={m:c for c,m in ids.items()}
    locais=[dict(linha(cidades[m],("m",m),len(ss)),ident=m,codigo=codigos.get(m,"local-"+str(m))) for m in ms]
    atividades=[linha(setores[s],("s",s),len(ms)) for s in ss]
    lugares=posicoes(locais,crit)
    locais.sort(key=lambda r:(lugares.get(r["codigo"],999),r["nome"]))
    disponiveis=sum(bool(r["registros"]) for r in locais)
    cobertura=f'{disponiveis} de {len(ms)} municípios do recorte com registros. {total["registros"]} de {total["esperados"]} registros mensais por setor.'
    if not total["registros"]:
        cobertura="Não existem dados empresariais disponíveis para o período selecionado. "+cobertura
    elif not total["completo"]:
        cobertura="Cobertura parcial. "+cobertura
    contexto=periodo(a,b)
    filtros="Municípios: "+("toda a amostra" if len(ms)==len(cidades) and tipo!="municipal" else ", ".join(cidades[m] for m in ms))
    filtros+=". Setores: "+("todos" if len(ss)==len(setores) else ", ".join(setores[s] for s in ss))
    filtros+=f". Indicador: {CAMPOS[k]}. Ranking: {CAMPOS[crit]}."
    filtros+=f" Referência dos comparativos: {periodo(de,ate)}."
    if ate-de!=b-a:
        filtros+=" Intervalos de durações distintas. Variação percentual omitida."
    media=total["aberturas"]/n if total["completo"] else None
    def ex(r,c):
        return formatar(r[c],c in ("crescimento","participacao"))
    resumo_texto=f'No encerramento de {periodo(b,b)}, o estoque de empresas ativas foi de {ex(total,"ativas")}.' if total["ativas"] is not None else "Estoque final indisponível."
    if total["completo"]:
        resumo_texto+=f' O período registrou {ex(total,"aberturas")} aberturas e {ex(total,"baixas")} baixas, com saldo de {ex(total,"saldo")}.'
    if lugares and len(ms)>1:
        lideres=[r["nome"] for r in locais if lugares.get(r["codigo"])==1]
        resumo_texto+=f' Primeiro lugar em {CAMPOS[crit].lower()}: '+", ".join(lideres[:3])+(" e outros empatados." if len(lideres)>3 else ".")
    resumo_texto+=" "+cobertura
    ranking=[[lugares.get(r["codigo"]),r["nome"],*[r[c] for c in CAMPOS],r["registros"]] for r in locais]
    if tipo=="ranking" and not q.getlist("municipio"):
        ranking.extend([None,nome,*([None]*6),0] for codigo,nome in sorted(catalogo().items(),key=lambda x:x[1]) if codigo not in ids)
    historico=[]
    for t in range(a,b+1):
        item=agregar(("t",t),pares,t,t)
        anterior=agregar(("t",t-12),pares,t-12,t-12)
        crescimento=diferenca(item["aberturas"],anterior["aberturas"])["variacao"]
        historico.append([periodo(t,t),item["ativas"],item["aberturas"],item["baixas"],item["saldo"],crescimento,
                          percentual(item["aberturas"],total["aberturas"]),item["registros"]])
    comparacoes=[]
    for r in locais:
        referencia=agregar(("m",r["ident"]),len(ss),de,ate)
        dif=diferenca(r["aberturas"],referencia["aberturas"],ate-de==b-a)
        comparacoes.append([r["nome"],r["aberturas"],referencia["aberturas"],dif["diferenca"],dif["variacao"],r[k]])
    indicadores=tabela("Indicadores",["Ativas","Aberturas","Baixas","Saldo","Cresc. anual","Média mensal","Municípios"],
                       [[total[c] for c in list(CAMPOS)[:5]]+[media,disponiveis]],(4,))
    municipal=tabela("Ranking Municipal",["Pos.","Município","Ativas","Aberturas","Baixas","Saldo","Cresc. anual","Part.","Reg."],ranking,(6,7))
    setorial=tabela("Setores Econômicos",["Setor","Ativas","Aberturas","Baixas","Saldo","Cresc. anual","Part."],
                    [[r["nome"],*[r[c] for c in CAMPOS]] for r in atividades],(5,6))
    historica=tabela("Histórico Empresarial",["Mês","Ativas","Aberturas","Baixas","Saldo","Cresc. anual","Part.","Reg."],historico,(5,6))
    comparativa=tabela("Comparativos",["Município","Aberturas","Referência","Diferença","Variação","Foco · "+CAMPOS[k]],comparacoes,[4]+([5] if k in ("crescimento","participacao") else []))
    metodo=tabela("Metodologia",["Tema","Critério"],[
      ["Fonte","SQLite do Observatório Empresarial do Piauí, JUCEPI. Dados demonstrativos. A amostra não representa a totalidade dos 224 municípios."],
      ["Cobertura",cobertura+" Reg. indica registros recebidos. Traços ou células vazias indicam indisponibilidade."],
      ["Estoque","Empresas ativas no mês final, sem somar meses. Aberturas e baixas exigem todos os meses e setores selecionados."],
      ["Movimentação","Saldo = aberturas menos baixas. Média mensal = aberturas divididas por "+str(n)+" mês(es)."],
      ["Crescimento","Aberturas contra igual intervalo de "+periodo(a-12,b-12)+". Sem variação percentual quando a base é zero ou incompleta."],
      ["Participação","Part. indica a fração das aberturas do recorte por município, setor ou mês. Denominador: "+ex(total,"aberturas")+"."],
      ["Ranking","Ordem decrescente entre elegíveis do recorte. Empates mantêm a posição. Sem valor, não há classificação."],
      *[["Associação",v] for v in avisos]])
    secoes=[municipal,setorial,historica,comparativa]
    prioridade=dict(setor=setorial,comparativo=comparativa,municipal=historica,anual=historica,mensal=setorial).get(tipo,municipal)
    secoes.sort(key=lambda s:s is not prioridade)
    if tipo=="municipal":
        secoes.remove(municipal)
    titulo=TIPOS[tipo]+(" · "+cidades[ms[0]] if tipo=="municipal" else "")
    return dict(tipo=tipo,titulo=titulo,periodo=contexto,filtros=filtros,resumo=resumo_texto,
                orientacao=q["orientacao"],indicador=k,criterio=crit,rotulo=CAMPOS[k],
                secoes=[indicadores,*secoes,metodo])


def resposta(dados=None,erro=None,status=200):
    return jsonify(sucesso=not erro,dados=dados,erro=erro,meta={"demonstrativo":True}),status


@rotas.before_request
def local():
    if ((not current_app.config.get("DEMO_RENDER") and (request.remote_addr not in ("127.0.0.1","::1")
            or not re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?",request.host)))
            or request.headers.get("Sec-Fetch-Site")=="cross-site"
            or request.headers.get("Origin",request.host_url.rstrip("/"))!=request.host_url.rstrip("/")):
        return resposta(erro="Origem não permitida.",status=403)
    request.max_content_length=16384
    if len(request.query_string)>16384:
        return resposta(erro="Filtros muito extensos.",status=413)


@rotas.after_request
def sem_cache(resp):
    resp.headers["Cache-Control"]="no-store"
    return resp


@rotas.errorhandler(sqlite3.Error)
def erro_banco(exc):
    current_app.logger.exception("Falha na base de relatórios")
    return resposta(erro="Base de relatórios indisponível.",status=503)


def registrar(d,formato,status):
    with conectar(current_app.config["BANCO"]) as db:
        db.execute(DDL)
        db.execute("""INSERT INTO historico_relatorios(tipo,periodo,formato,gerado,status)
                   VALUES(?,?,?,?,?)""",(d["titulo"].split(" · ")[0],d["periodo"],formato,d["gerado"],status))


@rotas.get("/historico")
def historico():
    if request.args:
        return resposta(erro="Histórico sem filtros.",status=400)
    with conectar(current_app.config["BANCO"],leitura=True) as db:
        existe=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='historico_relatorios'").fetchone()
        rows=db.execute("SELECT * FROM historico_relatorios ORDER BY id DESC LIMIT 100") if existe else []
        return resposta([dict(r) for r in rows])


@rotas.get("/preview")
@rotas.post("/gerar/<formato>")
def gerar(formato=None):
    if formato is not None and formato not in FORMATOS:
        return resposta(erro="Formato inválido.",status=400)
    if request.content_length or not vagas.acquire(blocking=False):
        return resposta(erro="Use filtros na URL ou aguarde a geração atual.",status=400 if request.content_length else 429)
    try:
        try:
            with conectar(current_app.config["BANCO"],leitura=True) as db:
                d=montar(db,request.args)
        except ValueError as exc:
            return resposta(erro=str(exc),status=400)
        revisao=sha256(json.dumps(d,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if formato is None:
            return resposta(dict(d,revisao=revisao))
        if request.headers.get("X-Previa")!=revisao:
            return resposta(erro="Prévia ausente ou desatualizada. Gere uma nova prévia.",status=409)
        d["gerado"]=agora()
        funcao,mime=FORMATOS[formato]
        try:
            arquivo=funcao(d)
            if len(arquivo)>16*1024*1024:
                raise ValueError("Limite de 16 MiB.")
        except Exception:
            current_app.logger.exception("Falha ao gerar documento")
            registrar(d,formato,"Falha")
            return resposta(erro="Falha ao gerar o arquivo. Reduza a seleção e tente novamente.",status=500)
        registrar(d,formato,"Gerado")
        nome=f'Relatorio_{d["tipo"]}_{request.args["inicio"]}_{request.args["fim"]}.{formato}'
        return send_file(BytesIO(arquivo),mimetype=mime,as_attachment=True,download_name=nome)
    finally:
        vagas.release()

