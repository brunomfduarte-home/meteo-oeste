"""Alertas sobre pedidos de queimas (ntfy / Telegram técnicos). Sem dados pessoais."""
import json
import os
import sys

from notify import ntfy, post

URL = os.getenv("SMPC_FOGO_URL") or "https://perigo-incendio-smpc-obidos.streamlit.app/"


def main(path):
    rep = json.load(open(path, encoding="utf-8"))
    lines = rep.get("alertas") or []
    if not lines:
        print("Sem alterações nos pedidos de queimas.")
        return 0
    title = "SMPC Óbidos · Pedidos de queimas"
    body = "\n".join(lines + [f"Painel: {URL}"])
    topic = os.getenv("SMPC_NTFY_TOPIC", "").strip()
    if topic:
        try:
            ntfy(topic, title, body, 3, tags=["fire"], click=URL)
        except Exception as error:  # noqa: BLE001
            print(f"::warning::ntfy: {error}")
    token, chat = os.getenv("SMPC_TELEGRAM_TOKEN", ""), os.getenv("SMPC_TELEGRAM_CHAT", "")
    if token and chat:
        try:
            post(f"https://api.telegram.org/bot{token}/sendMessage",
                 json.dumps({"chat_id": chat, "text": f"🪵 {title}\n\n{body}"}).encode("utf-8"),
                 {"Content-Type": "application/json"})
        except Exception as error:  # noqa: BLE001
            print(f"::warning::Telegram: {type(error).__name__}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
