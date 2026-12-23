"""Frases simples para o executivo municipal e efeitos expectáveis por fenómeno e nível (IPMA)."""
REPORTS_VERSION = "2026-12-23c"  # tem de coincidir com app.py
from datetime import datetime

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# Efeitos expectáveis no concelho por fenómeno e nível de aviso IPMA (1 amarelo · 2 laranja · 3 vermelho).
EFEITOS = {
    "Rajada": {1: "queda de ramos e de algumas árvores, danos ligeiros em coberturas, toldos e estruturas temporárias",
               2: "queda de árvores e postes, danos em telhados e coberturas, cortes de energia e de estradas",
               3: "danos generalizados em edifícios e redes, muitas estradas cortadas, cortes de energia prolongados"},
    "Chuva 1h": {1: "lençóis de água e inundações rápidas em zonas baixas e passagens inferiores",
                 2: "inundações urbanas, sumidouros entupidos, estradas cortadas por água",
                 3: "inundações graves e rápidas, arrastamento de viaturas, deslizamentos"},
    "Chuva 6h": {1: "subida de linhas de água e da lagoa, terrenos encharcados, pequenos deslizamentos",
                 2: "cheias em linhas de água, inundações de caves e zonas baixas, deslizamentos",
                 3: "cheias graves, isolamento de lugares, deslizamentos e danos em infraestruturas"},
    "Trovoada": {1: "descargas elétricas, aguaceiros fortes e rajadas súbitas, por vezes granizo",
                 2: "descargas frequentes, granizo, inundações rápidas e cortes de energia",
                 3: "trovoada severa com granizo grande e rajadas destrutivas"},
    "Neve": {1: "piso escorregadio e circulação difícil nas zonas altas",
             2: "estradas cortadas, queda de ramos pelo peso da neve",
             3: "isolamento de lugares, danos em redes e coberturas"},
    "Nevoeiro": {1: "visibilidade reduzida na estrada", 2: "visibilidade muito reduzida", 3: "visibilidade quase nula"},
    "Tempo Quente": {1: "desconforto, desidratação e risco para idosos, crianças e doentes crónicos",
                     2: "golpes de calor e aumento de idas às urgências", 3: "risco grave para a saúde"},
    "Tempo Frio": {1: "risco para idosos e pessoas sem abrigo, gelo nas estradas de manhã",
                   2: "hipotermia e gelo generalizado", 3: "risco grave para a saúde, estradas com gelo"},
    "Agitação Marítima": {1: "ondas fortes na costa e na barra da lagoa, risco de arrastamento",
                          2: "galgamentos costeiros, perigo nas praias e paredões",
                          3: "galgamentos graves e danos na orla costeira"},
}
MEDIDAS = {
    "Rajada": "fixar ou retirar estruturas temporárias, toldos e faixas; vigiar árvores junto a vias e escolas",
    "Chuva 1h": "limpar sumidouros, vigiar passagens inferiores e zonas baixas",
    "Chuva 6h": "vigiar linhas de água, a lagoa e zonas baixas; ter bombagem pronta",
    "Trovoada": "suspender atividades ao ar livre durante a trovoada",
    "Tempo Quente": "abrir espaços climatizados e avisar a população vulnerável",
    "Tempo Frio": "apoio às pessoas sem abrigo e vulneráveis; atenção ao gelo de manhã",
    "Agitação Marítima": "evitar a orla costeira, a barra da lagoa e os paredões",
    "Neve": "preparar a limpeza de estradas nas zonas altas",
    "Nevoeiro": "alertar para a condução com visibilidade reduzida",
}
NOMES = {"Rajada": "vento forte", "Vento médio": "vento", "Chuva 1h": "chuva forte", "Chuva 6h": "chuva persistente",
         "Trovoada": "trovoada", "Neve": "neve", "Nevoeiro": "nevoeiro", "Tempo Quente": "calor",
         "Tempo Frio": "frio", "Agitação Marítima": "mar agitado na costa"}
NIVEL = {1: "amarelo", 2: "laranja", 3: "vermelho"}


