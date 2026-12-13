"""Séries horárias para os meteogramas (de -24 h a +168 h) em Óbidos.

- Determinísticos: rajada, chuva em 1 h e chuva acumulada nas 6 h anteriores.
- Ensembles (ECMWF ENS + NOAA GEFS, membros agrupados): percentis 10, 50 e 90 e máximo.
- Probabilidade horária de atingir cada limiar IPMA, por ensemble.
"""
import statistics
from datetime import timedelta

H = timedelta(hours=1)


def rolling6(values, t):
    xs = [values.get(t - i * H) for i in range(6)]
    return None if any(x is None for x in xs) else sum(xs)


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = q * (len(xs) - 1)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def r1(x):
    return None if x is None else round(x, 1)


def build(loaded, sources, limits, now, n_expected):
    """loaded: {fonte: {"precipitation": {membro: {t: v}}, "wind_gusts_10m": {...}}}"""
    start = now.replace(minute=0, second=0, microsecond=0) - 24 * H
    times = [start + i * H for i in range(24 + 169)]
    out = {"times": [t.isoformat() for t in times], "now": now.isoformat(), "deterministic": {},
           "ensemble": {}, "probability": {}, "limits": {k: list(v[1:]) for k, v in limits.items()}}
    for name, data in loaded.items():
        if sources[name][2]:
            continue
        gust = data["wind_gusts_10m"].get(0, {})
        rain = data["precipitation"].get(0, {})
        if not gust and not rain:
            continue
        out["deterministic"][name] = {
            "Rajada": [r1(gust.get(t)) for t in times],
            "Chuva 1h": [r1(rain.get(t)) for t in times],
            "Chuva 6h": [r1(rolling6(rain, t)) for t in times],
        }
    pools = {"Rajada": [], "Chuva 1h": [], "Chuva 6h": []}
    for name, data in loaded.items():
        if not sources[name][2]:
            continue
        gusts = list(data["wind_gusts_10m"].values())
        rains = list(data["precipitation"].values())
        pools["Rajada"] += gusts
        pools["Chuva 1h"] += rains
        pools["Chuva 6h"] += [{t: rolling6(m, t) for t in times} for m in rains]
        prob = {}
        for metric, members in (("Rajada", gusts), ("Chuva 6h", [{t: rolling6(m, t) for t in times} for m in rains])):
            yellow, orange, red = limits[metric][1:]
            series = []
            for t in times:
                vals = [m.get(t) for m in members if m.get(t) is not None]
                if len(vals) < 0.8 * n_expected[name]:
                    series.append(None)
                    continue
                n = len(vals)
                series.append([round(sum(v >= yellow for v in vals) / n, 3),
                               round(sum(v >= orange for v in vals) / n, 3),
                               round(sum(v > red for v in vals) / n, 3)])
            prob[metric] = series
        out["probability"][name] = prob
    for metric, members in pools.items():
        if not members:
            continue
        band = {"p10": [], "p50": [], "p90": [], "max": []}
        for t in times:
            vals = [m.get(t) for m in members if m.get(t) is not None]
            ok = len(vals) >= 0.5 * len(members)
            band["p10"].append(r1(pct(vals, 0.1)) if ok else None)
            band["p50"].append(r1(statistics.median(vals)) if ok else None)
            band["p90"].append(r1(pct(vals, 0.9)) if ok else None)
            band["max"].append(r1(max(vals)) if ok else None)
        out["ensemble"][metric] = band
    return out
