"""Pirometeorologia de Óbidos: FWI multimodelo, ensembles, RCM/PIR do IPMA e observações.

Corre no GitHub Actions (job `perigo-incendio`) e grava fogo.json no ramo `fogo-data`.

- FWI calculado com os modelos determinísticos (ECMWF, GFS, ICON, Météo-France) às 12 UTC,
  com arranque de 92 dias para os códigos de humidade (DMC e sobretudo DC) estabilizarem.
- Ensembles ECMWF ENS (51) e NOAA GEFS (31): probabilidade de cada classe de FWI.
- RCM do IPMA (hoje, amanhã, depois) nos concelhos do Oeste.
- Estações IPMA próximas: temperatura, humidade e vento observados.

Uso: python fogo.py --previous ANTERIOR.json --output fogo.json
"""
import argparse
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import fwi
import observations
import pirometeo as pm
from smpc_meteo import LAT, LISBON, LON, dt, get_json

_default_get = get_json

UTC = timezone.utc
DET = {"ECMWF": "ecmwf_ifs025", "GFS": "ncep_gfs_global", "ICON": "icon_seamless",
       "Météo-France": "meteofrance_seamless"}
ENS = {"ECMWF ENS": ("ecmwf_ifs025_ensemble", 51), "NOAA GEFS": ("ncep_gefs025", 31)}
DAYS = {"Météo-France": 4}
SPINUP = 92
HORIZON = 7
HOURLY = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m", "precipitation",
          "temperature_850hPa", "temperature_700hPa", "dew_point_850hPa"]
ENS_HOURLY = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation"]
RCM_URL = "https://api.ipma.pt/open-data/forecast/meteorology/rcm/rcm-d{}.json"
OESTE = {"1001": "Alcobaça", "1005": "Bombarral", "1006": "Caldas da Rainha", "1011": "Nazaré", "1012": "Óbidos",
         "1014": "Peniche", "1101": "Alenquer", "1102": "Arruda dos Vinhos", "1104": "Cadaval", "1108": "Lourinhã",
         "1112": "Sobral de Monte Agraço", "1113": "Torres Vedras"}
OBIDOS = "1012"
APP_URL = "https://meteo-oeste-smpc-obidos.streamlit.app/"


def get_long(url, timeout=60):
    from urllib.request import Request, urlopen
    if get_json is not _default_get:  # testes
        return get_json(url)
    with urlopen(Request(url, headers={"User-Agent": "SMPC-Obidos-fogo/1.0"}), timeout=timeout) as r:
        return json.load(r)


def r1(v):
    return None if v is None else round(v, 1)


def fetch(url):
    data = None
    for attempt in range(2):  # pedidos longos (92 dias de arranque) podem exceder o tempo uma vez
        try:
            data = get_long(url)
            break
        except Exception:  # noqa: BLE001
            if attempt:
                raise
    data = data or {}
    hourly = data["hourly"]
    times = [dt(t) for t in hourly["time"]]
    if not times or sorted(times) != times:
        raise ValueError("Validades inválidas")
    return times, hourly


def load_det(model, past=SPINUP, days=8):
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": LAT, "longitude": LON, "models": model, "timezone": "GMT", "past_days": past,
        "forecast_days": days, "hourly": ",".join(HOURLY), "wind_speed_unit": "kmh"})
    times, h = fetch(url)
    return {"times": times, **{k: h.get(k) or [None] * len(times) for k in HOURLY}}


def load_ens(model, n):
    url = "https://ensemble-api.open-meteo.com/v1/ensemble?" + urlencode({
        "latitude": LAT, "longitude": LON, "models": model, "timezone": "GMT", "past_days": 1,
        "forecast_days": 8, "hourly": ",".join(ENS_HOURLY), "wind_speed_unit": "kmh"})
    times, h = fetch(url)
    members = []
    for m in range(n):
        suffix = "" if m == 0 else f"_member{m:02d}"
        s = {k: h.get(k + suffix) for k in ENS_HOURLY}
        if all(s.values()):
            members.append({"times": times, **s})
    if len(members) < n // 2:
        raise ValueError(f"Só {len(members)} membros válidos")
    return members


