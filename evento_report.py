"""Relatório para organizadores de eventos ao ar livre (PDF, 1 página A4).

- 3 dias, hora a hora entre as 10h e as 21h: chuva, rajada, vento médio, temperatura e trovoada,
  com valores, setas (sobe / desce / estável) e cores; picos indicados por período ("12h–15h").
- Avisos IPMA em vigor e possíveis (análise multimodelo), com as cores oficiais.
- Antevisão a 7 dias e últimas 24 h observadas (estações IPMA) com previsto vs observado.
- Medidas de autoproteção para a organização, ajustadas aos fenómenos previstos.
"""
REPORTS_VERSION = "2026-12-28a"  # tem de coincidir com app.py
import io
import statistics
from datetime import datetime, timedelta, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import params
from sol import nascer_por
from diario import _t, daily
from report import LOGOS, NAVY, _fonts, official_warnings
from smpc_meteo import LAT, LISBON, LON

UTC = timezone.utc
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MODELS = ("ECMWF", "GFS", "ICON", "Météo-France")
YELLOW, ORANGE, RED = params.WARN_COLORS[1], params.WARN_COLORS[2], params.WARN_COLORS[3]
GREEN, BLUE1, BLUE2, BLUE3 = "#2e9e4f", "#dcebfa", "#8dbbe8", "#2f6db5"
PALE = {YELLOW: "#fdf3c4", ORANGE: "#fde0c5", RED: "#f7cdd3"}   # tons claros sólidos (nunca transparências)
DARK_TEXT = {YELLOW, ORANGE, "#ffffff", "#f3f5f8", BLUE1, BLUE2, "#fdf3c4", "#fde0c5", "#f7cdd3", "#e8f5ec"}

# Limiares para organização de eventos (indicativos; prevalecem os limites do fabricante das estruturas)
RAIN = [(0.5, None, "seco"), (2, BLUE1, "fraca"), (5, BLUE2, "moderada"), (10, BLUE3, "forte"),
        (20, YELLOW, "muito forte"), (40, ORANGE, "muito forte"), (1e9, RED, "excecional")]
GUST = [(40, None, ""), (55, "#fdf3c4", "atenção a insufláveis e objetos leves"),
        (70, "#fde0c5", "reforçar ou fechar estruturas"), (91, YELLOW, "aviso amarelo"),
        (130, ORANGE, "aviso laranja"), (1e9, RED, "aviso vermelho")]
WIND = [(30, None), (45, "#fdf3c4"), (60, "#fde0c5"), (1e9, YELLOW)]
HEAT = [(-50, "#d6e6f7"), (5, None), (30, None), (32, "#fdf3c4"), (36, ORANGE), (1e9, RED)]


def f(v, nd=0):
    if v is None:
        return "—"
    return f"{v:.{nd}f}".replace(".", ",")


def label(day, i=None, short=False):
    name = "Hoje" if i == 0 else "Amanhã" if i == 1 else DIAS[day.weekday()].capitalize()
    if short and i is not None and i > 1:
        name = name[:3]
    return f"{name} {day:%d/%m}"


def pick(scale, v):
    if v is None:
        return None
    for limit, *rest in scale:
        if v < limit:
            return rest
    return scale[-1][1:]


def heat_color(t):
    if t is None:
        return None
    if t <= 3:
        return "#d6e6f7"
    if t >= 36:
        return RED
    if t >= 32:
        return ORANGE
    if t >= 30:
        return "#fdf3c4"
    return None


COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
FLOW = ["↓", "↙", "←", "↖", "↑", "↗", "→", "↘"]  # seta = para onde o vento sopra (vem de COMPASS)