def _n(v, nd=0):
    if v is None:
        return "—"
    return (f"{v:.{nd}f}" if nd else f"{round(v)}").replace(".", ",")


def vento(g):
    if g is None:
        return None
    return ("vento fraco" if g < 25 else "vento moderado" if g < 45 else "vento forte" if g < 70
            else "vento muito forte")


def chuva(mm):
    if mm is None or mm < 0.5:
        return "sem chuva"
    return ("chuva fraca" if mm < 5 else "chuva moderada" if mm < 15 else "chuva forte" if mm < 40
            else "chuva muito forte")


def _prob_chuva(report, day):
    """Probabilidade de chover (≥ 0,2 mm/h) nesse dia: máximo horário dos ensembles."""
    from diario import _t
    from smpc_meteo import LISBON
    mg = report.get("meteogram") or {}
    rp = (mg.get("rain_probability") or {}).get("0.2") or []
    vals = [rp[i] for i, t in enumerate(mg.get("times") or [])
            if i < len(rp) and rp[i] is not None and _t(t).astimezone(LISBON).date() == day]
    return max(vals) if vals else None


def _prob_aviso(report, metric, k):
    """Probabilidade (ensembles) de atingir o amarelo no segmento de 24 h do dia k (0, 1, 2)."""
    for i in (report.get("risk") or {}).get("items", []):
        if i.get("metric") == metric:
            seg = (i.get("segments") or {}).get(["0–24 h", "24–48 h", "48–72 h"][min(k, 2)]) or {}
            return seg.get("1")
    return None


def dia_simples(d, report=None, now=None, k=0):
    """Um dia em poucas palavras, com picos, intensidade, probabilidade e confiança.
    Ex.: «Sex 25/12 · seco (prob. chuva 5%) · vento moderado, pico 34 km/h às 13h · 7–16 °C · confiança alta»"""
    nome = d["label"] if d["label"] in ("Hoje", "Amanhã") else DIAS[d["date"].weekday()].capitalize()[:3]
    out = [f"{nome} {d['date']:%d/%m}"]
    rows, pk = [], {}
    if report is not None:
        try:
            from evento_report import hourly, peak
            from smpc_meteo import LISBON
            h0 = now.astimezone(LISBON).hour if now and d["date"] == now.astimezone(LISBON).date() else 0
            rows = [r for r in hourly(report, d["date"], h0, 23) if r.get("gust") is not None]
            pk["gust"] = peak(rows, "gust", 0.05, "km/h")
            pk["rain"] = peak(rows, "rain", 0.1, "mm/h", 1, ratio=0.6)
        except Exception:  # noqa: BLE001
            pass
    rain = d["rain_day"][0] or 0
    pr = _prob_chuva(report, d["date"]) if report is not None else None
    ptxt = f"prob. {round(pr * 100)}%" if pr is not None else ""
    if rain < 0.5:
        out.append("seco" + (f" ({ptxt.replace('prob.', 'prob. chuva')})" if ptxt and pr >= 0.1 else ""))
    else:
        r = pk.get("rain")
        hrs = f", mais forte {r['from']}h–{r['to']}h" if r else ""
        out.append(f"{chuva(rain)} {_n(rain)} mm{hrs}" + (f" ({ptxt})" if ptxt else ""))
    g = pk.get("gust")
    gv = g["value"] if g else d["gust"][0]
    if gv is not None:
        t = f"{vento(gv)}, pico {_n(gv)} km/h"
        if g:
            t += f" às {g['at']}h" if gv < 50 else f" {g['from']}h–{g['to']}h"
        pa = _prob_aviso(report, "Rajada", k) if report is not None else None
        if pa:
            t += f" (prob. aviso amarelo {round(pa * 100)}%)"
        out.append(t)
    if d["tmin"][0] is not None and d["tmax"][0] is not None:
        a_, b_ = _n(d['tmin'][0]), _n(d['tmax'][0])
        out.append(f"{a_} °C" if a_ == b_ else f"{a_}–{b_} °C")
    if d.get("storm"):
        out.append("possível trovoada")
    if d.get("confidence"):
        out.append(f"confiança {d['confidence']}")
    return " · ".join(out)


