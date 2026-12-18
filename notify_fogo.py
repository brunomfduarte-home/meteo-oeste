"""Alertas de perigo de incêndio rural (ntfy / Telegram técnicos), só quando há subidas novas.

Usa os mesmos segredos do painel meteorológico (SMPC_NTFY_TOPIC, SMPC_TELEGRAM_TOKEN/CHAT).
Uso: python notify_fogo.py fogo.json
"""
import json
import os
import sys

from notify import ntfy, post
from smpc_meteo import local

FIRE_APP_URL = os.getenv("SMPC_FOGO_URL") or "https://perigo-incendio-smpc-obidos.streamlit.app/"


def main(path):
    report = json.load(open(path, encoding="utf-8"))
    lines = report.get("alerts") or []
    if os.getenv("SMPC_TEST_ALERT") == "true":
        lines = ["Alerta de teste do perigo de incêndio rural."]
    if not lines:
        print("Sem alterações para notificar.")
        return 0
    top = max((d.get("rcm") or 0 for d in report.get("daily", [])[:3]), default=0)
    title = "SMPC Óbidos · Perigo de incêndio rural"
    body = "\n".join([f"Análise: {local(report['generatedAt'])}", *lines, f"Painel: {FIRE_APP_URL}"])
    sent, failed = [], []
    topic = os.getenv("SMPC_NTFY_TOPIC", "").strip()
    if topic:
        try:
            ntfy(topic, title, body, 5 if top >= 5 else 4, tags=["fire"], click=FIRE_APP_URL)
            sent.append("ntfy")
        except Exception as error:  # noqa: BLE001
            failed.append(f"ntfy: {error}")
    token, chat = os.getenv("SMPC_TELEGRAM_TOKEN", ""), os.getenv("SMPC_TELEGRAM_CHAT", "")
    if token and chat:
        try:
            post(f"https://api.telegram.org/bot{token}/sendMessage",
                 json.dumps({"chat_id": chat, "text": f"🔥 {title}\n\n{body}"}).encode("utf-8"),
                 {"Content-Type": "application/json"})
            sent.append("Telegram")
        except Exception as error:  # noqa: BLE001
            failed.append(f"Telegram: {type(error).__name__}")
    print(f"Enviado: {', '.join(sent) or 'nenhum canal configurado'}")
    if failed:
        print("::warning::Falhas: " + "; ".join(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
