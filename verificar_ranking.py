"""Testes opcionais no Edge com Playwright. Importa apenas na base temporária."""
import logging
import threading
from contextlib import ExitStack

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from app import app
from apoio_testes import entrar, amostra
from test_estrategia import Estrategia


def verificar(p,url):
    erros=[]
    p.on("pageerror",lambda e: (print(e.stack),erros.append(e.stack)))
    p.set_default_timeout(6000)
    menu='[data-pagina="Ranking Empresarial"]'
    entrar(p,url)
    p.click(menu)
    p.wait_for_selector("#r-linhas button")
    assert p.locator("#r-podio article").count()==3
    for k in ("aberturas","baixas","crescimento","participacao","saldo","ativas"):
        p.select_option("#r-tema",k)
        assert p.locator("#r-graficos canvas:visible").count()==3
        assert p.locator("th.r-principal button").get_attribute("data-campo")==k
    for botao in p.locator("#r-graficos button").all():
        with p.expect_download(timeout=12000) as arquivo:
            botao.click()
        assert arquivo.value.path().read_bytes().startswith(b"\x89PNG")
    for v in ["20","todos"]:
        p.select_option("#r-limite",v)
        p.click("#r-prox")
        assert p.locator("#r-linhas tr").count()==2
        p.click("#r-ant")
    for ordem in ("ascending","descending"):
        p.click('#r-colunas button[data-campo="ativas"]')
        assert p.locator("th.r-principal").get_attribute("aria-sort")==ordem
        valores=[int(c.inner_text().replace(".","")) for c in p.locator("td.r-principal").all()]
        assert valores==sorted(valores,reverse=ordem=="descending")
    pos=p.locator("#r-linhas tr").nth(3).locator("td").first.inner_text()
    nome=p.locator("#r-linhas button[data-codigo]").nth(3).inner_text()
    p.fill("#r-busca",nome)
    assert p.locator("#r-linhas td").first.inner_text()==pos
    p.fill("#r-busca","")
    p.select_option("#r-limite","fora")
    assert "212" in p.inner_text("#r-contagem")
    p.select_option("#r-limite","10")
    for k,v in [("ano","2025"),("mes","2"),("setor","1"),("tema","saldo")]:
        p.select_option("#r-"+k,v)
        p.wait_for_selector("#r-linhas button")
    p.fill("#r-busca","parnaiba")
    p.click("#r-linhas button[data-mapa]")
    p.wait_for_selector("#m-ficha h3")
    assert "Parnaíba" in p.inner_text("#m-ficha")
    assert [p.input_value("#m-"+k) for k in ("ano","mes","setor","tema")]==["2025","2","1","saldo"]
    p.click(menu)
    p.click("#r-limpar")
    p.wait_for_selector("#r-linhas button")
    for w in (1440,820,360):
        p.set_viewport_size(dict(width=w,height=850))
        p.wait_for_timeout(350)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),w
        assert p.eval_on_selector_all("#r-graficos canvas","cs=>cs.every(c=>c.clientWidth>100)")
    p.set_viewport_size(dict(width=1440,height=950))
    p.locator("#ranking").screenshot(path=__import__('tempfile').gettempdir()+"/ranking10.png")
    p.route("**/api/ranking/empresarial*",lambda r:r.abort(),times=1)
    p.select_option("#r-mes","1")
    p.click("#r-repetir")
    p.wait_for_selector("#r-linhas button")
    assert not erros,erros


def importar(p,url):
    menu='[data-pagina="Ranking Empresarial"]'
    entrar(p,url)
    p.click(menu)
    p.wait_for_selector("#r-linhas button")
    assert p.locator("#r-podio article").count()==2
    p.select_option("#r-setor","1")
    p.select_option("#r-mes","3")
    p.select_option("#r-tema","saldo")
    p.wait_for_selector("#r-contagem")
    assert "Nenhum" in p.inner_text("#r-contagem")
    p.click('[data-pagina="Importação de Dados"]')
    csv="municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;141;0;2"
    p.set_input_files("#arquivo",dict(name="marco.csv",mimeType="text/csv",buffer=csv.encode()))
    p.click("#validar")
    p.check("#concordo")
    p.click("#confirmar")
    p.get_by_text("Importação concluída.",exact=False).wait_for()
    p.click(menu)
    p.wait_for_selector("#r-linhas button")
    assert p.inner_text("#r-podio strong")=="-2"


if __name__=="__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with ExitStack() as stack:
        servidor=stack.enter_context(make_server("127.0.0.1",0,app))
        threading.Thread(target=servidor.serve_forever,daemon=True).start()
        stack.callback(servidor.shutdown)
        url=f"http://127.0.0.1:{servidor.server_port}"
        pw=stack.enter_context(sync_playwright())
        navegador=pw.chromium.launch(channel="msedge",headless=True)
        stack.callback(navegador.close)
        verificar(navegador.new_page(device_scale_factor=0.55),url)
        caso=Estrategia()
        stack.callback(caso.doCleanups)
        caso.setUp()
        importar(navegador.new_page(),url)
        print("OK")
