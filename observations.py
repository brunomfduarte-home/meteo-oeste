"""Observações das estações do IPMA perto de Óbidos e verificação dos modelos.

- Últimas observações horárias (vento médio, direção, precipitação, pressão, temperatura)
  das estações IPMA num raio de 40 km.
- Verificação dos modelos nas últimas 12 h: erro médio absoluto do vento e da pressão e
  desvio da precipitação acumulada, na estação de referência (a mais próxima com dados).
- Só é indicado um modelo preferencial quando as observações o sustentam claramente.

Nota: a API aberta do IPMA não publica rajadas observadas, só vento médio.
"""
import math
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

UTC = timezone.utc
OBIDOS = (39.36, -9.16)
RADIUS_KM = 40
MAP_RADIUS_KM = 75  # estações mostradas no mapa de observações
STATIONS_URL = "https://api.ipma.pt/open-data/observation/meteorology/stations/stations.json"
OBS_URL = "https://api.ipma.pt/open-data/observation/meteorology/stations/observations.json"
VERIFY_HOURS = 12
MIN_HOURS = 6
VERIFY_STATIONS = 3
COAST_LON = -9.3   # estações a oeste disto são do litoral (Cabo Carvoeiro, Santa Cruz)
NOWCAST_COASTAL, NOWCAST_INLAND = 2, 2  # estações usadas no nowcast
CALM_WIND = 10   # km/h: abaixo disto (e sem chuva) a comparação do vento é pouco informativa
CALM_RAIN = 1.0  # mm em 12 h
VERIFY_MODELS = {"ECMWF": "ecmwf_ifs025", "GFS": "ncep_gfs_global", "ICON": "icon_seamless"}
DIRECTIONS = {1: "N", 2: "NE", 3: "E", 4: "SE", 5: "S", 6: "SW", 7: "W", 8: "NW", 9: "N"}
OBS_RAIN_LIMITS = [10, 21, 41]  # mm/1h, critérios IPMA (amarelo, laranja, vermelho)


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1, h)))


def value(record, key):
    v = (record or {}).get(key)
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) and v > -90 else None


def stations_near(raw, radius=RADIUS_KM):
    features = raw.get("features", []) if isinstance(raw, dict) else raw
    out = []
    for f in features or []:
        props = f.get("properties", {})
        coords = (f.get("geometry") or {}).get("coordinates")
        if not coords or props.get("idEstacao") is None:
            continue
        lon, lat = float(coords[0]), float(coords[1])
        d = km(OBIDOS, (lat, lon))
        if d <= radius:
            out.append({"id": str(props["idEstacao"]), "name": props.get("localEstacao", str(props["idEstacao"])),
                        "lat": lat, "lon": lon, "km": round(d), "coastal": lon <= COAST_LON})
    return sorted(out, key=lambda s: s["km"])


def series(obs, station_id):
    rows = []
    for stamp, by_station in obs.items():
        rec = (by_station or {}).get(station_id)
        if not rec:
            continue
        t = datetime.fromisoformat(stamp).replace(tzinfo=UTC)
        rows.append({"t": t, "wind": value(rec, "intensidadeVentoKM"), "dir": rec.get("idDireccVento"),
                     "rain": value(rec, "precAcumulada"), "pressure": value(rec, "pressao"),
                     "temp": value(rec, "temperatura"), "humidity": value(rec, "humidade")})
    return sorted(rows, key=lambda r: r["t"])


def model_series(get_json, station, now):
    url = "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": station["lat"], "longitude": station["lon"], "models": ",".join(VERIFY_MODELS.values()),
        "hourly": "wind_speed_10m,precipitation,pressure_msl,temperature_2m", "past_days": 1, "forecast_days": 1,
        "timezone": "GMT"})
    hourly = get_json(url)["hourly"]
    times = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in hourly["time"]]
    out = {}
    for name, model in VERIFY_MODELS.items():
        cols = {k: hourly.get(f"{k}_{model}") for k in ("wind_speed_10m", "precipitation", "pressure_msl")}
        if not all(cols.values()):
            continue
        temp = hourly.get(f"temperature_2m_{model}") or [None] * len(times)
        out[name] = {t: {"wind": cols["wind_speed_10m"][i], "rain": cols["precipitation"][i],
                         "pressure": cols["pressure_msl"][i], "temp": temp[i]}
                     for i, t in enumerate(times) if t <= now}
    return out