def at(series, key, t):
    try:
        v = series[key][series["times"].index(t)]
    except (ValueError, IndexError, KeyError, TypeError):
        return None
    return float(v) if isinstance(v, (int, float)) else None


def daily_inputs(series, first, last):
    """Entradas do FWI às 12 UTC (chuva das 24 h anteriores) e extremos do dia local."""
    out = []
    times = series["times"]
    d = first
    while d <= last:
        noon = datetime(d.year, d.month, d.day, 12, tzinfo=UTC)
        rain = [series["precipitation"][i] for i, t in enumerate(times) if noon - timedelta(hours=24) < t <= noon]
        rain = [x for x in rain if x is not None]
        day_idx = [i for i, t in enumerate(times) if t.astimezone(LISBON).date() == d]

        def vals(key):
            return [float(series[key][i]) for i in day_idx if key in series and series[key][i] is not None]

        hs, ts, ws = vals("relative_humidity_2m"), vals("temperature_2m"), vals("wind_speed_10m")
        gs = vals("wind_gusts_10m")
        r30 = max((pm.rule30(series["temperature_2m"][i], series["relative_humidity_2m"][i],
                             series["wind_speed_10m"][i]) for i in day_idx
                   if series["temperature_2m"][i] is not None), default=None)
        out.append({
            "date": d, "t": at(series, "temperature_2m", noon), "h": at(series, "relative_humidity_2m", noon),
            "w": at(series, "wind_speed_10m", noon), "r": sum(rain) if len(rain) >= 20 else None,
            "tmax": max(ts) if ts else None, "hmin": min(hs) if hs else None,
            "wmax": max(ws) if ws else None, "gmax": max(gs) if gs else None, "rule30": r30,
            "haines": pm.haines(at(series, "temperature_850hPa", noon), at(series, "temperature_700hPa", noon),
                                at(series, "dew_point_850hPa", noon)),
        })
        d += timedelta(days=1)
    return out


def model_days(series, today):
    first = today - timedelta(days=SPINUP - 1)
    inputs = daily_inputs(series, first, today + timedelta(days=HORIZON - 1))
    states = fwi.run(inputs)
    rows = []
    for inp, st in zip(inputs, states):
        row = {k: (r1(v) if isinstance(v, float) else v) for k, v in inp.items() if k != "date"}
        row["date"] = inp["date"].isoformat()
        if st:
            row.update({k: r1(v) for k, v in st.items()})
        rows.append(row)
    return rows, states


def state_before(rows, today):
    """Estado dos códigos no dia anterior a hoje (arranque dos ensembles)."""
    key = (today - timedelta(days=1)).isoformat()
    for r in rows:
        if r["date"] == key and r.get("ffmc") is not None:
            return {"ffmc": r["ffmc"], "dmc": r["dmc"], "dc": r["dc"]}
    return None


def ensemble_days(members, state, today):
    per_day = {}
    for m in members:
        inputs = daily_inputs(m, today, today + timedelta(days=HORIZON - 1))
        for inp, st in zip(inputs, fwi.run(inputs, state)):
            if st:
                per_day.setdefault(inp["date"].isoformat(), []).append(st["fwi"])
    out = {}
    for day, xs in per_day.items():
        xs.sort()
        n = len(xs)
        out[day] = {"n": n, "p50": r1(statistics.median(xs)), "p90": r1(xs[min(n - 1, int(0.9 * n))]),
                    "prob": {pm.CLASS_NAMES[k]: round(sum(pm.fwi_class(x) >= k for x in xs) / n, 2)
                             for k in range(2, 6)}}
    return out


def rcm(now):
    days = []
    for d in range(3):
        try:
            raw = get_json(RCM_URL.format(d))
        except Exception as error:  # noqa: BLE001
            days.append({"error": str(error)[:120]})
            continue
        local = raw.get("local", {})
        days.append({"date": raw.get("dataPrev"), "run": raw.get("dataRun"), "file": raw.get("fileDate"),
                     "concelhos": {dico: {"nome": nome, "rcm": (local.get(dico) or {}).get("data", {}).get("rcm")}
                                   for dico, nome in OESTE.items()}})
    return days


