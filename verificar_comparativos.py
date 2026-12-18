"""Teste opcional no Edge com Playwright e a amostra local em leitura."""
import logging
import tempfile
import threading
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import app
from apoio_testes import entrar, amostra
from test_estrategia import Estrategia


def verificar(p,url):
    erros=[]
    p.on("pageerror",lambda e:(print(e.stack),erros.append(e.stack)))
    p.on("console",lambda m:print(m.text) if m.type=="error" else None)
    p.set_default_timeout(5500)
    entrar(p,url)
    p.click("#menu-comparativos")
    p.wait_for_selector("#c-linhas td")
    assert p.locator("#c-cards article").count()==2
    assert p.locator("#c-grade canvas:visible").count()==4
    p.screenshot(path=tempfile.gettempdir()+"/central12.png")
    for i in range(4):
        p.locator("#c-grade article").nth(i).get_by_text("Expandir").click()
        with p.expect_download(timeout=12000) as arq:
            p.click("#c-modal .v-acoes button:last-child")
        assert arq.value.path().read_bytes().startswith(b"\x89PNG")
        p.keyboard.press("Escape")

    def aplicar():
        with p.expect_response("**/api/comparativos?*"):
            p.click("#c-aplicar")
        p.wait_for_selector("#c-dados")
    cidades=p.locator("#c-municipio input")
    for j in range(2,6):
        cidades.nth(j).check()
    p.click("#c-aplicar")
    assert "quantidade" in p.inner_text("#c-info")
    cidades.nth(5).uncheck()
    p.select_option("#c-indicador","saldo")
    p.select_option("#c-tipo","ano")
    aplicar()
    assert p.locator("#c-cards article").count()==5
    p.fill("#c-busca","Altos")
    assert "Altos" in p.inner_text("#c-linhas")
    p.click('#c-colunas [data-campo="atual"]')
    p.fill("#c-busca","")
    p.select_option("#c-modo","setores")
    p.select_option("#c-tipo","livre")
    p.fill("#c-de","2025-05")
    aplicar()
    assert "Durações diferentes" in p.inner_text("#c-resumo")
    p.select_option("#c-tipo","consecutivos")
    p.fill("#c-fim","2026-02")
    for e in p.locator("#c-setor input").all()[1:]:
        e.uncheck()
    aplicar()
    p.click("#c-salvar")
    nova=p.context.new_page()
    nova.goto(url)
    nova.click("#menu-comparativos")
    nova.wait_for_selector("#c-linhas td")
    assert nova.input_value("#c-modo")=="setores"
    assert nova.input_value("#c-fim")=="2026-02"
    nova.close()
    p.reload()
    p.click("#menu-comparativos")
    p.wait_for_selector("#c-linhas td")
    assert p.input_value("#c-modo")=="setores"
    assert p.input_value("#c-fim")=="2026-02"
    setor=p.locator("#c-setor input:checked").first.input_value()
    for menu,prefixo in [("#menu-visual","v"),("#menu-estrategia","e"),
                           ('[data-pagina="Mapa empresarial"]',"m"),('[data-pagina="Ranking Empresarial"]',"r")]:
        p.click(menu)
        p.locator("#"+prefixo+"-setor option").nth(1).wait_for(state="attached")
        assert p.input_value("#"+prefixo+"-setor")==setor
        assert p.input_value("#"+prefixo+"-mes")=="2"
    p.click('[data-pagina="Visão geral"]')
    assert p.input_value("#mes")=="2"
    p.click("#menu-comparativos")
    p.click("#c-padrao")
    p.wait_for_selector("#c-linhas td")
    assert p.input_value("#c-modo")=="municipios"
    for w in (1440,820,360):
        p.set_viewport_size(dict(width=w,height=900))
        p.wait_for_timeout(300)
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"),w
        assert p.eval_on_selector_all("#c-grade canvas","ns=>ns.every(n=>n.clientWidth>100)")
    assert not erros,erros


def importar(p,url):
    p.set_default_timeout(8000)
    entrar(p,url)
    p.click("#menu-comparativos")
    p.wait_for_selector("#c-linhas td")
    p.select_option("#c-tipo","consecutivos")
    p.fill("#c-fim","2026-03")
    p.select_option("#c-indicador","saldo")
    p.uncheck('#c-setor input[value="2"]')
    p.click("#c-aplicar")
    p.get_by_text("Sem registros para o período selecionado.").wait_for()
    p.click('[data-pagina="Importação de Dados"]')
    csv="municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;141;0;2"
    p.set_input_files("#arquivo",dict(name="marco.csv",mimeType="text/csv",buffer=csv.encode()))
    p.click("#validar")
    p.check("#concordo")
    p.click("#confirmar")
    p.get_by_text("Importação concluída.",exact=False).wait_for()
    p.click("#menu-comparativos")
    p.locator("#c-cards strong").get_by_text("-2",exact=True).wait_for()
    assert "Cobertura insuficiente" in p.inner_text("#c-resumo")


if __name__=="__main__":
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with make_server("127.0.0.1",0,app) as servidor,sync_playwright() as pw:
        threading.Thread(target=servidor.serve_forever,daemon=True).start()
        navegador=pw.chromium.launch(channel="msedge",headless=True)
        try:
            url=f"http://127.0.0.1:{servidor.server_port}"
            contexto=navegador.new_context(viewport=dict(width=1440,height=1080),device_scale_factor=0.65)
            verificar(contexto.new_page(),url)
            contexto.close()
            caso=Estrategia()
            try:
                caso.setUp()
                importar(navegador.new_page(),url)
            finally:
                caso.doCleanups()
        finally:
            navegador.close()
            servidor.shutdown()
        print("OK")