def verify(samples, now):
    """samples: lista de (observações da estação, séries dos modelos nessa estação)."""
    since = now - timedelta(hours=VERIFY_HOURS)
    result = {}
    for name in VERIFY_MODELS:
        pairs = [(r, models[name][r["t"]]) for observed, models in samples if name in models
                 for r in observed if r["t"] > since and r["t"] in models[name]]
        wind = [abs(m["wind"] - o["wind"]) for o, m in pairs if o["wind"] is not None and m["wind"] is not None]
        press = [abs(m["pressure"] - o["pressure"]) for o, m in pairs
                 if o["pressure"] is not None and m["pressure"] is not None]
        rain = [(o["rain"], m["rain"]) for o, m in pairs if o["rain"] is not None and m["rain"] is not None]
        if not pairs:
            continue
        result[name] = {
            "hours": len(pairs),
            "wind_mae": round(sum(wind) / len(wind), 1) if len(wind) >= MIN_HOURS else None,
            "pressure_mae": round(sum(press) / len(press), 1) if len(press) >= MIN_HOURS else None,
            "rain_obs": round(sum(o for o, _ in rain), 1) if len(rain) >= MIN_HOURS else None,
            "rain_model": round(sum(m for _, m in rain), 1) if len(rain) >= MIN_HOURS else None,
        }
    return result


def preferred(scores, calm=False):
    """Modelo preferencial só se tiver o menor erro de vento com margem ≥ 20 % e não for pior na pressão."""
    if calm:
        return None, ("Condições calmas e sem chuva: a comparação ainda não distingue os modelos, "
                      "por isso nenhum é destacado.")
    wind = sorted((s["wind_mae"], k) for k, s in scores.items() if s["wind_mae"] is not None)
    if len(wind) < 2:
        return None, "Sem observações suficientes para comparar os modelos."
    (best, name), (second, _) = wind[0], wind[1]
    if second <= 0 or best > 0.8 * second:
        return None, "Os modelos têm desempenho semelhante face às observações: nenhum é destacado."
    press = [(s["pressure_mae"], k) for k, s in scores.items() if s["pressure_mae"] is not None]
    if press and scores[name]["pressure_mae"] is not None and scores[name]["pressure_mae"] > min(press)[0] + 1:
        return None, f"{name} acerta melhor no vento mas não na pressão: nenhum modelo é destacado."
    return name, (f"{name} é o que melhor acompanha as observações nas últimas {VERIFY_HOURS} h "
                  f"(erro médio do vento {best:g} km/h, contra {second:g} km/h no seguinte).")


def collect(get_json, now):
    raw_stations = get_json(STATIONS_URL)
    stations = stations_near(raw_stations)
    if not stations:
        raise ValueError("Sem estações IPMA no raio definido")
    obs = get_json(OBS_URL)
    out, samples = [], []
    map_stations = [x for x in (summary(s, series(obs, s["id"]))
                                for s in stations_near(raw_stations, MAP_RADIUS_KM)) if x]
    for s in stations:
        rows = series(obs, s["id"])
        item = summary(s, rows)
        if not item:
            continue
        out.append(item)
        if len(samples) < VERIFY_STATIONS and sum(r["wind"] is not None for r in rows) >= MIN_HOURS:
            samples.append((s, rows))
    if not out:
        raise ValueError("Estações próximas sem observações recentes")
    report = {"stations": out, "map_stations": map_stations, "verification": None, "history": None,
              "nowcast_stations": []}
    return _finish(report, get_json, obs, stations, out, samples, now)


