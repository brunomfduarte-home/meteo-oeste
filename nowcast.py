"""Nowcast: as previsões estão a verificar-se?

Compara, nas últimas 6 h, o observado na estação IPMA de referência (a mais próxima com dados) com o
previsto para as mesmas horas: mediana dos ensembles e cada modelo determinístico. Para cada parâmetro
dá o estado: «a verificar-se», «acima do previsto» ou «abaixo do previsto», e se o observado está
dentro do intervalo dos ensembles (80 % dos membros).

Sem observação aberta no IPMA: rajadas, visibilidade, CAPE/descargas elétricas e ondas. Nesses casos o
quadro indica onde confirmar (descargas elétricas IPMA, boias do Instituto Hidrográfico).
"""
from datetime import datetime, timedelta, timezone

H = timedelta(hours=1)
WINDOW = 6
# série do meteograma, campo observado, agregação, tolerância absoluta, tolerância relativa, parâmetros ligados
CHECKS = [
    ("Vento médio", "wind", "mean", 5, 0.25, ("Vento médio", "Rajada")),
    ("Chuva 1h", "rain", "sum", 2, 0.3, ("Chuva 1h", "Chuva 6h", "Trovoada")),
    ("Temperatura", "temp", "mean", 1.5, 0, ("Tempo Quente", "Tempo Frio")),
]
LABELS = {"Vento médio": ("Vento médio", "km/h"), "Chuva 1h": ("Precipitação (soma 6 h)", "mm"),
          "Temperatura": ("Temperatura", "°C")}
NO_OBS = [
    ("Rajada", "O IPMA não publica rajadas observadas: use o vento médio observado como indicador."),
    ("Trovoada", "Confirmar descargas elétricas no IPMA (últimas 24 h, de 10 em 10 min) e no radar."),
    ("Nevoeiro", "Sem visibilidade observada na API aberta: confirmar em câmaras e no terreno."),
    ("Agitação Marítima", "Confirmar nas boias MONICAN do Instituto Hidrográfico (canhão da Nazaré) e no marégrafo de Peniche."),
]
LINKS = {"Trovoada": "https://www.ipma.pt/pt/otempo/obs.dea/",
         "Agitação Marítima": "https://monican.hidrografico.pt/"}


def _t(x):
    t = datetime.fromisoformat(x)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _agg(vals, how):
    if not vals:
        return None
    return round(sum(vals) / len(vals), 1) if how == "mean" else round(sum(vals), 1)


def verify(observed, mg, now=None):
    hist = (observed or {}).get("history") or {}
    rows = hist.get("rows") or []
    if not rows or not mg:
        return None
    times = [_t(t) for t in mg["times"]]
    index = {t: i for i, t in enumerate(times)}
    obs = {_t(r["t"]): r for r in rows}
    last = max(obs)
    hours = [last - i * H for i in range(WINDOW)]
    out = []
    for key, field, how, tol_abs, tol_rel, linked in CHECKS:
        pairs = [h for h in hours if h in index and obs.get(h, {}).get(field) is not None]
        if len(pairs) < WINDOW // 2:
            continue
        o = _agg([obs[h][field] for h in pairs], how)
        band = (mg.get("ensemble") or {}).get(key) or {}
        med = [band["p50"][index[h]] for h in pairs if band.get("p50") and band["p50"][index[h]] is not None]
        p10 = [band["p10"][index[h]] for h in pairs if band.get("p10") and band["p10"][index[h]] is not None]
        p90 = [band["p90"][index[h]] for h in pairs if band.get("p90") and band["p90"][index[h]] is not None]
        models = {}
        for name, series in (mg.get("deterministic") or {}).items():
            vals = [series[key][index[h]] for h in pairs if series.get(key) and series[key][index[h]] is not None]
            if len(vals) == len(pairs):
                models[name] = _agg(vals, how)
        ref = _agg(med, how) if len(med) == len(pairs) else (
            round(sorted(models.values())[len(models) // 2], 1) if models else None)
        if ref is None:
            continue
        diff = round(o - ref, 1)
        tol = max(tol_abs, tol_rel * abs(ref))
        status = "a verificar-se" if abs(diff) <= tol else "acima do previsto" if diff > 0 else "abaixo do previsto"
        inside = None
        if len(p10) == len(pairs) and len(p90) == len(pairs):
            lo, hi = _agg(p10, how), _agg(p90, how)
            inside = lo <= o <= hi
        best = min(models.items(), key=lambda kv: abs(kv[1] - o))[0] if len(models) >= 2 else None
        label, unit = LABELS[key]
        icon = "✅" if status == "a verificar-se" else "🔺" if diff > 0 else "🔻"
        text = (f"{icon} {label}: observado {o:g} {unit} vs previsto {ref:g} {unit} "
                f"({'+' if diff > 0 else ''}{diff:g}) · {status}")
        out.append({"key": key, "label": label, "unit": unit, "linked": list(linked),
                    "observed": o, "forecast": ref, "diff": diff, "status": status, "inside": inside,
                    "models": models, "closest": best, "hours": len(pairs), "text": text})
    return {"station": hist.get("station"), "from": hours[-1].isoformat(), "to": last.isoformat(),
            "window_h": WINDOW, "items": out,
            "missing": [{"metric": k, "note": n, "link": LINKS.get(k)} for k, n in NO_OBS]}


def attach(risk_report, check):
    """Junta o estado da verificação a cada parâmetro da avaliação de risco."""
    if not risk_report or not check:
        return
    by = {m: c for c in check["items"] for m in c["linked"]}
    for item in risk_report.get("items", []):
        c = by.get(item.get("metric"))
        if c:
            item["verification"] = {"status": c["status"], "text": c["text"], "inside": c["inside"]}
