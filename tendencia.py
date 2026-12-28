"""Avisos muito prováveis entre as 72 h e as 168 h (só cálculo: serve o painel, os relatórios e o bot).

Critério de certeza.py, dia a dia: os modelos têm de cumprir o critério do IPMA no mesmo dia e, nos parâmetros com
ensembles, a probabilidade em todo o prazo (extendedRows) também tem de ser ≥ 80 %; sem essa probabilidade, não entra.
A chuva em 1 h fica de fora: a grelha não resolve extremos de 1 h a este prazo.
"""
import statistics
from datetime import datetime, timedelta

import certeza
import params
from official import dt

H = timedelta(hours=1)
INICIO, FIM = 72, 168
# variável do modelo ← série do meteograma (mesmas unidades)
VARS = {"wind_gusts_10m": "Rajada", "precipitation": "Chuva 1h", "cape": "CAPE", "temperature_2m": "Temperatura",
        "visibility": "Visibilidade", "wave_power": "Potência das ondas"}


def _modelos(mg):
    """{modelo determinístico: {variável: {t: valor}}}"""
    times = [dt(t) for t in mg.get("times") or []]
    serie = lambda vs: {t: v for t, v in zip(times, vs) if isinstance(v, (int, float))}
    return {nome: {**{var: serie(m[k]) for var, k in VARS.items() if m.get(k)},
                   "_neve24": serie(m.get("Neve 24h") or []), "_ondas": serie(m.get("Ondas") or [])}
            for nome, m in (mg.get("deterministic") or {}).items()}


def _pico(metric, modelo, a, b):
    if metric == "Neve":  # o meteograma já traz o acumulado de 24 h
        return max(((v, t - 24 * H, t) for t, v in modelo.get("_neve24", {}).items() if a < t <= b), default=None)
    if not any(a < t <= b for t in modelo.get(params.METRICS[metric]["var"]) or {}):
        return None
    return params.peak(metric, modelo, a, b)


def _horas(metric, modelo, a, b, k):
    """(início, fim) das horas do dia em que o modelo atinge o nível k."""
    if params.METRICS[metric]["kind"] not in ("max", "trov"):
        _, i, f = _pico(metric, modelo, a, b)
        return i, f
    hs = [(i, f) for v, i, f in params.windows(metric, modelo, a, b) if params.level(metric, v) >= k]
    return min(i for i, _ in hs), max(f for _, f in hs)


def _prob(report, metric, k):
    """Probabilidade média dos ensembles de atingir o nível k das 72 h às 168 h, ou None se não houver dados."""
    ps = [r["probability"].get(params.LEVELS[k], 0) / r["n"] for r in report.get("extendedRows") or []
          if r.get("metric") == metric and r.get("probability") and r.get("n")]
    return sum(ps) / len(ps) if ps else None


def calcular(report, now):
    """[{metric, phenomenon, level, value, unit, height?, from, to, agree, total, probability}], por data."""
    modelos = _modelos(report.get("meteogram") or {})
    hora = now.replace(minute=0, second=0, microsecond=0)
    ini, fim = hora + INICIO * H, hora + FIM * H
    certos = {i["metric"]: certeza.nivel(i) for i in (report.get("risk") or {}).get("items", []) if "error" not in i}
    out = []
    for metric, m in params.METRICS.items():
        if not m.get("thr") or metric == "Chuva 1h":
            continue
        probs = {k: _prob(report, metric, k) for k in (1, 2, 3)}
        if m["ens"] and probs[1] is None:
            continue
        dura = 48 * H if m["kind"] in ("tmax2", "tmin2") else fim - ini if m["kind"] == "fog" else 24 * H
        dia, ultimo = ini.astimezone(params.LISBON).date(), None
        while True:
            t0 = datetime.combine(dia, datetime.min.time(), params.LISBON)
            a, b = max(ini, t0), min(fim, t0 + dura)
            if m["kind"] in ("tmax2", "tmin2") and t0 < ini:
                a, b = fim, fim  # só dias completos
            if t0 >= fim:
                break
            dia += timedelta(days=1)
            # nas janelas de 6 h e 24 h, o período pode ter começado no dia anterior
            folga = {"sum6": 6 * H, "sum24": 24 * H}.get(m["kind"], 0 * H)
            picos = {n: p for n, f in modelos.items() if a < b and (p := _pico(metric, f, a - folga, b))}
            niveis = [params.level(metric, p[0]) for p in picos.values()]
            lv = max((k for k in (1, 2, 3) if certeza.cumpre(probs[k] if m["ens"] else None, niveis, k)
                      and sum(x >= k for x in niveis) >= certeza.PROB * len(niveis)), default=0)
            if not lv:
                ultimo = None
                continue
            sim = {n: p for n, p in picos.items() if params.level(metric, p[0]) >= lv}
            horas = [_horas(metric, modelos[n], a - folga, b, lv) for n in sim]
            x = {"metric": metric, "phenomenon": m["phen"][0], "level": lv,
                 "value": round(statistics.median(p[0] for p in sim.values()), 1), "unit": m["unit"],
                 "from": min(h[0] for h in horas).isoformat(), "to": max(h[1] for h in horas).isoformat(),
                 "agree": len(sim), "total": len(picos), "probability": probs[lv] if m["ens"] else None}
            hs = [modelos[n]["_ondas"][p[2]] for n, p in sim.items() if p[2] in modelos[n]["_ondas"]]
            if metric == "Agitação Marítima" and hs:
                x["height"] = round(statistics.median(hs), 1)
            if ultimo and dt(x["from"]) - dt(ultimo["to"]) <= 12 * H:  # o mesmo episódio, com o dia mais grave
                pior = x if (x["level"], params.sign(metric) * x["value"]) > \
                    (ultimo["level"], params.sign(metric) * ultimo["value"]) else dict(ultimo)
                pior = {**pior, "from": min(x["from"], ultimo["from"], key=dt), "to": max(x["to"], ultimo["to"], key=dt)}
                ultimo.clear()
                ultimo.update(pior)
            else:
                ultimo = x
                out.append(x)
            if m["kind"] == "fog":
                break
    # o fim de um episódio já anunciado nas próximas 72 h não é um aviso novo
    out = [x for x in out if not (dt(x["from"]) <= ini and certos.get(x["metric"], 0) >= x["level"])]
    return sorted(out, key=lambda x: (dt(x["from"]), -x["level"]))
