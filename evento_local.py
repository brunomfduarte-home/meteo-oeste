"""Previsão para o local de um evento diferente do habitual (um ponto escolhido no mapa do painel).

Os avisos do IPMA são do distrito e a agitação marítima é a da costa: não mudam com o ponto. O resto
(vento, chuva, temperatura, trovoada) é pedido de novo aos mesmos modelos para as coordenadas do evento.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import meteogram
import risk
import smpc_meteo as sm

GEO = Path(__file__).with_name("data") / "regiao.geojson"
MODELOS = [n for n, (servico, _, _) in sm.SOURCES.items() if servico != "marine"]


def concelho():
    """Limite do concelho de Óbidos (GeoJSON)."""
    fs = json.loads(GEO.read_text(encoding="utf-8"))["features"]
    return next(f for f in fs if f["properties"]["tipo"] != "distrito" and f["properties"]["nome"] == "Óbidos")


def no_concelho(lat, lon):
    g = concelho()["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]

    def dentro(anel):
        d = False
        for (x1, y1, *_), (x2, y2, *_) in zip(anel, anel[1:] + anel[:1]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                d = not d
        return d
    return any(dentro(p[0]) and not any(dentro(b) for b in p[1:]) for p in polys)


def previsao(report, lat, lon, now=None):
    """Cópia da análise com a previsão do ponto. Falha se responderem menos de 2 modelos determinísticos:
    nunca se apresenta a previsão da vila como se fosse a do local escolhido."""
    now = now or datetime.now(timezone.utc)
    loaded = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for nome, f in {n: pool.submit(sm.load_model, n, lat, lon) for n in MODELOS}.items():
            try:
                loaded[nome] = f.result()
            except Exception:  # noqa: BLE001 - um modelo em falta não impede os restantes
                pass
    if sum(not sm.SOURCES[n][2] for n in loaded) < 2:
        raise ValueError("Previsão indisponível para este local")
    mg = meteogram.build(loaded, sm.SOURCES, now, sm.N_EXPECTED)
    # ondas: as da análise da costa, acertadas à hora de início desta (podem diferir uma hora)
    antes = report.get("meteogram") or {}
    pos = {sm.dt(t): k for k, t in enumerate(antes.get("times") or [])}
    idx = [pos.get(sm.dt(t)) for t in mg["times"]]
    for nome, (servico, _, _) in sm.SOURCES.items():
        if servico == "marine" and nome in (antes.get("deterministic") or {}):
            mg["deterministic"][nome] = {chave: [vs[k] if k is not None and k < len(vs) else None for k in idx]
                                         for chave, vs in antes["deterministic"][nome].items()}
    avaliado = risk.assess(sys.modules[sm.__name__], loaded, now, report.get("warnings"), None)
    mar = [i for i in (report.get("risk") or {}).get("items", []) if i["metric"] == "Agitação Marítima"]
    avaliado["items"] = [i for i in avaliado["items"] if i["metric"] != "Agitação Marítima"] + mar
    return {**report, "meteogram": mg, "risk": avaliado, "generatedAt": now.isoformat()}
