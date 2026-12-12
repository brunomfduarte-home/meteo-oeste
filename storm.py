"""Trajetórias prováveis de depressões que possam afetar Óbidos.

Segue o centro de baixa pressão (pressão ao nível médio do mar) numa grelha de 3° sobre o
Atlântico Nordeste e a Península Ibérica, em modelos determinísticos (ECMWF, GFS, ICON) e
em ensembles (ECMWF ENS, NOAA GEFS). Os membros dos ensembles são agrupados por cenário
(setor de passagem em relação a Óbidos) para obter a trajetória mais provável e as
alternativas, com horários, distância, pressão central e grau de concordância.
"""
import math
import statistics
import time
from urllib.error import HTTPError, URLError
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

UTC = timezone.utc
OBIDOS = (39.36, -9.16)
STEP = 3  # grelha de 3° (150 pontos): suficiente para depressões sinópticas e dentro dos limites do Open-Meteo
LATS = list(range(30, 58, STEP))
LONS = list(range(-36, 7, STEP))
GRID = [(la, lo) for la in LATS for lo in LONS]
DAYS = 5
MAX_CENTER_P = 1012.0   # hPa: mínimo considerado centro de depressão
MAX_ANCHOR_P = 1004.0   # hPa: depressão relevante na máxima aproximação
MAX_APPROACH = 1500.0   # km
MAX_STEP = 700.0        # km em 6 h
TRACK_SOURCES = {
    "ECMWF": ("forecast", "ecmwf_ifs025", False),
    "GFS": ("forecast", "ncep_gfs_global", False),
    "ICON": ("forecast", "icon_seamless", False),
    "ECMWF ENS": ("ensemble", "ecmwf_ifs025_ensemble", True),
    "NOAA GEFS": ("ensemble", "ncep_gefs025", True),
}
NO_STORM = "Sem depressão relevante"


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1, h)))


