"""Relatório para organizadores de eventos ao ar livre (PDF, 1 página A4).

- 3 dias, hora a hora entre as 10h e as 21h: chuva, rajada, vento médio, temperatura e trovoada,
  com valores, setas (sobe / desce / estável) e cores; picos indicados por período ("12h–15h").
- Avisos IPMA em vigor e possíveis (análise multimodelo), com as cores oficiais.
- Antevisão a 7 dias e últimas 24 h observadas (estações IPMA) com previsto vs observado.
- Medidas de autoproteção para a organização, ajustadas aos fenómenos previstos.
"""
import io
import statistics
from datetime import datetime, timedelta, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

import params
from diario import _t, daily
from report import LOGOS, NAVY, _fonts, official_warnings
from smpc_meteo import LISBON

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
        target = datetime(day.year, day.month, day.day, h, tzinfo=LISBON)
        try:
            i = next(k for k, t in enumerate(times) if abs((t - target).total_seconds()) < 1800)
        except StopIteration:
            out.append({"h": h})
            continue
        row = {"h": h}
        for key, field in (("Chuva 1h", "rain"), ("Rajada", "gust"), ("Vento médio", "wind"),
                           ("Temperatura", "temp"), ("CAPE", "cape")):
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


def peak(rows, field, threshold, fmt_unit, nd=0, low=False):
    """Período de pico: horas consecutivas em torno do máximo acima do limiar."""
    vals = [(r["h"], r.get(field)) for r in rows if r.get(field) is not None]
    if not vals:
        return None
    h_best, v_best = (min if low else max)(vals, key=lambda x: x[1])
    if (v_best > threshold) if not low else (v_best < threshold):
        cut = v_best * (0.75 if not low else 1) if not low else v_best + 1.5
        hours = [h for h, v in vals if (v >= cut and v > threshold) if not low] if not low else \
            [h for h, v in vals if v <= cut]
        block = [h_best]
        for step in (-1, 1):
            h = h_best + step
            while h in hours:
                block.append(h)
                h += step
        a, b = min(block), max(block) + 1
        return {"from": a, "to": b, "value": v_best, "text": f"{a}h–{b}h", "fmt": f"{f(v_best, nd)} {fmt_unit}"}
    return None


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
                             "when": f"{ws.astimezone(LISBON):%d/%m %Hh}–{we.astimezone(LISBON):%d/%m %Hh}"})
    return sorted(official, key=lambda x: -x["level"])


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
TEMP_SCALE = [(5, "#bcd5ef"), (12, "#dbe7f3"), (20, "#efeadf"), (26, "#ecdcc0"), (31, "#e3c9a0")]


def band_color(field, v):
    if v is None:
        return "#ffffff"
    if field == "rain":
        lv = params.level("Chuva 1h", v)
        if lv:
            return params.WARN_COLORS[lv]
        return next((col for lim, col in RAIN_SCALE if v < lim), "#2f6db5")
    if field == "gust":
        lv = params.level("Rajada", v)
        if lv:
            return params.WARN_COLORS[lv]
        return next((col for lim, col in GUST_SCALE if v < lim), "#5d7896")
    if field == "temp":
        lv = params.level("Tempo Quente", v)
        if lv:
            return params.WARN_COLORS[lv]
        return next((col for lim, col in TEMP_SCALE if v < lim), "#e3c9a0")
    return EMPTY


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


