"""Navegação real em banco efêmero, sem credenciais institucionais."""
import logging
from pathlib import Path
from tempfile import gettempdir
from threading import Thread
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import app
from apoio_testes import amostra, senha


def testar(p,url):
    erros=[]
    p.set_default_timeout(6500)
    p.on("pageerror",lambda e:erros.append(e.stack))
    p.goto(url)
    p.wait_for_selector('[name="usuario"]')
    for largura in (1440,360):
        p.set_viewport_size(dict(width=largura,height=850))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if largura==1440:
            p.screenshot(path=str(Path(gettempdir())/"login14.png"))
    p.check("#mostrar")
    assert p.get_attribute('[name="senha"]',"type")=="text"
    p.uncheck("#mostrar")
    p.fill('[name="usuario"]',"teste")
    p.fill('[name="senha"]',senha)
    p.click("button")
    p.wait_for_selector("#dashboard")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.click("#botao-menu")
    p.click('[data-pagina="Administração"]')
    p.wait_for_selector("#busca-conta")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.get_by_text("Cadastrar usuário").click()
    form=p.locator('form[action="/admin/usuarios"]')
    for nome,v in (("nome","Pessoa de teste"),("usuario","pessoa"),("email","pessoa@example.invalid")):
        form.locator(f'[name="{nome}"]').fill(v)
    form.locator("button").click()
    temporaria=p.inner_text("#credencial")
    p.click('a[href="/admin"]')
    p.fill("#busca-conta","pessoa")
    assert p.locator(".registro:visible").count()==1
    p.click(".usuario-jucepi summary")
    p.click('form[action="/logout"] button')
    p.fill('[name="usuario"]',"pessoa")
    p.fill('[name="senha"]',temporaria)
    p.click("button")
    p.fill('[name="atual"]',temporaria)
    for nome in ("nova","confirmacao"):
        p.fill(f'[name="{nome}"]',senha)
    p.get_by_text("Alterar senha",exact=True).click()
    p.fill('[name="usuario"]',"pessoa")
    p.fill('[name="senha"]',senha)
    p.click("button")
    p.wait_for_selector("#dashboard")
    assert p.locator('[data-pagina="Administração"]').is_hidden()
    assert p.locator('[data-pagina="Relatórios"]').is_hidden()
    assert not erros,erros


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
    print("OK")