def resumo(report, days, warnings, now, com_avisos=True):
    """Em resumo, para o executivo: título, frases dos dias, o que pode acontecer, o que propomos."""
    risk = report.get("risk") or {}
    items = [i for i in risk.get("items", []) if "error" not in i and i.get("level")]
    terra = [i for i in items if i["metric"] != "Agitação Marítima"]
    mar = [i for i in items if i["metric"] == "Agitação Marítima"]
    avisos = [w for w in warnings if datetime.fromisoformat(w["end"]) > now]
    av_terra = [w for w in avisos if "agita" not in w["phenomenon"].lower()]
    av_mar = [w for w in avisos if "agita" in w["phenomenon"].lower()]

    def janela(w):
        a, b = datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"])
        from smpc_meteo import LISBON
        a, b = a.astimezone(LISBON), b.astimezone(LISBON)
        return f"{DIAS[a.weekday()]} {a:%d/%m} das {a:%H}h às {b:%H}h" if a.date() == b.date() else \
            f"de {DIAS[a.weekday()]} {a:%d/%m} {a:%H}h a {DIAS[b.weekday()]} {b:%d/%m} {b:%H}h"

    lv = max([i["level"] for i in terra] + [{"Amarelo": 1, "Laranja": 2, "Vermelho": 3}.get(w["level"], 0) for w in av_terra] + [0])
    if lv:
        top = max(terra, key=lambda i: i["level"]) if terra else None
        fen = NOMES.get(top["metric"], top["metric"].lower()) if top else av_terra[0]["phenomenon"].lower()
        titulo = f"Atenção: {fen} (nível {NIVEL[lv]})"
    elif av_mar or mar:
        titulo = "Sem tempo perigoso em terra; atenção ao mar"
    else:
        titulo = "Sem tempo perigoso nos próximos 3 dias"

    pode = []
    for i in sorted(terra, key=lambda i: -i["level"])[:2]:
        e = EFEITOS.get(i["metric"], {}).get(min(i["level"], 3))
        lk, w = i.get("likely") or {}, i.get("worst") or {}
        if e:
            pode.append(f"{NOMES.get(i['metric'], i['metric']).capitalize()}: {e}. "
                        f"O mais provável é {_n(lk.get('value'))} {i.get('unit', '')}; no pior cenário "
                        f"{_n(w.get('value'))} {i.get('unit', '')}.")
    for w in (av_terra[:2] if com_avisos else []):
        pode.append(f"Aviso {w['level'].lower()} do IPMA ({w['phenomenon'].lower()}) {janela(w)}.")
    rank = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
    for w in (sorted(av_mar, key=lambda w: -rank.get(w["level"], 0))[:1] if com_avisos else []):
        pode.append(f"Aviso {w['level'].lower()} de agitação marítima na costa {janela(w)}: "
                    f"{EFEITOS['Agitação Marítima'][1]}.")
    if not pode and (av_terra or av_mar):
        pode.append("Ver os avisos do IPMA abaixo.")
    if not pode:
        pode.append("Nada de relevante: o tempo previsto não deve causar problemas no concelho.")

    prop = [MEDIDAS[i["metric"]] for i in sorted(terra, key=lambda i: -i["level"]) if i["metric"] in MEDIDAS][:2]
    if av_mar or mar:
        prop.append(MEDIDAS["Agitação Marítima"])
    if not prop:
        prop = ["sem medidas especiais; o SMPC mantém a vigilância e volta a informar se a previsão mudar"]
    conf = {i.get("agreement", {}).get("grade") for i in risk.get("items", []) if isinstance(i.get("agreement"), dict)}
    confianca = ("os modelos estão de acordo (confiança alta)" if conf <= {"alta", "sem critério", None}
                 else "os modelos não estão todos de acordo: a previsão pode mudar")
    return {"nivel": lv, "titulo": titulo, "dias": [dia_simples(d, report, now, k) for k, d in enumerate(days[:3])], "pode": pode,
            "propomos": "; ".join(prop).capitalize() + ".", "confianca": confianca.capitalize() + "."}