def day_grid(c, x, y, W, day, i, rows, report, now_):
    """Um dia em faixas horizontais (10h–21h): cor = intensidade; valor escrito só no pico."""
    warn = warnings_for(report, day)
    top = max([w["level"] for w in warn if not w["marine"]] + [0])
    hdr_col = params.WARN_COLORS.get(top, NAVY)
    hh = 6 * mm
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
    th = 4.2 * mm
    for k, r in enumerate(rows):
        text(c, x + first + cw * (k + 0.5), y - th + 1.2 * mm, f"{r['h']}h", 7, True,
             "#9aa3ad" if past[k] else NAVY, "center")
    y -= th
    sh, gap = 7 * mm, 1.4 * mm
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
                y -= sh + 0.9 * mm
                text(c, x + first + 0.5 * mm, y - 2.6 * mm, m, 7, True, "#1f1f1f")
                y -= 3.4 * mm + gap
                return
            strip_label(c, x + first + cw * a, x + first + cw * b, y - sh, sh, m, None, bool(mode))
        y -= sh + gap

    def span(p):
        return (p["from"] - rows[0]["h"], p["to"] - rows[0]["h"])

    # Chuva (cor = intensidade; número pequeno = probabilidade de chover nessa hora)
    p = peak(rows, "rain", 0.5, "mm/h", 1)
    peaks["rain"] = p

    def probs(k, r, col):
        cx = x + first + cw * (k + 0.5)
        tc = on(col) if luminance(col) < 0.55 else "#1f1f1f"
        v = r.get("rain")
        c.setFillColor(colors.HexColor(tc))
        c.setFont("DVB", 7.6)
        c.drawCentredString(cx, y - sh + 3.7 * mm, "–" if v is None or v < 0.05 else f(v, 1))
        pr = r.get("rain_prob")
        if pr is not None:
            c.setFillColor(colors.HexColor(on(col) if luminance(col) < 0.55 else "#1f4f86"))
            c.setFont("DVB" if pr >= 0.5 else "DV", 6)
            c.drawCentredString(cx, y - sh + 0.9 * mm, f"{'~' if r.get('rain_prob_est') else ''}{round(pr * 100)}%")
    if p:
        sel = [r for r in rows if p["from"] <= r["h"] < p["to"]]
        worst = max((r.get("rain_max") or 0) for r in sel)
        pr = max((r.get("rain_prob") or 0) for r in sel)
        msg = (f"▲ Pico de chuva {p['text']}: até {f(p['value'], 1)} mm/h · probabilidade {round(pr * 100)}%"
               + (f" · cenário gravoso {f(worst, 1)} mm/h" if worst > p["value"] + 0.4 else ""), 0, n, "below")
    else:
        total = sum((r.get("rain") or 0) for r in rows)
        pr = max([r.get("rain_prob") or 0 for r in rows] + [0])
        msg = (f"Sem chuva significativa (total {f(total, 1)} mm entre as {rows[0]['h']}h e as {rows[-1]['h'] + 1}h"
               f" · probabilidade máx. {round(pr * 100)}%)", 0, n, "below")
    bar("☂ Chuva mm/h", "rain", lambda r: band_color("rain", r.get("rain")), msg, probs)

    # Vento: cor pela rajada, setas pela direção do vento médio
    p = peak(rows, "gust", 40, "km/h")
    peaks["gust"] = p

    def arrows(k, r, col):
        cx = x + first + cw * (k + 0.5)
        tc = on(col) if luminance(col) < 0.55 else "#1f1f1f"
        c.setFillColor(colors.HexColor(tc))
        c.setFont("DVB", 7.6)
        c.drawCentredString(cx, y - sh + 3.9 * mm, f(r.get("wind")))
        name, arr = direction(r.get("dir"))
        if arr:
            c.setFillColor(colors.HexColor(on(col) if luminance(col) < 0.55 else NAVY))
            c.setFont("DVB", 8.4)
            c.drawCentredString(cx, y - sh + 0.8 * mm, arr)
    if p:
        dirs = [r.get("dir") for r in rows if p["from"] <= r["h"] < p["to"]]
        dname, darr = direction(circ_mean(dirs))
        worst = max((r.get("gust_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        wmax = max((r.get("wind") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        msg = (f"▲ Pico de vento {p['text']}: médio até {f(wmax)} km/h · rajadas até {f(p['value'])} km/h"
               + (f" · de {dname} {darr}" if dname else "")
               + (f" · cenário gravoso {f(worst)} km/h" if worst > p["value"] + 4 else ""), 0, n, "below")
    else:
        dname, darr = direction(circ_mean([r.get("dir") for r in rows]))
        gmax = max([r.get("gust") or 0 for r in rows] + [0])
        wmax = max([r.get("wind") or 0 for r in rows] + [0])
        msg = (f"Vento fraco a moderado: médio até {f(wmax)} km/h · rajadas até {f(gmax)} km/h"
               + (f" · de {dname} {darr}" if dname else ""), 0, n, "below")
    bar("≋ Vento km/h", "gust", lambda r: band_color("gust", r.get("gust")), msg, arrows)

    # Temperatura
    temps = [(k, r.get("temp")) for k, r in enumerate(rows) if r.get("temp") is not None]
    msg = None
    if temps:
        kx, tx = max(temps, key=lambda z: z[1])
        kn, tn = min(temps, key=lambda z: z[1])
        msg = (f"máx. {f(tx)} °C às {rows[kx]['h']}h · mín. {f(tn)} °C às {rows[kn]['h']}h", 0, n)
    bar("☀ Temperatura", "temp", lambda r: band_color("temp", r.get("temp")), msg)

    # Trovoada
    storms = [k for k, r in enumerate(rows) if r.get("storm")]

    def bolts(k, r, col):
        if r.get("storm"):
            c.setFillColor(colors.HexColor("#1f1f1f"))
            c.setFont("DVB", 9)
            c.drawCentredString(x + first + cw * (k + 0.5), y - sh + 1.8 * mm, "⚡")
    msg = (f"trovoada possível {rows[min(storms)]['h']}h–{rows[max(storms)]['h'] + 1}h", min(storms), max(storms) + 1) \
        if storms else None
    bar("⚡ Trovoada", "storm", lambda r: YELLOW if r.get("storm") else EMPTY,
        msg or ("sem trovoada prevista", 0, n, True), bolts)
    return y, peaks, warn


def peak_lines(day, i, rows, peaks):
    out = []
    p = peaks.get("rain")
    if p:
        worst = max((r.get("rain_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        out.append(f"☂ Chuva mais intensa {p['text']} · {p['fmt']} (até {f(worst, 1)} no cenário gravoso)")
    p = peaks.get("gust")
    if p:
        worst = max((r.get("gust_max") or 0) for r in rows if p["from"] <= r["h"] < p["to"])
        dirs = [r.get("dir") for r in rows if p["from"] <= r["h"] < p["to"]]
        name, arr = direction(circ_mean(dirs))
        out.append(f"≋ Rajadas mais fortes {p['text']} · {p['fmt']} (até {f(worst)} km/h)"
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


def build_pdf(report, start_day=None, h0=10, h1=21, now=None):
    _fonts()
    now = now or datetime.now(UTC)
    start_day = start_day or now.astimezone(LISBON).date()
    days = [start_day + timedelta(days=d) for d in range(3)]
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
    text(c, W - M, H - M - 12 * mm, "Concelho de Óbidos", 8, False, "#444444", "right")
    y = H - M - lh - 6.5 * mm
    text(c, M, y, "EVENTOS AO AR LIVRE", 17, True, NAVY)
    text(c, M + 78 * mm, y + 0.5 * mm, f"· previsão para a organização, {h0}h–{h1}h, 3 dias + 7 dias", 9, False, "#444444")
    y -= 2.5 * mm
    c.setStrokeColor(colors.HexColor(NAVY))
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)
    y -= 2 * mm

    # Avisos: em vigor e possíveis
    poss = possible(report)
    all_warn = [w for d in days for w in warnings_for(report, d)]
    seen, uniq = set(), []
    for w in all_warn:
        k = (w["phen"], w["level"], w["when"])
        if k not in seen:
            seen.add(k)
            uniq.append(w)
    bh = 4.6 * mm
    text(c, M, y - 3.3 * mm, "Avisos IPMA:", 8, True, NAVY)
    xx = M + c.stringWidth("Avisos IPMA:", "DVB", 8) + 2.5 * mm
    stale_w = official_warnings(report)[1]
    if not uniq:
        text(c, xx, y - 3.3 * mm, "sem avisos meteorológicos para estes dias", 8, False, "#1e8e3e")
    for w in uniq[:4]:
        col = params.WARN_COLORS[w["level"]]
        s = f"{params.LEVELS[w['level']]} · {w['phen']} · {w['when']}"
        tw = c.stringWidth(s, "DVB", 7.2) + 4 * mm
        if xx + tw > W - M:
            break
        c.setFillColor(colors.HexColor(col))
        c.roundRect(xx, y - bh, tw, bh - 0.6, 1.2 * mm, stroke=0, fill=1)
        text(c, xx + 2 * mm, y - 3.3 * mm, s, 7.2, True, "#1f1f1f" if col in (YELLOW, ORANGE) else "#ffffff")
        xx += tw + 2 * mm
    y -= bh + 1.2 * mm
    if stale_w:
        text(c, M, y - 3 * mm, "IPMA indisponível nesta análise: avisos acima são os últimos conhecidos — "
             "confirme em ipma.pt antes de decidir.", 7.2, True, "#b03a2e")
        y -= 4.4 * mm
    possible_txt = [p for p in poss if not p["official"]]
    if possible_txt:
        s = " · ".join(f"{p['label']}: {params.LEVELS[p['level']].lower()} possível"
                       + (f" ({round(p['prob'] * 100)} %)" if p.get("prob") else "") for p in possible_txt[:3])
        lab = "Podem vir a verificar-se (72 h):"
        text(c, M, y - 3 * mm, lab, 7.6, True, NAVY)
        text(c, M + c.stringWidth(lab, "DVB", 7.6) + 2 * mm, y - 3 * mm, s, 7.4, False, "#333333")
        y -= 4.6 * mm

    # Veredicto por dia
    all_rows = [hourly(report, d, h0, h1) for d in days]
    bw = (W - 2 * M - 4 * mm) / 3
    vh = 9 * mm
    for k, (d, rows) in enumerate(zip(days, all_rows)):
        col, msg = verdict(rows, warnings_for(report, d))
        bx = M + k * (bw + 2 * mm)
        c.setFillColor(colors.HexColor(col))
        c.roundRect(bx, y - vh, bw, vh, 2 * mm, stroke=0, fill=1)
        tc = "#1f1f1f" if col in (YELLOW, ORANGE) else "#ffffff"
        text(c, bx + bw / 2, y - 3.8 * mm, label(d, k), 8.5, True, tc, "center")
        text(c, bx + bw / 2, y - 7.4 * mm, msg, 8, True, tc, "center")
    y -= vh + 2.5 * mm

    # Grelhas hora a hora + picos
    for k, (d, rows) in enumerate(zip(days, all_rows)):
        y, peaks, warn = day_grid(c, M, y, W - 2 * M, d, k, rows, report, now)
        y -= 2.2 * mm

    # Legenda de cores
    lx = M
    items = [("#cfe3f7", "chuva fraca"), ("#8dbbe8", "moderada"), ("#2f6db5", "forte"),
             ("#d5dde7", "vento 25–40"), ("#9fb1c6", "40–55"), ("#5d7896", "55–70 km/h"),
             (YELLOW, "aviso amarelo"), (ORANGE, "laranja"), (RED, "vermelho")]
    for col, name in items:
        c.setFillColor(colors.HexColor(col))
        c.rect(lx, y - 0.6 * mm, 3.2 * mm, 2.6 * mm, stroke=0, fill=1)
        text(c, lx + 4 * mm, y, name, 6.5, False, "#444444")
        lx += 4.6 * mm + c.stringWidth(name, "DV", 6.5) + 2.2 * mm
    y -= 3.4 * mm
    y = wrap(c, "Chuva: mm/h previstos (em cima) e probabilidade de chover (em baixo). Vento: velocidade média em "
             "km/h e seta para onde sopra; a cor mostra a intensidade das rajadas. Esbatido = horas já decorridas.",
             M, y, W - 2 * M, size=6.5, leading=2.8 * mm, color="#555555")
    y -= 1.4 * mm

    # Antevisão 7 dias
    week = daily(report, now, 7)
    text(c, M, y, "Antevisão a 7 dias", 9, True, NAVY)
    y -= 1.5 * mm
    if week:
        cw = (W - 2 * M) / len(week)
        ch = 13 * mm
        for k, d in enumerate(week):
            bx = M + k * cw
            lv = max(params.level("Rajada", (d.get("gust") or (None, None))[1]),
                     params.level("Chuva 1h", (d.get("rain1") or (None, None))[1]), 0)
            off = 0
            for w in official_warnings(report)[0]:
                try:
                    ws, we = _t(w["start"]).astimezone(LISBON).date(), _t(w["end"]).astimezone(LISBON).date()
                except (KeyError, TypeError, ValueError):
                    continue
                if ws <= d["date"] <= we and "agita" not in (w.get("phenomenon") or "").lower():
                    off = max(off, {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}.get(w.get("level"), 0))
            lv = max(lv, off)
            fill = params.WARN_COLORS.get(lv, "#e8f5ec")
            tc_ = on(fill)
            c.setFillColor(colors.HexColor(fill))
            c.rect(bx + 0.4 * mm, y - ch, cw - 0.8 * mm, ch, stroke=0, fill=1)
            tc = "#1f1f1f" if fill in (YELLOW, ORANGE, "#e8f5ec") else "#ffffff"
            dname = DIAS[d["date"].weekday()][:3].capitalize()
            text(c, bx + cw / 2, y - 3.4 * mm, f"{dname} {d['date']:%d/%m}", 7.4, True, tc, "center")
            rain = (d.get("rain_day") or (None, None))[0]
            gust = (d.get("gust") or (None, None))[0]
            tmax = (d.get("tmax") or (None, None))[0]
            tmin = (d.get("tmin") or (None, None))[0]
            mg = report.get("meteogram") or {}
            rp = (mg.get("rain_probability") or {}).get("0.2") or []
            idx = [ii for ii, t in enumerate(mg.get("times") or [])
                   if _t(t).astimezone(LISBON).date() == d["date"] and ii < len(rp) and rp[ii] is not None]
            pr = max((rp[ii] for ii in idx), default=None)
            ptxt = f" ({round(pr * 100)}%)" if pr is not None else ""
            text(c, bx + cw / 2, y - 6.8 * mm, f"☂ {f(rain, 0)} mm{ptxt} · ≋ {f(gust)}", 6.6, False, tc, "center")
            text(c, bx + cw / 2, y - 10.2 * mm, f"☀ {f(tmin)}–{f(tmax)} °C", 6.8, False, tc, "center")
        y -= ch + 3 * mm

    # Últimas 24 h
    st, nc = last24(report)
    text(c, M, y, "Últimas 24 h · o que se verificou (estações IPMA)", 9, True, NAVY)
    y -= 3.8 * mm
    if not st and not nc:
        text(c, M + 1 * mm, y, "Observações IPMA indisponíveis nesta análise (sem resposta do IPMA). "
             "Consulte o painel para a próxima atualização.", 7.2, False, "#555555")
        y -= 3.4 * mm
    if st:
        parts = []
        for s_ in st[:3]:
            bits = []
            if s_.get("rain_24h") is not None:
                bits.append(f"chuva {f(s_['rain_24h'], 1)} mm"
                            + (f" (máx. {f(s_['max_rain_1h'], 1)} mm/h)" if s_.get("max_rain_1h") is not None else ""))
            if s_.get("max_wind") is not None:
                bits.append(f"vento médio máx. {f(s_['max_wind'])} km/h")
            if s_.get("temp_min") is not None and s_.get("temp_max") is not None:
                bits.append(f"{f(s_['temp_min'])}–{f(s_['temp_max'])} °C")
            if bits:
                parts.append(f"{s_['name']}{' (litoral)' if s_.get('coastal') else ''}: " + " · ".join(bits))
        for p_ in parts:
            text(c, M + 1 * mm, y, "● " + p_, 7.2)
            y -= 3.2 * mm
    vs = []
    for it in nc[:4]:
        sym = {"acima do previsto": "↑", "abaixo do previsto": "↓"}.get(it.get("status"), "✓")
        vs.append(f"{sym} {it['label']} {it['station']}: obs. {f(it.get('observed'), 1)} vs prev. "
                  f"{f(it.get('forecast'), 1)} {it.get('unit', '')}")
    if vs:
        y = wrap(c, "Previsto vs observado (últimas horas): " + " · ".join(vs), M + 1 * mm, y, W - 2 * M - 2 * mm,
                 size=7, leading=3 * mm)
    y -= 1.5 * mm

    # Medidas de autoproteção
    hz = set()
    for rows in all_rows:
        if any((r.get("rain") or 0) >= 0.5 for r in rows):
            hz.add("rain")
        if any((r.get("gust") or 0) >= 40 for r in rows):
            hz.add("gust")
        if any(r.get("storm") for r in rows):
            hz.add("storm")
        if any((r.get("temp") or 0) >= 30 for r in rows):
            hz.add("heat")
        if any(r.get("temp") is not None and r["temp"] <= 5 for r in rows):
            hz.add("cold")
    if any("agita" in (w["phen"] or "").lower() for w in uniq):
        hz.add("sea")
    if any(w["phen"] and "vento" in w["phen"].lower() for w in uniq):
        hz.add("gust")
    text(c, M, y, "Medidas de autoproteção para a organização", 9, True, NAVY)
    y -= 3.6 * mm
    for key in [k for k in ("storm", "gust", "rain", "sea", "heat", "cold") if k in hz] + ["base"]:
        y = wrap(c, "✓ " + MEASURES[key], M + 1 * mm, y, W - 2 * M - 2 * mm, size=7.3, leading=3.1 * mm)
        if y < 17 * mm:
            break

    # Rodapé
    c.setStrokeColor(colors.HexColor("#c9d1dc"))
    c.line(M, 13 * mm, W - M, 13 * mm)
    wrap(c, "Fontes: IPMA (avisos e observações), Open-Meteo (ECMWF, GFS, ICON, Météo-France e ensembles). "
         "Limiares de vento para estruturas indicativos: prevalecem os limites do fabricante. Apoio à decisão — "
         "os avisos oficiais são os do IPMA. Painel: meteo-oeste-smpc-obidos.streamlit.app",
         M, 10 * mm, W - 2 * M, size=6.4, leading=2.7 * mm, color="#555555")
    c.showPage()
    c.save()
    return buf.getvalue()
