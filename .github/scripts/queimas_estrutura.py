"""Descobre a estrutura da aplicação de queimas do ICNF depois de iniciar sessão.

Imprime SÓ estrutura (menus, endereços de listas, títulos de colunas, nº de linhas) —
nunca valores das linhas, porque os registos do GitHub deste repositório são públicos.
Credenciais: segredos ICNF_QQ_USER e ICNF_QQ_PASS.
"""
import http.cookiejar
import os
import re
import sys
from html import unescape
from urllib.parse import urlencode, urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = "https://fogos.icnf.pt:8443/queimasqueimadas/"
user, pwd = os.getenv("ICNF_QQ_USER", ""), os.getenv("ICNF_QQ_PASS", "")
if not user or not pwd:
    print("::warning::Segredos ICNF_QQ_USER / ICNF_QQ_PASS não configurados.")
    sys.exit(0)

op = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(url, data=None):
    req = Request(url, data=urlencode(data).encode() if data else None,
                  headers={"User-Agent": "SMPC-Obidos-queimas/1.0"})
    with op.open(req, timeout=40) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def text(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


_, html = get(BASE + "login.asp")
token = re.search(r'name="token"\s+value="([^"]*)"', html)
url, html = get(BASE + "login.asp", {"token": token.group(1) if token else "", "username": user,
                                     "password": pwd, "btnsubmit": ""})
ok = "flogin" not in html
print(f"Sessão: {'iniciada' if ok else 'NÃO iniciada'} · página {url.split('/')[-1]}")
if not ok:
    msg = re.search(r'class="[^"]*alert[^"]*"[^>]*>(.*?)</div>', html, re.S)
    print("Mensagem:", text(msg.group(1))[:160] if msg else "—")
    sys.exit(0)

if "home.asp" not in url:
    url, html = get(BASE + "home.asp")
links = {(h, text(t)) for h, t in re.findall(r'<a[^>]+href="([^"#][^"]*)"[^>]*>(.*?)</a>', html, re.S)}
# menus ASPMaker: AddMenuItem(id, "nome", "texto", "url", ...) ou objetos JSON com "Url"/"Text"
for m in re.finditer(r'AddMenuItem\(([^)]*)\)', html):
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1))
    urls = [x for x in parts if ".asp" in x]
    if urls:
        links.add((urls[0], text(parts[1] if len(parts) > 1 else parts[0])))
for t, u in re.findall(r'"Text"\s*:\s*"([^"]*)"[^}]*?"Url"\s*:\s*"([^"]*)"', html):
    links.add((u.replace("\\/", "/"), text(t)))
links = sorted(x for x in links if x[0] and "logout" not in x[0].lower() and not x[0].startswith(("http", "mailto", "javascript")))
scripts = re.findall(r'<script[^>]+src="([^"]+)"', html)
print("Scripts:", [s_.split("/")[-1][:40] for s_ in scripts][:15])
print("Tamanho home:", len(html), "· ocorrências 'list.asp':", len(re.findall(r"list\.asp", html)))
files = []
for m in re.finditer(r'([A-Za-z0-9_]+(?:list|view|search|report|summary)\.asp)', html):
    if m.group(1) not in files:
        files.append(m.group(1))
        ctx = html[max(0, m.start() - 160):m.start()]
        label = re.findall(r'"text"\s*:\s*"([^"]{1,60})"', ctx, re.I) or re.findall(r'"Text"\s*:\s*"([^"]{1,60})"', ctx)
        print(f"Página: {m.group(1):40s} etiqueta: {label[-1] if label else '—'}")
        links.append((m.group(1), label[-1] if label else m.group(1)))
print("Menus / ligações:")
for h, t in links[:80]:
    print(f"  {t[:50]:50s} -> {h[:90]}")
for h, t in links:
    if "list" in h.lower():
        try:
            u, page = get(urljoin(BASE, h))
        except Exception as error:  # noqa: BLE001
            print(f"[{h}] erro {type(error).__name__}")
            continue
        heads = [text(x) for x in re.findall(r"<th[^>]*>(.*?)</th>", page, re.S)]
        rows = len(re.findall(r"<tr[^>]*data-rowindex|<tr[^>]*class=\"[^\"]*ewTableRow", page))
        total = re.search(r"(\d+)\s*-\s*(\d+)\s*de\s*(\d+)", text(page))
        exp = sorted(set(re.findall(r'href="([^"]*export=[a-z]+[^"]*)"', page)))[:6]
        print(f"[{t[:40]}] {h[:60]} · colunas: {heads[:25]} · linhas na página: {rows}"
              f" · total: {total.group(3) if total else '?'} · exportações: {[e.split('export=')[1][:12] for e in exp]}")
