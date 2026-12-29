"""Antevisão de avisos meteorológicos, igual nos 3 relatórios PDF e no destaque do painel.

Uma linha por fenómeno, sem confundir as duas situações:
- «Aviso amarelo do IPMA»: só o que o IPMA emitiu, com o período do aviso;
- «Previsão com critérios para aviso amarelo»: é muito provável (certeza.py) que se atinjam os critérios do
  IPMA nas próximas 72 h, mas o aviso não foi emitido para essa hora ou esse nível.
"""
REPORTS_VERSION = "2026-12-29a"  # tem de coincidir com app.py
import statistics
from datetime import timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.units import mm

import certeza
import official
import params
import risk
import tempestade
import tendencia
from official import dt

LISBON = params.LISBON
ICONES = Path(__file__).with_name("assets") / "icones"
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
NIVEL = {1: "amarelo", 2: "laranja", 3: "vermelho"}
COR = {1: "#f6d21b", 2: "#f07f13", 3: "#d7263d"}
# fenómeno do IPMA: (nome, ícone, métricas, pode ser causado por uma tempestade)
FENOMENOS = [
    ("Vento", "vento", ("Rajada",), True),
    ("Precipitação", "chuva", ("Chuva 1h", "Chuva 6h"), True),
    ("Trovoada", "trovoada", ("Trovoada",), True),
    ("Agitação marítima", "mar", ("Agitação Marítima",), True),
    ("Neve", "neve", ("Neve",), True),
    ("Nevoeiro", "nevoeiro", ("Nevoeiro",), False),
    ("Tempo quente", "calor", ("Tempo Quente",), False),
    ("Tempo frio", "frio", ("Tempo Frio",), False),
]
VALOR = {"Rajada": ("Rajadas até {} km/h", 0), "Chuva 1h": ("Até {} mm numa hora", 0),
         "Chuva 6h": ("Até {} mm em 6 h", 0), "Agitação Marítima": ("Ondas até {} m", 1),
         "Neve": ("Até {} cm em 24 horas", 0), "Nevoeiro": ("Até {} horas seguidas", 0),
         "Tempo Quente": ("Máxima até {} °C", 0), "Tempo Frio": ("Mínima até {} °C", 0)}


# série horária do meteograma e duração (h) do período a que cada valor horário se refere
SERIE = {"Rajada": ("Rajada", 1), "Chuva 1h": ("Chuva 1h", 1), "Chuva 6h": ("Chuva 6h", 6),
         "Agitação Marítima": ("Potência das ondas", 1), "Neve": ("Neve 24h", 24)}
FOLGA = timedelta(hours=3)  # interrupções até 3 h contam como o mesmo período
MOTIVO = {"Rajada": "rajadas fortes", "Chuva 1h": "precipitação intensa", "Chuva 6h": "precipitação persistente",
          "Trovoada": "condições favoráveis a trovoada", "Agitação Marítima": "ondulação forte", "Neve": "queda de neve",
          "Nevoeiro": "nevoeiro prolongado", "Tempo Quente": "temperaturas máximas elevadas",
          "Tempo Frio": "temperaturas mínimas muito baixas"}


def _serie(report, chave, gravoso=False):
    """[(t, valor)] mais provável (mediana dos modelos e do ensemble) ou mais gravoso, hora a hora."""
    mg = report.get("meteogram") or {}
    fontes = [m[chave] for m in (mg.get("deterministic") or {}).values() if m.get(chave)]
    banda = ((mg.get("ensemble") or {}).get(chave) or {}).get("p90" if gravoso else "p50")
    fontes += [banda] if banda else []
    out = []
    for k, t in enumerate(mg.get("times") or []):
        vals = [f[k] for f in fontes if k < len(f) and isinstance(f[k], (int, float))]
        if vals:
            out.append((dt(t), max(vals) if gravoso else statistics.median(vals)))
    return out


