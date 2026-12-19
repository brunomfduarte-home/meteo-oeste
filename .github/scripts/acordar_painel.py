"""Mantém o painel do Streamlit Cloud acordado.

O Streamlit Community Cloud adormece apps sem visitas e mostra o ecrã
"This app has gone to sleep due to inactivity". Este script abre o painel num
navegador real (a app só arranca com JavaScript/WebSocket), carrega no botão de
acordar se aparecer e confirma que o painel carregou.

Nunca faz falhar o workflow: em caso de problema deixa apenas um aviso.
Uso: python acordar_painel.py URL
"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "https://meteo-oeste-smpc-obidos.streamlit.app/"
WAKE = ["Yes, get this app back up", "get this app back up", "Wake up", "Acordar"]
READY = ["Verificar atualização", "Reanálise:", "SEM DADOS", "Proteção Civil de Óbidos"]
LIMIT = 240  # s — arranque de uma app adormecida demora 1–3 min


def page_text(page):
    texts = []
    for frame in page.frames:
        try:
            texts.append(frame.locator("body").inner_text(timeout=2000))
        except Exception:
            pass
    return "\n".join(texts)


def click_wake(page):
    for frame in page.frames:
        for label in WAKE:
            button = frame.get_by_role("button", name=label)
            try:
                if button.count() and button.first.is_visible():
                    button.first.click()
                    return True
            except Exception:
                pass
    return False


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(URL, wait_until="domcontentloaded", timeout=90_000)
        woke = False
        start = time.time()
        while time.time() - start < LIMIT:
            if not woke and click_wake(page):
                woke = True
                print("Painel estava a dormir: pedido de arranque enviado.")
            if any(mark in page_text(page) for mark in READY):
                print(f"Painel ativo ({time.time() - start:.0f} s)" + (" · acordado agora." if woke else "."))
                expect = [x for x in (sys.argv[2:] or []) if x]
                if expect:
                    time.sleep(12)
                    txt = page_text(page)
                    for x in expect:
                        print(f"  {'✓' if x in txt else '✗ FALTA'} {x}")
                browser.close()
                return
            time.sleep(5)
        print(f"::warning::O painel não confirmou o carregamento em {LIMIT} s ({URL}).")
        print("Frames:", [f.url for f in page.frames])
        print("Texto visível:", " | ".join(page_text(page).split())[:600])
        browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # nunca falhar o job por causa disto
        print(f"::warning::Verificação do painel falhou: {error}")
