"""Séries horárias para os meteogramas (de -24 h a +168 h) em Óbidos.

Uma série por parâmetro dos avisos IPMA (ver params.SERIES): rajada, vento médio, chuva em 1 e 6 h,
CAPE (trovoada), temperatura, visibilidade (nevoeiro), neve em 24 h, potência e altura das ondas.

- Determinísticos: uma linha por modelo.
- Ensembles (ECMWF ENS + NOAA GEFS, membros agrupados): percentis 10, 50 e 90, máximo e mínimo.
- Probabilidade horária de atingir cada limiar IPMA, por ensemble (rajada, chuva em 6 h, neve).
"""
import statistics
from datetime import timedelta

import params

H = timedelta(hours=1)


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = q * (len(xs) - 1)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def r1(x):
    return None if x is None else round(x, 1)


def build(loaded, sources, now, n_expected):
    """loaded: {fonte: {variável: {membro: {t: v}}}}"""
    start = now.replace(minute=0, second=0, microsecond=0) - 24 * H
    times = [start + i * H for i in range(24 + 169)]
    out = {"times": [t.isoformat() for t in times], "now": now.isoformat(), "deterministic": {},
           "ensemble": {}, "probability": {},
           "limits": {k: list(m["thr"]) for k, m in params.METRICS.items() if m.get("thr")}}
    pools = {}
    before = []  # chuva nas 24 h antes do início da janela (para a chuva antecedente de 48 h nos eventos)
    for name, data in loaded.items():
        ensemble = sources[name][2]
        pr = [m for m in (data.get("precipitation") or {}).values() if m]
        if pr and not ensemble:
            vals = [pr[0].get(start - k * H) for k in range(1, 25)]
            if sum(v is not None for v in vals) >= 20:
                before.append(sum(v or 0 for v in vals))
        feels = [m for m in (data.get("apparent_temperature") or {}).values() if m]
        if feels and not ensemble:  # sensação térmica (Open-Meteo, Steadman: vento, humidade e radiação)
            vals = [feels[0].get(t) for t in times]
            if any(v is not None for v in vals):
                out["deterministic"].setdefault(name, {})["Sensação"] = [None if v is None else round(v, 1) for v in vals]
        direction = [m for m in (data.get("wind_direction_10m") or {}).values() if m]
        if direction and not ensemble:  # direção do vento (graus, de onde sopra) — só modelos determinísticos
            vals = [direction[0].get(t) for t in times]
            if any(v is not None for v in vals):
                out["deterministic"].setdefault(name, {})["Direção"] = [None if v is None else round(v) for v in vals]
        for key, _, _, var, transform, _, _ in params.SERIES:
            members = [m for m in (data.get(var) or {}).values() if m]
            if not members:
                continue
            if not ensemble:
                values = [r1(params.series_value(members[0], t, transform)) for t in times]
                if any(v is not None for v in values):
                    out["deterministic"].setdefault(name, {})[key] = values
                continue
            series = [{t: params.series_value(m, t, transform) for t in times} for m in members]
            pools.setdefault(key, []).extend(series)
            metric = params.PROB_SERIES.get(key)
            if not metric:
                continue
            prob = []
            for t in times:
                vals = [m[t] for m in series if m.get(t) is not None]
                if len(vals) < 0.8 * n_expected[name]:
                    prob.append(None)
                    continue
                n = len(vals)
                prob.append([round(sum(params.level(metric, v) >= k for v in vals) / n, 3) for k in (1, 2, 3)])
            out["probability"].setdefault(name, {})[key] = prob
    rain = pools.get("Chuva 1h") or []
    if rain:  # probabilidade de chuva por hora: fração de membros dos ensembles com ≥ 0,2 e ≥ 1 mm/h
        prob = {"0.2": [], "1": []}
        for t in times:
            vals = [m[t] for m in rain if m.get(t) is not None]
            ok = len(vals) >= 0.5 * len(rain)
            for thr in prob:
                prob[thr].append(round(sum(v >= float(thr) for v in vals) / len(vals), 2) if ok else None)
        out["rain_probability"] = prob
    for key, members in pools.items():
        band = {"p10": [], "p50": [], "p90": [], "max": [], "min": []}
        for t in times:
            vals = [m[t] for m in members if m.get(t) is not None]
            ok = len(vals) >= 0.5 * len(members)
            band["p10"].append(r1(pct(vals, 0.1)) if ok else None)
            band["p50"].append(r1(statistics.median(vals)) if ok else None)
            band["p90"].append(r1(pct(vals, 0.9)) if ok else None)
            band["max"].append(r1(max(vals)) if ok else None)
            band["min"].append(r1(min(vals)) if ok else None)
        out["ensemble"][key] = band
    if before:
        out["rain_before_24h"] = round(statistics.median(before), 1)
    return out
