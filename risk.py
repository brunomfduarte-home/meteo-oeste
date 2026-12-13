"""Avaliação de risco a 0–72 h e regra de notificação.

Para cada parâmetro com critério IPMA (rajada, chuva em 6 h, chuva em 1 h):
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

H = timedelta(hours=1)
HORIZON = 72
NOTIFY_LEVEL = 1  # Amarelo ou superior (cada subida de nível é notificada uma vez)
END_LEVEL = 2     # fim do risco só é notificado quando desce de Laranja ou superior
PROB_MIN = {1: 0.5, 2: 0.3, 3: 0.2}  # probabilidade mínima nos ensembles para considerar o nível
SEGMENTS = [("0–24 h", 0, 24), ("24–48 h", 24, 48), ("48–72 h", 48, 72)]
PHENOMENON = {"Rajada": "vento", "Chuva 6h": "precipita", "Chuva 1h": "precipita"}


def _pct(xs, q):
    xs = sorted(xs)
    k = q * (len(xs) - 1)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _peaks(m, metric, members, start, end):
    out = []
    for values in members:
        found = list(m.samples(metric, values, start, end))
        if found:
            v, t0, t1 = max(found, key=lambda x: x[0])
            out.append((v, t1))
    return out


def assess_metric(m, metric, loaded, now, official, observed):
    hour = now.replace(minute=0, second=0, microsecond=0)
    start, end = hour, hour + HORIZON * H
    var = "wind_gusts_10m" if metric == "Rajada" else "precipitation"
    unit = m.LIMITS[metric][0]
    det, ens_probs, ens_peaks, seg_probs = {}, {}, [], {}
    for name, data in loaded.items():
        service, model, ensemble = m.SOURCES[name]
        members = list(data[var].values())
        if not ensemble:
            if metric == "Chuva 1h" and name == "ECMWF":
                continue  # grelha horária interpolada; não resolve extremos de 1 h
            pk = _peaks(m, metric, members[:1], start, end)
            if pk:
                v, t = pk[0]
                det[name] = {"value": round(v, 1), "level": m.level(metric, v), "t": t.isoformat()}
            continue
        if metric == "Chuva 1h":
            continue  # a resolução dos ensembles não representa extremos de 1 h
        pk = _peaks(m, metric, members, start, end)
        if len(pk) < math.ceil(0.8 * m.N_EXPECTED[name]):
            continue
        ens_probs[name] = {k: round(sum(m.level(metric, v) >= k for v, _ in pk) / len(pk), 3) for k in (1, 2, 3)}
        ens_peaks += pk
        for label, a, b in SEGMENTS:
            sp = _peaks(m, metric, members, hour + a * H, hour + b * H)
            if sp:
                seg_probs.setdefault(label, {})[name] = {
                    k: round(sum(m.level(metric, v) >= k for v, _ in sp) / len(sp), 3) for k in (1, 2, 3)}
    prob = ({k: round(sum(p[k] for p in ens_probs.values()) / len(ens_probs), 3) for k in (1, 2, 3)}
            if ens_probs else None)
    segments = {label: {k: round(sum(p[k] for p in ps.values()) / len(ps), 3) for k in (1, 2, 3)}
                for label, ps in seg_probs.items()}

    likely = worst = extreme = None
    if ens_peaks:
        vals = [v for v, _ in ens_peaks]
        base = min(t for _, t in ens_peaks)
        med_t = base + timedelta(hours=statistics.median((t - base) / H for _, t in ens_peaks))
        likely = {"value": round(statistics.median(vals), 1), "t": med_t.isoformat()}
        worst = {"value": round(_pct(vals, 0.9), 1), "source": "Ensembles (percentil 90)"}
        extreme = {"value": round(max(vals), 1), "source": "Membro mais extremo"}
    elif det:
        vals = sorted(d["value"] for d in det.values())
        likely = {"value": round(statistics.median(vals), 1),
                  "t": sorted(d["t"] for d in det.values())[len(det) // 2]}
    if det:
        top = max(det.items(), key=lambda kv: kv[1]["value"])
        if worst is None or top[1]["value"] > worst["value"]:
            worst = {"value": top[1]["value"], "source": f"{top[0]} (determinístico)", "t": top[1]["t"]}
    for s in (likely, worst, extreme):
        if s:
            s["level"] = m.level(metric, s["value"])

    # Nível por evidência
    evidence = []
    level_prob = max((k for k in (3, 2, 1) if prob and prob[k] >= PROB_MIN[k]), default=0)
    if level_prob:
        evidence.append(f"ensembles: {prob[level_prob]:.0%} ≥ {m.LEVELS[level_prob]}")
    det_levels = sorted((d["level"] for d in det.values()), reverse=True)
    level_det = det_levels[1] if len(det_levels) >= 2 else 0  # pelo menos 2 modelos de acordo
    if level_det:
        evidence.append(f"{sum(l >= level_det for l in det_levels)} modelos determinísticos ≥ {m.LEVELS[level_det]}")
    level_off, matching = 0, []
    for w in official or []:
        if PHENOMENON[metric] in w["phenomenon"].lower() and m.dt(w["start"]) < end and m.dt(w["end"]) > now:
            lv = m.LEVELS.index(w["level"])
            matching.append(w)
            level_off = max(level_off, lv)
    if level_off:
        evidence.append(f"aviso IPMA {m.LEVELS[level_off]}")
    level_obs, nowcast = 0, None
    if observed and metric == "Chuva 1h":
        top = max((s for s in observed.get("stations", []) if s.get("rain_1h") is not None),
                  key=lambda s: s["rain_1h"], default=None)
        if top:
            level_obs = m.level("Chuva 1h", top["rain_1h"])
            nowcast = f"{top['rain_1h']:g} mm na última hora em {top['name']}"
    elif observed and metric == "Chuva 6h":
        top = max((s for s in observed.get("stations", []) if s.get("rain_6h") is not None),
                  key=lambda s: s["rain_6h"], default=None)
        if top:
            level_obs = m.level("Chuva 6h", top["rain_6h"])
            nowcast = f"{top['rain_6h']:g} mm nas últimas 6 h em {top['name']}"
    elif observed and metric == "Rajada":
        top = max((s for s in observed.get("stations", []) if s.get("wind") is not None),
                  key=lambda s: s["wind"], default=None)
        if top:
            nowcast = f"vento médio {top['wind']:g} km/h em {top['name']} (o IPMA não publica rajadas)"
    if level_obs:
        evidence.append(f"observado {m.LEVELS[level_obs]}")
    level_risk = max(level_prob, level_det, level_off, level_obs)

    # Concordância para o nível em causa (ou Amarelo, se não houver risco)
    target = max(level_risk, 1)
    votes = {k: d["level"] >= target for k, d in det.items()}
    votes.update({k: p[target] >= PROB_MIN[target] for k, p in ens_probs.items()})
    share = sum(votes.values()) / len(votes) if votes else None
    spread = (abs(ens_probs["ECMWF ENS"][target] - ens_probs["NOAA GEFS"][target])
              if {"ECMWF ENS", "NOAA GEFS"} <= ens_probs.keys() else None)
    if share is None:
        grade = "indeterminada"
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
        "metric": metric, "unit": unit, "level": level_risk, "evidence": evidence,
        "probability": prob, "by_ensemble": ens_probs, "segments": segments, "onset": onset,
        "likely": likely, "worst": worst, "extreme": extreme, "deterministic": det,
        "official": matching, "nowcast": nowcast,
        "agreement": {"grade": grade, "target": target, "share": share, "spread": spread,
                      "agree": agree, "disagree": disagree},
    }


def assess(m, loaded, now, official, observed):
    items = []
    for metric in m.LIMITS:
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
    lines = [f"{icon} {item['metric']} · risco {lv} nas próximas 72 h" +
             (f" (a partir de {item['onset']})" if item.get("onset") else "")]
    p = item.get("probability")
    if p:
        parts = [f"≥{m.LEVELS[k]} {p[k]:.0%}" for k in (1, 2, 3)]
        by = "; ".join(f"{k} {v[item['level'] or 1]:.0%}" for k, v in item["by_ensemble"].items())
        lines.append(f"Probabilidade: {', '.join(parts)} (≥{lv}: {by})")
    u = item["unit"]
    if item.get("likely"):
        lines.append(f"Mais provável: {item['likely']['value']:g} {u} ({m.LEVELS[item['likely']['level']]}) · "
                     f"pico ~{m.local(item['likely']['t'])}")
    if item.get("worst"):
        lines.append(f"Mais gravoso: {item['worst']['value']:g} {u} ({m.LEVELS[item['worst']['level']]}) · "
                     f"{item['worst']['source']}")
    if item.get("deterministic"):
        lines.append("Modelos: " + ", ".join(f"{k} {v['value']:g}" for k, v in sorted(item["deterministic"].items())))
    a = item["agreement"]
    lines.append(f"Concordância {a['grade']}: a favor {', '.join(a['agree']) or '—'}; "
                 f"contra {', '.join(a['disagree']) or '—'}")
    if item.get("official"):
        lines.append("IPMA: " + "; ".join(f"{w['level']} {w['phenomenon']} {m.local(w['start'])}–{m.local(w['end'])}"
                                         for w in item["official"]))
    if item.get("nowcast"):
        lines.append(f"Observado agora: {item['nowcast']}")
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
        _, yellow, _, _ = m.LIMITS[metric]
        worst = item.get("worst") or {}
        wv, wl = worst.get("value") or 0, worst.get("level") or 0
        prob = item.get("probability") or {}
        pk = lambda k: prob.get(k, prob.get(str(k), 0)) or 0
        if item["level"] >= 1:
            reasons.append(f"{metric}: risco {m.LEVELS[item['level']]} previsto")
        elif wv >= WATCH_FRACTION * yellow or pk(1) >= 0.1:
            reasons.append(f"{metric}: cenário mais gravoso {wv:g} {unit}, a aproximar-se do Amarelo ({yellow} {unit})")
        # pré-aviso do nível seguinte (Laranja ou Vermelho) quando já é plausível
        for target in (3, 2):
            if item["level"] < target and target >= 2 and (pk(target) >= EARLY_ORANGE_PROB or wl >= target):
                possible[metric] = {"level": target, "text": (
                    f"{metric}: {m.LEVELS[target]} possível · mais gravoso {wv:g} {unit} · "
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
