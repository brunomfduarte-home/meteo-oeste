"""Comparação da previsão com eventos extremos passados (events.json).

A comparação é indicativa: os valores de referência foram medidos em estações expostas
(p. ex. Cabo Carvoeiro), enquanto a previsão é para o ponto de Óbidos.
"""
import json
from pathlib import Path

PATH = Path(__file__).with_name("events.json")


def load():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))["eventos"]
    except (OSError, ValueError, KeyError):
        return []


def compare(risk_report, catalog=None):
    """Para cada parâmetro em risco, ordena os eventos do mesmo parâmetro pela proximidade
    entre o valor de referência e o cenário mais gravoso previsto."""
    catalog = load() if catalog is None else catalog
    out = {}
    for item in (risk_report or {}).get("items", []):
        worst = (item.get("worst") or {}).get("value")
        metric = item.get("metric")
        family = "Chuva" if metric and metric.startswith("Chuva") else metric
        matches = []
        for e in catalog:
            efam = "Chuva" if e["parametro"].startswith("Chuva") else e["parametro"]
            if efam != family:
                continue
            ref = (e.get("referencia") or {}).get("valor")
            ratio = round(worst / ref, 2) if worst and ref else None
            matches.append({"id": e["id"], "nome": e["nome"], "inicio": e["inicio"], "ratio": ratio})
        matches.sort(key=lambda x: abs(1 - x["ratio"]) if x["ratio"] else 9)
        out[metric] = matches
    return out


def phrase(match):
    r = match.get("ratio")
    if r is None:
        return f"{match['nome']} ({match['inicio'][:7]}): sem valor de referência comparável"
    if r >= 0.9:
        how = "da mesma ordem ou acima"
    elif r >= 0.7:
        how = "abaixo, mas na mesma classe"
    else:
        how = "bastante abaixo"
    return f"{match['nome']} ({match['inicio'][:7]}): cenário mais gravoso {how} ({r:.0%} do valor registado)"
