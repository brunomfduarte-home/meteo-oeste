"""Envia alertas (ntfy e/ou Telegram) a partir do snapshot, só quando há alterações.

Corre no GitHub Actions depois de o snapshot ser guardado. As alterações já são calculadas
face à execução anterior, por isso cada alteração é enviada uma única vez.
Configuração por secrets: SMPC_NTFY_TOPIC (e opcionalmente SMPC_NTFY_SERVER, SMPC_NTFY_TOKEN),
SMPC_TELEGRAM_TOKEN e SMPC_TELEGRAM_CHAT. Sem secrets configurados, não envia nada.
"""
import json
import os
import sys
from urllib.request import Request, urlopen

import events
import official
from smpc_meteo import local

FAILURE_ALERT_AT = 3
WARN_URL = "https://www.ipma.pt/pt/otempo/prev-sam/"


def build(report):
    alerts = list(report.get("alerts", []))  # risco ≥ Amarelo até 72 h (cada subida uma vez) e fim do Laranja+
    lines = list(alerts)
    for source, count in sorted(report.get("consecutive_failures", {}).items()):
        if count == FAILURE_ALERT_AT:
            lines.append(f"Monitor: {source} sem dados há {count} execuções seguidas.")
    if not lines:
        return None
    severe = [i for i in (report.get("risk") or {}).get("items", []) if i.get("level", 0) >= 2]
    top_level = max((i["level"] for i in severe), default=0) if alerts else 0
    priority = 5 if top_level >= 3 else 4 if top_level == 2 else 3
    body = [f"Reanálise: {local(report['generatedAt'])}", *lines]
    if alerts and severe:
        comps = events.compare(report["risk"])
        for item in severe:
            best = (comps.get(item["metric"]) or [None])[0]
            if best:
                body.append(f"Referência histórica ({item['metric']}): {events.phrase(best)}")
        storm = report.get("storm") or {}
        sc = storm.get("scenarios") or []
        if sc and sc[0]["scenario"] != "Sem depressão relevante":
            top = sc[0]
            body.append(f"Trajetória mais provável: {top['scenario'].lower()} ({top['share']:.0%} dos membros), "
                        f"máxima aproximação ~{local(top['t_median'])}, ~{top['p_median']:g} hPa")
            alt = [f"{s['scenario'].lower()} ({s['share']:.0%})" for s in sc[1:3]]
            if alt:
                body.append("Alternativas: " + "; ".join(alt))
    body.append("Validar antes de difundir. Avisos oficiais: " + WARN_URL)
    if os.getenv("SMPC_APP_URL"):
        body.append("Painel: " + os.environ["SMPC_APP_URL"])
    return "SMPC Óbidos · Meteorologia", "\n".join(x for x in body if x), priority


def post(url, data, headers):
    with urlopen(Request(url, data=data, headers=headers, method="POST"), timeout=20) as r:
        if r.status >= 300:
            raise OSError(f"HTTP {r.status}")


def ntfy(topic, title, body, priority, tags=None, click=None):
    """Publica no ntfy em JSON (tudo em UTF-8).

    Os cabeçalhos HTTP (Title, Tags…) são enviados em latin-1 pelo Python e o ntfy lê-os como
    UTF-8, pelo que "Ó", "·" ou "—" apareciam como "?" no telemóvel. Em JSON não há esse problema.
    """
    server = (os.getenv("SMPC_NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    payload = {"topic": topic, "title": title, "message": body, "priority": int(priority)}
    if tags:
        payload["tags"] = list(tags)
    if click:
        payload["click"] = click
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if os.getenv("SMPC_NTFY_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['SMPC_NTFY_TOKEN']}"
    post(server + "/", json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers)


def public(report):
    """Canal público (Telegram e/ou tópico ntfy público): avisos IPMA bilingues, sem repetição."""
    items = report.get("public_items") or []
    if not items:
        return [], []
    title, body, priority = official.message(items)
    sent, failed = [], []
    token, chat = os.getenv("SMPC_PUBLIC_TELEGRAM_TOKEN", ""), os.getenv("SMPC_PUBLIC_TELEGRAM_CHAT", "")
    if token and chat:
        try:
            post(f"https://api.telegram.org/bot{token}/sendMessage",
                 json.dumps({"chat_id": chat, "text": body, "disable_web_page_preview": False}).encode("utf-8"),
                 {"Content-Type": "application/json"})
            sent.append("Telegram público")
        except Exception as error:
            failed.append(f"Telegram público: {type(error).__name__}")
    topic = os.getenv("SMPC_NTFY_PUBLIC_TOPIC", "").strip()
    if topic:
        try:
            ntfy(topic, "Avisos meteorológicos · Óbidos", body, priority, click=official.TIMELINE)
            sent.append("ntfy público")
        except Exception as error:
            failed.append(f"ntfy público: {error}")
    return sent, failed


def main(path):
    report = json.load(open(path, encoding="utf-8"))
    psent, pfailed = public(report)
    if psent or pfailed:
        print(f"Público: {', '.join(psent) or 'nenhum'}")
        if pfailed:
            print("Falhas no público: " + "; ".join(pfailed), file=sys.stderr)
    message = build(report)
    if os.getenv("SMPC_TEST_ALERT") == "true":
        message = ("SMPC Óbidos · Teste de alertas",
                   f"Alerta de teste. A ligação GitHub → telemóvel está a funcionar.\n"
                   f"Reanálise: {local(report['generatedAt'])}", 3)
    if not message:
        print("Sem alterações para notificar (técnicos).")
        return 1 if pfailed else 0
    title, body, priority = message
    sent, failed = [], []
    topic = os.getenv("SMPC_NTFY_TOPIC", "").strip()
    if topic:
        try:
            ntfy(topic, title, body, priority, tags=["warning"], click=os.getenv("SMPC_APP_URL") or None)
            sent.append("ntfy")
        except Exception as error:
            failed.append(f"ntfy: {error}")
    token, chat = os.getenv("SMPC_TELEGRAM_TOKEN", ""), os.getenv("SMPC_TELEGRAM_CHAT", "")
    if token and chat:
        try:
            post(f"https://api.telegram.org/bot{token}/sendMessage",
                 json.dumps({"chat_id": chat, "text": f"{title}\n\n{body}"}).encode("utf-8"),
                 {"Content-Type": "application/json"})
            sent.append("Telegram")
        except Exception as error:
            failed.append(f"Telegram: {type(error).__name__}")
    print(f"Enviado: {', '.join(sent) or 'nenhum canal configurado'}")
    if not sent and not failed and os.getenv("SMPC_TEST_ALERT") == "true":
        print("Teste pedido mas nenhum canal está configurado (falta o segredo SMPC_NTFY_TOPIC).", file=sys.stderr)
        return 1
    if failed or pfailed:
        print("Falhas: " + "; ".join(failed + pfailed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
