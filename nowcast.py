"""Nowcast: as previsões estão a verificar-se?

Para cada estação IPMA usada no nowcast (as 2 mais próximas do litoral e as 2 mais próximas do
interior), compara as últimas 6 h observadas com o previsto PARA O LOCAL DA ESTAÇÃO pelos modelos
ECMWF, GFS e ICON (mediana dos três e cada modelo): vento médio, precipitação e temperatura.
Comparar com a previsão do ponto de Óbidos daria diferenças que são só litoral vs. interior.

Estado: «a verificar-se» (dentro da tolerância), «acima do previsto» ou «abaixo do previsto».

Sem observação na API aberta do IPMA: rajadas, visibilidade, descargas elétricas e ondas. O quadro
indica onde as confirmar.
"""
import statistics
from datetime import datetime, timedelta, timezone

H = timedelta(hours=1)
WINDOW = 6
# variável, agregação, tolerância absoluta, tolerância relativa, rótulo, unidade, parâmetros ligados
CHECKS = [
    ("wind", "mean", 5, 0.25, "Vento médio", "km/h", ("Vento médio", "Rajada")),
    ("rain", "sum", 2, 0.3, "Precipitação (soma 6 h)", "mm", ("Chuva 1h", "Chuva 6h", "Trovoada")),
    ("temp", "mean", 1.5, 0, "Temperatura", "°C", ("Tempo Quente", "Tempo Frio")),
]
PREFER_COAST = {"wind"}  # resumo: vento no litoral; chuva e temperatura na estação mais próxima
NO_OBS = [
    ("Rajada", "O IPMA não publica rajadas observadas: use o vento médio observado como indicador."),
    ("Trovoada", "Confirmar descargas elétricas no IPMA (últimas 24 h, de 10 em 10 min) e no radar."),
    ("Nevoeiro", "Sem visibilidade observada na API aberta: confirmar em câmaras e no terreno."),
    ("Agitação Marítima", "Confirmar nas boias MONICAN do Instituto Hidrográfico (canhão da Nazaré)."),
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


def _station(st):
    obs = {_t(r["t"]): r for r in st.get("rows", [])}
    if not obs:
        return []
    models = {name: {_t(t): v for t, v in m.items()} for name, m in (st.get("models") or {}).items()}
    last = max(obs)
    hours = [last - i * H for i in range(WINDOW)]
    out = []
    for field, how, tol_abs, tol_rel, label, unit, linked in CHECKS:
        ok = [h for h in hours if (obs.get(h) or {}).get(field) is not None]
        if len(ok) < WINDOW // 2:
            continue
        per_model = {}
        for name, m in models.items():
            vals = [(m.get(h) or {}).get(field) for h in ok]
            if all(v is not None for v in vals):
                per_model[name] = _agg(vals, how)
        if not per_model:
            continue
        o = _agg([obs[h][field] for h in ok], how)
        ref = round(statistics.median(per_model.values()), 1)
        diff = round(o - ref, 1)
        tol = max(tol_abs, tol_rel * abs(ref))
        status = "a verificar-se" if abs(diff) <= tol else "acima do previsto" if diff > 0 else "abaixo do previsto"
        lo, hi = min(per_model.values()), max(per_model.values())
        inside = (lo - tol <= o <= hi + tol) if len(per_model) >= 2 else None
        best = min(per_model.items(), key=lambda kv: abs(kv[1] - o))[0] if len(per_model) >= 2 else None
        icon = "✅" if status == "a verificar-se" else "🔺" if diff > 0 else "🔻"
        where = f"{st['name']}{' (litoral)' if st.get('coastal') else ''}"
        out.append({"field": field, "key": field, "label": label, "unit": unit, "linked": list(linked),
                    "station": st["name"], "coastal": bool(st.get("coastal")), "km": st.get("km"),
                    "observed": o, "forecast": ref, "diff": diff, "status": status, "inside": inside,
                    "models": per_model, "closest": best, "hours": len(ok),
                    "from": hours[-1].isoformat(), "to": last.isoformat(),
                    "text": (f"{icon} {label} em {where}: observado {o:g} {unit} vs previsto {ref:g} {unit} "
                             f"({'+' if diff > 0 else ''}{diff:g}) · {status}")})
    return out


def verify(observed, mg=None, now=None):
    stations = (observed or {}).get("nowcast_stations") or []
    if not stations:
        return None
    items = [c for st in stations for c in _station(st)]
    return {"window_h": WINDOW, "items": items,
            "stations": [{"name": s["name"], "km": s.get("km"), "coastal": s.get("coastal")} for s in stations],
            "station": " · ".join(s["name"] for s in stations),
            "from": min((c["from"] for c in items), default=None), "to": max((c["to"] for c in items), default=None),
            "missing": [{"metric": k, "note": n, "link": LINKS.get(k)} for k, n in NO_OBS]}


def pick(check, field):
    """Item de resumo para uma variável: vento no litoral, o resto na estação mais próxima."""
    cands = [c for c in (check or {}).get("items", []) if c.get("field") == field]
    if not cands:
        return None
    if field in PREFER_COAST and any(c["coastal"] for c in cands):
        cands = [c for c in cands if c["coastal"]]
    return min(cands, key=lambda c: c["km"] or 0)


def attach(risk_report, check):
    """Junta o estado da verificação a cada parâmetro da avaliação de risco."""
    if not risk_report or not check:
        return
    by = {}
    for field, *_ in CHECKS:
        c = pick(check, field)
        if c:
            for m in c["linked"]:
                by[m] = c
    for item in risk_report.get("items", []):
        c = by.get(item.get("metric"))
        if c:
            item["verification"] = {"status": c["status"], "text": c["text"], "inside": c["inside"],
                                    "station": c["station"]}
