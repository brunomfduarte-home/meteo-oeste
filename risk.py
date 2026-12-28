"""Avaliação de risco a 0–72 h e regra de notificação.

Para cada parâmetro dos avisos IPMA (vento/rajada, chuva 1 h e 6 h, trovoada, neve, nevoeiro,
tempo quente, tempo frio, agitação marítima) e o vento médio (informativo), ver params.py:
- cenário mais provável (mediana dos picos dos membros dos ensembles);
- cenário mais gravoso plausível (percentil 90 dos picos, ou o pico determinístico mais alto);
- probabilidade de atingir cada nível (média dos ensembles ECMWF ENS e NOAA GEFS);
- concordância entre fontes: modelos determinísticos, ensembles, aviso IPMA e observações (nowcast).

É notificado o risco Amarelo ou superior previsto nas próximas 72 h, com probabilidade e grau de
concordância, uma vez por cada subida de nível. O fim do risco só é notificado quando desce de
Laranja ou superior.
"""
import math
import statistics
from datetime import timedelta

import params

H = timedelta(hours=1)
HORIZON = 72
NOTIFY_LEVEL = 1  # Amarelo ou superior (cada subida de nível é notificada uma vez)
END_LEVEL = 2     # fim do risco só é notificado quando desce de Laranja ou superior
PROB_MIN = {1: 0.5, 2: 0.3, 3: 0.2}  # probabilidade mínima nos ensembles para considerar o nível
SEGMENTS = [("0–24 h", 0, 24), ("24–48 h", 24, 48), ("48–72 h", 48, 72)]


def _pct(xs, q):
    xs = sorted(xs)
    k = q * (len(xs) - 1)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _peaks(metric, members, start, end):
    out = []
    for member in members:
        p = params.peak(metric, member, start, end)
        if p:
            out.append((p[0], p[2]))
    return out


def _info(metric, loaded, m, start, end):
    """Informação complementar (sem nível): CAPE, visibilidade mínima, vento médio, ondulação."""
    def extreme(var, fn):
        vals = [(fn(v for t, v in s.items() if start < t <= end), name)
                for name, data in loaded.items() if not m.SOURCES[name][2]
                for s in [(data.get(var) or {}).get(0) or {}] if any(start < t <= end for t in s)]
        return fn(vals) if vals else None
    if metric == "Trovoada":
        x = extreme("cape", max)
        return f"CAPE máximo {x[0]:g} J/kg ({x[1]}); favorável a trovoada a partir de {params.CAPE_MIN}" if x else None
    if metric == "Nevoeiro":
        x = extreme("visibility", min)
        return f"Visibilidade mínima prevista {x[0]:g} m ({x[1]})" if x else None
    if metric == "Rajada":
        x = extreme("wind_speed_10m", max)
        return f"Vento médio máximo {x[0]:g} km/h ({x[1]}) · o aviso usa a rajada" if x else None
    if metric == "Agitação Marítima":
        x = extreme("wave_height", max)
        return f"Altura significativa máxima {x[0]:g} m ({x[1]})" if x else None
    return None


def _nowcast(metric, observed):
    """Observado agora nas estações IPMA (nível só onde o critério se pode avaliar com 1 observação)."""
    stations = (observed or {}).get("stations", [])
    def top(key, fn=max):
        cands = [s for s in stations if s.get(key) is not None]
        return fn(cands, key=lambda s: s[key]) if cands else None
    if metric == "Chuva 1h" and (s := top("rain_1h")):
        return params.level(metric, s["rain_1h"]), f"{s['rain_1h']:g} mm na última hora em {s['name']}"
    if metric == "Chuva 6h" and (s := top("rain_6h")):
        return params.level(metric, s["rain_6h"]), f"{s['rain_6h']:g} mm nas últimas 6 h em {s['name']}"
    if metric in ("Rajada", "Vento médio") and (s := top("wind")):
        extra = " (o IPMA não publica rajadas observadas)" if metric == "Rajada" else ""
        return 0, f"vento médio {round(s['wind']):g} km/h {s.get('dir') or ''} em {s['name']}{extra}".replace("  ", " ")
    if metric == "Tempo Quente" and (s := top("temp_max")):
        return 0, f"máxima das últimas 24 h {s['temp_max']:g} °C em {s['name']}"
    if metric == "Tempo Frio" and (s := top("temp_min", min)):
        return 0, f"mínima das últimas 24 h {s['temp_min']:g} °C em {s['name']}"
    return 0, None