def _janela(report, metric, lv, pico, now):
    """(início, fim) do período à volta do pico em que a previsão atinge o nível, ou None."""
    if metric in ("Tempo Quente", "Tempo Frio") and pico:
        return pico - timedelta(hours=48), pico  # o critério do IPMA é de 48 h seguidas
    if metric not in SERIE:
        return None
    chave, dura = SERIE[metric]
    for gravoso in (False, True):
        blocos = []
        for t, v in _serie(report, chave, gravoso):
            if t <= now - timedelta(hours=1) or params.level(metric, v) < lv:
                continue
            a = t - timedelta(hours=dura)
            if blocos and a <= blocos[-1][1] + FOLGA:
                blocos[-1][1] = t
            else:
                blocos.append([a, t])
        # começa nas próximas 72 h, mas pode acabar depois
        blocos = [b for b in blocos if b[0] < now + timedelta(hours=risk.HORIZON)]
        if blocos:
            longe = lambda b: max(timedelta(0), b[0] - pico, pico - b[1]) if pico else timedelta(0)
            return tuple(min(blocos, key=longe))
    return None


def _acumulado(report, a, b):
    vals = [v for t, v in _serie(report, "Chuva 1h") if a < t <= b]
    return sum(vals) if vals else None


def _num(v, nd):
    return f"{v:.{nd}f}".replace(".", ",").replace("-", "−")


def _hora(t):
    return f"{t.hour}h" + (f"{t.minute:02d}" if t.minute else "")


def _dia(t):
    return f"{DIAS[t.weekday()]} {t:%d/%m}"


def periodo(a, b):
    a, b = dt(a).astimezone(LISBON), dt(b).astimezone(LISBON)
    if a.date() == b.date():
        return f"{_dia(a)}, das {_hora(a)} às {_hora(b)}"
    return f"{_dia(a)} às {_hora(a)} até {_dia(b)} às {_hora(b)}"


def _previsao(item, report=None, now=None):
    """{nivel, valor, pico (texto), t} da previsão que atinge critérios de aviso, ou None."""
    metric, lv = item.get("metric"), certeza.nivel(item) if item.get("metric") in params.METRICS else 0
    if not lv:
        return None
    x = item.get("likely") or {}
    gravoso = (x.get("level") or 0) < lv  # o valor mais provável não chega ao nível: mostra-se o mais gravoso
    if gravoso:
        x = {**x, **(item.get("worst") or {})}
    altura = item.get("height") if metric == "Agitação Marítima" else None  # nível pela potência das ondas
    v = (altura or {}).get("value") if altura else x.get("value")
    valor = ""
    if metric in VALOR and v is not None and (metric != "Agitação Marítima" or altura or item.get("unit") == "m"):
        frase, nd = VALOR[metric]
        valor = frase.format(_num(v, nd)) + (" no pior cenário" if gravoso and not altura else "")
    t = dt(x["t"]).astimezone(LISBON) if x.get("t") else None
    pico = ""
    if t and params.METRICS[metric]["kind"] not in ("tmax2", "tmin2", "fog", "sum24"):
        pico = f"Pico {_dia(t)} às {_hora(t)}"
    out = {"nivel": lv, "valor": valor, "pico": pico, "t": t, "metric": metric, "periodo": "", "janela": None}
    j = _janela(report, metric, lv, t, now) if report else None
    if j:
        out["janela"] = j
        out["periodo"] = (f"{_dia(j[0].astimezone(LISBON))} e {_dia((j[1] - timedelta(hours=1)).astimezone(LISBON))}"
                          if metric in ("Tempo Quente", "Tempo Frio") else periodo(*(x.isoformat() for x in j)))
        total = _acumulado(report, *j) if metric.startswith("Chuva") else None
        if total and not gravoso and round(total) > round(x.get("value") or 0):
            out["valor"] += f", {_num(total, 0)} mm acumulados"
    return out


