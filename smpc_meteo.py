"""Reanálise de Óbidos. Só recolhe, avalia e guarda dados; não envia mensagens."""
import argparse
import json
import sys
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import archive
import certeza
import meteogram
import nowcast
import observations
import params
import official as official_mod
import risk
import storm
import tempestade
import tendencia

UTC = timezone.utc
H = timedelta(hours=1)
LISBON = ZoneInfo("Europe/Lisbon")
IPMA = "https://api.ipma.pt/open-data/forecast/warnings/warnings_www.json"
CRITERIOS = "https://www.ipma.pt/pt/enciclopedia/otempo/sam/index.html?page=criterios.xml"
LAT, LON = 39.36, -9.16
SEA_LAT, SEA_LON = 39.42, -9.30  # ao largo da Foz do Arelho (o modelo de ondas não tem valores em terra)
# (unidade, Amarelo, Laranja, Vermelho) dos parâmetros com critério IPMA; definição completa em params.py
LIMITS = {k: (m["unit"], *m["thr"]) for k, m in params.METRICS.items() if m.get("thr")}
LEVELS = ["Sem aviso meteorológico IPMA", "Amarelo", "Laranja", "Vermelho"]
OFFICIAL = {"yellow": "Amarelo", "orange": "Laranja", "red": "Vermelho"}
ICONS = {"Amarelo": "🟡", "Laranja": "🟠", "Vermelho": "🔴"}
SOURCES = {
    "GFS": ("forecast", "ncep_gfs_global", False),
    "ECMWF": ("forecast", "ecmwf_ifs025", False),
    "ICON": ("forecast", "icon_seamless", False),
    "Météo-France": ("forecast", "meteofrance_seamless", False),  # AROME (alta resolução) + ARPEGE
    "NOAA GEFS": ("ensemble", "ncep_gefs025", True),
    "ECMWF ENS": ("ensemble", "ecmwf_ifs025_ensemble", True),
    # Ondas (Open-Meteo Marine): altura e período, para a potência das ondas da agitação marítima
    "MF-Wave": ("marine", "meteofrance_wave", False),
    "ECMWF WAM": ("marine", "ecmwf_wam025", False),
    "GFS-Wave": ("marine", "ncep_gfswave025", False),
}
N_EXPECTED = {"NOAA GEFS": 31, "ECMWF ENS": 51}
FORECAST_DAYS = {"Météo-France": 4, "MF-Wave": 7, "ECMWF WAM": 7, "GFS-Wave": 7}  # horizonte disponível no modelo


def dt(x):
    t = datetime.fromisoformat(x)
    return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


def local(x):
    return dt(x).astimezone(LISBON).strftime("%d/%m %H:%M %Z")


def get_json(url, headers=None):
    with urlopen(Request(url, headers={"User-Agent": "SMPC-Obidos-meteo/1.0", **(headers or {})}),
                 timeout=20) as response:
        return json.load(response)


def warnings(now):
    raw = get_json(IPMA)
    if not isinstance(raw, list) or any(not isinstance(x, dict) or
                                       "idAreaAviso" not in x for x in raw):
        raise ValueError("Formato inesperado dos avisos IPMA")
    found = {}
    for row in raw:
        if row["idAreaAviso"] != "LRA":
            continue
        severity = row.get("awarenessLevelID")
        if severity == "green":
            continue
        if severity not in OFFICIAL or not row.get("awarenessTypeName"):
            raise ValueError("Aviso IPMA de Leiria sem nível ou fenómeno reconhecível")
        start, end = dt(row["startTime"]), dt(row["endTime"])
        if end <= start:
            raise ValueError("Validade IPMA inválida")
        if end <= now:
            continue
        alert = {"level": OFFICIAL[severity], "phenomenon": row["awarenessTypeName"],
                 "start": start.isoformat(), "end": end.isoformat(), "description": row.get("text") or "",
                 "issued": row.get("issuedAt")}
        found[warning_key(alert)] = alert
    return [found[k] for k in sorted(found)]


