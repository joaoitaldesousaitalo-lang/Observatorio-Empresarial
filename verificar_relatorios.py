"""Verificação opcional. Requer PyMuPDF, pypdf e Playwright com Microsoft Edge."""
from io import BytesIO
import logging
from pathlib import Path
import tempfile
import threading

from openpyxl import load_workbook
from pypdf import PdfReader
import pymupdf
from werkzeug.datastructures import MultiDict
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright
from app import app
from apoio_testes import entrar, amostra
from banco import conectar
from relatorios import TIPOS, montar, agora, pdf, excel, csv_relatorio
from test_relatorios import filtros
from test_estrategia import Estrategia


def documentos(pasta):
    destino=pasta/"exemplos_relatorios"
    destino.mkdir(exist_ok=True)
    with conectar(app.config["BANCO"],leitura=True) as db:
        for tipo in TIPOS:
            f=filtros(tipo)
            if tipo=="ranking":
                f["orientacao"]="paisagem"
            d=montar(db,MultiDict((k,str(v)) for k,v in MultiDict(f).items(multi=True)))
            d["gerado"]=agora()
            conteudo=pdf(d)
            livro=excel(d)
            wb=load_workbook(BytesIO(livro))
            assert all(s.freeze_panes and s.auto_filter.ref for s in wb)
            assert not any(c.data_type=="f" for s in wb for row in s for c in row)
            wb.close()
            leitor=PdfReader(BytesIO(conteudo))
            doc=pymupdf.open(stream=conteudo,filetype="pdf")
            print(tipo,len(doc))
            assert len(doc)==len(leitor.pages)
            for i,p in enumerate(doc):
                t=leitor.pages[i].extract_text()
                assert "Piauí" in t and f"Página {i+1}" in t and "Dados demonstrativos" in t
                for x,y,x2,y2,*_ in p.get_text("words"):
                    assert x>=30 and x2<=p.rect.width-30 and y>0 and y2<p.rect.height
                if "Sem registros" not in t and "Teresina" in t and "Ranking Municipal" in t:
                    assert "Município" in t
                p.get_pixmap(matrix=pymupdf.Matrix(.9,.9)).save(pasta/f"{tipo}{i}.png")
            assert "Metodologia" in doc[-1].get_text() or "Participação" in doc[-1].get_text()
            if tipo in ("executivo","ranking"):
                for ext,blob in [("pdf",conteudo),("xlsx",livro),("csv",csv_relatorio(d))]:
                    (destino/f"JUCEPI_{tipo}_2026.{ext}").write_bytes(blob)


def navegador(p,url,pasta):
    erros=[]
    p.on("pageerror",lambda e:erros.append(e.stack))
    p.set_default_timeout(7000)
    entrar(p,url)
    p.click('[data-pagina="Relatórios"]')
    p.wait_for_selector("#doc-ano option",state="attached")
    for tipo in TIPOS:
        p.select_option("#doc-tipo",tipo)
        if tipo=="municipal":
            p.locator("#doc-cidades input").first.check()
        if tipo=="comparativo":
            p.locator("#doc-cidades input").nth(1).check()
        p.click("#doc-previa")
        p.wait_for_selector("#doc-papel")
        assert p.is_enabled("#doc-baixar")
    for formato in ["pdf","xlsx","csv"]:
        p.select_option("#doc-formato",formato)
        with p.expect_download() as arquivo:
            p.click("#doc-baixar")
        assert arquivo.value.suggested_filename.endswith("."+formato)
    p.locator("#doc-historico tbody tr").nth(2).wait_for()
    for w in (1440,820,360):
        p.set_viewport_size(dict(width=w,height=950))
        p.wait_for_timeout(200)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),w
    assert not erros,erros


if __name__=="__main__":
    pasta=Path(tempfile.gettempdir())/"jucepi13-render"
    pasta.mkdir(exist_ok=True)
    amostra()
    documentos(pasta)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    caso=Estrategia()
    try:
        caso.setUp()
        with make_server("127.0.0.1",0,app) as servidor,sync_playwright() as pw:
            threading.Thread(target=servidor.serve_forever,daemon=True).start()
            edge=pw.chromium.launch(channel="msedge",headless=True)
            try:
                navegador(edge.new_page(),f"http://127.0.0.1:{servidor.server_port}",pasta)
            finally:
                edge.close()
                servidor.shutdown()
    finally:
        caso.doCleanups()
    print("OK")