def linhas(report, now, mar=True):
    """Uma entrada por aviso do IPMA e por previsão com critérios que esse aviso não cubra, a mais grave primeiro.
    mar=False: sem agitação marítima (eventos longe da costa)."""
    avisos = report["warnings"] if report.get("warnings") is not None else report.get("last_valid_warnings") or []
    eps = [w for w in official.episodes(avisos) if dt(w["end"]) > now
           and (mar or not params.matches("Agitação Marítima", w["phenomenon"]))]
    itens = {i["metric"]: i for i in (report.get("risk") or {}).get("items", []) if "error" not in i}
    out, vistos = [], set()
    for nome, icone, metricas, temporal in FENOMENOS:
        if icone == "mar" and not mar:
            continue
        prev = max(filter(None, (_previsao(itens[m], report, now) for m in metricas if m in itens)),
                   key=lambda p: p["nivel"], default=None)
        base = {"fenomeno": nome, "icone": icone, "temporal": temporal}
        cobre = False
        for w in eps:
            if not any(params.matches(m, w["phenomenon"]) for m in metricas):
                continue
            vistos.add(id(w))
            lv = official.LEVEL_N[w["level"]]
            dentro = prev and prev["t"] and dt(w["start"]) <= prev["t"] <= dt(w["end"]) + timedelta(hours=1)
            cobre = cobre or bool(prev and lv >= prev["nivel"] and (dentro or not prev["pico"]))
            out.append({**base, "nivel": lv, "emitido": True, "quando": periodo(w["start"], w["end"]),
                        "valor": prev["valor"] if dentro else "", "pico": prev["pico"] if dentro else "",
                        "inicio": w["start"]})
        if prev and not cobre:
            out.append({**base, "nivel": prev["nivel"], "emitido": False, "quando": prev["periodo"],
                        "valor": prev["valor"], "motivo": MOTIVO[prev["metric"]], "pico": prev["pico"], "inicio": prev["t"].isoformat() if prev["t"] else ""})
    for w in eps:  # fenómeno que o IPMA venha a criar: nunca se perde um aviso oficial
        if id(w) not in vistos:
            out.append({"fenomeno": w["phenomenon"], "icone": "atencao", "temporal": False, "emitido": True,
                        "nivel": official.LEVEL_N[w["level"]], "quando": periodo(w["start"], w["end"]),
                        "valor": "", "pico": "", "inicio": w["start"]})
    return sorted(out, key=lambda x: (-x["nivel"], not x["emitido"], x["inicio"]))


def episodios(report, now):
    """[(métrica, nível, início, fim)] dos avisos do IPMA e das previsões muito prováveis até às 168 h.
    Serve para dizer o nível de cada dia, coerente com linhas() e tendencias()."""
    avisos = report["warnings"] if report.get("warnings") is not None else report.get("last_valid_warnings") or []
    vigor = [w for w in avisos if dt(w["end"]) > now]
    out = [(params.metric_for(w["phenomenon"]), official.LEVEL_N[w["level"]], dt(w["start"]), dt(w["end"]))
           for w in vigor]
    for i in (report.get("risk") or {}).get("items", []):
        p = _previsao(i, report, now) if "error" not in i else None
        if p and p["t"] and any(
                params.matches(p["metric"], w["phenomenon"]) and official.LEVEL_N[w["level"]] >= p["nivel"]
                and dt(w["start"]) <= p["t"] <= dt(w["end"]) + timedelta(hours=1) for w in vigor):
            continue  # o mesmo episódio, já com aviso: vale o período do IPMA
        if p and (p["janela"] or p["t"]):
            out.append((p["metric"], p["nivel"], *(p["janela"] or (p["t"], p["t"] + timedelta(hours=1)))))
    return out + [(x["metric"], x["level"], dt(x["from"]) + timedelta(hours=1), dt(x["to"])) for x in tendencia.calcular(report, now)]


