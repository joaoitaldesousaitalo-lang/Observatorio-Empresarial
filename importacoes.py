"""Módulo demonstrativo local. Prévia de uso único, restrita a um processo."""
import hashlib
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file

from banco import conectar
from flask_login import current_user
from acesso import hash_id
from planilha import COLUNAS, TAMANHO, ler, modelo, normalizar

rotas = Blueprint("importacoes", __name__, url_prefix="/api/importacoes")
pendentes = {}
trava = threading.Lock()
PRAZO = 600


def resposta(dados=None, erro=None, status=200):
    return jsonify(sucesso=not erro, dados=dados, erro=erro, meta={"demonstrativo": True}), status


@rotas.before_request
def validar_origem():
    # O filtro global já validou domínio, HTTPS, perfil e CSRF.
    if not current_app.config.get("JUCEPI_DOMINIO") and request.remote_addr not in ("127.0.0.1", "::1"):
        return resposta(erro="Acesso exclusivo ao servidor local.", status=403)
    if (request.headers.get("Sec-Fetch-Site") == "cross-site"
            or request.headers.get("Origin", request.host_url.rstrip("/")) != request.host_url.rstrip("/")):
        return resposta(erro="Origem não permitida.", status=403)
    request.max_content_length = TAMANHO+65536 if request.endpoint.endswith(".validar") else 4096
    request.max_form_parts = 2


@rotas.after_request
def sem_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


@rotas.errorhandler(sqlite3.Error)
def indisponivel(exc):
    return resposta(erro="Falha no SQLite. Verifique a inicialização do banco e tente novamente.", status=503)


