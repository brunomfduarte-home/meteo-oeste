"""Antevisão de avisos meteorológicos, igual nos 3 relatórios PDF.

Uma linha por fenómeno, sem confundir as duas situações:
- «Aviso amarelo do IPMA»: só o que o IPMA emitiu, com o período do aviso;
- «Previsão com critérios para aviso amarelo»: os modelos atingem os critérios do IPMA nas próximas 72 h,
  mas o aviso não foi emitido para essa hora ou esse nível.
"""
REPORTS_VERSION = "2026-12-28a"  # tem de coincidir com app.py
import re
from datetime import timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.units import mm

import official
import params
import risk
import tempestade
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
         "Chuva 6h": ("Até {} mm em 6 horas", 0), "Agitação Marítima": ("Ondas até {} m", 1),
         "Neve": ("Até {} cm em 24 horas", 0), "Nevoeiro": ("Até {} horas seguidas", 0),
         "Tempo Quente": ("Máxima até {} °C", 0), "Tempo Frio": ("Mínima até {} °C", 0)}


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


def nivel_modelos(item):
    """Nível só pela previsão (sem o aviso do IPMA nem o observado), com as regras de risk.assess_metric."""
    prob = item.get("probability") or {}
    p = max((k for k in (3, 2, 1) if (prob.get(str(k), prob.get(k)) or 0) >= risk.PROB_MIN[k]), default=0)
    det = sorted((d.get("level") or 0 for d in (item.get("deterministic") or {}).values()), reverse=True)
    mar = params.METRICS.get(item["metric"], {}).get("group") == "marine"
    d = det[1] if len(det) >= 2 else det[0] if det and not item.get("by_ensemble") and mar else 0
    return max(p, d)


def _previsao(item):
    """{nivel, valor, pico (texto), t} da previsão que atinge critérios de aviso, ou None."""
    metric, lv = item.get("metric"), nivel_modelos(item) if item.get("metric") in params.METRICS else 0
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
    return {"nivel": lv, "valor": valor, "pico": pico, "t": t}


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
        prev = max(filter(None, (_previsao(itens[m]) for m in metricas if m in itens)),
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
            out.append({**base, "nivel": prev["nivel"], "emitido": False, "quando": "", "valor": prev["valor"],
                        "pico": prev["pico"], "inicio": prev["t"].isoformat() if prev["t"] else ""})
    for w in eps:  # fenómeno que o IPMA venha a criar: nunca se perde um aviso oficial
        if id(w) not in vistos:
            out.append({"fenomeno": w["phenomenon"], "icone": "atencao", "temporal": False, "emitido": True,
                        "nivel": official.LEVEL_N[w["level"]], "quando": periodo(w["start"], w["end"]),
                        "valor": "", "pico": "", "inicio": w["start"]})
    return sorted(out, key=lambda x: (-x["nivel"], not x["emitido"], x["inicio"]))


def nivel_mar(report, a, b):
    """Nível da agitação marítima entre a e b: aviso do IPMA nesse período ou previsão com o pico nesse período."""
    avisos = report["warnings"] if report.get("warnings") is not None else report.get("last_valid_warnings") or []
    lv = max((official.LEVEL_N[w["level"]] for w in avisos if params.matches("Agitação Marítima", w["phenomenon"])
              and dt(w["start"]) < b and dt(w["end"]) > a), default=0)
    item = next((i for i in (report.get("risk") or {}).get("items", [])
                 if i["metric"] == "Agitação Marítima" and "error" not in i), None)
    prev = _previsao(item) if item else None
    return max(lv, prev["nivel"]) if prev and prev["t"] and a <= prev["t"] <= b else lv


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
        escreve(f"Sem previsão com critérios para aviso{terra}." if falhou else
                f"Sem avisos do IPMA{terra} nem previsão com critérios para aviso.", x + 6 * mm, y - 4 * mm, 10, True,
                "#1f1f1f" if falhou else "#1e8e3e")
        y -= 6.5 * mm
    alt = 11.5 * mm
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
            partes.append(("ipma", "IPMA indisponível, confirme em ipma.pt" if falhou else "Aviso do IPMA ainda não emitido"))
        partes = [p for p in partes if p[1]]
        size = 8.8
        while size > 6.5 and sum(c.stringWidth(p[1], "DV", size) + 9 * mm for p in partes) > largura - 14 * mm:
            size -= 0.2
        for nome, txt in partes:
            _icone(c, nome, tx, y - 10.2 * mm, 3.4 * mm)
            tx = escreve(txt, tx + 4.4 * mm, y - 9.5 * mm, size) + 4.5 * mm
        y -= alt + 1 * mm
    if falhou:
        escreve("IPMA indisponível nesta análise: últimos avisos conhecidos, confirme em ipma.pt.", x, y - 3 * mm, 8,
                True, "#b03a2e")
        y -= 5 * mm
    return y