def nivel_mar(report, a, b):
    """Nível da agitação marítima entre a e b: aviso do IPMA nesse período ou previsão com o pico nesse período."""
    avisos = report["warnings"] if report.get("warnings") is not None else report.get("last_valid_warnings") or []
    lv = max((official.LEVEL_N[w["level"]] for w in avisos if params.matches("Agitação Marítima", w["phenomenon"])
              and dt(w["start"]) < b and dt(w["end"]) > a), default=0)
    item = next((i for i in (report.get("risk") or {}).get("items", [])
                 if i["metric"] == "Agitação Marítima" and "error" not in i), None)
    prev = _previsao(item) if item else None
    return max(lv, prev["nivel"]) if prev and prev["t"] and a <= prev["t"] <= b else lv


def tendencias(report, now, mar=True):
    """Avisos muito prováveis das 72 h às 168 h, sem repetir o que as linhas das 72 h ou os avisos do IPMA já cobrem."""
    itens = {i["metric"]: i for i in (report.get("risk") or {}).get("items", []) if "error" not in i}
    avisos = report["warnings"] if report.get("warnings") is not None else report.get("last_valid_warnings") or []
    out = []
    for x in tendencia.calcular(report, now):
        nome, icone, _, temporal = next(f for f in FENOMENOS if x["metric"] in f[2])
        if icone == "mar" and not mar:
            continue
        a, b = dt(x["from"]), dt(x["to"])
        prev = _previsao(itens[x["metric"]], report, now) if x["metric"] in itens else None
        if prev and prev["janela"] and prev["nivel"] >= x["level"] and b <= prev["janela"][1] + timedelta(hours=12):
            continue  # é o fim do mesmo episódio
        if any(params.matches(x["metric"], w["phenomenon"]) and official.LEVEL_N[w["level"]] >= x["level"]
               and dt(w["start"]) <= a and b <= dt(w["end"]) for w in avisos):
            continue
        v = x.get("height") if x["metric"] == "Agitação Marítima" else x["value"]
        valor = VALOR[x["metric"]][0].format(_num(v, VALOR[x["metric"]][1])) if x["metric"] in VALOR and v is not None else ""
        d1, d2 = (a + timedelta(hours=1)).astimezone(LISBON), (b - timedelta(minutes=1)).astimezone(LISBON)
        quando = _dia(d1) if d1.date() == d2.date() else f"entre {_dia(d1)} e {_dia(d2)}"
        out.append({"fenomeno": nome, "icone": icone, "temporal": temporal, "nivel": x["level"], "quando": quando,
                    "valor": valor, "motivo": MOTIVO[x["metric"]],
                    "confianca": f"muito provável ({x['agree']} de {x['total']} modelos)"})
    return out


def titulo(x):
    return (f"Aviso {NIVEL[x['nivel']]} do IPMA" if x["emitido"] else
            f"Previsão com critérios para aviso meteorológico {NIVEL[x['nivel']]}")


def _icone(c, nome, x, y, lado):
    f = ICONES / f"{nome}.png"
    if f.exists():
        c.drawImage(str(f), x, y, lado, lado, mask="auto")