def sector(center, distance):
    if distance < 200:
        return "Sobre a região"
    la1, lo1, la2, lo2 = map(math.radians, (OBIDOS[0], OBIDOS[1], center[0], center[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    bearing = (math.degrees(math.atan2(y, x)) + 360) % 360
    if bearing >= 292.5 or bearing < 45:
        return "Passagem a norte / noroeste"
    if bearing >= 202.5:
        return "Passagem a oeste / sudoeste"
    return "Passagem a sul / interior"


def call(get_json, url, wait=65):
    """Pedido com nova tentativa em HTTP 429 (limite de ritmo) e em falhas de ligação."""
    for attempt in range(3):
        try:
            return get_json(url)
        except HTTPError as error:
            if error.code != 429 or attempt == 2:
                raise
            time.sleep(wait)
        except (URLError, TimeoutError, OSError):
            if attempt == 2:
                raise
            time.sleep(10)


def fetch(get_json, service, model, ensemble, now):
    """Devolve (tempos de 6 em 6 h, {membro: [[p por ponto] por tempo]})."""
    host = "api" if service == "forecast" else "ensemble-api"
    start = now.replace(minute=0, second=0, microsecond=0)
    fields, times = {}, None
    for i in range(0, len(GRID), 50):
        chunk = GRID[i:i + 50]
        url = f"https://{host}.open-meteo.com/v1/{service}?" + urlencode({
            "latitude": ",".join(str(a) for a, _ in chunk),
            "longitude": ",".join(str(b) for _, b in chunk),
            "models": model, "timezone": "GMT", "forecast_days": DAYS, "hourly": "pressure_msl",
        })
        data = call(get_json, url)
        data = data if isinstance(data, list) else [data]
        if len(data) != len(chunk):
            raise ValueError("Resposta da grelha incompleta")
        for k, loc in enumerate(data):
            hourly = loc["hourly"]
            raw = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in hourly["time"]]
            keep = [j for j, t in enumerate(raw) if t >= start and t.hour % 6 == 0]
            if times is None:
                times = [raw[j] for j in keep]
            elif [raw[j] for j in keep] != times:
                raise ValueError("Validades diferentes entre pontos da grelha")
            for key, vals in hourly.items():
                if not key.startswith("pressure_msl"):
                    continue
                suffix = key[len("pressure_msl"):]
                if suffix and not suffix.startswith("_member"):
                    continue
                member = int(suffix[7:]) if suffix else 0
                if not ensemble and member:
                    continue
                grid = fields.setdefault(member, [[None] * len(GRID) for _ in times])
                for row, j in zip(grid, keep):
                    v = vals[j]
                    row[i + k] = float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None
    if not fields or not times:
        raise ValueError("Sem pressão ao nível do mar na resposta")
    return times, fields


def minima(row):
    """Mínimos locais (centros de baixa) com posição afinada por interpolação parabólica."""
    n_lon = len(LONS)
    found = []
    for a in range(1, len(LATS) - 1):
        for b in range(1, n_lon - 1):
            p = row[a * n_lon + b]
            if p is None or p > MAX_CENTER_P:
                continue
            ring = [row[(a + da) * n_lon + b + db] for da in (-1, 0, 1) for db in (-1, 0, 1) if da or db]
            if any(q is None or q <= p for q in ring):
                continue
            s, n = row[(a - 1) * n_lon + b], row[(a + 1) * n_lon + b]
            w, e = row[a * n_lon + b - 1], row[a * n_lon + b + 1]
            dlat = 0.5 * (s - n) / (s - 2 * p + n) * STEP if s - 2 * p + n else 0
            dlon = 0.5 * (w - e) / (w - 2 * p + e) * STEP if w - 2 * p + e else 0
            found.append((LATS[a] + dlat, LONS[b] + dlon, p))
    return found


def track(field, times):
    cands = [minima(row) for row in field]
    best = None
    for ti, cs in enumerate(cands):
        for c in cs:
            d = km(c, OBIDOS)
            if c[2] <= MAX_ANCHOR_P and d <= MAX_APPROACH and (best is None or d < best[0]):
                best = (d, ti, c)
    if best is None:
        return None
    d0, t0, c0 = best
    path = {t0: c0}
    for step in (-1, 1):
        prev, ti = c0, t0 + step
        while 0 <= ti < len(times) and cands[ti]:
            nxt = min(cands[ti], key=lambda c: km(c, prev))
            if km(nxt, prev) > MAX_STEP:
                break
            path[ti], prev, ti = nxt, nxt, ti + step
    return {"points": [{"t": times[i].isoformat(), "lat": round(c[0], 2), "lon": round(c[1], 2),
                        "p": round(c[2], 1)} for i, c in sorted(path.items())],
            "closest": {"t": times[t0].isoformat(), "km": round(d0), "p": round(c0[2], 1),
                        "sector": sector(c0, d0)}}


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def scenarios(members, deterministic):
    total = len(members)
    groups = {}
    for m in members:
        groups.setdefault(m["track"]["closest"]["sector"] if m["track"] else NO_STORM, []).append(m)
    out = []
    for name, ms in groups.items():
        row = {"scenario": name, "n": len(ms), "share": round(len(ms) / total, 3),
               "by_source": {s: sum(m["source"] == s for m in ms) for s in sorted({m["source"] for m in ms})},
               "models": sorted(k for k, v in deterministic.items()
                                if (v["closest"]["sector"] if v else NO_STORM) == name)}
        tracked = [m["track"] for m in ms if m["track"]]
        if tracked:
            ts = [datetime.fromisoformat(t["closest"]["t"]) for t in tracked]
            base = min(ts)
            hours = [(t - base) / timedelta(hours=1) for t in ts]
            row.update({
                "t_median": (base + timedelta(hours=statistics.median(hours))).isoformat(),
                "t_early": (base + timedelta(hours=pct(hours, 0.1))).isoformat(),
                "t_late": (base + timedelta(hours=pct(hours, 0.9))).isoformat(),
                "km_median": round(statistics.median(t["closest"]["km"] for t in tracked)),
                "p_median": round(statistics.median(t["closest"]["p"] for t in tracked), 1),
                "p_min": round(min(t["closest"]["p"] for t in tracked), 1),
                "path": median_path(tracked),
            })
        out.append(row)
    return sorted(out, key=lambda r: -r["n"])


def median_path(tracked):
    by_time = {}
    for t in tracked:
        for p in t["points"]:
            by_time.setdefault(p["t"], []).append(p)
    need = max(2, math.ceil(len(tracked) / 2))
    return [{"t": t, "lat": round(statistics.median(p["lat"] for p in ps), 2),
             "lon": round(statistics.median(p["lon"] for p in ps), 2),
             "p": round(statistics.median(p["p"] for p in ps), 1)}
            for t, ps in sorted(by_time.items()) if len(ps) >= need]


def agreement(top, deterministic, rows):
    if top["scenario"] == NO_STORM:
        return "A maioria dos membros não mostra depressão relevante junto da região."
    level = "alta" if top["share"] >= 0.7 else "moderada" if top["share"] >= 0.4 else "baixa"
    agree = [k for k in top["models"]]
    other = [k for k in deterministic if k not in agree]
    text = f"Concordância {level}: {top['share']:.0%} dos membros dos ensembles neste cenário."
    if agree:
        text += f" Modelos determinísticos no mesmo cenário: {', '.join(agree)}."
    if other:
        text += f" Em cenário diferente: {', '.join(other)}."
    return text


def analyse(get_json, now, reasons):
    deterministic, members, issues = {}, [], {}
    for name, spec in TRACK_SOURCES.items():  # sequencial, para não exceder o limite por minuto
        try:
            times, fields = fetch(get_json, *spec, now)
        except Exception as error:
            issues[name] = str(error)
            continue
        if TRACK_SOURCES[name][2]:
            for member, field in sorted(fields.items()):
                members.append({"source": name, "member": member, "track": track(field, times)})
        else:
            deterministic[name] = track(fields[0], times)
    if not members:
        return {"generatedAt": now.isoformat(), "reasons": reasons, "issues": issues,
                "error": "Sem ensembles disponíveis; trajetórias não quantificáveis.",
                "deterministic": deterministic, "scenarios": [], "members": []}
    sc = scenarios(members, deterministic)
    return {
        "generatedAt": now.isoformat(), "reasons": reasons, "issues": issues,
        "n_members": len(members), "deterministic": deterministic, "scenarios": sc,
        "agreement": agreement(sc[0], deterministic, sc),
        "members": [{"source": m["source"], "scenario": m["track"]["closest"]["sector"],
                     "path": [[p["lon"], p["lat"]] for p in m["track"]["points"]]}
                    for m in members if m["track"]],
    }


def triggers(rows, warnings_ipma):
    """Razões para calcular trajetórias: sinal de vento forte nos modelos ou aviso IPMA."""
    reasons = []
    for w in warnings_ipma or []:
        p = w["phenomenon"].lower()
        if "vento" in p or "agita" in p:
            reasons.append(f"Aviso IPMA {w['level']} · {w['phenomenon']}")
    for r in rows:
        if r["metric"] != "Rajada":
            continue
        if r.get("level", 0) >= 1:
            reasons.append(f"{r['source']} · rajada {r['value']:g} km/h ({r['window']})")
        p = r.get("probability")
        if p and r["n"] and p["Amarelo"] / r["n"] >= 0.2:
            reasons.append(f"{r['source']} · {p['Amarelo']}/{r['n']} membros com rajada ≥ amarelo ({r['window']})")
    return sorted(set(reasons))