IPMA_FWI = "https://mf2.ipma.pt/downloads/data/ipma/{d:%Y/%m/%d}/IPMA_OPER_FWI_POINTS_{h}_{d:%Y%m%d}1200.geojson"
IPMA_FWI_RADIUS = 45  # km


def ipma_fwi(now):
    """FWI e componentes calculados pelo IPMA nas estações (previsões H24…H96), perto de Óbidos."""
    from urllib.error import HTTPError
    today = now.astimezone(LISBON).date()
    out, tried = {}, []
    for run_day in (today, today - timedelta(days=1)):
        for h in ("H24", "H48", "H72", "H96"):
            url = IPMA_FWI.format(d=run_day, h=h)
            try:
                raw = get_long(url, timeout=30)
            except HTTPError as error:
                tried.append(f"{h} {run_day:%d/%m}: HTTP {error.code}")
                continue
            except Exception as error:  # noqa: BLE001
                tried.append(f"{h} {run_day:%d/%m}: {type(error).__name__}")
                continue
            target = (run_day + timedelta(days=int(h[1:]) // 24)).isoformat()
            pts = []
            for f in raw.get("features", []):
                p = f.get("properties", {})
                try:
                    dist = observations.km(observations.OBIDOS, (float(p["Lat_dec"]), float(p["Lon_dec"])))
                except (KeyError, TypeError, ValueError):
                    continue
                if dist <= IPMA_FWI_RADIUS:
                    pts.append({"estacao": p.get("Nome"), "km": round(dist), **{
                        k.lower(): p.get(k) for k in ("FWI", "FFMC", "DMC", "DC", "ISI", "BUI")},
                        "perc_fwi": p.get("PERC_FWI")})
            if pts and target not in out:
                out[target] = {"run": run_day.isoformat(), "h": h, "estacoes": sorted(pts, key=lambda x: x["km"])}
        if out:
            break
    return {"dias": out, "tentativas": tried[:8]}


def observed(now):
    raw = get_json(observations.STATIONS_URL)
    obs = get_json(observations.OBS_URL)
    out = []
    for s in observations.stations_near(raw, observations.MAP_RADIUS_KM):
        rows = [r for r in observations.series(obs, s["id"]) if r["t"] >= now - timedelta(hours=24)]
        if not rows:
            continue
        last = rows[-1]
        hs = [r["humidity"] for r in rows if r["humidity"] is not None]
        ts = [r["temp"] for r in rows if r["temp"] is not None]
        ws = [r["wind"] for r in rows if r["wind"] is not None]
        out.append({"name": s["name"], "km": s["km"], "lat": s["lat"], "lon": s["lon"], "coastal": s["coastal"],
                    "t": last["t"].isoformat(), "temp": last["temp"], "humidity": last["humidity"],
                    "wind": last["wind"], "dir": observations.DIRECTIONS.get(last["dir"]),
                    "hmin24": min(hs) if hs else None, "tmax24": max(ts) if ts else None,
                    "wmax24": max(ws) if ws else None,
                    "rule30": pm.rule30(last["temp"], last["humidity"], last["wind"])})
    return out


CLIMA_YEARS = (2001, 2025)
CLIMA_VERSION = 1


def climatology():
    """Percentis locais de FWI e DSR (15 mai–31 out, 2001–2025) — Calheiros, Benali et al. (2022).

    ERA5-Land como no estudo; se vier incompleto, usa o ERA5."""
    problems = []
    for model in ("era5_land", "era5"):
        try:
            return _climatology(model)
        except Exception as error:  # noqa: BLE001
            problems.append(f"{model}: {str(error)[:90]}")
    raise ValueError("; ".join(problems))


def _climatology(model):
    fwis, dsrs, missing = [], [], {}
    keys = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation")
    for y0 in range(CLIMA_YEARS[0], CLIMA_YEARS[1] + 1, 5):
        y1 = min(y0 + 4, CLIMA_YEARS[1])
        url = "https://archive-api.open-meteo.com/v1/archive?" + urlencode({
            "latitude": LAT, "longitude": LON, "models": model, "timezone": "GMT",
            "start_date": f"{y0}-01-01", "end_date": f"{y1}-12-31", "wind_speed_unit": "kmh",
            "hourly": ",".join(keys)})
        times, h = fetch(url)
        for k in keys:
            missing[k] = missing.get(k, 0) + sum(v is None for v in (h.get(k) or [None] * len(times)))
        series = {"times": times, **{k: h.get(k) or [None] * len(times) for k in keys}}
        for year in range(y0, y1 + 1):
            first, last = datetime(year, 3, 1).date(), datetime(year, 10, 31).date()
            inputs = daily_inputs_fast(series, first, last)
            for inp, st in zip(inputs, fwi.run(inputs)):
                if st and (inp["date"].month, inp["date"].day) >= (5, 15):
                    fwis.append(st["fwi"])
                    dsrs.append(st["dsr"])

    def pct(xs):
        xs = sorted(xs)
        return {f"p{p}": r1(xs[min(len(xs) - 1, int(p / 100 * len(xs)))]) for p in (50, 75, 90, 95, 99)}
    if len(fwis) < 1000:
        raise ValueError(f"incompleta ({len(fwis)} dias; valores em falta: {missing})")
    return {"version": CLIMA_VERSION, "years": list(CLIMA_YEARS), "n": len(fwis),
            "source": ("ERA5-Land" if model == "era5_land" else "ERA5") + " (Open-Meteo)",
            "fwi": pct(fwis), "dsr": pct(dsrs)}


def daily_inputs_fast(series, first, last):
    """Entradas diárias do FWI (só 12 UTC e chuva 24 h), indexadas por hora — para séries longas."""
    idx = {t: i for i, t in enumerate(series["times"])}
    out, d = [], first
    while d <= last:
        noon = datetime(d.year, d.month, d.day, 12, tzinfo=UTC)
        i = idx.get(noon)
        if i is None or i < 24:
            out.append({"date": d, "t": None, "h": None, "w": None, "r": None})
        else:
            rain = [x for x in series["precipitation"][i - 23:i + 1] if x is not None]
            out.append({"date": d, "t": series["temperature_2m"][i], "h": series["relative_humidity_2m"][i],
                        "w": series["wind_speed_10m"][i], "r": sum(rain) if len(rain) >= 20 else None})
        d += timedelta(days=1)
    return out


def summary(models, ens, rcm_days, today):
    out = []
    for d in range(HORIZON):
        day = (today + timedelta(days=d)).isoformat()
        rows = {n: next((r for r in m["days"] if r["date"] == day), None) for n, m in models.items()}
        rows = {n: r for n, r in rows.items() if r and r.get("fwi") is not None}
        if not rows:
            continue
        e = [v[day] for v in ens.values() if day in v]

        def med(key):
            xs = [r[key] for r in rows.values() if r.get(key) is not None]
            return r1(statistics.median(xs)) if xs else None

        def mx(key, low=False):
            xs = [r[key] for r in rows.values() if r.get(key) is not None]
            return r1((min if low else max)(xs)) if xs else None

        likely_c = [r["fwi"] for r in rows.values()] + [x["p50"] for x in e]
        worst_c = [r["fwi"] for r in rows.values()] + [x["p90"] for x in e]
        likely, worst = r1(statistics.median(likely_c)), r1(max(worst_c))
        probs = {}
        for x in e:
            for k, p in x["prob"].items():
                probs.setdefault(k, []).append(p)
        prob = {k: round(sum(v) / len(v), 2) for k, v in probs.items()}
        spread = worst - likely
        conf = "alta" if d <= 2 else "média" if d <= 4 else "baixa"
        if spread > 10 and conf != "baixa":
            conf = "média" if conf == "alta" else "baixa"
        ipma = None
        if d < 3 and d < len(rcm_days) and rcm_days[d].get("date") == day:
            ipma = (rcm_days[d]["concelhos"].get(OBIDOS) or {}).get("rcm")
        out.append({
            "date": day, "fwi": likely, "fwi_worst": worst, "classe": pm.fwi_class(likely),
            "classe_worst": pm.fwi_class(worst), "prob": prob, "confianca": conf, "rcm": ipma,
            "models": {n: r["fwi"] for n, r in rows.items()},
            **{k: med(k) for k in ("ffmc", "dmc", "dc", "isi", "bui", "dsr", "t", "h", "w", "r")},
            "tmax": mx("tmax"), "hmin": mx("hmin", low=True), "wmax": mx("wmax"), "gmax": mx("gmax"),
            "haines": mx("haines"), "rule30": mx("rule30"),
        })
    return out


def hourly(models, now):
    """Séries horárias das próximas 72 h para o meteograma."""
    start = now.replace(minute=0, second=0, microsecond=0)
    times = [start + timedelta(hours=i) for i in range(73)]
    out = {"times": [t.isoformat() for t in times], "models": {}}
    for name, m in models.items():
        s = m["series"]
        out["models"][name] = {k: [r1(at(s, key, t)) for t in times] for k, key in
                               (("t", "temperature_2m"), ("h", "relative_humidity_2m"),
                                ("w", "wind_speed_10m"), ("g", "wind_gusts_10m"))}
    return out


def alerts(report, previous):
    """Mensagens novas: subida do RCM do IPMA para Muito elevado/Máximo em Óbidos, ou FWI provável
    ≥ Muito elevado nos próximos 3 dias. Cada (dia, tipo, nível) é notificado uma vez."""
    sent = set(tuple(x) for x in (previous or {}).get("notified", []))
    new, keys = [], set()
    for d in report["daily"][:3]:
        label = datetime.fromisoformat(d["date"]).strftime("%d/%m")
        if d.get("rcm") and d["rcm"] >= 4:
            key = (d["date"], "rcm", d["rcm"])
            keys.add(key)
            if key not in sent:
                new.append(f"{label}: perigo de incêndio rural IPMA {pm.RCM_NAMES[d['rcm']].upper()} em Óbidos. "
                           f"{pm.USO_FOGO[d['rcm']]}")
        if d["classe"] is not None and d["classe"] >= 3:
            key = (d["date"], "fwi", d["classe"])
            keys.add(key)
            if key not in sent:
                new.append(f"{label}: FWI {d['fwi']:g} ({pm.CLASS_NAMES[d['classe']]}), até {d['fwi_worst']:g}. "
                           f"Humidade mín. {d['hmin']:g} %, rajada até {d['gmax']:g} km/h. "
                           f"Potencial: incêndios {d.get('dimensao') or '—'}"
                           + (" · DIA EXTREMO (DSR ≥ P90 local)." if d.get("extremo") else "."))
    keep = sorted(k for k in sent | keys if k[0] >= report["daily"][0]["date"]) if report["daily"] else []
    return new, [list(k) for k in keep]


def run(previous=None, now=None):
    now = now or datetime.now(UTC)
    today = now.astimezone(LISBON).date()
    issues, models, ens = {}, {}, {}
    for name, model in DET.items():
        try:
            series = load_det(model, days=DAYS.get(name, 8))
            rows, _ = model_days(series, today)
            models[name] = {"series": series, "days": rows}
        except Exception as error:  # noqa: BLE001
            issues[name] = str(error)[:160]
    base = state_before(models.get("ECMWF", {}).get("days", []), today) or next(
        (state_before(m["days"], today) for m in models.values() if state_before(m["days"], today)), None)
    for name, (model, n) in ENS.items():
        try:
            if base is None:
                raise ValueError("Sem estado inicial dos modelos determinísticos")
            ens[name] = ensemble_days(load_ens(model, n), base, today)
        except Exception as error:  # noqa: BLE001
            issues[name] = str(error)[:160]
    try:
        rcm_days = rcm(now)
    except Exception as error:  # noqa: BLE001
        rcm_days, issues["IPMA RCM"] = [], str(error)[:160]
    try:
        ipma_points = ipma_fwi(now)
    except Exception as error:  # noqa: BLE001
        ipma_points = {"dias": {}, "tentativas": [str(error)[:120]]}
    try:
        obs = observed(now)
    except Exception as error:  # noqa: BLE001
        obs, issues["IPMA observações"] = [], str(error)[:160]
    clima = (previous or {}).get("clima")
    if not clima or clima.get("version") != CLIMA_VERSION:
        try:
            clima = climatology()
        except Exception as error:  # noqa: BLE001
            clima, issues["Climatologia"] = None, str(error)[:300]
    if not models:
        raise SystemExit("Nenhum modelo disponível: " + json.dumps(issues, ensure_ascii=False))
    report = {
        "generatedAt": now.isoformat(), "today": today.isoformat(), "issues": issues,
        "rcm": rcm_days, "ensemble": ens, "observed": obs, "clima": clima, "ipma_fwi": ipma_points,
        "models": {n: {"days": m["days"][-(HORIZON + 30):]} for n, m in models.items()},  # 30 dias de tendência
        "daily": summary(models, ens, rcm_days, today), "hourly": hourly(models, now),
    }
    for d in report["daily"]:
        official = (ipma_points.get("dias") or {}).get(d["date"])
        if official:
            st = official["estacoes"]
            d["ipma_fwi"] = {k: r1(statistics.median([x[k] for x in st if isinstance(x.get(k), (int, float))]))
                             if any(isinstance(x.get(k), (int, float)) for x in st) else None
                             for k in ("fwi", "ffmc", "dmc", "dc", "isi", "bui")}
            d["ipma_fwi"]["estacoes"] = ", ".join(x["estacao"] for x in st[:4] if x.get("estacao"))
        d["mfino"] = r1(pm.dead_moisture(d.get("ffmc")))
        d["secura"] = (pm.secura(d["mfino"]) or {}).get("nome")
        d["tipologia"] = pm.tipologia(d.get("wmax"), d.get("haines"), d.get("gmax"))
        d["dimensao"] = pm.size_potential(d["fwi"])
        d["dimensao_worst"] = pm.size_potential(d["fwi_worst"])
        if clima:
            d["fwi_pct"] = pm.percentile_rank(d["fwi"], clima["fwi"])
            d["dsr_pct"] = pm.percentile_rank(d["dsr"], clima["dsr"])
            d["extremo"] = d["dsr"] is not None and d["dsr"] >= clima["dsr"]["p90"]
    report["alerts"], report["notified"] = alerts(report, previous)
    return report


def feed(report):
    """Resumo compacto para a Plataforma de Gestão SMPC (fogo-feed.json, CORS aberto)."""
    def nivel_rcm(r):
        return {"nivel": r, "nome": pm.RCM_NAMES.get(r), "cor": pm.RCM_COLORS.get(r)} if r else None
    days = []
    for d in report.get("daily", []):
        days.append({
            "data": d["date"], "perigo_ipma": nivel_rcm(d.get("rcm")),
            "fwi": {"provavel": d["fwi"], "gravoso": d["fwi_worst"], "classe": pm.CLASS_NAMES[d["classe"]],
                    "cor": pm.CLASS_COLORS[d["classe"]], "percentil_local": d.get("fwi_pct")},
            "componentes": {k: d.get(k) for k in ("ffmc", "dmc", "dc", "isi", "bui", "dsr")},
            "combustivel_fino_morto_pct": d.get("mfino"), "secura": d.get("secura"),
            "tipologia": d.get("tipologia"), "dimensao_potencial": d.get("dimensao"),
            "dia_extremo": d.get("extremo"), "temp_max": d.get("tmax"), "hr_min": d.get("hmin"),
            "rajada_max": d.get("gmax"), "haines": d.get("haines"),
            "uso_do_fogo": pm.USO_FOGO.get(d.get("rcm") or 1)})
    return {"versao": 1, "gerado_em": report["generatedAt"],
            "fonte": "SMPC Óbidos · FWI multimodelo (Open-Meteo) e RCM/PIR oficial do IPMA — apoio à decisão",
            "validade": {"atrasado_apos_min": 120, "sem_dados_apos_h": 6}, "dias": days,
            "ligacoes": {"perigo_ipma": "https://www.ipma.pt/pt/riscoincendio/rcm.pt/"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--previous")
    ap.add_argument("--output", required=True)
    ap.add_argument("--feed")
    a = ap.parse_args()
    previous = None
    if a.previous and Path(a.previous).exists():
        try:
            previous = json.loads(Path(a.previous).read_text(encoding="utf-8"))
        except ValueError:
            previous = None
    report = run(previous)
    Path(a.output).write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if a.feed:
        Path(a.feed).write_text(json.dumps(feed(report), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"FWI hoje: {report['daily'][0]['fwi'] if report['daily'] else '—'} · falhas: {list(report['issues'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