def region_warnings(now):
    """Avisos IPMA (≥ Amarelo) de todos os distritos do continente, para o mapa."""
    raw = get_json(IPMA)
    if not isinstance(raw, list):
        raise ValueError("Formato inesperado dos avisos IPMA")
    out = []
    for row in raw:
        severity = row.get("awarenessLevelID")
        if severity not in OFFICIAL or not row.get("awarenessTypeName") or not row.get("idAreaAviso"):
            continue
        try:
            start, end = dt(row["startTime"]), dt(row["endTime"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > now and end > start:
            out.append({"area": row["idAreaAviso"], "level": OFFICIAL[severity], "phenomenon": row["awarenessTypeName"],
                        "start": start.isoformat(), "end": end.isoformat(), "description": row.get("text") or ""})
    return sorted(out, key=lambda w: (w["area"], w["start"], w["phenomenon"]))


def warning_key(a):
    return (a["phenomenon"], a["level"], a["start"], a["end"], a["description"])


def level(metric, value):
    return params.level(metric, value)


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def load_model(name, lat=LAT, lon=LON):
    service, model, ensemble = SOURCES[name]
    marine = service == "marine"
    wanted = params.MARINE_VARS if marine else params.ATM_VARS
    host = {"forecast": "api", "ensemble": "ensemble-api", "marine": "marine-api"}[service]
    url = f"https://{host}.open-meteo.com/v1/{service}?" + urlencode({
        "latitude": SEA_LAT if marine else lat, "longitude": SEA_LON if marine else lon,
        "models": model, "timezone": "GMT", "past_days": 2, "forecast_days": FORECAST_DAYS.get(name, 9),
        "hourly": ",".join(wanted), **({} if marine else {"wind_speed_unit": "kmh", "precipitation_unit": "mm"}),
    })
    data = get_json(url)
    hourly = data["hourly"]
    times = [dt(t) for t in hourly["time"]]
    if len(set(times)) != len(times) or sorted(times) != times or not times:
        raise ValueError("Validades inválidas")
    series = {base: {} for base in wanted}
    units = data.get("hourly_units", {})
    for base, collection in series.items():
        for key, vals in hourly.items():
            match = re.fullmatch(re.escape(base) + r"(?:_member(\d+))?", key)
            if not match or len(vals) != len(times) or units.get(key) != wanted[base]:
                continue
            member = int(match.group(1) or 0)
            if ensemble and member >= N_EXPECTED[name]:
                continue
            values = {t: float(v) for t, v in zip(times, vals)
                      if finite(v) and (base in params.SIGNED or v >= 0)}
            if values:
                collection[member] = values
    core = "wave_height" if marine else "precipitation"
    if not series.get(core):
        raise ValueError("Nenhuma variável válida")
    if marine:
        series["wave_power"] = params.wave_power(name, series)
        if not series["wave_power"]:
            raise ValueError("Sem período das ondas")
    return series


def summarize(name, series, start, end, group):
    rows = []
    ensemble = SOURCES[name][2]
    for metric in params.METRICS:
        if not params.has_levels(metric) or not params.applies(metric, name, SOURCES):
            continue
        if metric == "Chuva 1h" and group == "+72 a +168 h":
            continue  # a grelha horária interpolada não resolve extremos de 1 h
        member_peaks = [p for p in (params.peak(metric, mb, start, end) for mb in params.members(series)) if p]
        if not member_peaks:
            continue
        if ensemble:
            n, N = len(member_peaks), N_EXPECTED[name]
            if n < math.ceil(N * 0.8):
                rows.append({"source": name, "window": group, "metric": metric, "n": n,
                             "N": N, "probability": None})
                continue
            probabilities = {LEVELS[k]: sum(level(metric, x[0]) >= k for x in member_peaks)
                             for k in (1, 2, 3)}
            rows.append({"source": name, "window": group, "metric": metric, "n": n,
                         "N": N, "probability": probabilities})
        else:
            value, t0, t1 = member_peaks[0]
            rows.append({"source": name, "window": group, "metric": metric,
                         "value": round(value, 2), "level": level(metric, value),
                         "start": t0.isoformat(), "end": t1.isoformat()})
    return rows


def material(previous, report):
    changes = []
    prior = previous.get("last_valid_warnings")
    if report["warnings"] is not None:
        new = {warning_key(a): a for a in report["warnings"]}
        old = {warning_key(a): a for a in prior or []}
        for k in new.keys() - old.keys():
            if prior is not None or new[k]["level"] in {"Laranja", "Vermelho"}:
                changes.append(f"IPMA: {new[k]['level']} · {new[k]['phenomenon']} · "
                               f"{local(new[k]['start'])}–{local(new[k]['end'])}")
        for k in old.keys() - new.keys():
            if dt(old[k]["end"]) > dt(report["generatedAt"]):
                changes.append(f"IPMA: aviso anterior alterado ou retirado · {old[k]['phenomenon']} · "
                               f"{local(old[k]['start'])}–{local(old[k]['end'])}")
    for metric in ("Rajada", "Chuva 6h"):
        current = report["signal_baseline"].get(metric)
        before = previous.get("signal_baseline", {}).get(metric)
        if not current or current == before:
            continue
        if current["level"] >= 2 and (not before or before["level"] != current["level"]
                or abs(dt(current["end"]) - dt(before["end"])) >= 3*H):
            changes.append(f"Previsão: {metric} · sinal concordante · {local(current['end'])}")
    def top(s):
        return s["scenarios"][0] if s and s.get("scenarios") else None
    new_top, old_top = top(report.get("storm")), top(previous.get("storm"))
    if (new_top and new_top["scenario"] != storm.NO_STORM and
            (not old_top or old_top["scenario"] != new_top["scenario"])):
        changes.append(f"Depressão: cenário mais provável {new_top['scenario'].lower()} · "
                       f"máxima aproximação ~{local(new_top['t_median'])} · "
                       f"{new_top['share']:.0%} dos membros · pressão central ~{new_top['p_median']:g} hPa")
    changes += observations.changes(previous.get("observed"), report.get("observed"))
    return sorted(set(changes))


def run(previous, now=None, tracks=True, force_storm=False):
    now = now or datetime.now(UTC)
    hour = now.replace(minute=0, second=0, microsecond=0)
    # Inclui a hora em curso; os gráficos representam intervalos, não observações.
    windows = [("0–6 h", 0, 6), ("0–24 h", 0, 24), ("24–48 h", 24, 48),
               ("48–72 h", 48, 72)]
    extended_slot = hour.astimezone(LISBON).hour in {0, 6, 12, 18}
    extended = extended_slot or not previous.get("extendedAt")
    if extended:
        windows.append(("+72 a +168 h", 72, 168))
    active = list(SOURCES)
    issues, rows, loaded = {}, [], {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        ipma = pool.submit(warnings, now)
        region = pool.submit(region_warnings, now)
        pending = {name: pool.submit(load_model, name) for name in active}
        try:
            official = ipma.result()
        except Exception as error:
            official = None
            issues["IPMA"] = str(error)
        try:
            region_list = region.result()
        except Exception as error:
            region_list = None
            issues["IPMA (mapa)"] = str(error)
        for name, future in pending.items():
            try:
                data = future.result()
                loaded[name] = data
                groups = windows
                result = [row for group, a, b in groups
                          for row in summarize(name, data, hour+a*H, hour+b*H, group)]
                if not result:
                    raise ValueError("Sem amostras válidas nas janelas analisadas")
                rows.extend(result)
            except Exception as error:
                issues[name] = str(error)
    signals = dict(previous.get("signal_baseline", {}))
    for metric in ("Rajada", "Chuva 6h"):
        picks = {name: next((r for r in rows if r["source"] == name and r["metric"] == metric
                             and r["window"] == "0–24 h"), None) for name in ("GFS", "ECMWF")}
        if all(picks.values()):
            a, b = picks.values()
            agreed = min(a["level"], b["level"]) if abs(dt(a["end"]) - dt(b["end"])) <= 3*H else 0
            signals[metric] = {"level": agreed, "end": a["end"]}
    reasons = storm.triggers(rows, official)
    if force_storm and not reasons:
        reasons = ["Cálculo forçado manualmente"]
    prior_storm = previous.get("storm")
    storm_report = None
    if reasons:
        storm_report = prior_storm
        recent = (prior_storm and not force_storm and
                  now - dt(prior_storm["generatedAt"]) < 6 * H)  # limita o consumo da API (grelha de 150 pontos)
        if tracks and not recent:
            try:
                storm_report = storm.analyse(get_json, now, reasons)
            except Exception as error:
                issues["Trajetórias"] = str(error)
    try:
        observed = observations.collect(get_json, now)
    except Exception as error:
        observed = None
        issues["Observações IPMA"] = str(error)
    named_storm, _ = tempestade.collect(now, previous.get("named_storm"))
    report = {"generatedAt": now.isoformat(), "anchor": hour.isoformat(), "warnings": official,
              "last_valid_warnings": official if official is not None else previous.get("last_valid_warnings"),
              "issues": issues, "rows": rows, "signal_baseline": signals,
              "extendedAt": now.isoformat() if extended else previous.get("extendedAt"),
              "extendedRows": [r for r in rows if r["window"] == "+72 a +168 h"]
                              if extended else previous.get("extendedRows", []),
              "extendedIssues": issues if extended else previous.get("extendedIssues", {}),
              "storm": storm_report, "observed": observed, "region_warnings": region_list,
              "named_storm": named_storm}
    try:
        report["meteogram"] = meteogram.build(loaded, SOURCES, now, N_EXPECTED)
    except Exception as error:
        report["meteogram"] = None
        issues["Meteogramas"] = str(error)
    report["risk"] = risk.assess(sys.modules[__name__], loaded, now, official, observed)
    for item in report["risk"]["items"]:
        item["certain"] = certeza.nivel(item)  # nível que se pode anunciar (critério de certeza)
    try:
        report["trend"] = tendencia.calcular(report, now)  # 72 h às 168 h; precisa de report["risk"]
    except Exception as error:
        report["trend"] = None
        issues["Tendência"] = str(error)
    try:
        report["nowcast"] = nowcast.verify(observed, report.get("meteogram"), now)
        nowcast.attach(report["risk"], report["nowcast"])
    except Exception as error:
        report["nowcast"] = None
        issues["Verificação (nowcast)"] = str(error)
    report["alerts"] = risk.alerts(sys.modules[__name__], previous.get("risk"), report["risk"])
    report["watch"] = risk.watch(sys.modules[__name__], report["risk"], official, observed, storm_report, now)
    if previous.get("watch", {}).get("active") and report["watch"]["active"]:
        report["watch"]["since"] = previous["watch"].get("since", report["watch"]["since"])
    report["alerts"] += risk.early_alerts(previous.get("watch"), report["watch"])
    report["episode"], report["archive"] = archive.update(previous.get("episode"), report, now)
    if report["warnings"] is not None:
        # Técnicos: avisos IPMA ≥ Amarelo de fenómenos que a análise dos modelos não cobre
        tech, report["official_notified"] = official_mod.diff(
            previous.get("official_notified"), report["warnings"], now, min_level=1,
            phenomena=set(official_mod.PHEN) - {"Vento", "Precipitação"})
        report["alerts"] += [f"{official_mod.DOT[e['level']]} IPMA · {e['phenomenon']} {e['level']}"
                             f"{' (agravamento)' if e['change'] == 'agravamento' else ''} · "
                             f"{local(e['start'])} – {local(e['end'])}" for e in tech]
        # Público: todos os avisos IPMA, sem repetir o mesmo nível no mesmo período ou dia
        report["public_items"], report["public_notified"] = official_mod.diff(
            previous.get("public_notified"), report["warnings"], now, min_level=1)
    else:
        report["official_notified"] = previous.get("official_notified")
        report["public_items"], report["public_notified"] = [], previous.get("public_notified")
    prior_failures = previous.get("consecutive_failures", {})
    report["consecutive_failures"] = {name: (prior_failures.get(name, 0) + 1) if name in issues else 0
                                      for name in ["IPMA", "Observações IPMA", *active]}
    report["changes"] = material(previous, report)
    before = previous.get("last_valid_warnings") or []
    live_keys = {warning_key(w) for w in official or []}
    report["withdrawn"] = [w for w in before if official is not None and
                           warning_key(w) not in live_keys and dt(w["end"]) > now]
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--previous", default="snapshot.json")
    parser.add_argument("--output", default="snapshot.json")
    parser.add_argument("--force-storm", action="store_true",
                        help="calcular trajetórias mesmo sem sinal de tempestade")
    parser.add_argument("--skip-if-calm", action="store_true",
                        help="não reanalisar se não houver vigilância reforçada e a última análise tiver < 50 min")
    args = parser.parse_args()
    previous = Path(args.previous)
    if args.skip_if_calm and previous.exists():
        prior = json.loads(previous.read_text())
        age = datetime.now(timezone.utc) - dt(prior["generatedAt"])
        if not prior.get("watch", {}).get("active") and age < timedelta(minutes=50):
            print(f"Sem vigilância reforçada e última análise há {age.seconds // 60} min: nada a fazer.")
            return
    result = run(json.loads(previous.read_text()) if previous.exists() else {},
                 force_storm=args.force_storm)
    output = Path(args.output)
    temp = output.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(output)
    print(f'{result["generatedAt"]}: {len(result["rows"])} resultados; '
          f'{len(result["changes"])} sinais para revisão; fontes com falha: {", ".join(result["issues"]) or "nenhuma"}')


if __name__ == "__main__":
    main()
