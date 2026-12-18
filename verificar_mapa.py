"""Teste de navegador opcional. Edge e Playwright, com SQLite temporário."""
import threading
from contextlib import ExitStack
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from test_estrategia import Estrategia
from app import app
from apoio_testes import entrar, amostra


def verificar(p, url):
    erros = []
    p.on("pageerror", lambda e: (print(e.stack), erros.append(e.stack)))
    p.set_default_timeout(6000)
    entrar(p,url)
    menu = '[data-pagina="Mapa empresarial"]'
    p.click(menu)
    paths = p.locator("#m-tela path.leaflet-interactive")
    paths.first.wait_for(state="attached")
    p.wait_for_selector("#m-cidade option", state="attached")
    assert paths.count() == 224
    assert p.locator("#m-cidade option").count() == 225
    p.fill("#m-nome","Parnaiba")
    p.click("#m-busca button")
    assert "Sem dados" in p.inner_text("#m-ficha")
    p.click("#m-restaurar")
    p.click(".leaflet-control-zoom-in")
    p.wait_for_timeout(350)
    tela = p.locator("#m-tela")
    centro = tela.bounding_box()
    x,y = centro["x"]+100,centro["y"]+110
    pane = p.locator("#m-tela .leaflet-map-pane")
    antes = pane.get_attribute("style")
    p.mouse.move(x,y)
    p.mouse.down()
    p.mouse.move(x+60,y+30,steps=10)
    p.mouse.up()
    p.wait_for_timeout(400)
    assert pane.get_attribute("style") != antes
    p.click("#m-restaurar")
    p.select_option("#m-cidade","2208007")
    p.wait_for_timeout(300)
    p.locator('#m-tela path[stroke="#901d51"]').dispatch_event("click")
    assert "Picos" in p.inner_text("#m-ficha")
    for tema in ("ativas","aberturas","baixas","saldo","crescimento","participacao"):
        p.select_option("#m-tema",tema)
        assert p.locator("#m-legenda span").count() >= 2
    for campo, v in [("ano","2025"),("ano","2026"),("setor","1"),("mes","3")]:
        p.select_option("#m-"+campo,v)
        p.locator("#m-status").filter(has_text="Carregando").wait_for(state="hidden")
    assert "Sem registros" in p.inner_text("#m-status")
    p.click('[data-pagina="Importação de Dados"]')
    csv = "municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;141;0;2"
    p.set_input_files("#arquivo", dict(name="marco.csv", mimeType="text/csv", buffer=csv.encode()))
    p.click("#validar")
    p.check("#concordo")
    p.click("#confirmar")
    p.get_by_text("Importação concluída.",exact=False).wait_for()
    p.click(menu)
    p.locator("#m-ficha").get_by_text("-2",exact=True).wait_for()
    for tema,cor in [("saldo","#9f2945"),("aberturas","#DBEAFE")]:
        p.select_option("#m-tema",tema)
        assert p.locator('#m-tela path[stroke="#901d51"]').get_attribute("fill") == cor
    p.click("#m-limpar")
    p.wait_for_selector("#m-legenda span")
    for w in (1440,820,360):
        p.set_viewport_size(dict(width=w,height=850))
        p.wait_for_timeout(300)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
        p.click("#m-expandir")
        assert p.is_visible("#m-modal")
        assert p.eval_on_selector("#m-modal","e=>e.scrollWidth<=e.clientWidth"), w
        p.keyboard.press("Escape")
        p.wait_for_selector("#m-modal",state="hidden")
    assert not erros, erros


if __name__ == "__main__":
    with ExitStack() as stack:
        caso = Estrategia()
        stack.callback(caso.doCleanups)
        caso.setUp()
        servidor = stack.enter_context(make_server("127.0.0.1", 0, app))
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        stack.callback(servidor.shutdown)
        pw = stack.enter_context(sync_playwright())
        navegador = pw.chromium.launch(channel="msedge", headless=True)
        stack.callback(navegador.close)
        verificar(navegador.new_page(), f"http://127.0.0.1:{servidor.server_port}")
        print("OK")
