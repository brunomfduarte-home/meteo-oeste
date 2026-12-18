"""Valores diários (provável / gravoso) a partir do meteograma — sem dependências pesadas.

Usado pelo relatório PDF (report.py) e pelo feed da plataforma (feed.py).
"""
import statistics
from datetime import datetime, timedelta, timezone

import params

LISBON = params.LISBON
DAYS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MODELS = ("ECMWF", "GFS", "ICON", "Météo-France")


def _t(x):
    t = datetime.fromisoformat(x)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)



def daily(report, now=None, ndays=3):
    """Valores por dia local (hoje a partir de agora, amanhã, ...), para ndays dias."""
    mg = report.get("meteogram") or {}
    if not mg.get("times"):
        return []
    now = now or datetime.now(timezone.utc)
    times = [_t(x) for x in mg["times"]]
    det = mg.get("deterministic") or {}
    ens = mg.get("ensemble") or {}
    today = now.astimezone(LISBON).date()
    out = []
    for d in range(ndays):
        day = today + timedelta(days=d)
        idx = [i for i, t in enumerate(times) if t.astimezone(LISBON).date() == day and t >= now - timedelta(hours=1)]
        if not idx:
            continue

        def per_model(key, fn, skip=()):
            vals = {}
            for name in MODELS:
                if name in skip:
                    continue
                s = (det.get(name) or {}).get(key)
                xs = [s[i] for i in idx if s and s[i] is not None] if s else []
                if len(xs) >= 0.8 * len(idx):
                    vals[name] = fn(xs)
            return vals

        def band(key, field, fn):
            s = (ens.get(key) or {}).get(field)
            xs = [s[i] for i in idx if s and s[i] is not None] if s else []
            return fn(xs) if xs else None

        def summary(models, ens_likely=None, ens_worst=None, low=False):
            vals = list(models.values()) + ([ens_likely] if ens_likely is not None else [])
            if not vals:
                return None, None
            likely = statistics.median(vals)
            worst_c = list(models.values()) + ([ens_worst] if ens_worst is not None else [])
            worst = (min if low else max)(worst_c) if worst_c else None
            return likely, worst

        rain_day = summary(per_model("Chuva 1h", sum, skip=("ECMWF",)) or per_model("Chuva 1h", sum))
        rain1 = summary(per_model("Chuva 1h", max, skip=("ECMWF",)))
        rain6 = summary(per_model("Chuva 6h", max), band("Chuva 6h", "p50", max), band("Chuva 6h", "p90", max))
        wind = summary(per_model("Vento médio", max), band("Vento médio", "p50", max), band("Vento médio", "p90", max))
        gust = summary(per_model("Rajada", max), band("Rajada", "p50", max), band("Rajada", "p90", max))
        tmax = summary(per_model("Temperatura", max), band("Temperatura", "p50", max), band("Temperatura", "p90", max))
        tmin = summary(per_model("Temperatura", min), band("Temperatura", "p50", min), band("Temperatura", "p10", min),
                       low=True)
        # trovoada: modelos com CAPE ≥ 400 J/kg em hora com chuva ≥ 1 mm ou rajada ≥ 50 km/h
        storm = 0
        for name in MODELS:
            s = det.get(name) or {}
            cape, rain, g = s.get("CAPE"), s.get("Chuva 1h"), s.get("Rajada")
            if cape and any((cape[i] or 0) >= params.CAPE_MIN and (((rain or [0] * len(times))[i] or 0) >= 1
                                                                   or ((g or [0] * len(times))[i] or 0) >= 50)
                            for i in idx):
                storm += 1
        cape_max = max((v for v in per_model("CAPE", max).values()), default=None)
        label = "Hoje" if d == 0 else "Amanhã" if d == 1 else DAYS_PT[day.weekday()].capitalize()
        spread = (gust[1] - gust[0]) if gust[0] is not None and gust[1] is not None else None
        n_src = len(per_model("Rajada", max)) + (1 if band("Rajada", "p50", max) is not None else 0)
        conf = "alta" if d <= 2 else "média" if d <= 4 else "baixa"
        if spread is not None and spread > 25 and conf != "baixa":
            conf = "média" if conf == "alta" else "baixa"
        if n_src < 2:
            conf = "baixa"
        out.append({"label": label, "date": day, "from_now": d == 0, "rain_day": rain_day, "rain1": rain1,
                    "confidence": conf,
                    "rain6": rain6, "wind": wind, "gust": gust, "tmax": tmax, "tmin": tmin,
                    "storm": storm, "cape": cape_max})
    return out
