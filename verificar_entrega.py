"""Percurso local, com falha de rede e expiração na base descartável."""
import logging
from pathlib import Path
from tempfile import gettempdir
from threading import Thread
from time import perf_counter
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import app
from apoio_testes import amostra, entrar
from banco import conectar


def testar(p, url):
    chamadas = []
    erros = []
    p.on("pageerror", lambda e: erros.append(str(e)))
    p.on("request", lambda req: chamadas.append(urlsplit(req.url).path))
    p.set_default_timeout(8000)
    inicio = perf_counter()
    entrar(p, url)
    p.wait_for_selector("#dashboard")
    print("login + painel", round(1000*(perf_counter()-inicio)))
    for largura in (360, 1440):
        p.set_viewport_size(dict(width=largura, height=900))
        if largura == 360:
            p.locator("#sidebar").wait_for(state="hidden")
            p.click("#botao-menu")
            p.locator("#sidebar").wait_for()
            p.keyboard.press("Escape")
            p.locator("#sidebar").wait_for(state="hidden")
        p.screenshot(path=str(Path(gettempdir())/f"painel15-{largura}.png"))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), largura
    p.select_option("#mes", "1")
    p.wait_for_selector("#dashboard")
    assert chamadas.count("/api/dashboard")==2
    for menu, alvo in [
        ("#menu-estrategia","#e-conteudo"),
        ("#menu-visual","#v-grade canvas"),
        ('[data-pagina="Mapa empresarial"]',"#m-legenda span"),
        ('[data-pagina="Ranking Empresarial"]',"#r-linhas button"),
        ("#menu-comparativos","#c-linhas td"),
        ("#menu-estrategia","#e-conteudo"),
        ('[data-pagina="Mapa empresarial"]',"#m-legenda span"),
        (".menu-item:first-of-type","#dashboard")
    ]:
        inicio = perf_counter()
        p.click(menu)
        p.wait_for_selector(alvo)
        print(alvo,round(1000*(perf_counter()-inicio)))
    assert chamadas.count("/api/mapa/municipios")==1
    assert chamadas.count("/api/indicadores/estrategicos")==1
    p.route("**/api/dashboard?*",lambda r:r.abort(),times=1)
    p.select_option("#mes","2")
    p.get_by_text("Falha ao carregar o painel",exact=False).first.wait_for()
    p.click("#limpar")
    p.wait_for_selector("#dashboard")
    with conectar(app.config["BANCO"]) as db:
        db.execute("UPDATE sessoes SET atividade=0")
        db.commit()
    p.select_option("#mes","3")
    p.wait_for_url(url+"/login")
    assert not erros, erros


if __name__=="__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    amostra()
    with make_server("127.0.0.1",0,app) as servidor,sync_playwright() as pw:
        Thread(target=servidor.serve_forever,daemon=True).start()
        navegador=pw.chromium.launch(channel="msedge",headless=True)
        try:
            testar(navegador.new_page(device_scale_factor=.65),f"http://127.0.0.1:{servidor.server_port}")
        finally:
            navegador.close()
            servidor.shutdown()