def assess_metric(m, metric, loaded, now, official, observed):
    P = params.METRICS[metric]
    s = params.sign(metric)
    hour = now.replace(minute=0, second=0, microsecond=0)
    start, end = hour, hour + HORIZON * H
    unit = P["unit"]
    det, ens_probs, ens_peaks, seg_probs = {}, {}, [], {}
    for name, data in loaded.items():
        if not params.applies(metric, name, m.SOURCES):
            continue
        ensemble = m.SOURCES[name][2]
        members = params.members(data)
        if not ensemble:
            pk = _peaks(metric, members[:1], start, end)
            if pk:
                v, t = pk[0]
                det[name] = {"value": round(v, 1), "level": params.level(metric, v), "t": t.isoformat()}
                if metric == "Agitação Marítima":  # altura e período na hora do pico, para as mensagens
                    det[name].update(hs=round(members[0]["wave_height"][t], 1),
                                     tp=round(params.peak_period(name, data, t), 1))
            continue
        pk = _peaks(metric, members, start, end)
        if len(pk) < math.ceil(0.8 * m.N_EXPECTED[name]):
            continue
        ens_probs[name] = {k: round(sum(params.level(metric, v) >= k for v, _ in pk) / len(pk), 3) for k in (1, 2, 3)}
        ens_peaks += pk
        for label, a, b in SEGMENTS:
            sp = _peaks(metric, members, hour + a * H, hour + b * H)
            if sp:
                seg_probs.setdefault(label, {})[name] = {
                    k: round(sum(params.level(metric, v) >= k for v, _ in sp) / len(sp), 3) for k in (1, 2, 3)}
    levels = params.has_levels(metric)
    prob = ({k: round(sum(p[k] for p in ens_probs.values()) / len(ens_probs), 3) for k in (1, 2, 3)}
            if ens_probs and levels else None)
    segments = {label: {k: round(sum(p[k] for p in ps.values()) / len(ps), 3) for k in (1, 2, 3)}
                for label, ps in seg_probs.items()} if levels else {}

    likely = worst = extreme = None
    if ens_peaks:
        vals = [s * v for v, _ in ens_peaks]
        base = min(t for _, t in ens_peaks)
        med_t = base + timedelta(hours=statistics.median((t - base) / H for _, t in ens_peaks))
        likely = {"value": round(s * statistics.median(vals), 1), "t": med_t.isoformat()}
        worst = {"value": round(s * _pct(vals, 0.9), 1), "source": "Ensembles (percentil 90)"}
        extreme = {"value": round(s * max(vals), 1), "source": "Membro mais extremo"}
    elif det:
        vals = sorted(det.values(), key=lambda d: s * d["value"])
        mid = vals[len(vals) // 2]
        likely = {k: mid[k] for k in ("value", "t", "hs", "tp") if k in mid}
    if det:
        top = max(det.items(), key=lambda kv: s * kv[1]["value"])
        if worst is None or s * top[1]["value"] > s * worst["value"]:
            worst = {"value": top[1]["value"], "source": f"{top[0]} (determinístico)", "t": top[1]["t"]}
    for x in (likely, worst, extreme):
        if x:
            x["level"] = params.level(metric, x["value"])

    # Nível por evidência
    evidence = []
    level_prob = max((k for k in (3, 2, 1) if prob and prob[k] >= PROB_MIN[k]), default=0)
    if level_prob:
        evidence.append(f"ensembles: {prob[level_prob]:.0%} ≥ {m.LEVELS[level_prob]}")
    det_levels = sorted((d["level"] for d in det.values()), reverse=True)
    # pelo menos 2 modelos de acordo (com um só modelo disponível, como nas ondas, basta esse)
    level_det = det_levels[1] if len(det_levels) >= 2 else (det_levels[0] if len(det_levels) == 1 and
                                                             not ens_probs and P["group"] == "marine" else 0)
    if level_det:
        evidence.append(f"{sum(l >= level_det for l in det_levels)} modelos determinísticos ≥ {m.LEVELS[level_det]}")
    level_off, matching = 0, []
    for w in official or []:
        if params.matches(metric, w["phenomenon"]) and m.dt(w["start"]) < end and m.dt(w["end"]) > now:
            lv = m.LEVELS.index(w["level"])
            matching.append(w)
            level_off = max(level_off, lv)
    if level_off:
        evidence.append(f"aviso IPMA {m.LEVELS[level_off]}")
    level_obs, nowcast = _nowcast(metric, observed)
    if level_obs:
        evidence.append(f"observado {m.LEVELS[level_obs]}")
    level_risk = max(level_prob, level_det, level_off, level_obs) if levels else 0

    # Concordância para o nível em causa (ou Amarelo, se não houver risco)
    target = max(level_risk, 1)
    votes = {k: d["level"] >= target for k, d in det.items()}
    votes.update({k: p[target] >= PROB_MIN[target] for k, p in ens_probs.items()})
    share = sum(votes.values()) / len(votes) if votes and levels else None
    spread = (abs(ens_probs["ECMWF ENS"][target] - ens_probs["NOAA GEFS"][target])
              if {"ECMWF ENS", "NOAA GEFS"} <= ens_probs.keys() else None)
    if share is None:
        grade = "indeterminada" if levels else "sem critério"
    elif (share >= 0.75 or share <= 0.25) and (spread is None or spread <= 0.2):
        grade = "alta"
    elif share >= 0.6 or share <= 0.4:
        grade = "moderada"
    else:
        grade = "baixa"
    agree = sorted(k for k, v in votes.items() if v)
    disagree = sorted(k for k, v in votes.items() if not v)

    onset = next((label for label, a, b in SEGMENTS if segments.get(label, {}).get(target, 0) >= PROB_MIN[target]), None)
    if onset is None and level_risk:
        times = [d["t"] for d in det.values() if d["level"] >= level_risk]
        onset = next((label for label, a, b in SEGMENTS for t in sorted(times)
                      if hour + a * H < m.dt(t) <= hour + b * H), None)
    return {
        "metric": metric, "label": P["label"], "unit": unit, "level": level_risk, "evidence": evidence,
        "probability": prob, "by_ensemble": ens_probs if levels else {}, "segments": segments, "onset": onset,
        "likely": likely, "worst": worst, "extreme": extreme, "deterministic": det,
        # agitação marítima: altura (m) e período de pico (s) das ondas na hora do pico mais provável
        **({"height": {"value": likely["hs"], "t": likely["t"], "period": likely["tp"]}} if "hs" in (likely or {}) else {}),
        "official": matching, "nowcast": nowcast, "info": _info(metric, loaded, m, start, end),
        "criterion": P["crit"],
        "agreement": {"grade": grade, "target": target, "share": share, "spread": spread,
                      "agree": agree, "disagree": disagree},
    }


def assess(m, loaded, now, official, observed):
    items = []
    for metric in params.METRICS:
        try:
            items.append(assess_metric(m, metric, loaded, now, official, observed))
        except Exception as error:  # um parâmetro com problema não impede os restantes
            items.append({"metric": metric, "error": str(error), "level": 0})
    return {"horizon_h": HORIZON, "generatedAt": now.isoformat(), "items": items,
            "level": max((i["level"] for i in items), default=0)}


def describe(m, item):
    """Texto curto para notificação."""
    lv = m.LEVELS[item["level"]]
    icon = m.ICONS.get(lv, "ℹ️")
    lines = [f"{icon} {item.get('label', item['metric'])} · risco {lv} nas próximas 72 h" +
             (f" (a partir de {item['onset']})" if item.get("onset") else "")]
    p = item.get("probability")
    if p:
        parts = [f"≥{m.LEVELS[k]} {p[k]:.0%}" for k in (1, 2, 3)]
        by = "; ".join(f"{k} {v[item['level'] or 1]:.0%}" for k, v in item["by_ensemble"].items())
        lines.append(f"Probabilidade: {', '.join(parts)} (≥{lv}: {by})")
    f = lambda v: params.fmt(item["metric"], v)
    nivel = item["unit"] == "nível"
    lv_txt = lambda x: "" if nivel else f" ({m.LEVELS[x['level']]})"
    if item.get("likely"):
        lines.append(f"🟢 Mais provável: {f(item['likely']['value'])}{lv_txt(item['likely'])} · "
                     f"pico ~{m.local(item['likely']['t'])}")
    if item.get("worst"):
        lines.append(f"🔴 Mais gravoso: {f(item['worst']['value'])}{lv_txt(item['worst'])} · "
                     f"{item['worst']['source']}")
    if item.get("deterministic"):
        lines.append("Modelos: " + ", ".join(f"{k} {f(v['value'])}" for k, v in sorted(item["deterministic"].items())))
    a = item["agreement"]
    lines.append(f"Concordância {a['grade']}: a favor {', '.join(a['agree']) or '—'}; "
                 f"contra {', '.join(a['disagree']) or '—'}")
    if item.get("official"):
        lines.append("IPMA: " + "; ".join(f"{w['level']} {w['phenomenon']} {m.local(w['start'])}–{m.local(w['end'])}"
                                         for w in item["official"]))
    if item.get("nowcast"):
        lines.append(f"📡 Observado agora: {item['nowcast']}")
    if item.get("verification"):
        lines.append(f"🔎 Verificação: {item['verification']['text']}")
    return "\n".join(lines)


def alerts(m, previous_risk, risk):
    """Notificações: risco novo ou agravado (≥ Amarelo) e fim de risco Laranja ou superior."""
    old = {i["metric"]: i["level"] for i in (previous_risk or {}).get("items", [])}
    out = []
    for item in risk["items"]:
        before, now_level = old.get(item["metric"], 0), item["level"]
        if now_level >= NOTIFY_LEVEL and now_level > before:
            out.append(describe(m, item))
        elif before >= END_LEVEL and now_level < END_LEVEL:
            out.append(f"✅ {item['metric']}: deixou de haver risco Laranja ou superior nas próximas 72 h "
                       f"(agora: {m.LEVELS[now_level]}).")
    return out


# ---------------------------------------------------------------- vigilância reforçada
WATCH_FRACTION = 0.7   # cenário mais gravoso a ≥ 70 % do limiar Amarelo
EARLY_ORANGE_PROB = 0.1  # pré-aviso aos técnicos: ≥ 10 % de probabilidade de Laranja
CALM_INTERVAL, WATCH_INTERVAL = 60, 15  # minutos entre análises


def watch(m, risk_report, official, observed, storm_report, now):
    """Antecipação: verifica com mais frequência quando um aviso se pode aproximar."""
    reasons, possible = [], {}
    for item in (risk_report or {}).get("items", []):
        if "error" in item:
            continue
        metric, unit = item["metric"], item["unit"]
        P = params.METRICS.get(metric) or {}
        if not P.get("thr"):
            continue
        yellow, s = P["thr"][0], params.sign(metric)
        worst = item.get("worst") or {}
        wv, wl = worst.get("value") or 0, worst.get("level") or 0
        prob = item.get("probability") or {}
        pk = lambda k: prob.get(k, prob.get(str(k), 0)) or 0
        if item["level"] >= 1:
            reasons.append(f"{metric}: risco {m.LEVELS[item['level']]} previsto")
        elif (worst and s * wv >= s * P.get("watch", WATCH_FRACTION * yellow)) or pk(1) >= 0.1:
            reasons.append(f"{metric}: cenário mais gravoso {params.fmt(metric, wv)}, "
                           f"a aproximar-se do Amarelo ({params.fmt(metric, yellow)})")
        # pré-aviso do nível seguinte (Laranja ou Vermelho) quando já é plausível
        for target in (3, 2):
            if item["level"] < target and target >= 2 and (pk(target) >= EARLY_ORANGE_PROB or wl >= target):
                possible[metric] = {"level": target, "text": (
                    f"{metric}: {m.LEVELS[target]} possível · mais gravoso {params.fmt(metric, wv)} · "
                    f"probabilidade ≥ {m.LEVELS[target]} {pk(target):.0%}"
                    + (f" · pico ~{m.local(item['likely']['t'])}" if item.get("likely") else ""))}
                break
    for w in official or []:
        if m.dt(w["end"]) > now and m.dt(w["start"]) < now + HORIZON * H:
            reasons.append(f"Aviso IPMA {w['level']} de {w['phenomenon']} até 72 h")
    for s in (observed or {}).get("stations", []):
        if (s.get("rain_1h") or 0) >= 5:
            reasons.append(f"Chuva observada {s['rain_1h']:g} mm/1h em {s['name']}")
    if storm_report and storm_report.get("reasons") != ["Cálculo forçado manualmente"]:
        reasons.append("Depressão em seguimento (trajetórias)")  # um teste forçado não conta
    reasons = sorted(set(reasons))
    return {"active": bool(reasons), "reasons": reasons, "possible": possible,
            "orange_possible": {k: v["text"] for k, v in possible.items()},
            "interval_min": WATCH_INTERVAL if reasons else CALM_INTERVAL, "since": now.isoformat()}


def early_alerts(previous_watch, current):
    """Pré-aviso aos técnicos quando passa a ser possível o nível seguinte (Laranja ou Vermelho)."""
    before = (previous_watch or {}).get("possible") or {
        k: {"level": 2} for k in ((previous_watch or {}).get("orange_possible") or {})}
    new = [(v["level"], v["text"]) for k, v in sorted(current["possible"].items())
           if v["level"] > (before.get(k) or {}).get("level", 0)]
    if not new:
        return []
    top = max(lv for lv, _ in new)
    name = "Vermelho" if top == 3 else "Laranja"
    return [f"👀 Vigilância reforçada · possível risco {name} nas próximas 72 h\n" + "\n".join(t for _, t in new) +
            f"\nAinda abaixo do critério de confirmação. Análise passa a cada {current['interval_min']} min."]
