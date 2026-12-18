"""Pedidos de queimas, queimadas e trabalhos com máquinas de Óbidos (aplicação ICNF, conta municipal).

Entra com os segredos ICNF_QQ_USER / ICNF_QQ_PASS, exporta as listas em CSV e grava APENAS dados
agregados e não pessoais (contagens por dia, tipo, estado e freguesia). Nomes, NIF, contactos, locais e
coordenadas nunca saem deste processo — o repositório e os seus registos são públicos.

Uso: python queimas.py --previous ANTERIOR.json --output queimas.json [--describe]
"""
import argparse
import csv
import http.cookiejar
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = "https://fogos.icnf.pt:8443/queimasqueimadas/"
LISTS = {
    "ativos": "ActividadesQueimadaslist.asp",                       # hoje e datas posteriores
    "pendentes": "ActividadesQueimadasGTFDecisaoPendentelist.asp",  # decisão pendente
    "historico": "ActividadesQueimadasHistoricoslist.asp",
    "maquinas": "ActividadesMaquinaslist.asp",
}
SAFE = ["Data", "DataPedido", "Tipo", "Autorizacao", "Freguesia", "RCM", "fwi", "Perigosidade", "Legalidade",
        "PerigoAcao", "RestricoesCDDF", "NecessitaApoio", "Area", "DataHoraOperacoes", "Motivo"]
CATEGORICAL = ["Tipo", "Autorizacao", "Legalidade", "PerigoAcao", "RestricoesCDDF", "NecessitaApoio", "RCM", "Motivo"]
UTC = timezone.utc


class Session:
    def __init__(self, user, pwd):
        self.op = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        html = self.get("login.asp")
        token = re.search(r'name="token"\s+value="([^"]*)"', html)
        html = self.get("login.asp", {"token": token.group(1) if token else "", "username": user,
                                      "password": pwd, "btnsubmit": ""})
        if "flogin" in html:
            raise PermissionError("Sessão não iniciada (credenciais recusadas?)")

    def get(self, path, data=None, timeout=60):
        req = Request(BASE + path, data=urlencode(data).encode() if data else None,
                      headers={"User-Agent": "SMPC-Obidos-queimas/1.0"})
        with self.op.open(req, timeout=timeout) as r:
            return r.read().decode("utf-8-sig", "replace")


