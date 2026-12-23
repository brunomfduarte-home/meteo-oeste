"""Feed JSON compacto para a Plataforma de Gestão SMPC Óbidos (e outros sites).

Gerado em cada reanálise e publicado no ramo `meteo-data` ao lado de snapshot.json:
  https://raw.githubusercontent.com/brunomfduarte-home/meteo-oeste/meteo-data/feed.json
O GitHub serve-o com CORS aberto, por isso pode ser lido diretamente no navegador (fetch).
Os dados vêm do GitHub e não do Streamlit: o site funciona mesmo que o painel esteja a dormir.

Uso: python feed.py SNAPSHOT.json FEED.json
"""
import json
import sys
from datetime import datetime, timezone

import params
import diario as rep

PAINEL = "https://meteo-oeste-smpc-obidos.streamlit.app/"
IPMA = "https://www.ipma.pt/pt/otempo/prev-sam/"
NIVEL = {0: "Sem aviso", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
COR = {0: "#2e9e4f", **params.WARN_COLORS}
LEVEL_IDX = {name: i for i, name in enumerate(params.LEVELS)}
LEVEL_IDX.update({"Amarelo": 1, "Laranja": 2, "Vermelho": 3, "Verde": 0})


def lv(name):
    return LEVEL_IDX.get(name, 0)


def em_vigor(w, now):
    try:
        return rep._t(w["start"]) <= now < rep._t(w["end"])
    except (KeyError, TypeError, ValueError):
        return False


def nivel(i):
    return {"nivel": i, "nome": NIVEL[i], "cor": COR[i]}


def r1(v):
    return None if v is None else round(v, 1)


def par(pair, metric=None, low=False):
    likely, worst = pair if pair else (None, None)
    out = {"provavel": r1(likely), "gravoso": r1(worst)}
    if metric:
        out.update(nivel(max(params.level(metric, worst) if worst is not None else 0, 0)))
    return out


def dia(d):
    return {
        "dia": d["label"], "data": str(d["date"]), "confianca": d["confidence"],
        "chuva_dia_mm": par(d["rain_day"]),
        "chuva_1h_mm": par(d["rain1"], "Chuva 1h"),
        "chuva_6h_mm": par(d["rain6"], "Chuva 6h"),
        "vento_medio_kmh": par(d["wind"], "Vento médio"),
        "rajada_kmh": par(d["gust"], "Rajada"),
        "temp_max_c": par(d["tmax"], "Tempo Quente"),
        "temp_min_c": par(d["tmin"], "Tempo Frio", low=True),
        "trovoada_modelos": d["storm"],
    }


def build(report, now=None):
    now = now or datetime.now(timezone.utc)
    avisos = [{
        "fenomeno": w.get("phenomenon"), **nivel(lv(w.get("level"))),
        "inicio": w.get("start"), "fim": w.get("end"), "descricao": w.get("description"),
        "em_vigor": em_vigor(w, now),
    } for w in (report.get("warnings") or []) if lv(w.get("level")) > 0]
    avisos.sort(key=lambda a: (a["inicio"] or "", -a["nivel"]))
    risco = [{
        "parametro": i.get("metric"), "descricao": i.get("label"), "unidade": i.get("unit"),
        **nivel(int(i.get("level") or 0)),
        "probabilidade": {NIVEL[int(k)]: v for k, v in (i.get("probability") or {}).items()},
        "evidencia": i.get("evidence") or [],
    } for i in ((report.get("risk") or {}).get("items") or [])]
    geral = max([a["nivel"] for a in avisos] + [r["nivel"] for r in risco] + [0])
    agora = max([a["nivel"] for a in avisos if a["em_vigor"]] + [0])
    topo = max(avisos, key=lambda a: a["nivel"], default=None)
    obs = [{
        "estacao": s.get("name"), "litoral": s.get("coastal"), "distancia_km": s.get("km"), "hora": s.get("t"),
        "temperatura_c": s.get("temp"), "vento_kmh": s.get("wind"), "direcao": s.get("dir"),
        "rajada_max_kmh": s.get("max_wind"), "chuva_1h_mm": s.get("rain_1h"), "chuva_24h_mm": s.get("rain_24h"),
        "humidade_pct": s.get("humidity"), "pressao_hpa": s.get("pressure"),
    } for s in ((report.get("observed") or {}).get("stations") or [])]
    nowcast = [i.get("text") for i in ((report.get("nowcast") or {}).get("items") or []) if i.get("text")]
    return {
        "versao": 1,
        "fonte": "SMPC Óbidos · reanálise multimodelo (Open-Meteo, IPMA) — apoio à decisão, não substitui o IPMA",
        "gerado_em": report.get("generatedAt"),
        "publicado_em": now.isoformat(timespec="seconds"),
        "validade": {"atrasado_apos_min": 95, "sem_dados_apos_h": 6},
        "local": {"nome": "Óbidos", "lat": 39.36, "lon": -9.16},
        # estado = nível mais alto nas próximas 72 h (avisos IPMA e análise); agora = avisos IPMA em vigor
        "estado": {**nivel(geral), "agora": nivel(agora),
                   "resumo": (f"Aviso {topo['nome']} IPMA ({topo['fenomeno']}) "
                              f"{'em vigor' if topo['em_vigor'] else 'emitido'} para o distrito de Leiria"
                              if topo else
                              "Possibilidade de aviso nas próximas 72 h" if geral else
                              "Sem aviso meteorológico IPMA previsto nas próximas 72 h")},
        "avisos_ipma": avisos,
        "risco_72h": risco,
        "previsao_3_dias": [dia(d) for d in rep.daily(report, now, 3)],
        "antevisao_7_dias": [dia(d) for d in rep.daily(report, now, 7)],
        "observado": obs,
        "nowcast": nowcast,
        "ligacoes": {"painel": PAINEL, "avisos_ipma": IPMA},
        "eventos": eventos(report),
    }


def eventos(report):
    """Proposta do SMPC para eventos ao ar livre e popup de emissão do relatório (precisa de reportlab)."""
    try:
        import eventos_core
        return eventos_core.feed(report)
    except Exception as error:  # noqa: BLE001 - o resto do feed não pode falhar por isto
        print(f"::warning::Secção eventos indisponível no feed ({type(error).__name__}: {error})")
        return None


if __name__ == "__main__":
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(build(data), f, ensure_ascii=False, separators=(",", ":"))