def desenhar(c, report, now, x, y, largura, mar=True):
    """Desenha a antevisão a partir de y (topo) e devolve o novo y."""
    itens = linhas(report, now, mar)
    tend = tendencias(report, now, mar)
    terra = "" if mar else " em terra"
    falhou = report.get("warnings") is None

    def escreve(t, xx, yy, size, bold=False, cor="#1f1f1f"):
        c.setFont("DVB" if bold else "DV", size)
        c.setFillColor(colors.HexColor(cor))
        c.drawString(xx, yy, t)
        return xx + c.stringWidth(t, "DVB" if bold else "DV", size)

    storm = tempestade.atual(report.get("named_storm"), now)
    if storm and any(i["temporal"] for i in itens):
        _icone(c, "tempestade", x, y - 5 * mm, 4.4 * mm)
        escreve(tempestade.frase(storm), x + 6 * mm, y - 4 * mm, 10, True, "#0d2c54")
        y -= 6.5 * mm
    if not itens:
        _icone(c, "atencao" if falhou else "ok", x, y - 5 * mm, 4.4 * mm)
        escreve(f"Nenhum aviso{terra} muito provável nas próximas 72 h." if falhou else
                f"Sem avisos do IPMA{terra}. Nenhum muito provável nas próximas 72 h." if tend else
                f"Sem avisos do IPMA{terra}. Nenhum muito provável nos próximos 7 dias.", x + 6 * mm, y - 4 * mm, 10, True,
                "#1f1f1f" if falhou else "#1e8e3e")
        y -= 6.5 * mm
    alt = 11.5 * mm
    if len(itens) + len(tend) > 6:
        alt = 10.6 * mm
    for i in itens:
        c.setFillColor(colors.HexColor("#f5f7fa"))
        c.rect(x, y - alt, largura, alt, stroke=0, fill=1)
        c.setFillColor(colors.HexColor(COR[i["nivel"]]))
        c.rect(x, y - alt, 2.2 * mm, alt, stroke=0, fill=1)
        _icone(c, i["icone"], x + 4 * mm, y - alt + 2 * mm, 7.5 * mm)
        tx = x + 14 * mm
        fim = escreve(i["fenomeno"], tx, y - 4.6 * mm, 10, True, "#0d2c54") + 3 * mm
        t = titulo(i)
        tw = c.stringWidth(t, "DVB", 9)
        c.setFillColor(colors.HexColor(COR[i["nivel"]]))
        c.roundRect(fim, y - 5.9 * mm, tw + 4 * mm, 4.8 * mm, 1.2 * mm, stroke=0, fill=1)
        escreve(t, fim + 2 * mm, y - 4.5 * mm, 9, True, "#ffffff" if i["nivel"] == 3 else "#1f1f1f")
        partes = [("hora", i["quando"]), ("valor", i["valor"]), ("hora", i["pico"])]
        if not i["emitido"]:
            partes.append(("ipma", "IPMA indisponível, confirme em ipma.pt" if falhou else "IPMA: aviso ainda não emitido"))
        partes = [p for p in partes if p[1]]
        ocupa = lambda ps, sz: sum(c.stringWidth(p[1], "DV", sz) + 9 * mm for p in ps) > largura - 14 * mm
        if not i["emitido"] and not falhou and ocupa(partes, 7.4):
            partes.pop()  # linha cheia: o título já diz que é previsão
        size = 8.8
        while size > 6 and ocupa(partes, size):
            size -= 0.2
        for nome, txt in partes:
            _icone(c, nome, tx, y - 10.2 * mm, 3.4 * mm)
            tx = escreve(txt, tx + 4.4 * mm, y - 9.5 * mm, size) + (4.5 * mm if size > 8 else 3 * mm)
        y -= alt + 1 * mm
    if tend:  # linhas mais leves, para não se confundirem com avisos nem com a previsão a 72 h
        escreve("Depois das 72 h, muito provável", x, y - 3.4 * mm, 8.8, True, "#444444")
        y -= 5 * mm
    for i in tend:
        c.setStrokeColor(colors.HexColor(COR[i["nivel"]]))
        c.setLineWidth(1)
        c.roundRect(x + 0.3 * mm, y - 6 * mm, largura - 0.6 * mm, 6 * mm, 1 * mm, stroke=1, fill=0)
        _icone(c, i["icone"], x + 2 * mm, y - 5.2 * mm, 4.4 * mm)
        cab = f"{i['fenomeno']}: possível aviso {NIVEL[i['nivel']]}"
        resto = " · ".join(filter(None, (i["quando"], i["valor"], i["confianca"])))
        size = 8.4
        while size > 6 and (c.stringWidth(cab, "DVB", size) + c.stringWidth(resto, "DV", size) > largura - 13 * mm):
            size -= 0.2
        fim = escreve(cab, x + 8 * mm, y - 4.2 * mm, size, True)
        escreve(resto, fim + 3 * mm, y - 4.2 * mm, size)
        y -= 7 * mm
    if falhou:
        escreve("IPMA indisponível nesta análise: últimos avisos conhecidos, confirme em ipma.pt.", x, y - 3 * mm, 8,
                True, "#b03a2e")
        y -= 5 * mm
    return y