def direction(deg):
    if deg is None:
        return None, None
    k = int(((deg % 360) + 22.5) // 45) % 8
    return COMPASS[k], FLOW[k]


def circ_mean(vals):
    import math
    vals = [v for v in vals if isinstance(v, (int, float))]
    if not vals:
        return None
    sx = sum(math.sin(math.radians(v)) for v in vals)
    cx = sum(math.cos(math.radians(v)) for v in vals)
    return math.degrees(math.atan2(sx, cx)) % 360


def arrow(prev, cur, eps):
    if prev is None or cur is None:
        return ""
    if cur - prev > eps:
        return "↑"
    if prev - cur > eps:
        return "↓"
    return "→"


# --------------------------------------------------------------------------- dados

def hourly(report, day, h0=10, h1=21):
    """Valor mais provável (mediana dos modelos + ensemble) e mais gravoso, hora a hora."""
    mg = report.get("meteogram") or {}
    times = [_t(x) for x in mg.get("times") or []]
    det, ens = mg.get("deterministic") or {}, mg.get("ensemble") or {}
    out = []
    for h in range(h0, h1 + 1):
        target = datetime(day.year, day.month, day.day, tzinfo=LISBON) + timedelta(hours=h)  # h ≥ 24: dia seguinte
        try:
            i = next(k for k, t in enumerate(times) if abs((t - target).total_seconds()) < 1800)
        except StopIteration:
            out.append({"h": h})
            continue
        row = {"h": h}
        for key, field in (("Chuva 1h", "rain"), ("Rajada", "gust"), ("Vento médio", "wind"),
                           ("Temperatura", "temp"), ("Sensação", "feels"), ("CAPE", "cape")):
            vals = [v for v in ((det.get(m) or {}).get(key, [None] * (i + 1))[i] for m in MODELS)
                    if isinstance(v, (int, float))]
            band = ens.get(key) or {}
            p50 = (band.get("p50") or [None] * (i + 1))[i]
            p90 = (band.get("p90") or [None] * (i + 1))[i]
            likely_c = vals + ([p50] if isinstance(p50, (int, float)) else [])
            row[field] = statistics.median(likely_c) if likely_c else None
            worst_c = vals + ([p90] if isinstance(p90, (int, float)) else [])
            row[field + "_max"] = max(worst_c) if worst_c else None
            if key == "Temperatura":
                p10 = (band.get("p10") or [None] * (i + 1))[i]
                low_c = vals + ([p10] if isinstance(p10, (int, float)) else [])
                row["temp_min"] = min(low_c) if low_c else None
        rp = (mg.get("rain_probability") or {}).get("0.2")
        if rp and i < len(rp) and rp[i] is not None:
            row["rain_prob"] = rp[i]
        else:  # análises antigas: estimativa pelas bandas do ensemble
            band = ens.get("Chuva 1h") or {}
            q = [(band.get(k) or [None] * (i + 1))[i] for k in ("p10", "p50", "p90")]
            if None not in q:
                row["rain_prob"] = 0.95 if q[0] >= 0.2 else 0.6 if q[1] >= 0.2 else 0.25 if q[2] >= 0.2 else 0.05
                row["rain_prob_est"] = True
        row["dir"] = circ_mean([((det.get(m) or {}).get("Direção") or [None] * (i + 1))[i] for m in MODELS])
        cape, rain, gust = row.get("cape_max"), row.get("rain_max"), row.get("gust_max")
        row["storm"] = bool(cape is not None and cape >= params.CAPE_MIN and ((rain or 0) >= 1 or (gust or 0) >= 50))
        out.append(row)
    return out


def peak(rows, field, threshold, fmt_unit, nd=0, ratio=0.95):
    """Pico: hora do valor máximo, janela curta à volta dele (valor ≥ ratio × máximo) e, se for mais longo,
    o período total acima do limiar. Responde a «quando?», não só a «quanto?»."""
    vals = {r["h"]: r.get(field) for r in rows if r.get(field) is not None}
    if not vals:
        return None
    h_best = max(vals, key=vals.get)
    v_best = vals[h_best]
    if v_best <= threshold:
        return None

    def around(cut):
        a = b = h_best
        while (vals.get(a - 1) if vals.get(a - 1) is not None else -1) >= cut:
            a -= 1
        while (vals.get(b + 1) if vals.get(b + 1) is not None else -1) >= cut:
            b += 1
        return a, b + 1
    cut = max(threshold, v_best * ratio)
    a, b = around(cut)
    a2, b2 = around(threshold + 1e-9)
    when = f"às {h_best}h" if b - a == 1 else f"às {h_best}h (≥ {f(cut, nd)} das {a}h às {b}h)"
    if (a2, b2) != (a, b):
        when += f" · acima de {f(threshold, nd)} {fmt_unit} das {a2}h às {b2}h"
    return {"from": a, "to": b, "at": h_best, "value": v_best, "cut": cut, "span": (a2, b2),
            "text": f"{a}h–{b}h", "fmt": f"{f(v_best, nd)} {fmt_unit}", "when": when}


def hour_of_max(rows, field):
    vals = [(r["h"], r[field]) for r in rows if r.get(field) is not None]
    return max(vals, key=lambda z: z[1]) if vals else (None, None)


def warnings_for(report, day):
    """Avisos IPMA (distrito de Leiria) que tocam o dia, e avisos possíveis segundo a análise."""
    start = datetime(day.year, day.month, day.day, tzinfo=LISBON)
    end = start + timedelta(days=1)
    lvl = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
    official = []
    for w in official_warnings(report)[0]:
        k = lvl.get(w.get("level"))
        try:
            ws, we = _t(w["start"]), _t(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if k and ws < end and we > start:
            official.append({"level": k, "phen": w.get("phenomenon"),
                             "marine": "agita" in (w.get("phenomenon") or "").lower(),
                             "start": ws, "end": we,
                             "when": f"{ws.astimezone(LISBON):%d/%m %Hh}–{we.astimezone(LISBON):%d/%m %Hh}"})
    return sorted(official, key=lambda x: -x["level"])


DEFAULT_PLACE = {"nome": "Cerca da muralha, vila de Óbidos", "lat": LAT, "lon": LON}


# Períodos do evento: horas contadas desde as 0h do dia em que começa (26 = 2h do dia seguinte)
def periods(day, spec, place=None):
    """[(nome, h0, h1, texto das horas)] de «dia_noite», «dia», «noite» ou (hora de início, hora de fim)."""
    if isinstance(spec, (tuple, list)):
        h0, h1 = spec
        if h1 <= h0:
            h1 += 24  # atravessa a meia-noite
        return [("", h0, h1, f"{h0}h–{h1 % 24}h")]
    at = (place["lat"], place["lon"]) if place else ()
    rise, set_ = nascer_por(day, *at)
    next_rise = nascer_por(day + timedelta(days=1), *at)[0]
    hm = lambda t: f"{t.hour}h{t.minute:02d}"
    out = [("Dia", rise.hour, set_.hour, f"{hm(rise)}–{hm(set_)}"),
           ("Noite", set_.hour, next_rise.hour + 24, f"{hm(set_)}–{hm(next_rise)}")]
    return {"dia_noite": out, "dia": out[:1], "noite": out[1:]}[spec]


def hour_from(now, day):
    """Hora atual contada desde as 0h desse dia."""
    n = now.astimezone(LISBON)
    return (n.date() - day).days * 24 + n.hour


def period_warnings(report, day, h0, h1):
    """Avisos IPMA que tocam o período do evento."""
    t0 = datetime(day.year, day.month, day.day, tzinfo=LISBON)
    a, b = t0 + timedelta(hours=h0), t0 + timedelta(hours=h1 + 1)
    out = []
    for d in (day, day + timedelta(days=1)):
        out += [w for w in warnings_for(report, d) if w["start"] < b and w["end"] > a and w not in out]
    return sorted(out, key=lambda w: -w["level"])


def possible(report):
    """Fenómenos que podem atingir níveis de aviso nas próximas 72 h (análise multimodelo)."""
    out = []
    for it in (report.get("risk") or {}).get("items") or []:
        lv = int(it.get("level") or 0)
        if lv >= 1:
            prob = (it.get("probability") or {}).get(str(lv))
            out.append({"level": lv, "label": it.get("label") or it.get("metric"), "metric": it.get("metric"),
                        "prob": prob, "onset": it.get("onset"),
                        "official": bool(it.get("official"))})
    return sorted(out, key=lambda x: -x["level"])


# --------------------------------------------------------------------------- medidas

MEASURES = {
    "rain": "Chuva: confirmar abrigos e coberturas, escoamento e acessos; piso antiderrapante nas zonas de passagem; "
            "proteger quadros e cabos elétricos.",
    "gust": "Vento: rajadas ≥ 40 km/h param insufláveis; ≥ 55 km/h reforçar ou fechar tendas, palcos e estruturas "
            "temporárias (seguir os limites do fabricante); recolher objetos soltos, faixas e guarda-sóis.",
    "storm": "Trovoada: definir abrigo para o público e interromper ao primeiro trovão; retomar só 30 min depois do "
             "último; afastar de árvores isoladas, mastros e estruturas metálicas.",
    "heat": "Calor: sombra e água disponíveis, posto de primeiros socorros, evitar atividade intensa entre as 12h e "
            "as 17h e acompanhar pessoas vulneráveis.",
    "cold": "Frio: espaços abrigados e aquecidos, atenção a crianças e idosos, piso possivelmente gelado de manhã.",
    "sea": "Agitação marítima: não programar atividades junto à costa (Foz do Arelho); afastar o público de molhes "
           "e arribas.",
    "base": "Sempre: plano de emergência e responsável de segurança identificados, ponto de encontro definido, "
            "saídas desimpedidas e contactos (112 · SMPC Óbidos) visíveis. Atualizar a previsão antes do evento.",
}


# --------------------------------------------------------------------------- desenho

def text(c, x, y, s, size=8, bold=False, color="#222222", align="left"):
    c.setFont("DVB" if bold else "DV", size)
    c.setFillColor(colors.HexColor(color))
    if align == "center":
        c.drawCentredString(x, y, s)
    elif align == "right":
        c.drawRightString(x, y, s)
    else:
        c.drawString(x, y, s)


def wrap(c, s, x, y, width, size=7.6, leading=3.2 * mm, bold=False, color="#222222"):
    font = "DVB" if bold else "DV"
    c.setFont(font, size)
    c.setFillColor(colors.HexColor(color))
    line = ""
    for w in s.split():
        trial = (line + " " + w).strip()
        if c.stringWidth(trial, font, size) > width and line:
            c.drawString(x, y, line)
            y -= leading
            line = w
        else:
            line = trial
    if line:
        c.drawString(x, y, line)
        y -= leading
    return y


def cell(c, x, y, w, h, fill, value, arr="", bold=False, size=7.2, past=False, sub=None):
    if fill:
        c.setFillColor(colors.HexColor(fill))
        c.rect(x + 0.3, y + 0.3, w - 0.6, h - 0.6, stroke=0, fill=1)
    tc = "#1f1f1f" if (not fill or fill in DARK_TEXT) else "#ffffff"
    if past:
        tc = "#9aa3ad"
    c.setFillColor(colors.HexColor(tc))
    c.setFont("DVB" if bold else "DV", size)
    c.drawCentredString(x + w / 2 - (1.6 * mm if arr else 0), y + h / 2 - 1.1 * mm, value)
    if arr:
        trend = {"↑": "#c0392b", "↓": "#1e8e3e", "→": "#777777"}
        ac = trend.get(arr, NAVY) if tc == "#1f1f1f" else tc
        c.setFillColor(colors.HexColor(ac))
        c.setFont("DVB", size + (2.2 if arr not in trend else 0.6))
        c.drawString(x + w / 2 + 1.3 * mm, y + h / 2 - 1.3 * mm, arr)
    if sub:
        c.setFillColor(colors.HexColor(tc if past else "#555555"))
        c.setFont("DV", 4.6)
        c.drawCentredString(x + w / 2 + 2.3 * mm, y + 0.5 * mm, sub)


# Escalas de cor das faixas: tons neutros/azuis abaixo dos limiares IPMA; amarelo, laranja e vermelho SÓ
# quando o valor atinge os limiares de aviso do IPMA (cores oficiais, sólidas).
EMPTY = "#eef1f5"
RAIN_SCALE = [(0.5, EMPTY), (2, "#cfe3f7"), (5, "#8dbbe8"), (10, "#2f6db5")]  # depois: limiares IPMA (1h)
GUST_SCALE = [(25, EMPTY), (40, "#d5dde7"), (55, "#9fb1c6"), (70, "#5d7896")]   # depois: limiares IPMA
WIND_SCALE = [(15, EMPTY), (30, "#e1e7ee"), (45, "#b9c6d5"), (60, "#8396ad")]
TEMP_SCALE = [(5, "#bcd5ef"), (12, "#dbe7f3"), (20, "#efeadf"), (26, "#ecdcc0"), (31, "#e3c9a0")]


def band_color(field, v):
    """Cor da célula = nível da grelha do SMPC para eventos (verde / amarelo / laranja / vermelho)."""
    if v is None:
        return "#ffffff"
    if field == "rain":
        lv = grid_level("rain", round(v, 1))
    elif field == "gust":
        lv = grid_level("gust", round(v))
    elif field == "temp":
        lv = max(grid_level("heat", round(v)), grid_level("cold", round(v)))
    else:
        return EMPTY
    return GRID_COLOR[lv]


def luminance(hexc):
    h = hexc.lstrip("#")
    r, g, b = (int(h[k:k + 2], 16) / 255 for k in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def on(hexc):
    return "#1f1f1f" if luminance(hexc) > 0.55 else "#ffffff"


BAR = {}  # limites horizontais da faixa (preenchidos em day_grid)


def strip_label(c, x0, x1, y, h, msg, fill, muted=False):
    """Etiqueta centrada no período (ajustada para não sair da faixa), com fundo branco."""
    c.setFont("DVB" if not muted else "DV", 7.2)
    tw = c.stringWidth(msg, "DVB", 7.2) + 3 * mm
    cx = (x0 + x1) / 2
    lo, hi = BAR.get("x0", x0), BAR.get("x1", x1)
    cx = min(max(cx, lo + tw / 2 + 0.5 * mm), hi - tw / 2 - 0.5 * mm)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#111111" if not muted else "#b8c2cc"))
    c.setLineWidth(0.6)
    c.roundRect(cx - tw / 2, y + h / 2 - 2.2 * mm, tw, 4.4 * mm, 1.2 * mm, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#111111" if not muted else "#5a6672"))
    c.drawCentredString(cx, y + h / 2 - 1 * mm, msg)


def fade(col, k=0.6):
    """Mistura a cor com branco (horas já decorridas)."""
    h = col.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % tuple(round(v + (255 - v) * k) for v in (r, g, b))


def day_line(report, day, rows, k, now_):
    """Um dia em poucas palavras para leigos: chuva, vento, temperatura e sensação, com picos e probabilidade."""
    from linguagem import chuva as w_rain, vento as w_wind, _n
    live = [r for r in rows if r.get("gust") is not None]
    if not live:
        return "sem dados"
    out = []
    total = sum(r.get("rain") or 0 for r in live)
    prob = max([r.get("rain_prob") or 0 for r in live] + [0])
    p_r = peak(live, "rain", 0.1, "mm/h", 1, ratio=0.6)
    if total < 0.5:
        out.append("seco" + (f" (prob. chuva {round(prob * 100)}%)" if prob >= 0.1 else ""))
    else:
        out.append(f"{w_rain(total)} {_n(total)} mm" + (f", mais forte {p_r['from']}h–{p_r['to']}h" if p_r else "")
                   + f" (prob. {round(prob * 100)}%)")
    p_g = peak(live, "gust", 0.05, "km/h")
    if p_g:
        g = p_g["value"]
        out.append(f"{w_wind(g)}, rajadas até {_n(g)} km/h " + (f"às {p_g['at']}h" if g < 38 else f"{p_g['from']}h–{p_g['to']}h"))
    t = [r["temp"] for r in live if r.get("temp") is not None]
    fe = [r["feels"] for r in live if r.get("feels") is not None]
    if t:
        out.append(f"{_n(min(t))}–{_n(max(t))} °C" + (f" (sensação {_n(min(fe))}–{_n(max(fe))} °C)" if fe else ""))
    if any(r.get("storm") for r in live):
        out.append("possível trovoada")
    return " · ".join(out)


def wrap_rich(c, s, x, y, w, size, lead):
    from realce import draw_rich, rich_lines
    for ln in rich_lines(c, s, size, w):
        draw_rich(c, x, y, ln, size, "#1f1f1f")
        y -= lead
    return y


def previsao_geral(report, days, all_rows, now_):
    """Frase curta para os 3 dias: chuva, vento, temperatura e trovoada, com quando."""
    from linguagem import chuva as w_rain, vento as w_wind, _n
    now_l = now_.astimezone(LISBON)
    allr = []
    for d, rows in zip(days, all_rows):
        for r in rows:
            if r.get("gust") is None or r["h"] < hour_from(now_, d):
                continue
            allr.append((d, r))
    if not allr:
        return "Previsão indisponível nesta análise."
    night = any(r["h"] > 24 for _, r in allr)  # períodos que atravessam a meia-noite
    dname = lambda d: (f"na noite de {d.day} para {d + timedelta(days=1):%d/%m}" if night else "hoje" if d == now_l.date() else "amanhã" if d == now_l.date() + timedelta(days=1)
                       else ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][d.weekday()])
    bits = []
    rain_d = {}
    for d, r in allr:
        rain_d[d] = rain_d.get(d, 0) + (r.get("rain") or 0)
    tot = sum(rain_d.values())
    if tot < 0.5:
        bits.append("tempo seco")
    else:
        wet = [d for d, v in rain_d.items() if v >= 0.5]
        dmax, rmax = max(((d, r) for d, r in allr), key=lambda z: z[1].get("rain") or 0)
        bits.append(f"{w_rain(tot)} ({_n(tot)} mm no total), sobretudo {', '.join(dname(d) for d in wet)}"
                    + (f", mais forte {dname(dmax)} às {rmax['h'] % 24}h" if (rmax.get("rain") or 0) >= 1 else ""))
    dg, rg = max(allr, key=lambda z: z[1]["gust"])
    bits.append(f"{w_wind(rg['gust'])}, rajadas até {_n(rg['gust'])} km/h"
                + gust_when([r for d, r in allr if d == dg], dname(dg)))
    t = [r["temp"] for _, r in allr if r.get("temp") is not None]
    fe = [r["feels"] for _, r in allr if r.get("feels") is not None]
    if t:
        bits.append(f"temperaturas entre {_n(min(t))} e {_n(max(t))} °C"
                    + (f" (sensação mínima {_n(min(fe))} °C)" if fe else ""))
    st_ = sorted({dname(d) for d, r in allr if r.get("storm")})
    if st_:
        bits.append(f"possível trovoada ({', '.join(st_)})")
    return "É expectável " + ", ".join(bits[:-1]) + (" e " if len(bits) > 1 else "") + bits[-1] + "."


def day_table(c, x, y, W, days, all_rows, report, now_, h0, h1):
    """Quadro dia a dia no horário do evento, como no relatório executivo: valor mais provável e,
    entre parênteses, o pior cenário. Cor = grelha do SMPC (rajada e chuva)."""
    now_l = now_.astimezone(LISBON)
    text(c, x, y - 1 * mm, f"Dia a dia · {h0}h–{h1}h · valor mais provável e, entre parênteses, o pior cenário", 9.5, True, NAVY)
    y -= 3 * mm
    lw = 40 * mm
    cw = (W - lw) / max(len(days), 1)
    hh, rh = 6.5 * mm, 9 * mm + LAYOUT["extra"]
    c.setFillColor(colors.HexColor(NAVY))
    c.rect(x, y - hh, W, hh, stroke=0, fill=1)
    text(c, x + 2 * mm, y - 4.1 * mm, "Parâmetro", 8.4, True, "#ffffff")
    for k, d in enumerate(days):
        lab = label(d, k) + (" (a partir de agora)" if d == now_l.date() else "")
        text(c, x + lw + (k + 0.5) * cw, y - 4.1 * mm, lab, 8.2, True, "#ffffff", "center")
    y -= hh

    def stats(day, rows):
        live = [r for r in rows if r.get("gust") is not None]
        if day == now_l.date():
            live = [r for r in live if r["h"] >= now_l.hour] or live
        return live

    def warn_lv(day, live, words):
        """Nível da proposta dado pelos avisos IPMA (vento ou chuva) nas horas do evento."""
        lv_ = 0
        for w in warnings_for(report, day):
            if w["marine"] or not any(k_ in (w["phen"] or "").lower() for k_ in words) or not w.get("start"):
                continue
            for r in live:
                t_ = datetime(day.year, day.month, day.day, r["h"], tzinfo=LISBON)
                if w["start"] <= t_ < w["end"]:
                    lv_ = max(lv_, CRITERIA[MODE["name"]]["off"][w["level"]])
        return lv_

    def mx(rows, key):
        vals = [(r[key], r["h"]) for r in rows if r.get(key) is not None]
        return max(vals) if vals else (None, None)

    rows_def = ["Chuva no período", "Chuva máx. em 1 h", "Vento médio máx.", "Rajada máx.", "Trovoada",
                "Temperatura mín. / máx."]
    for ri, name in enumerate(rows_def):
        fill_row = "#ffffff" if ri % 2 == 0 else "#f5f7fa"
        c.setFillColor(colors.HexColor(fill_row))
        c.rect(x, y - rh, W, rh, stroke=0, fill=1)
        text(c, x + 2 * mm, y - rh / 2 - 1.2 * mm, name, 8.8, False, "#1f1f1f")
        for k, (d, rows) in enumerate(zip(days, all_rows)):
            live = stats(d, rows)
            cx = x + lw + (k + 0.5) * cw
            main, sub, lv, warn_up = "—", "", 0, False
            if live:
                if ri == 0:
                    tot = sum(r.get("rain") or 0 for r in live)
                    totw = sum(r.get("rain_max") or 0 for r in live)
                    pr = max([r.get("rain_prob") or 0 for r in live] + [0])
                    main = f"{f(tot, 1) if tot >= 0.05 else '0'} mm"
                    sub = (f"(até {f(totw, 1)} mm) · " if totw >= tot + 0.5 else "") + f"prob. chuva {round(pr * 100)}%"
                elif ri == 1:
                    v, hv = mx(live, "rain")
                    vw, _ = mx(live, "rain_max")
                    main = f"{f(v, 1) if v and v >= 0.05 else '0'} mm"
                    sub = ((f"às {hv}h · " if v and v >= 0.1 else "") + (f"(até {f(vw, 1)} mm)" if vw and vw >= (v or 0) + 0.3 else "")).strip(" ·")
                    lv = max(grid_level("rain", round(v or 0, 1)), warn_lv(d, live, ("precip", "chuva")))
                    warn_up = grid_level("rain", round(vw or 0, 1)) > lv
                elif ri == 2:
                    v, hv = mx(live, "wind")
                    vw, _ = mx(live, "wind_max")
                    arr = direction(circ_mean([r.get("dir") for r in live]))[1]
                    main = f"{f(v)} km/h {arr}".strip()
                    sub = f"(até {f(vw)} km/h)" if vw and vw > (v or 0) + 2 else ""
                elif ri == 3:
                    p_ = peak(live, "gust", 0.05, "km/h")
                    v = p_["value"] if p_ else None
                    vw, _ = mx(live, "gust_max")
                    main = f"{f(v)} km/h"
                    sub = ((f"às {p_['at']}h" if (v or 0) < 38 else f"{p_['from']}h–{p_['to']}h") if p_ else "") + \
                          (f" · (até {f(vw)} km/h)" if vw and vw > (v or 0) + 2 else "")
                    lv = max(grid_level("gust", round(v or 0)), warn_lv(d, live, ("vento",)))
                    warn_up = grid_level("gust", round(vw or 0)) > lv
                    if warn_lv(d, live, ("vento",)) > grid_level("gust", round(v or 0)):
                        sub = "aviso IPMA · " + sub
                elif ri == 4:
                    st = [r["h"] for r in live if r.get("storm")]
                    main = f"Possível {min(st)}h–{max(st) + 1}h" if st else "Não prevista"
                    lv = 1 if st else 0
                else:
                    t = [r["temp"] for r in live if r.get("temp") is not None]
                    fe = [r["feels"] for r in live if r.get("feels") is not None]
                    main = f"{f(min(t))} / {f(max(t))} °C" if t else "—"
                    sub = f"(sensação {f(min(fe))} / {f(max(fe))} °C)" if fe else ""
            if lv:
                c.setFillColor(colors.HexColor(GRID_COLOR[lv]))
                c.rect(x + lw + k * cw + 0.3 * mm, y - rh + 0.3 * mm, cw - 0.6 * mm, rh - 0.6 * mm, stroke=0, fill=1)
            tc = "#ffffff" if lv == 3 else "#1f1f1f"
            off_ = LAYOUT["extra"] / 2
            text(c, cx, y - (4 * mm + off_ if sub else rh / 2 + 1.5 * mm), main + (" ⚠" if warn_up else ""), 10.2, True, tc, "center")
            if sub:
                text(c, cx, y - 7.3 * mm - off_, sub, 6.9, False, "#c0392b" if "até" in sub and not lv else tc, "center")
        c.setStrokeColor(colors.HexColor("#dde3ea"))
        c.setLineWidth(.4)
        c.line(x, y - rh, x + W, y - rh)
        y -= rh
    y = wrap(c, "Cor = critérios do SMPC para eventos (no fim da página). ⚠ = o pior cenário atinge um nível acima. "
             "Seta = para onde sopra o vento.", x, y - 3 * mm, W, size=6.4, leading=2.7 * mm, color="#555555")
    return y


def day_summary(c, x, y, W, day, k, rows, report, now_):
    """Linha do dia + faixa horária colorida (grelha SMPC)."""
    now_l = now_.astimezone(LISBON)
    lab = label(day, k)
    line = day_line(report, day, rows, k, now_)
    lw = 34 * mm
    text(c, x, y - 3.4 * mm, lab, 9.4, True, NAVY)
    yy = wrap(c, line, x + lw, y - 3.4 * mm, W - lw, size=9, leading=4 * mm, color="#1f1f1f")
    yy += 2 * mm
    n_ = max(len(rows), 1)
    cw = (W - lw) / n_
    warn = [w for w in warnings_for(report, day) if not w["marine"]
            and any(k in (w["phen"] or "").lower() for k in ("vento", "precip", "chuva", "trovoada"))]
    for j, r in enumerate(rows):
        lv = max(grid_level("gust", round(r.get("gust") or 0)), grid_level("rain", round(r.get("rain") or 0, 1)))
        t_ = datetime(day.year, day.month, day.day, r["h"], tzinfo=LISBON)
        for w in warn:  # hora dentro de um aviso IPMA: a cor segue a proposta (amarelo → laranja, laranja → vermelho)
            if w.get("start") and w["start"] <= t_ < w["end"]:
                lv = max(lv, CRITERIA[MODE["name"]]["off"][w["level"]])
        col = GRID_COLOR[lv]
        past = day == now_l.date() and r["h"] < now_l.hour
        if past:
            col, lv = "#eeeeee", 0
        c.setFillColor(colors.HexColor(col))
        c.rect(x + lw + j * cw + 0.2 * mm, yy - 5 * mm, cw - 0.4 * mm, 5 * mm, stroke=0, fill=1)
        text(c, x + lw + (j + 0.5) * cw, yy - 3.5 * mm, f"{r['h']}h", 6.8, not past,
             "#ffffff" if lv == 3 else "#9a9a9a" if past else "#1f1f1f", "center")
    return yy - 5 * mm - 4 * mm


def day_grid(c, x, y, W, day, i, rows, report, now_):
    """Um dia em faixas horizontais (10h–21h): cor = intensidade; valor escrito só no pico."""
    warn = warnings_for(report, day)
    top = max([w["level"] for w in warn if not w["marine"]] + [0])
    hdr_col = params.WARN_COLORS.get(top, NAVY)
    hh = 5.4 * mm
    c.setFillColor(colors.HexColor(hdr_col))
    c.rect(x, y - hh, W, hh, stroke=0, fill=1)
    tcol = on(hdr_col)
    text(c, x + 2 * mm, y - hh + 1.8 * mm, label(day, i).upper(), 9.5, True, tcol)
    xr = x + W - 1.5 * mm
    xmin = x + 2 * mm + c.stringWidth(label(day, i).upper(), "DVB", 9.5) + 4 * mm
    if not warn:
        text(c, xr, y - hh + 1.9 * mm, "Sem aviso meteorológico IPMA", 7.4, False, tcol, "right")
    for w in warn:
        col = params.WARN_COLORS[w["level"]]
        s_ = f"{params.LEVELS[w['level']]} · {w['phen']}" + (" (costa)" if w["marine"] else "")
        tw = c.stringWidth(s_, "DVB", 6.8) + 3 * mm
        if xr - tw < xmin:
            break
        c.setFillColor(colors.HexColor(col))
        c.setStrokeColor(colors.white)
        c.setLineWidth(0.8)
        c.roundRect(xr - tw, y - hh + 0.8 * mm, tw, hh - 1.6 * mm, 1.2 * mm, stroke=1, fill=1)
        text(c, xr - tw / 2, y - hh + 2 * mm, s_, 6.8, True, on(col), "center")
        xr -= tw + 1.5 * mm
    y -= hh
    first = 25 * mm
    n = len(rows)
    cw = (W - first) / n
    BAR.update(x0=x + first, x1=x + W)
    past = [datetime(day.year, day.month, day.day, r["h"], tzinfo=LISBON) < now_ - timedelta(hours=1) for r in rows]
    # escala horária
    th = 3.8 * mm
    for k, r in enumerate(rows):
        text(c, x + first + cw * (k + 0.5), y - th + 1.2 * mm, f"{r['h']}h", 7, True,
             "#9aa3ad" if past[k] else NAVY, "center")
    y -= th
    sh, gap = 5.1 * mm, 0.6 * mm
    peaks = {}

    def bar(name, field, fill_fn, msg, extra=None):
        nonlocal y
        text(c, x + 1 * mm, y - sh + 2.1 * mm, name, 7.8, True)
        for k, r in enumerate(rows):
            col = fill_fn(r)
            c.setFillColor(colors.HexColor(col))
            c.rect(x + first + cw * k, y - sh, cw - 0.5, sh, stroke=0, fill=1)
            if extra:
                extra(k, r, col)
            if past[k]:
                c.setFillColor(colors.white)
                c.setFillAlpha(0.55)
                c.rect(x + first + cw * k, y - sh, cw - 0.5, sh, stroke=0, fill=1)
                c.setFillAlpha(1)
        if msg:
            m, a, b, *mode = msg
            if mode and mode[0] == "below":  # frase do pico por baixo da faixa (não tapa os valores)
                y -= sh + 0.4 * mm
                text(c, x + first + 0.5 * mm, y - 2.2 * mm, m, 6.4, True, "#1f1f1f")
                y -= 2.7 * mm + gap
                return
            strip_label(c, x + first + cw * a, x + first + cw * b, y - sh, sh, m, None, bool(mode))
        y -= sh + gap

    def span(p):
        return (p["from"] - rows[0]["h"], p["to"] - rows[0]["h"])

    # Chuva (cor = intensidade; número pequeno = probabilidade de chover nessa hora; ⚡ = trovoada possível)
    storms = [r["h"] for r in rows if r.get("storm")]
    p = peak(rows, "rain", 0.5, "mm/h", 1, ratio=0.6)
    peaks["rain"] = p

    def two(top, bottom, bottom_bold=False, bottom_col=None):
        def draw(k, r, col):
            cx = x + first + cw * (k + 0.5)
            dark = luminance(col) < 0.55
            c.setFillColor(colors.HexColor(on(col) if dark else "#1f1f1f"))
            c.setFont("DVB", 7.6)
            c.drawCentredString(cx, y - sh + 2.85 * mm, top(r))
            b_ = bottom(r)
            if b_:
                c.setFillColor(colors.HexColor(on(col) if dark else (bottom_col or "#1f4f86")))
                c.setFont("DVB" if bottom_bold else "DV", 6.2)
                c.drawCentredString(cx, y - sh + 0.6 * mm, b_)
        return draw

    def rain_prob_txt(r):
        pr = r.get("rain_prob")
        return None if pr is None else f"{'~' if r.get('rain_prob_est') else ''}{round(pr * 100)}%"
    if p:
        sel = [r for r in rows if p["from"] <= r["h"] < p["to"]]
        worst = max((r.get("rain_max") or 0) for r in sel)
        pr = max((r.get("rain_prob") or 0) for r in sel)
        msg = (f"▲ Pico de chuva {p['when']}: até {f(p['value'], 1)} mm/h · probabilidade {round(pr * 100)}%"
               + (f" · cenário gravoso {f(worst, 1)} mm/h" if worst > p["value"] + 0.4 else ""), 0, n, "below")
    else:
        total = sum((r.get("rain") or 0) for r in rows)
        pr = max([r.get("rain_prob") or 0 for r in rows] + [0])
        msg = (f"Sem chuva significativa (total {f(total, 1)} mm entre as {rows[0]['h']}h e as {rows[-1]['h'] + 1}h"
               f" · probabilidade máx. {round(pr * 100)}%)", 0, n, "below")
    if storms:
        msg = (msg[0] + f" · ⚡ trovoada possível {min(storms)}h–{max(storms) + 1}h",) + msg[1:]
    rain_draw = two(lambda r: "–" if r.get("rain") is None or r["rain"] < 0.05 else f(r["rain"], 1), rain_prob_txt)

    def rain_cells(k, r, col):
        rain_draw(k, r, col)
        if r.get("storm"):
            c.setFillColor(colors.HexColor("#b8860b" if luminance(col) > 0.55 else YELLOW))
            c.setFont("DVB", 7)
            c.drawString(x + first + cw * k + 0.6 * mm, y - 2.6 * mm, "⚡")
    bar("☂ Chuva", "rain", lambda r: band_color("rain", r.get("rain")), msg, rain_cells)

    # Rajadas: valor hora a hora; cor = intensidade; frase com a hora do pico e a janela
    p = peak(rows, "gust", 38, "km/h")
    peaks["gust"] = p
    if p:
        worst = max((r.get("gust_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        msg = (f"▲ Rajada máxima {p['when']}: {f(p['value'])} km/h"
               + (f" · cenário gravoso {f(worst)} km/h" if worst > p["value"] + 4 else ""), 0, n, "below")
    else:
        hx, gx = hour_of_max(rows, "gust")
        msg = (f"Rajadas fracas: máx. {f(gx)} km/h às {hx}h" if hx is not None
               else "Rajadas sem dados", 0, n, "below")
    bar("≋ Rajadas", "gust", lambda r: band_color("gust", r.get("gust")), msg,
        two(lambda r: f(r.get("gust")), lambda r: None))

    # Vento médio: valor e seta para onde sopra
    def wind_bottom(r):
        return direction(r.get("dir"))[1] or None
    hx, wx = hour_of_max(rows, "wind")
    dname, darr = direction(circ_mean([r.get("dir") for r in rows if (r.get("wind") or 0) >= (wx or 0) * 0.8]))
    msg = (f"Vento médio máx. {f(wx)} km/h às {hx}h" + (f" · de {dname} {darr}" if dname else ""), 0, n, "below") \
        if hx is not None else None
    bar("➔ Vento médio", "wind", lambda r: band_color("wind", r.get("wind")), msg,
        two(lambda r: f(r.get("wind")), wind_bottom, bottom_bold=True, bottom_col=NAVY))

    # Temperatura e sensação térmica
    def feels_txt(r):
        v = r.get("feels")
        return None if v is None else f"sens. {f(v)}°"
    temps = [(r["h"], r.get("temp")) for r in rows if r.get("temp") is not None]
    msg = None
    if temps:
        hx_, tx = max(temps, key=lambda z: z[1])
        hn_, tn = min(temps, key=lambda z: z[1])
        msg = f"Temperatura máx. {f(tx)} °C às {hx_}h · mín. {f(tn)} °C às {hn_}h"
        fe = [(r["h"], r["feels"]) for r in rows if r.get("feels") is not None]
        if fe:
            hfn, fmin = min(fe, key=lambda z: z[1])
            hfx, fmax = max(fe, key=lambda z: z[1])
            msg += f" · sensação térmica {f(fmin)} °C ({hfn}h) a {f(fmax)} °C ({hfx}h)"
        msg = (msg, 0, n, "below")
    bar("☀ Temp. °C", "temp", lambda r: band_color("temp", r.get("temp")), msg,
        two(lambda r: f(r.get("temp")), feels_txt, bottom_col="#5a4a2a"))

    return y, peaks, warn


def peak_lines(day, i, rows, peaks):
    out = []
    p = peaks.get("rain")
    if p:
        worst = max((r.get("rain_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        out.append(f"☂ Chuva mais intensa {p['when']} · {p['fmt']} (até {f(worst, 1)} no cenário gravoso)")
    p = peaks.get("gust")
    if p:
        worst = max((r.get("gust_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        dirs = [r.get("dir") for r in rows if p["from"] <= r["h"] < p["to"]]
        name, arr = direction(circ_mean(dirs))
        out.append(f"≋ Rajada máxima {p['when']} · {p['fmt']} (até {f(worst)} km/h)"
                   + (f" · vento de {name} {arr}" if name else ""))
    storms = [r["h"] for r in rows if r.get("storm")]
    if storms:
        out.append(f"⚡ Trovoada possível {min(storms)}h–{max(storms) + 1}h")
    temps = [(r["h"], r.get("temp")) for r in rows if r.get("temp") is not None]
    if temps:
        hx, tx = max(temps, key=lambda z: z[1])
        hn, tn = min(temps, key=lambda z: z[1])
        out.append(f"☀ Temperatura máx. {f(tx)} °C às {hx}h · mín. {f(tn)} °C às {hn}h")
    if not (peaks.get("rain") or peaks.get("gust") or storms):
        out.insert(0, "✓ Sem chuva significativa nem vento forte previstos entre as 10h e as 21h")
    return out


LEVEL_NAME = {1: "amarelo", 2: "laranja", 3: "vermelho"}
# Grelha do SMPC para eventos ao ar livre (4 níveis): verde manter · amarelo condicionar · laranja e vermelho encerrar.
# Vento: Beaufort + EN 14960 (insufláveis ≤ 38 km/h) + estruturas temporárias (~18 m/s) + avisos IPMA.
# Chuva e trovoada: intensidade em 1 h, acumulado em 6 h e avisos IPMA. Calor e frio: avisos IPMA (Leiria).
DECISION = {0: ("MANTER", GREEN, "#ffffff"), 1: ("CONDICIONAR", YELLOW, "#1f1f1f"),
            2: ("ENCERRAR", ORANGE, "#1f1f1f"), 3: ("ENCERRAR", RED, "#ffffff")}
GRID_COLOR = {0: "#e3f1e5", 1: YELLOW, 2: ORANGE, 3: RED}
GRID = {  # limites inferiores de amarelo, laranja e vermelho
    "gust": (38, 61, 91),      # km/h
    "rain": (2, 10, 21),       # mm em 1 h
    "rain6": (10, 30, 41),     # mm em 6 h
    "heat": (31, 36, 41),      # °C (máxima)
}
COLD = (3, -4, -7)              # °C (mínima): amarelo ≤ 3, laranja ≤ −4, vermelho ≤ −7 (< −6)
# Critérios alternativos: só os avisos do IPMA (distrito de Leiria), para comparação
CRITERIA = {
    "smpc": dict(grid=dict(GRID), cold=COLD, off={0: 0, 1: 2, 2: 3, 3: 3}, storm_forecast=1, extras=True,
                 name="Grelha SMPC"),
    "ipma": dict(grid={"gust": (70, 91, 131), "rain": (10, 21, 41), "rain6": (30, 41, 61), "heat": (31, 36, 41)},
                 cold=(-1, -4, -7), off={0: 0, 1: 1, 2: 2, 3: 3}, storm_forecast=0, extras=False,
                 name="Avisos IPMA"),
}
MODE = {"name": "smpc"}


def set_criteria(name):
    """Muda os limiares em uso ("smpc" ou "ipma")."""
    global COLD
    cfg = CRITERIA[name]
    GRID.clear()
    GRID.update(cfg["grid"])
    COLD = cfg["cold"]
    MODE["name"] = name
    return cfg


def grid_level(field, v):
    if v is None:
        return 0
    if field == "cold":
        return 3 if v <= COLD[2] else 2 if v <= COLD[1] else 1 if v <= COLD[0] else 0
    lo = GRID[field]
    return 3 if v >= lo[2] else 2 if v >= lo[1] else 1 if v >= lo[0] else 0


TEXT = {
    "gust": {1: ("Vento · rajadas {v} km/h",
                 "toldos, faixas e objetos leves deslocados; insufláveis e tendas ligeiras instáveis",
                 "Parar insufláveis, recolher toldos e objetos leves, fechar laterais; a partir de 50 km/h fechar "
                 "as muralhas e suspender atividades sob tendas ligeiras."),
             2: ("Vento forte · rajadas {v} km/h",
                 "queda de ramos e árvores, danos em tendas, palcos e coberturas, objetos projetados",
                 "Encerrar o evento ao ar livre: ninguém sob tendas, palcos ou estruturas; afastar o público de árvores."),
             3: ("Vento muito forte · rajadas {v} km/h",
                 "danos em estruturas e coberturas, queda de árvores e postes, cortes de energia",
                 "Encerrar e evacuar a zona das estruturas; não montar nem desmontar com vento; contactar o SMPC.")},
    "rain": {1: ("Chuva · até {v} mm numa hora",
                 "piso escorregadio, equipamento elétrico molhado, público procura abrigo",
                 "Abrigo para o público, proteger quadros e cabos elétricos, tapetes antiderrapantes."),
             2: ("Chuva forte · até {v} mm numa hora",
                 "aguaceiro forte, lençóis de água, risco elétrico",
                 "Encerrar as atividades ao ar livre enquanto durar, desligar equipamento exposto, abrigar o público."),
             3: ("Chuva muito forte · até {v} mm numa hora",
                 "inundação de pontos baixos e acessos",
                 "Encerrar o evento e contactar o SMPC.")},
    "rain6": {1: ("Chuva acumulada · {v} mm em 6 h",
                  "água nas coberturas, terreno encharcado, estacas a ceder",
                  "Esvaziar coberturas, verificar ancoragens e lastro, abrir drenagens."),
              2: ("Chuva acumulada forte · {v} mm em 6 h",
                  "acessos e estacionamentos alagados, ancoragens instáveis",
                  "Encerrar o evento ao ar livre."),
              3: ("Chuva acumulada muito forte · {v} mm em 6 h",
                  "inundações, quedas de estruturas",
                  "Encerrar e evacuar a zona das estruturas; contactar o SMPC.")},
    "storm": {1: ("Trovoada prevista na região",
                  "descargas elétricas possíveis, aguaceiros e rajadas súbitas",
                  "Prontidão: ao primeiro trovão interromper e abrigar o público em edifício."),
              2: ("Trovoada (aviso amarelo IPMA)",
                  "descargas elétricas, aguaceiros fortes, rajadas súbitas, por vezes granizo",
                  "Encerrar ao primeiro trovão e abrigar o público em edifício; retomar só 30 min depois do último."),
              3: ("Trovoada forte (aviso laranja/vermelho IPMA)",
                  "descargas elétricas frequentes, granizo, rajadas violentas, cortes de energia",
                  "Encerrar o evento; não manter público ao ar livre.")},
    "sea": {1: ("Agitação marítima · nível amarelo", "ondas fortes na costa e na barra da lagoa, risco de arrastamento",
                "Afastar o público da orla, da barra da lagoa e dos paredões; suspender atividades na água."),
            2: ("Agitação marítima · nível laranja", "galgamentos costeiros, perigo nas praias e paredões",
                "Encerrar as atividades junto ao mar e à barra da lagoa e vedar o acesso à orla."),
            3: ("Agitação marítima · nível vermelho", "galgamentos graves e danos na orla costeira",
                "Encerrar o evento junto ao mar e à lagoa e contactar o SMPC.")},
    "heat": {1: ("Calor · até {v} °C", "desidratação, insolação, sobretudo em crianças e idosos",
                 "Sombra e água para o público, posto de primeiros socorros, evitar esforço entre as 12h e as 17h."),
             2: ("Calor intenso · até {v} °C", "golpes de calor, agravamento de doenças crónicas",
                 "Encerrar ou mudar para o fim do dia / espaço climatizado."),
             3: ("Calor extremo · até {v} °C", "golpes de calor graves", "Encerrar o evento.")},
    "cold": {1: ("Frio · até {v} °C", "desconforto e hipotermia em quem está parado, piso gelado de manhã",
                 "Espaço abrigado e aquecido, atenção a crianças e idosos."),
             2: ("Frio intenso · até {v} °C", "hipotermia, gelo nos acessos, quedas",
                 "Encerrar ou passar para espaço aquecido."),
             3: ("Frio extremo · até {v} °C", "hipotermia grave, gelo generalizado", "Encerrar o evento.")},
}
EFFECTS = TEXT  # compatibilidade (guarda de módulos antigos)
WIND_GRID = GRID["gust"]


def _window(rows, test):
    hs = [r["h"] for r in rows if test(r)]
    if not hs:
        return None
    return f"{min(hs) % 24}h–{(max(hs) + 1) % 24}h"


def _spans(rows, test):
    """Períodos seguidos em que o critério se verifica: "entre as 10h e as 13h e entre as 16h e as 20h"."""
    spans = []
    for h in sorted(r["h"] for r in rows if test(r)):
        if spans and spans[-1][1] == h:
            spans[-1][1] = h + 1
        else:
            spans.append([h, h + 1])
    out = [f"entre as {a % 24}h e as {b % 24}h" for a, b in spans]
    return ", ".join(out[:-1]) + (" e " if len(out) > 1 else "") + out[-1] if out else ""


def gust_when(rows, day=""):
    """Período em que as rajadas atingem o critério do nível e hora do pico:
    " entre as 10h e as 20h, com pico às 14h" (abaixo dos critérios, só o pico)."""
    g = lambda r: round(r.get("gust") or 0)
    top = max(rows, key=lambda r: r.get("gust") or 0, default=None)
    if top is None or not g(top):
        return ""
    day = f" {day}" if day else ""
    lv = grid_level("gust", g(top))
    if not lv:
        return f", com pico{day} às {top['h'] % 24}h"
    lo = GRID["gust"][lv - 1]
    return f"{day} {_spans(rows, lambda r: g(r) >= lo)}, com pico às {top['h'] % 24}h"


def antecedent_rain(report, day, h0):
    """Chuva nas 48 h antes do início do evento (mediana dos modelos; para trás da janela do meteograma usa
    o acumulado guardado em rain_before_24h)."""
    t0 = datetime(day.year, day.month, day.day, tzinfo=LISBON) + timedelta(hours=h0)
    total = 0.0
    for k in (2, 1, 0, -1):
        d = day - timedelta(days=k)
        for r in hourly(report, d, 0, 23):
            t = datetime(d.year, d.month, d.day, r["h"], tzinfo=LISBON)
            if t0 - timedelta(hours=48) <= t < t0 and r.get("rain") is not None:
                total += r["rain"]
    mg = report.get("meteogram") or {}
    try:
        start = datetime.fromisoformat(mg["times"][0])
        gap = (start - (t0 - timedelta(hours=48))).total_seconds() / 3600
        if gap > 0 and mg.get("rain_before_24h") is not None:
            total += mg["rain_before_24h"] * min(1, gap / 24)
    except (KeyError, IndexError, ValueError):
        pass
    return total


def decision(rows, warn, antecedent=None, sea=0):
    """Proposta única do SMPC para o evento segundo a grelha de 4 níveis (verde manter, amarelo condicionar,
    laranja e vermelho encerrar). Conta a previsão (valor mais provável), o cenário gravoso da chuva e os avisos
    IPMA em vigor (vento e trovoada: amarelo → laranja; laranja/vermelho → vermelho).
    sea: nível da agitação marítima, só para eventos junto ao mar ou à lagoa."""
    off = {}
    for w in warn:
        if w["marine"]:
            continue
        ph = (w["phen"] or "").lower()
        key = ("gust" if "vento" in ph else "rain" if ("precip" in ph or "chuva" in ph) else
               "storm" if "trovoada" in ph else "heat" if "quente" in ph else "cold" if "frio" in ph else None)
        if key:
            off[key] = max(off.get(key, 0), w["level"])
    g = lambda r: round(r.get("gust") or 0)  # valores como são mostrados
    rn = lambda r: round(r.get("rain") or 0, 1)
    hz = []  # (nível, chave, valor, período)

    gmax = max([g(r) for r in rows] + [0])
    lv = max(grid_level("gust", gmax), CRITERIA[MODE["name"]]["off"][off.get("gust", 0)])
    if lv:
        lo = GRID["gust"][lv - 1] if grid_level("gust", gmax) == lv else GRID["gust"][0]
        hz.append((lv, "gust", f"até {f(gmax)}", _window(rows, lambda r: g(r) >= min(lo, gmax))))

    rmax = max([rn(r) for r in rows] + [0])
    lv = max(grid_level("rain", rmax), CRITERIA[MODE["name"]]["off"][off.get("rain", 0)])
    worst = [r for r in rows if (r.get("rain_max") or 0) >= GRID["rain"][1] and (r.get("rain_prob") or 0) >= 0.3]
    if worst and lv < 1 and CRITERIA[MODE["name"]]["extras"]:  # cenário gravoso chega ao laranja com probabilidade ≥ 30 %: pelo menos amarelo
        lv = 1
    if lv:
        lo = GRID["rain"][lv - 1] if grid_level("rain", rmax) == lv else GRID["rain"][0]
        hz.append((lv, "rain", f(rmax, 1), _window(rows, lambda r: rn(r) >= min(lo, rmax) and rn(r) > 0)
                   or _window(worst, lambda r: True)))

    sums = [(i, sum(rn(x) for x in rows[i:i + 6])) for i in range(len(rows))]
    i6, r6 = max(sums, key=lambda z: z[1]) if sums else (0, 0)
    lv = grid_level("rain6", r6)
    wet = antecedent is not None and antecedent >= 30 and CRITERIA[MODE["name"]]["extras"]
    if lv and wet:
        lv = min(3, lv + 1)  # terreno encharcado: sobe um nível
    if lv:
        hz.append((lv, "rain6", f(r6), f"{rows[i6]['h'] % 24}h–{(rows[min(i6 + 5, len(rows) - 1)]['h'] + 1) % 24}h"))

    st = [r for r in rows if r.get("storm")]
    lv = max(CRITERIA[MODE["name"]]["storm_forecast"] if st else 0, CRITERIA[MODE["name"]]["off"][off.get("storm", 0)])
    if lv:
        hz.append((lv, "storm", None, _window(rows, lambda r: r.get("storm")) or "todo o horário do evento"))

    temps = [r["temp"] for r in rows if r.get("temp") is not None]
    if temps:
        tmax, tmin = round(max(temps)), round(min(temps))
        lv = max(grid_level("heat", tmax), off.get("heat", 0))
        if lv:
            hz.append((lv, "heat", f(tmax), _window(rows, lambda r: (r.get("temp") or 0) >= GRID["heat"][0])))
        lv = max(grid_level("cold", tmin), off.get("cold", 0))
        if lv:
            hz.append((lv, "cold", f(tmin), _window(rows, lambda r: r.get("temp") is not None and r["temp"] <= COLD[0])))

    if sea:
        hz.append((sea, "sea", None, None))

    if not hz:
        return {"level": 0, "risk": "Sem risco meteorológico relevante para o evento",
                "period": None, "effects": "Sem efeitos relevantes esperados.",
                "actions": ["Realizar como previsto, vigiando as estruturas, com o plano de segurança habitual."]}
    hz.sort(key=lambda z: -z[0])
    top = hz[:2]
    risks, detail = [], []
    for lv, k, v, per in top:
        t = TEXT[k][lv][0].format(v=v)
        full = t + (gust_when(rows) if k == "gust" else f" ({per})" if per else "")
        if off.get(k) and k != "storm":
            t += f" (aviso {LEVEL_NAME[off[k]]} IPMA)"
            full += f" (aviso {LEVEL_NAME[off[k]]} IPMA)"
        if k == "rain6" and wet:
            t += f" (terreno já com {f(antecedent)} mm nas 48 h antes)"
            full += f" (terreno já com {f(antecedent)} mm nas 48 h antes)"
        risks.append(t)
        detail.append(full)
    return {"level": hz[0][0], "risk": " · ".join(risks),
            "detail": ". ".join(detail),  # cada risco com o seu próprio período
            "period": " · ".join(dict.fromkeys(p_ for *_, p_ in top if p_)) or "todo o horário do evento",
            "effects": "; ".join(TEXT[k][lv][1] for lv, k, *_ in top).capitalize() + ".",
            "actions": [TEXT[k][lv][2] for lv, k, *_ in top]}


def verdict(rows, warn):
    gust = max([r.get("gust") or 0 for r in rows] + [0])
    rain = max([r.get("rain") or 0 for r in rows] + [0])
    storm = any(r.get("storm") for r in rows)
    top = max([w["level"] for w in warn if not w["marine"]] + [0])
    if top >= 2 or gust >= 70 or rain >= 10:
        return RED, "DESACONSELHADO / PLANO B"
    if top == 1 or gust >= 55 or rain >= 5 or storm:
        return ORANGE, "ATENÇÃO · MEDIDAS REFORÇADAS"
    if gust >= 40 or rain >= 0.5:
        return YELLOW, "VIGILÂNCIA"
    return GREEN, "CONDIÇÕES FAVORÁVEIS"


def last24(report):
    """Últimas 24 h observadas (estações IPMA) e previsto vs observado (últimas horas)."""
    obs = report.get("observed") or {}
    st = [s for s in obs.get("stations") or [] if s.get("rain_24h") is not None or s.get("max_wind") is not None]
    st = sorted(st, key=lambda s: s.get("km") or 99)[:4]
    nc = (report.get("nowcast") or {}).get("items") or []
    return st, nc


LAYOUT = {"extra": 0.0, "free": 0.0}
STRETCH_UNITS = 16  # 3 linhas da comunicação (×2) + 6 linhas do quadro + 7 dias + 3 intervalos


def build_pdf(report, start_day=None, period=(10, 21), now=None, criteria="smpc", sea=False, place=None):
    """period: (início, fim), «dia_noite», «dia» ou «noite». sea=True: evento junto ao mar ou à lagoa.
    place: {nome, lat, lon}; o relatório já tem de trazer a previsão desse ponto (ver evento_local.py).
    Gera o PDF em duas passagens: a primeira mede o espaço livre, a segunda distribui-o pela página."""
    set_criteria(criteria)
    try:
        LAYOUT["extra"] = 0.0
        _build_pdf(report, start_day, period, now, sea, place)
        LAYOUT["extra"] = max(0.0, min(LAYOUT["free"] / STRETCH_UNITS, 4.5 * mm))
        return _build_pdf(report, start_day, period, now, sea, place)
    finally:
        LAYOUT["extra"] = 0.0
        set_criteria("smpc")


def _build_pdf(report, start_day=None, period=(10, 21), now=None, sea=False, place=None):
    _fonts()
    now = now or datetime.now(UTC)
    today = now.astimezone(LISBON).date()
    # períodos por realizar ou em curso: o que já terminou não entra (de madrugada conta a noite que começou ontem)
    first = start_day or today - timedelta(days=1)
    n = len(periods(today, period, place))
    slots = [(d, *p) for d in (first + timedelta(days=k) for k in range(5)) for p in periods(d, period, place)
             if start_day or p[2] >= hour_from(now, d)][:3 * n]
    hours = periods(slots[0][0], period, place)[0][3] if n == 1 else "dia e noite"
    if n == 1 and slots[0][1]:
        hours = f"{slots[0][1].lower()}, {hours}"
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    M = 11 * mm
    c.setTitle("Eventos ao ar livre · Previsão meteorológica · Óbidos")
    c.setAuthor("Serviço Municipal de Proteção Civil de Óbidos")

    # Cabeçalho
    x, lh = M, 13 * mm
    for logo in LOGOS:
        if logo.exists():
            img = ImageReader(str(logo))
            iw, ih = img.getSize()
            c.drawImage(img, x, H - M - lh, lh * iw / ih, lh, mask="auto")
            x += lh * iw / ih + 5 * mm
    gen = _t(report["generatedAt"]).astimezone(LISBON)
    text(c, W - M, H - M - 4 * mm, f"Emitido: {now.astimezone(LISBON):%d/%m/%Y %H:%M}", 8, False, "#444444", "right")
    text(c, W - M, H - M - 8 * mm, f"Análise: {gen:%d/%m/%Y %H:%M}", 8, False, "#444444", "right")
    text(c, W - M, H - M - 12 * mm, f"Local: {(place or DEFAULT_PLACE)['nome'][:60]}", 8, False, "#444444", "right")
    y = H - M - lh - 6.5 * mm
    text(c, M, y, "EVENTOS AO AR LIVRE", 17, True, NAVY)
    text(c, M + 78 * mm, y + 0.5 * mm, (f"· previsão para a organização, {hours}, 3 dias + 7 dias" if MODE["name"] == "smpc"
          else f"· organização, {hours} · critério: só avisos IPMA"), 9, False, "#444444")
    y -= 2.5 * mm
    c.setStrokeColor(colors.HexColor(NAVY))
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)
    y -= 2 * mm

    # Curto e grosso: avisos em vigor · previsão geral · proposta do SMPC · antevisão a 7 dias
    from antevisao_avisos import desenhar, nivel_mar
    from realce import draw_rich, rich_lines
    E = LAYOUT["extra"]
    data = []  # (dia, nome do período, h0, horas, linhas por realizar)
    for d, name, h0, h1, hrs in slots:
        rows = hourly(report, d, h0, h1)
        data.append((d, name, h0, h1, hrs, [r for r in rows if r["h"] >= hour_from(now, d)] or rows))

    pages = [1]

    def new_page():
        nonlocal y
        c.showPage()
        pages[0] += 1
        y = H - M - 6 * mm

    def sea_level(d, a_, b_):
        t0 = datetime(d.year, d.month, d.day, tzinfo=LISBON)
        return nivel_mar(report, t0 + timedelta(hours=a_), t0 + timedelta(hours=b_ + 1)) if sea else 0

    def heading(t_, y_):
        text(c, M, y_, t_, 11.5, True, NAVY)
        return y_ - 3 * mm

    y -= 4 * mm + E
    y = heading("Avisos meteorológicos · emitidos e previstos", y)
    y = desenhar(c, report, now, M, y, W - 2 * M, mar=sea)

    # Previsão geral
    y -= 5 * mm + E
    y = heading(f"Previsão geral · próximos 3 dias · {hours}", y)
    y -= 4.5 * mm
    for name in (p[0] for p in periods(today, period, place)):
        mine = [x for x in data if x[1] == name]
        if not mine:
            continue
        txt = previsao_geral(report, [x[0] for x in mine], [x[5] for x in mine], now)
        y = wrap_rich(c, (f"{name}: " + txt[0].lower() + txt[1:]) if n > 1 else txt, M, y, W - 2 * M, 10.5 if n == 1 else 9.6,
                      5 * mm if n == 1 else 4.6 * mm)
        y -= 0 if n == 1 else 1 * mm

    # Proposta do SMPC por dia
    y -= 5 * mm + E
    y = heading("Proposta do SMPC", y)
    y -= 1.5 * mm
    bw = 36 * mm
    lw = 40 * mm
    small, big, lead = (9.6, 13 * mm, 4.4 * mm) if n == 1 else (8.6, 11 * mm, 3.8 * mm)
    for k, (d, name, h0, h1, hrs, live) in enumerate(data):
        dec = decision(live, period_warnings(report, d, live[0]["h"], h1), antecedent_rain(report, d, live[0]["h"]),
                       sea_level(d, live[0]["h"], h1))
        word, col, tc = DECISION[dec["level"]]
        if dec["level"]:
            line = f"{dec['detail']}. {dec['actions'][0]}"
        else:
            line = "Sem risco meteorológico relevante: realizar como previsto, vigiando as estruturas."
        tx = M + lw + bw + 4 * mm
        tw = W - M - tx
        lines = rich_lines(c, line, small, tw)
        hgt = max(big, 4 * mm + lead * len(lines)) + E
        if y - hgt < 17 * mm:
            new_page()
        c.setFillColor(colors.HexColor("#f5f7fa" if k % 2 == 0 else "#ffffff"))
        c.rect(M, y - hgt, W - 2 * M, hgt, stroke=0, fill=1)
        off_ = (d - today).days
        when_ = f"Ontem {d:%d/%m}" if off_ == -1 else label(d, off_)
        if name or tuple(period) != (10, 21):
            text(c, M + 2 * mm, y - hgt / 2 + 0.2 * mm, when_, 11, True, NAVY)
            text(c, M + 2 * mm, y - hgt / 2 - 3.8 * mm, f"{name} · {hrs}" if name else hrs, 8.2, False, "#444444")
        else:
            text(c, M + 2 * mm, y - hgt / 2 - 1.6 * mm, when_, 11.5, True, NAVY)
        c.setFillColor(colors.HexColor(col))
        c.roundRect(M + lw, y - hgt + 2 * mm, bw, hgt - 4 * mm, 2 * mm, stroke=0, fill=1)
        text(c, M + lw + bw / 2, y - hgt / 2 - 1.6 * mm, word, 11.5 if len(word) < 12 else 10, True, tc, "center")
        yy = y - (hgt - lead * len(lines)) / 2 - (3.2 if n == 1 else 2.8) * mm
        for ln in lines:
            draw_rich(c, tx, yy, ln, small, "#1f1f1f")
            yy -= lead
        y -= hgt + 1 * mm
    y = wrap(c, "Comunicação única do SMPC: qualquer alteração segue pelo mesmo canal. Emergência 112.",
             M, y - 3 * mm, W - 2 * M, size=7.6, leading=3.2 * mm, bold=True, color="#333333")
    y -= 3 * mm + E

    # Antevisão 7 dias
    week = daily(report, now, 7)
    ch = 13 * mm + LAYOUT["extra"]
    if y - (ch + 5 * mm) * n < 17 * mm:  # muitos avisos e textos longos: continua noutra página
        new_page()
    for p_ in range(n if week else 0):
        name = periods(today, period, place)[p_][0]
        text(c, M, y, ("Antevisão a 7 dias · proposta para o horário do evento "
                       f"({(name.lower() + ', ' if name else '') + periods(today, period, place)[p_][3]})"), 9, True, NAVY)
        y -= 1.5 * mm
        cw = (W - 2 * M) / len(week)
        for k, d in enumerate(week):
            bx = M + k * cw
            # mesma regra da comunicação: horário do evento, valor mais provável, avisos IPMA e chuva antecedente
            _, h0, h1, _ = periods(d["date"], period, place)[p_]
            ev = [r for r in hourly(report, d["date"], h0, h1) if r.get("gust") is not None or r.get("rain") is not None]
            ev = [r for r in ev if r["h"] >= hour_from(now, d["date"])] or ev
            full = len(ev) > (h1 - h0) / 2 or k == 0  # para lá do meteograma ficam os valores diários
            if ev and full:
                lv = decision(ev, period_warnings(report, d["date"], ev[0]["h"], h1),
                              antecedent_rain(report, d["date"], ev[0]["h"]), sea_level(d["date"], ev[0]["h"], h1))["level"]
                gust = max((r.get("gust") or 0) for r in ev)
                rain = sum((r.get("rain") or 0) for r in ev)
                temps = [r["temp"] for r in ev if r.get("temp") is not None] or [None]
                tmin, tmax = min(temps), max(temps)
                pr = max((r["rain_prob"] for r in ev if r.get("rain_prob") is not None), default=None)
            else:  # para lá do meteograma: valores diários mais prováveis
                lv = max(grid_level("gust", round((d.get("gust") or (0, None))[0] or 0)),
                         grid_level("rain", round((d.get("rain1") or (0, None))[0] or 0, 1)))
                gust, rain, tmin, tmax = ((d.get(q) or (None, None))[0] for q in ("gust", "rain_day", "tmin", "tmax"))
                pr = None
            fill = {0: "#e8f5ec", 1: YELLOW, 2: ORANGE, 3: RED}[lv]
            c.setFillColor(colors.HexColor(fill))
            c.rect(bx + 0.4 * mm, y - ch, cw - 0.8 * mm, ch, stroke=0, fill=1)
            tc = "#1f1f1f" if fill in (YELLOW, ORANGE, "#e8f5ec") else "#ffffff"
            dname = DIAS[d["date"].weekday()][:3].capitalize()
            text(c, bx + cw / 2, y - 3.1 * mm - LAYOUT["extra"] / 3, f"{dname} {d['date']:%d/%m}", 7.4, True, tc, "center")
            ptxt = f" ({round(pr * 100)}%)" if pr is not None else ""
            text(c, bx + cw / 2, y - 6.2 * mm - LAYOUT["extra"] / 2, f"☂ {f(rain, 0)} mm{ptxt} · ≋ {f(gust)}", 6.4, False, tc, "center")
            text(c, bx + cw / 2, y - 9.3 * mm - LAYOUT["extra"] * 2 / 3, f"☀ {f(tmin)}–{f(tmax)} °C", 6.6, False, tc, "center")
        y -= ch + (3 if n == 1 else 5) * mm

    LAYOUT["y_end"] = y
    crit_rows = [("Proposta", "MANTER", "CONDICIONAR", "ENCERRAR", "ENCERRAR"),
                 ("Rajadas", "< 38 km/h", "38 a 60 km/h", "> 60 km/h", "> 90 km/h"),
                 ("Chuva em 1 h", "< 2 mm", "2 a 9 mm", "10 a 20 mm", "> 20 mm"),
                 ("Chuva em 6 h", "< 10 mm", "10 a 29 mm", "30 a 40 mm", "> 40 mm"),
                 ("Trovoada", "sem trovoada", "prevista na região", "1.º trovão ou aviso amarelo",
                  "aviso laranja/vermelho")] if MODE["name"] == "smpc" else [
                 ("Proposta", "MANTER", "CONDICIONAR", "ENCERRAR", "ENCERRAR"),
                 ("Rajadas", "< 70 km/h", "70 a 90 km/h", "91 a 130 km/h", "> 130 km/h"),
                 ("Chuva em 1 h", "< 10 mm", "10 a 20 mm", "21 a 40 mm", "> 40 mm"),
                 ("Chuva em 6 h", "< 30 mm", "30 a 40 mm", "41 a 60 mm", "> 60 mm"),
                 ("Trovoada", "sem aviso", "aviso amarelo", "aviso laranja", "aviso vermelho")]
    if sea:
        crit_rows.append(("Mar", "sem critérios", "critérios de aviso amarelo", "critérios de aviso laranja",
                          "critérios de aviso vermelho"))
    rh = 3.4 * mm
    top_ = 15 * mm + rh * len(crit_rows) + 4 * mm
    LAYOUT["free"] = y - (top_ + 4 * mm) if pages[0] == 1 else 0
    if y > top_ + 2 * mm:
        text(c, M, top_ - 1 * mm, ("Critérios do SMPC para eventos ao ar livre" if MODE["name"] == "smpc" else
                                  "Critérios: avisos IPMA") + " · basta um critério para aplicar a coluna · vale o "
             "limite do fabricante se for mais baixo", 6.4, True, "#666666")
        cw0 = 24 * mm
        cwi = (W - 2 * M - cw0) / 4
        heads = [(GREEN, "#ffffff"), (YELLOW, "#1f1f1f"), (ORANGE, "#1f1f1f"), (RED, "#ffffff")]
        for ri, row in enumerate(crit_rows):
            yy = top_ - 3 * mm - ri * rh
            for ci, v in enumerate(row):
                bx = M if ci == 0 else M + cw0 + (ci - 1) * cwi
                bw = cw0 if ci == 0 else cwi
                if ri == 0 and ci > 0:
                    c.setFillColor(colors.HexColor(heads[ci - 1][0]))
                    c.rect(bx, yy - rh + 0.8 * mm, bw, rh, stroke=0, fill=1)
                c.setStrokeColor(colors.HexColor("#d5dce5"))
                c.setLineWidth(.3)
                c.rect(bx, yy - rh + 0.8 * mm, bw, rh, stroke=1, fill=0)
                col = heads[ci - 1][1] if ri == 0 and ci > 0 else "#555555"
                if ci == 0:
                    text(c, bx + 1.2 * mm, yy - 1.6 * mm, v, 6.2, True, "#555555")
                else:
                    text(c, bx + bw / 2, yy - 1.6 * mm, v, 6.2, ri == 0, col, "center")

    # Rodapé
    c.setStrokeColor(colors.HexColor("#c9d1dc"))
    c.line(M, 13 * mm, W - M, 13 * mm)
    wrap(c, "Fontes: IPMA (avisos e observações), Open-Meteo (ECMWF, GFS, ICON, Météo-France e ensembles). "
         "Limiares de vento para estruturas indicativos: prevalecem os limites do fabricante. Apoio à decisão — "
         "os avisos oficiais são os do IPMA.",
         M, 10 * mm, W - 2 * M, size=6.4, leading=2.7 * mm, color="#555555")
    c.showPage()
    c.save()
    return buf.getvalue()
