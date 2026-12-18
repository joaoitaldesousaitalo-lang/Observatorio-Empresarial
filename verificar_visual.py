"""Teste opcional com Playwright e Edge. Usa apenas SQLite temporário."""
import struct
import threading
from contextlib import ExitStack

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from test_estrategia import Estrategia
from app import app
from apoio_testes import entrar


def verificar(page, url):
    page.set_default_timeout(3500)
    erros = []
    page.on("pageerror", lambda e: erros.append(e.stack))
    entrar(page,url)
    page.click("#menu-visual")
    page.wait_for_selector("#v-grade canvas:visible")
    artigos = page.locator("#v-grade article")
    assert artigos.count() == 7
    for i in range(7):
        painel = artigos.nth(i)
        legenda = painel.locator(".v-legenda button").first
        for estado in ("false", "true"):
            legenda.click()
            assert legenda.get_attribute("aria-pressed") == estado
        painel.locator("summary").click()
        assert painel.locator("tbody tr").count()
        painel.locator("summary").click()
        painel.get_by_text("Expandir").click()
        assert page.is_visible("#v-modal")
        with page.expect_download(timeout=8000) as arquivo:
            page.click("#v-modal .v-acoes button:last-child")
        png = arquivo.value.path().read_bytes()
        assert png.startswith(b"\x89PNG") and struct.unpack(">II", png[16:24]) == (2400, 1400)
        page.keyboard.press("Escape")
        assert page.evaluate("document.activeElement.textContent") == "Expandir"
    for campo, valor in [("ano","2025"), ("comparar","2026"), ("ano","2026"),
                         ("municipio","1"), ("setor","2"), ("mes","2")]:
        page.select_option("#v-"+campo, valor)
        page.wait_for_selector("#v-dados")
    assert page.locator("#v-kpis strong").nth(1).inner_text() == "5"
    page.select_option("#v-mes", "4")
    page.wait_for_selector("#v-dados")
    assert "Sem dados" in page.inner_text("#v-status")
    assert page.locator("#v-grade canvas:visible").count() == 4
    page.route("**/api/analise-visual*", lambda r: r.abort(), times=1)
    page.select_option("#v-mes", "1")
    page.click("#v-repetir")
    page.wait_for_selector("#v-dados")
    assert page.input_value("#v-setor") == "2"
    page.click("#v-limpar")
    page.wait_for_selector("#v-dados")
    assert page.locator("#v-grade canvas:visible").count() == 7
    for largura in (1440, 820, 360):
        page.set_viewport_size(dict(width=largura, height=800))
        page.click("#v-apresentar")
        assert page.is_hidden(".v-filtros")
        for _ in range(2):
            page.wait_for_timeout(250)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), largura
            page.keyboard.press("Escape")
        assert page.is_visible(".v-filtros")
    page.set_viewport_size(dict(width=1440, height=900))
    page.select_option("#v-municipio", "1")
    page.select_option("#v-setor", "1")
    page.wait_for_selector("#v-dados")
    page.click('[data-pagina="Importação de Dados"]')
    csv = "municipio;setor;ano;mes;ativas;aberturas;baixas\nPicos;Comércio;2026;3;141;0;2"
    page.set_input_files("#arquivo", dict(name="marco.csv", mimeType="text/csv", buffer=csv.encode()))
    page.click("#validar")
    page.check("#concordo")
    page.click("#confirmar")
    page.get_by_text("Importação concluída.", exact=False).wait_for()
    page.click("#menu-visual")
    page.wait_for_selector("#v-dados")
    saldo = artigos.nth(4).locator("canvas")
    assert saldo.evaluate("""el => {
        const c = Chart.getChart(el);
        return c.data.datasets[0].data[2] === -2 && c.scales.y.min <= -2 && c.scales.y.max > 0;
    }""")
    page.click("#menu-estrategia")
    page.wait_for_selector("#estrategia")
    page.click(".menu-item")
    page.wait_for_selector("#dashboard")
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