@rotas.get("/modelo")
def modelo_xlsx():
    with conectar(current_app.config["BANCO"], leitura=True) as db:
        return send_file(modelo(db), as_attachment=True, download_name="modelo_jucepi.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def analisar(db, linhas):
    municipios = {normalizar(r[1]): r[0] for r in db.execute("SELECT id,nome FROM municipios")}
    setores = {normalizar(r[1]): r[0] for r in db.execute("SELECT id,nome FROM setores")}
    vistos, novos, previa = {}, [], []
    totais = dict(validos=0, invalidos=0, duplicados=0, conflitos=0)
    for n, valores in linhas:
        erros = []
        campos = []
        for i, v in enumerate(valores):
            nome = COLUNAS[i]
            if v is None or not str(v).strip():
                erros.append(f"{nome}: campo obrigatório")
            elif len(str(v)) > 120:
                erros.append(f"{nome}: conteúdo muito longo")
            elif i < 2:
                codigo = (municipios if i == 0 else setores).get(normalizar(v))
                if codigo is None:
                    erros.append(f"{nome}: não cadastrado")
                campos.append(codigo)
            else:
                if isinstance(v, float) and v.is_integer():
                    v = int(v)
                minimo, maximo = {2: (1000, 9999), 3: (1, 12)}.get(i, (0, 999999999))
                if not re.fullmatch(r"[0-9]{1,9}", str(v).strip()) or not minimo <= int(v) <= maximo:
                    erros.append(f"{nome}: informe inteiro de {minimo} a {maximo}")
                else:
                    campos.append(int(v))
        estado = "invalidos"
        if not erros:
            chave, numeros = tuple(campos[:4]), tuple(campos[4:])
            banco = db.execute("""SELECT ativas,aberturas,baixas FROM movimentacao_empresarial
                                 WHERE municipio_id=? AND setor_id=? AND ano=? AND mes=?""", chave).fetchone()
            if chave in vistos or banco:
                if chave in vistos:
                    ref, anterior = vistos[chave]
                    localizacao = f"linha {ref}"
                else:
                    anterior = tuple(banco)
                    localizacao = "banco"
                estado = "duplicados" if anterior == numeros else "conflitos"
                erros.append(f"Referência: {localizacao}")
                erros.extend(f"{c}: {a} → {b}" for c,a,b in zip(COLUNAS[4:], anterior, numeros) if a != b)
            else:
                estado = "validos"
                novos.append(campos)
            vistos.setdefault(chave, (n, numeros))
        totais[estado] += 1
        previa.append(dict(linha=n, valores=["" if v is None else str(v)[:80] for v in valores],
                           estado=estado, descricao="; ".join(erros)))
    return dict(totais=totais, linhas=previa), novos


def registrar(db, nome, sha, totais, sucesso=False):
    db.execute("""INSERT INTO historico_importacoes
        (origem,sha256,resultado,inseridos,repetidos,validos,rejeitados,conflitos)
        VALUES (?,?,?,?,?,?,?,?)""",
        (nome, sha, "sucesso" if sucesso else "falha", totais["validos"] if sucesso else 0,
         totais["duplicados"], totais["validos"], totais["invalidos"]+totais["conflitos"],
         totais["conflitos"]))


def registrar_rejeicao(nome, sha):
    # Sem uma tabela legível não há contagens de linhas confiáveis.
    with conectar(current_app.config["BANCO"]) as db:
        db.execute("""INSERT INTO historico_importacoes
            (origem,sha256,resultado,inseridos,repetidos,erro)
            VALUES (?,?,'falha',0,0,'Arquivo rejeitado antes da leitura das linhas')""", (nome, sha))


def retirar(token, dono=None):
    with trava:
        if dono is not None and token in pendentes and pendentes[token][-2]!=dono:
            return None
        return pendentes.pop(token, None)


def guardar(nome, sha, linhas, novos):
    token = secrets.token_urlsafe(32)
    timer = threading.Timer(PRAZO, retirar, args=(token,))
    timer.daemon = True
    with trava:
        if len(pendentes) >= 8:
            return None
        pendentes[token] = (time.monotonic()+PRAZO, current_app.config["BANCO"], nome,
                            sha, linhas, novos, hash_id(current_user.get_id()), timer)
    timer.start()
    return token


@rotas.post("/validar")
def validar():
    arquivos = list(request.files.items(multi=True))
    if len(arquivos) != 1 or arquivos[0][0] != "arquivo":
        return resposta(erro="Envie um único arquivo.", status=400)
    arquivo = arquivos[0][1]
    nome = Path((arquivo.filename or "").replace("\\", "/")).name
    if not nome or len(nome) > 150 or not nome.isprintable():
        return resposta(erro="Nome de arquivo inválido.", status=400)
    conteudo = arquivo.read(TAMANHO+1)
    if len(conteudo) > TAMANHO:
        registrar_rejeicao(nome, None)
        return resposta(erro="Limite de 2 MiB excedido.", status=413)
    sha = hashlib.sha256(conteudo).hexdigest()
    try:
        linhas = ler(conteudo, Path(nome).suffix.lower())
    except ValueError as exc:
        registrar_rejeicao(nome, sha)
        return resposta(erro=str(exc), status=422)
    with conectar(current_app.config["BANCO"], leitura=True) as db:
        dados, novos = analisar(db, linhas)
    t = dados["totais"]
    dados.update(arquivo=nome, sha256=sha, token=None)
    if t["invalidos"] or t["conflitos"]:
        with conectar(current_app.config["BANCO"]) as db:
            registrar(db, nome, sha, t)
    else:
        dados["token"] = guardar(nome, sha, linhas, novos)
        if not dados["token"]:
            return resposta(erro="Limite de prévias atingido. Cancele uma prévia ou aguarde 10 minutos.", status=429)
    return resposta(dados)


@rotas.post("/confirmar")
@rotas.post("/cancelar")
def concluir():
    corpo = request.get_json(silent=True)
    if not isinstance(corpo, dict) or not isinstance(corpo.get("token"), str):
        return resposta(erro="Informe a identificação da prévia.", status=400)
    confirmar = request.path.endswith("/confirmar")
    if confirmar and corpo.get("confirmar") is not True:
        return resposta(erro="Confirmação explícita obrigatória.", status=400)
    lote = retirar(corpo["token"],hash_id(current_user.get_id()))
    if not lote:
        return resposta(erro="Prévia encerrada ou expirada. Valide o arquivo novamente.", status=410)
    expira, caminho, nome, sha, linhas, originais, _, timer = lote
    timer.cancel()
    if time.monotonic() >= expira or caminho != current_app.config["BANCO"]:
        return resposta(erro="Prévia expirada.", status=410)
    if not confirmar:
        return resposta({"cancelado": True})
    if corpo.get("sha256") != sha:
        return resposta(erro="Arquivo diferente da prévia.", status=409)
    t = dict(validos=len(originais), invalidos=0, duplicados=len(linhas)-len(originais), conflitos=0)
    try:
        # BEGIN IMMEDIATE impede alterações concorrentes entre a leitura e a gravação.
        with conectar(caminho) as db:
            dados, novos = analisar(db, linhas)
            t = dados["totais"]
            if novos != originais or t["invalidos"] or t["conflitos"]:
                registrar(db, nome, sha, t)
                return resposta(dados, "A base mudou. Revise e valide novamente.", 409)
            db.executemany("""INSERT INTO movimentacao_empresarial
                (municipio_id,setor_id,ano,mes,ativas,aberturas,baixas)
                VALUES (?,?,?,?,?,?,?)""", novos)
            registrar(db, nome, sha, t, True)
    except sqlite3.Error:
        with conectar(caminho) as db:
            registrar(db, nome, sha, t)
        raise
    return resposta(dict(importados=len(novos), duplicados=t["duplicados"]))


@rotas.get("/historico")
def historico():
    pagina = request.args.get("pagina", type=int) if "pagina" in request.args else 1
    status = request.args.get("status", "")
    busca = request.args.get("arquivo", "").strip()
    if not pagina or not 1 <= pagina <= 1000000 or status not in ("", "sucesso", "falha"):
        return resposta(erro="Filtro inválido.", status=400)
    filtro = " WHERE (?='' OR resultado=?) AND instr(lower(origem),lower(?))>0"
    args = (status, status, busca)
    with conectar(current_app.config["BANCO"], leitura=True) as db:
        n = db.execute("SELECT count(*) FROM historico_importacoes"+filtro, args).fetchone()[0]
        registros = db.execute("""SELECT id,origem,data_utc,resultado,inseridos,repetidos,
            coalesce(validos,inseridos) AS validos,coalesce(rejeitados,0) AS rejeitados,
            coalesce(conflitos,0) AS conflitos FROM historico_importacoes""" + filtro +
            " ORDER BY id DESC LIMIT 10 OFFSET ?", (*args, (pagina-1)*10))
        return resposta(dict(total=n, registros=[dict(r) for r in registros]))
