"""Arquivo de episódios de aviso meteorológico.

Um episódio abre quando a vigilância reforçada fica ativa e fecha 12 h depois de ela terminar.
Em cada análise do episódio guarda-se um registo compacto: previsão por parâmetro, avisos IPMA,
observado nas estações e notificações enviadas. Os meteogramas completos são guardados a cada 3 h.
No fecho é criado um resumo: antecedência dos alertas, picos observados e previsto vs. observado.

Os ficheiros ficam no ramo `meteo-arquivo`, em episodios/<id>/:
  registos.json · meteograma-AAAAMMDDHHMM.json · resumo.json, e episodios/index.json

Uso no workflow:  python archive.py SNAPSHOT PASTA_DO_RAMO
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

CLOSE_AFTER = timedelta(hours=12)
METEOGRAM_EVERY = timedelta(hours=3)
LEVELS = ["Sem aviso meteorológico IPMA", "Amarelo", "Laranja", "Vermelho"]


def dt(v):
    t = datetime.fromisoformat(v)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def compact(report):
    items = []
    for i in (report.get("risk") or {}).get("items", []):
        if "error" in i:
            continue
        items.append({
            "metric": i["metric"], "unit": i["unit"], "level": i["level"], "probability": i.get("probability"),
            "likely": i.get("likely"), "worst": i.get("worst"), "onset": i.get("onset"),
            "deterministic": {k: v["value"] for k, v in (i.get("deterministic") or {}).items()},
            "agreement": (i.get("agreement") or {}).get("grade"),
        })
    stations = [{k: s.get(k) for k in ("name", "t", "wind", "rain_1h", "rain_6h", "rain_24h", "pressure")}
                for s in (report.get("observed") or {}).get("stations", [])]
    return {"t": report["generatedAt"], "risk": items, "warnings": report.get("warnings"),
            "observed": stations, "alerts": report.get("alerts", []),
            "watch": (report.get("watch") or {}).get("reasons", [])}


def update(previous_episode, report, now):
    """Devolve (estado do episódio, pacote a arquivar ou None)."""
    active = (report.get("watch") or {}).get("active")
    ep = dict(previous_episode) if previous_episode else None
    if ep is None and not active:
        return None, None
    if ep is None:
        ep = {"id": now.astimezone(timezone.utc).strftime("%Y-%m-%d_%H%M"), "start": now.isoformat(),
              "last_active": now.isoformat(), "last_meteogram": None, "real": True}
    if not ep.get("real"):
        return None, None  # episódio aberto por engano (sem marcação de episódio real): descartado
    if active:
        ep["last_active"] = now.isoformat()
    close = not active and now - dt(ep["last_active"]) >= CLOSE_AFTER
    with_meteogram = (ep.get("last_meteogram") is None or now - dt(ep["last_meteogram"]) >= METEOGRAM_EVERY or close)
    if with_meteogram:
        ep["last_meteogram"] = now.isoformat()
    payload = {"id": ep["id"], "record": compact(report), "meteogram": with_meteogram, "close": close}
    return (None if close else ep), payload


def summarize(ep_id, records, consequences=None):
    start, end = records[0]["t"], records[-1]["t"]
    metrics, first = {}, {}
    for r in records:
        for i in r["risk"]:
            m = metrics.setdefault(i["metric"], {"max_level": 0, "unit": i["unit"]})
            m["max_level"] = max(m["max_level"], i["level"])
            for k in range(1, i["level"] + 1):
                key = (i["metric"], k)
                if key not in first:
                    peak = (i.get("likely") or {}).get("t")
                    lead = round((dt(peak) - dt(r["t"])) / timedelta(hours=1)) if peak else None
                    first[key] = {"metric": i["metric"], "level": LEVELS[k], "at": r["t"], "peak_forecast": peak,
                                  "lead_hours": lead}
    early = []
    for r in records:
        for a in r["alerts"]:
            if a.startswith("👀"):
                lines = a.splitlines()
                for line in lines[1:]:
                    if ":" in line and "possível" in line:
                        metric, rest = line.split(":", 1)
                        early.append({"at": r["t"], "metric": metric.strip(),
                                      "level": rest.strip().split(" ")[0], "text": line})
    official = {}
    for r in records:
        for w in r.get("warnings") or []:
            k = (w["phenomenon"], w["level"])
            official.setdefault(k, {"phenomenon": w["phenomenon"], "level": w["level"], "start": w["start"],
                                    "end": w["end"]})
            official[k]["start"] = min(official[k]["start"], w["start"])
            official[k]["end"] = max(official[k]["end"], w["end"])
    observed = {}
    for r in records:
        for s in r["observed"]:
            for key in ("wind", "rain_1h", "rain_6h", "rain_24h"):
                v = s.get(key)
                if v is not None and v > observed.get(key, {}).get("value", -1):
                    observed[key] = {"value": v, "station": s["name"], "t": s["t"]}
    verification = []
    for metric, obs_key in (("Chuva 6h", "rain_6h"), ("Chuva 1h", "rain_1h"), ("Rajada", "wind")):
        o = observed.get(obs_key)
        if not o:
            continue
        # previsão em vigor antes do pico observado (as observações chegam com ~1 h de atraso)
        before = [r for r in records if dt(r["t"]) <= dt(o["t"]) + timedelta(hours=2)] or records[:1]
        item = next((i for i in before[-1]["risk"] if i["metric"] == metric), None)
        if not item:
            continue
        verification.append({
            "metric": metric, "observed": o, "forecast_at": before[-1]["t"],
            "likely": (item.get("likely") or {}).get("value"), "worst": (item.get("worst") or {}).get("value"),
            "deterministic": item.get("deterministic"),
            "note": "Observado é vento médio (o IPMA não publica rajadas)" if metric == "Rajada" else None})
    max_level = max([m["max_level"] for m in metrics.values()] +
                    [LEVELS.index(w["level"]) for w in official.values()] or [0])
    phen = sorted({w["phenomenon"] for w in official.values()} |
                  {k for k, m in metrics.items() if m["max_level"]})
    return {"id": ep_id, "start": start, "end": end, "records": len(records), "max_level": LEVELS[max_level],
            "title": f"{', '.join(phen) or 'Vigilância'} · máximo {LEVELS[max_level]}",
            "metrics": metrics, "first_alerts": sorted(first.values(), key=lambda x: x["at"]),
            "early_warnings": early, "official": list(official.values()), "observed_peaks": observed,
            "verification": verification, "consequencias": consequences or []}


def write(snapshot, folder):
    payload = snapshot.get("archive")
    if not payload:
        return False
    root = Path(folder) / "episodios"
    ep_dir = root / payload["id"]
    ep_dir.mkdir(parents=True, exist_ok=True)
    reg = ep_dir / "registos.json"
    records = json.loads(reg.read_text(encoding="utf-8")) if reg.exists() else []
    records.append(payload["record"])
    reg.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    if payload["meteogram"] and snapshot.get("meteogram"):
        stamp = dt(payload["record"]["t"]).strftime("%Y%m%d%H%M")
        (ep_dir / f"meteograma-{stamp}.json").write_text(json.dumps(snapshot["meteogram"]), encoding="utf-8")
    res = ep_dir / "resumo.json"
    keep = json.loads(res.read_text(encoding="utf-8")).get("consequencias", []) if res.exists() else []
    summary = summarize(payload["id"], records, keep)
    summary["open"] = not payload["close"]
    res.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    idx_path = root / "index.json"
    index = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else []
    entry = {k: summary[k] for k in ("id", "start", "end", "title", "max_level", "open", "records")}
    index = [e for e in index if e["id"] != payload["id"]] + [entry]
    idx_path.write_text(json.dumps(sorted(index, key=lambda e: e["start"], reverse=True), ensure_ascii=False, indent=2),
                        encoding="utf-8")
    return True


if __name__ == "__main__":
    wrote = write(json.load(open(sys.argv[1], encoding="utf-8")), sys.argv[2])
    print("Episódio arquivado." if wrote else "Sem episódio ativo: nada a arquivar.")
