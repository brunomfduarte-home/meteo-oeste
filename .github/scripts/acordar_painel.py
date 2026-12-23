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


PDF_MARKS = {  # botão → texto que só existe na versão atual de cada relatório
    "Relatório executivo (PDF)": "Agitação marítima · costa",
    "Eventos ao ar livre (PDF)": "Dia a dia · 10h–21h",
    "Relatório técnico SMPC (PDF)": "LEITURA EM 30 SEGUNDOS",
}


def check_pdfs(page):
    """Descarrega os PDFs dos botões e confirma que são a versão publicada (não uma cópia antiga em memória)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return
    import io
    for label, mark in PDF_MARKS.items():
        try:
            for frame in page.frames:
                loc = frame.get_by_text(label)
                if loc.count():
                    with page.expect_download(timeout=120_000) as dl:
                        loc.first.click()
                    data = open(dl.value.path(), "rb").read()
                    text = "".join(pg.extract_text() or "" for pg in PdfReader(io.BytesIO(data)).pages[:1])
                    print(f"  PDF {'✓ atual' if mark in text else '✗ VERSÃO ANTIGA'} · {label}")
                    break
        except Exception as error:  # noqa: BLE001
            print(f"  PDF ? · {label} ({type(error).__name__})")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900}, accept_downloads=True)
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
                    check_pdfs(page)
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