def summary(s, rows):
    """Última observação de uma estação e máximos/acumulados das últimas 24 h."""
    latest = next((r for r in reversed(rows) if any(r[k] is not None for k in ("wind", "rain", "pressure", "temp"))),
                  None)
    if not latest:
        return None
    last6 = [r["rain"] for r in rows if r["t"] > latest["t"] - timedelta(hours=6) and r["rain"] is not None]
    last24 = [r["rain"] for r in rows if r["rain"] is not None]
    return ({**s, "t": latest["t"].isoformat(), "wind": latest["wind"],
                    "dir": DIRECTIONS.get(latest["dir"]), "rain_1h": latest["rain"],
                    "rain_6h": round(sum(last6), 1) if last6 else None,
                    "rain_24h": round(sum(last24), 1) if last24 else None,
                    "pressure": latest["pressure"], "temp": latest["temp"], "humidity": latest["humidity"],
                    "max_rain_1h": max(last24) if last24 else None,
                    "max_wind": max((r["wind"] for r in rows if r["wind"] is not None), default=None),
                    "temp_max": max((r["temp"] for r in rows if r["temp"] is not None), default=None),
                    "temp_min": min((r["temp"] for r in rows if r["temp"] is not None), default=None)})


def _finish(report, get_json, obs, stations, out, samples, now):
    # Nowcast: estações do litoral e do interior próximo, cada uma comparada com a previsão no seu local
    with_data = {s["id"]: s for s in out}
    coastal = [s for s in stations if s["coastal"] and s["id"] in with_data][:NOWCAST_COASTAL]
    inland = [s for s in stations if not s["coastal"] and s["id"] in with_data][:NOWCAST_INLAND]
    cache = {}
    for s in sorted(coastal + inland, key=lambda s: s["km"]):
        rows = [r for r in series(obs, s["id"]) if r["t"] > now - timedelta(hours=13)]
        try:
            models = cache[s["id"]] = model_series(get_json, s, now)
        except Exception as error:
            report.setdefault("nowcast_issues", {})[s["name"]] = str(error)[:120]
            continue
        report["nowcast_stations"].append({
            "name": s["name"], "km": s["km"], "coastal": s["coastal"],
            "rows": [{"t": r["t"].isoformat(), "wind": r["wind"], "rain": r["rain"], "temp": r["temp"]} for r in rows],
            "models": {name: {t.isoformat(): v for t, v in m.items() if t > now - timedelta(hours=13)}
                       for name, m in models.items()}})
    if samples:
        station, rows = samples[0]
        report["history"] = {"station": station["name"], "rows": [
            {"t": r["t"].isoformat(), "wind": r["wind"], "rain": r["rain"], "temp": r["temp"],
             "humidity": r["humidity"], "pressure": r["pressure"]} for r in rows]}
    if samples:
        pairs = [(rows, cache.get(station["id"]) or model_series(get_json, station, now)) for station, rows in samples]
        scores = verify(pairs, now)
        since = now - timedelta(hours=VERIFY_HOURS)
        recent = [r for _, rows in samples for r in rows if r["t"] > since]
        winds = [r["wind"] for r in recent if r["wind"] is not None]
        rain = sum(r["rain"] for r in recent if r["rain"] is not None) / len(samples)
        calm = (sum(winds) / len(winds) if winds else 0) < CALM_WIND and rain < CALM_RAIN
        best, note = preferred(scores, calm)
        report["verification"] = {"stations": [s["name"] for s, _ in samples], "hours": VERIFY_HOURS,
                                  "scores": scores, "preferred": best, "note": note, "calm": calm}
    return report


def changes(previous, current):
    """Alterações a notificar: precipitação observada acima dos critérios do IPMA."""
    lines = []
    old = {s["id"]: s for s in ((previous or {}).get("stations") or [])}
    for s in (current or {}).get("stations") or []:
        level = sum(1 for lim in OBS_RAIN_LIMITS if (s["rain_1h"] or 0) >= lim)
        prior = old.get(s["id"])
        prior_level = sum(1 for lim in OBS_RAIN_LIMITS if prior and (prior["rain_1h"] or 0) >= lim)
        if level > prior_level:  # só quando sobe de nível, para não repetir a cada hora
            name = ["Amarelo", "Laranja", "Vermelho"][level - 1]
            lines.append(f"Observado: {s['rain_1h']:g} mm/1h em {s['name']} ({name} pelos critérios IPMA)")
    return lines