def text(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_csv(body):
    """O CSV pode vir com um bloco HTML de resumo antes do cabeçalho."""
    banner = ""
    m = re.search(r'id"?\s*,\s*"?NIF', body)
    if m:
        start = m.start() - 1 if m.start() > 0 and body[m.start() - 1] == '"' else m.start()
        banner = text(body[:start])
        body = body[start:]
        if not body.startswith('"') and body.startswith('id",'):
            body = '"' + body
    return banner, list(csv.DictReader(io.StringIO(body)))


def banner_counts(banner):
    nums = {}
    m = re.search(r"Hoje\s+Queimas:\s*(\d+)\s+Queimadas:\s*(\d+)", banner)
    if m:
        nums["pendentes_hoje"] = {"queimas": int(m.group(1)), "queimadas": int(m.group(2))}
    m = re.search(r"Próx\.?dias\s+Queimas:\s*(\d+)\s+Queimadas:\s*(\d+)", banner)
    if m:
        nums["pendentes_proximos"] = {"queimas": int(m.group(1)), "queimadas": int(m.group(2))}
    m = re.search(r"Hoje\s+Maquinas:\s*(\d+).*?Próx\.?dias\s+Maquinas:\s*(\d+)", banner)
    if m:
        nums["maquinas_pendentes"] = {"hoje": int(m.group(1)), "proximos": int(m.group(2))}
    return nums


def day(v):
    if not v:
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(v.strip()[:19], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def aggregate(rows, date_key="Data"):
    by_day = defaultdict(lambda: {"total": 0, "tipo": Counter(), "estado": Counter(), "freguesia": Counter(),
                                  "rcm_max": None, "fwi_max": None, "perigo_alto": 0})
    for r in rows:
        d = day(r.get(date_key)) or day(r.get("DataHoraOperacoes")) or "sem data"
        a = by_day[d]
        a["total"] += 1
        a["tipo"][(r.get("Tipo") or "—").strip()] += 1
        a["estado"][(r.get("Autorizacao") or r.get("Resposta") or "—").strip()[:40]] += 1
        a["freguesia"][(r.get("Freguesia") or "—").strip()] += 1
        rcm, fwi = num(r.get("RCM")), num(r.get("fwi"))
        if rcm is not None:
            a["rcm_max"] = max(a["rcm_max"] or 0, rcm)
            if rcm >= 4:
                a["perigo_alto"] += 1
        if fwi is not None:
            a["fwi_max"] = max(a["fwi_max"] or 0, fwi)
    return {d: {**v, "tipo": dict(v["tipo"]), "estado": dict(v["estado"]), "freguesia": dict(v["freguesia"])}
            for d, v in sorted(by_day.items())}


def describe_pages(s):
    """Estrutura das páginas de lista: filtros, mensagens e paginação (sem conteúdo das linhas)."""
    for key, page in LISTS.items():
        html = s.get(page, timeout=180)
        t = text(html)
        msgs = re.findall(r"(Não (?:há|existem)[^.]{0,60}|Nenhum[^.]{0,60}|No records[^.]{0,40}|\d+\s*-\s*\d+\s*de\s*\d+|Registos?\s*\d+[^.]{0,30})", t)
        fields = sorted(set(re.findall(r'<(?:input|select)[^>]+name="([^"]+)"', html)))
        rows = len(re.findall(r"<tr[^>]+data-rowindex", html))
        forms = re.findall(r'<form[^>]+(?:name|id)="([^"]+)"', html)
        print(f"<{key}> linhas HTML: {rows} · mensagens: {msgs[:4]} · formulários: {forms[:6]}")
        print(f"   campos: {[f for f in fields if not f.startswith('x_') or True][:40]}")
        cmds = sorted(set(re.findall(r'href="(' + page.replace('.', '\\.') + r'\?[^"]{0,60})"', html)))[:12]
        print(f"   ligações da lista: {cmds}")


def describe(lists):
    """Só domínios das colunas categóricas (sem dados pessoais) — para afinar os rótulos."""
    for name, (banner, rows) in lists.items():
        print(f"[{name}] {len(rows)} linhas · resumo: {banner_counts(banner)}")
        for col in CATEGORICAL:
            vals = Counter((r.get(col) or "").strip()[:30] for r in rows if col in r)
            if vals:
                print(f"   {col}: {dict(vals.most_common(12))}")


def run(previous=None, describe_only=False):
    user, pwd = os.getenv("ICNF_QQ_USER", ""), os.getenv("ICNF_QQ_PASS", "")
    if not user or not pwd:
        raise SystemExit("Segredos ICNF_QQ_USER / ICNF_QQ_PASS em falta")
    s = Session(user, pwd)
    lists, issues = {}, {}
    today_ = datetime.now(UTC).date()
    for key, page in LISTS.items():
        query = "?export=csv"
        if key == "historico":  # o histórico só devolve linhas com pesquisa por datas (últimos 30 dias)
            query = "?" + urlencode({"cmd": "search", "t": page.replace("list.asp", ""), "z_Data": "BETWEEN",
                                     "x_Data": f"{today_ - timedelta(days=30):%d/%m/%Y}",
                                     "y_Data": f"{today_:%d/%m/%Y}", "export": "csv"})
        try:
            lists[key] = parse_csv(s.get(page + query, timeout=180))
        except Exception as error:  # noqa: BLE001
            issues[key] = f"{type(error).__name__}: {str(error)[:80]}"
    if describe_only:
        describe(lists)
        # formato alternativo da data (ISO) para confirmar a pesquisa do histórico
        page = LISTS["historico"]
        alt = "?" + urlencode({"cmd": "search", "t": page.replace("list.asp", ""), "z_Data": "BETWEEN",
                               "x_Data": f"{today_ - timedelta(days=365):%Y/%m/%d}", "y_Data": f"{today_:%Y/%m/%d}",
                               "export": "csv"})
        b, rows = parse_csv(s.get(page + alt, timeout=180))
        print(f"[historico 365 d, data AAAA/MM/DD] {len(rows)} linhas")
        alt2 = alt.replace("%2F", "-")
        b, rows = parse_csv(s.get(page + alt2.replace(f"{today_:%Y-%m-%d}", f"{today_:%Y-%m-%d}"), timeout=180))
        print(f"[historico 365 d, data AAAA-MM-DD] {len(rows)} linhas")
        alt3 = "?" + urlencode({"cmd": "search", "t": page.replace("list.asp", ""), "z_Data": "BETWEEN",
                                "x_Data": f"{today_ - timedelta(days=365):%d/%m/%Y}", "y_Data": f"{today_:%d/%m/%Y}",
                                "export": "csv"})
        b, rows = parse_csv(s.get(page + alt3, timeout=180))
        print(f"[historico 365 d, data DD/MM/AAAA] {len(rows)} linhas")
        if rows:
            describe({"historico365": (b, rows)})
        return None
    now = datetime.now(UTC)
    today = now.date().isoformat()
    banner = " ".join(b for b, _ in lists.values())
    ativos = lists.get("ativos", ("", []))[1]
    pend = lists.get("pendentes", ("", []))[1]
    hist = lists.get("historico", ("", []))[1]
    maq = lists.get("maquinas", ("", []))[1]
    report = {
        "gerado_em": now.isoformat(timespec="seconds"), "fonte": "ICNF · plataforma de queimas e queimadas (conta municipal)",
        "nota": "Dados agregados sem dados pessoais.", "issues": issues,
        "resumo": banner_counts(banner),
        "ativos": aggregate(ativos), "pendentes": aggregate(pend), "maquinas": aggregate(maq),
        "historico_30d": {d: v for d, v in aggregate(hist).items()
                          if d != "sem data" and d >= (now.date() - timedelta(days=30)).isoformat()},
        "totais": {"ativos": len(ativos), "pendentes": len(pend), "maquinas": len(maq), "historico": len(hist)},
    }
    # alertas: novos pendentes e pedidos (ativos) para dias com perigo Muito elevado/Máximo
    prev = previous or {}
    alerts = []
    p_now, p_before = len(pend), (prev.get("totais") or {}).get("pendentes", 0)
    if p_now > p_before:
        alerts.append(f"{p_now - p_before} novo(s) pedido(s) com decisão pendente (total {p_now}).")
    for d, v in report["ativos"].items():
        if d >= today and v["perigo_alto"]:
            seen = ((prev.get("ativos") or {}).get(d) or {}).get("perigo_alto", 0)
            if v["perigo_alto"] > seen:
                alerts.append(f"{d}: {v['perigo_alto']} pedido(s) para dia com perigo Muito elevado/Máximo — verificar.")
    report["alertas"] = alerts
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--previous")
    ap.add_argument("--output")
    ap.add_argument("--describe", action="store_true")
    a = ap.parse_args()
    prev = None
    if a.previous and Path(a.previous).exists():
        try:
            prev = json.loads(Path(a.previous).read_text(encoding="utf-8"))
        except ValueError:
            prev = None
    rep = run(prev, a.describe)
    if rep and a.output:
        Path(a.output).write_text(json.dumps(rep, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"Queimas: totais {rep['totais']} · resumo {rep['resumo']} · alertas {len(rep['alertas'])} · falhas {list(rep['issues'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
