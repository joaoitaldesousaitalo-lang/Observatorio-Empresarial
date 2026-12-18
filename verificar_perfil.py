"""Teste opcional no Edge. A importação usa somente o banco temporário."""
import logging
import tempfile
import threading
from contextlib import ExitStack
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from test_estrategia import Estrategia
from app import app
from apoio_testes import entrar, amostra


def verificar(p,url):
    erros=[]
    p.on("pageerror",lambda e:(print(e.stack),erros.append(e.stack)))
    p.on("console",lambda m:print(m.text) if m.type=="error" else None)
    p.set_default_timeout(5500)
    entrar(p,url)
    p.click('[data-pagina="Ranking Empresarial"]')
    p.wait_for_selector("#r-linhas button")
    for k,v in [("mes","2"),("setor","1"),("tema","saldo")]:
        p.select_option("#r-"+k,v)
        p.wait_for_selector("#r-linhas button")
    p.fill("#r-busca","Teresina")
    p.click('#r-linhas button[data-codigo]')
    p.wait_for_selector("#p-cards strong")
    assert p.input_value("#p-setor")=="1" and p.input_value("#p-mes")=="2"
    assert "Saldo empresarial" in p.locator("#p-cards article").nth(8).inner_text()
    p.click("#p-voltar")
    p.wait_for_selector("#r-linhas button")
    assert p.input_value("#r-busca")=="Teresina" and p.input_value("#r-mes")=="2"
    p.click("#r-linhas button[data-mapa]")
    p.click("#m-perfil")
    p.wait_for_selector("#p-cards strong")
    p.click("#p-mapa")
    p.wait_for_selector("#m-perfil")
    assert p.input_value("#m-cidade")=="2211001" and p.input_value("#m-setor")=="1"
    p.click("#m-perfil")
    p.wait_for_selector("#p-cards strong")
    p.click("#p-limpar")
    p.wait_for_selector("#p-linhas td")
    assert p.locator("#p-cards article").count()==10
    assert p.locator("#v-grade canvas:visible").count()==6
    assert p.locator("#p-territorio path").count()>0
    p.click("#p-prox")
    assert "Jul" in p.inner_text("#p-linhas")
    p.click('[data-chave="aberturas"]')
    assert p.locator('#p-colunas [aria-sort]').get_attribute("aria-sort")=="ascending"
    for i in range(6):
        p.locator("#v-grade article").nth(i).get_by_text("Expandir").click()
        with p.expect_download(timeout=12000) as arq:
            p.click("#v-modal .v-acoes button:last-child")
        assert arq.value.path().read_bytes().startswith(b"\x89PNG")
        p.keyboard.press("Escape")
    for w in (1440,820,360):
        p.set_viewport_size(dict(width=w,height=900))
        p.wait_for_timeout(350)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),w
        if w==1440:
            p.evaluate("scrollTo(0,0)")
            p.screenshot(path=tempfile.gettempdir()+"/perfil11.png")
    p.select_option("#p-ano","2025")
    p.wait_for_selector("#p-linhas td")
    p.select_option("#p-cidade",label="Aroazes")
    p.wait_for_selector("#p-territorio path",state="attached")
    p.get_by_text("Não existem dados empresariais disponíveis para o período selecionado.").wait_for()
    assert p.input_value("#p-ano")=="2025"
    assert p.is_hidden("#p-dados")
    assert not erros,erros


def importar(p,url):
    p.set_default_timeout(6000)
    entrar(p,url)
    p.goto(url+"/municipio/2208007?ano=2026&mes=3&setor=1")
    p.get_by_text("Não existem dados empresariais disponíveis para o período selecionado.").wait_for()
    outra=p.context.new_page()
    outra.goto(url)
    outra.click('[data-pagina="Importação de Dados"]')
    csv="municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;141;0;2"
    outra.set_input_files("#arquivo",dict(name="marco.csv",mimeType="text/csv",buffer=csv.encode()))
    outra.click("#validar")
    outra.check("#concordo")
    outra.click("#confirmar")
    p.wait_for_selector("#p-cards strong")
    assert p.locator("#p-cards strong").first.inner_text()=="141"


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
        verificar(navegador.new_page(device_scale_factor=0.65),url)
        caso=Estrategia()
        stack.callback(caso.doCleanups)
        caso.setUp()
        importar(navegador.new_context().new_page(),url)
        print("OK")
