"""Texto com negrito automático em valores, intensidades e horas (PDF)."""
REPORTS_VERSION = "2026-12-29a"  # tem de coincidir com app.py
from reportlab.lib import colors
import re

BOLD = re.compile(
    r"((?:[Vv]ento|[Cc]huva)\s(?:muito forte|forte|moderad[oa]|fraca|fraco)(?:\s\d+(?:[,.]\d+)?\s?mm)?"
    r"|-?\d+(?:[,.]\d+)?\s?[–-]\s?-?\d+(?:[,.]\d+)?\s?°C"
    r"|\d+(?:[,.]\d+)?\s?(?:(?:km/h|mm/h|mm|°C|m)\b|%)"
    r"|\d{1,2}h\s?[–-]\s?\d{1,2}h"
    r"|entre as \d{1,2}h e as \d{1,2}h"
    r"|(?:às|das|até às)\s\d{1,2}h"
    r"|\d{2}/\d{2}\s\d{2}h"
    r"|\b(?:seco|trovoada|muito forte|forte|moderad[oa]|fraco|fraca|amarelo|laranja|vermelho|Amarelo|Laranja|Vermelho)\b)")


def rich(s):
    """Divide o texto em segmentos (texto, negrito) com negrito em valores, intensidades e horas."""
    out, last = [], 0
    for m in BOLD.finditer(s):
        if m.start() > last:
            out.append((s[last:m.start()], False))
        out.append((m.group(0), True))
        last = m.end()
    if last < len(s):
        out.append((s[last:], False))
    return out


def rich_lines(c, s, size, width, base_bold=False):
    """Quebra o texto em linhas com palavras marcadas (negrito ou não)."""
    words = []
    s = re.sub(r"(?<=\d) (?=°C|km/h|mm\b)", "\u00a0", s)  # o valor não se separa da unidade
    for seg, b in rich(s):
        for k, w_ in enumerate(re.split(r"([ \n]+)", seg)):
            if not w_ or w_.isspace():
                if words:
                    words[-1] = (words[-1][0], words[-1][1], True)
                continue
            words.append((w_, b or base_bold, False))
    lines, line, lw = [], [], 0
    sp = c.stringWidth(" ", "DV", size)
    larg = [c.stringWidth(w_, "DVB" if b else "DV", size) for w_, b, _ in words]
    for k, (w_, b, space_after) in enumerate(words):
        ww = larg[k]
        add = ww + (sp if line and line[-1][2] else 0)
        fim = k  # a pontuação colada à palavra passa de linha com ela
        while not words[fim][2] and fim < len(words) - 1:
            fim += 1
        if line and line[-1][2] and lw + add + sum(larg[k + 1:fim + 1]) > width:
            lines.append(line)
            line, lw = [], 0
            add = ww
        line.append((w_, b, space_after))
        lw += add
    if line:
        lines.append(line)
    return lines


def draw_rich(c, x, y, line, size, color, align="left", width=0):
    sp = c.stringWidth(" ", "DV", size)
    total = 0
    for k, (w_, b, space) in enumerate(line):
        total += c.stringWidth(w_, "DVB" if b else "DV", size) + (sp if space and k < len(line) - 1 else 0)
    xx = x - total / 2 if align == "center" else x
    c.setFillColor(colors.HexColor(color))
    for k, (w_, b, space) in enumerate(line):
        c.setFont("DVB" if b else "DV", size)
        c.drawString(xx, y, w_)
        xx += c.stringWidth(w_, "DVB" if b else "DV", size) + (sp if space else 0)




MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
WARN_FILL = {"Amarelo": "#ffe600", "Laranja": "#ff9900", "Vermelho": "#e3001b"}


def warning_card(c, x, y, width, w, tz, desc_lines=3, size=7.4, lead=None):
    """Aviso ao estilo do IPMA: barra na cor do nível com «Fenómeno - Nível [ 24 Dez 06:00 - 24 Dez 15:00 ]»
    e a descrição por baixo. Devolve o novo y."""
    from datetime import datetime
    from reportlab.lib.units import mm
    from reportlab.lib.utils import simpleSplit
    lead = lead or size * 0.42 * mm
    a = datetime.fromisoformat(w["start"]).astimezone(tz)
    b = datetime.fromisoformat(w["end"]).astimezone(tz)
    title = (f"{w['phenomenon']} - {w['level']} [ {a.day} {MESES[a.month - 1]} {a:%H:%M} - "
             f"{b.day} {MESES[b.month - 1]} {b:%H:%M} ]")
    bh = size * 0.55 * mm + (1.5 * mm if not desc_lines else 2.2 * mm)
    c.setFillColor(colors.HexColor(WARN_FILL.get(w["level"], "#ffe600")))
    c.rect(x, y - bh, width, bh, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#ffffff" if w["level"] == "Vermelho" else "#1f1f1f"))
    c.setFont("DVB", size + 0.4)
    c.drawString(x + 1.6 * mm, y - bh + (0.95 * mm if not desc_lines else 1.25 * mm), title)
    y -= bh + 0.6 * mm
    desc = (w.get("description") or "").replace(".Impactos", ". Impactos").strip()
    if desc and desc_lines:
        lines = simpleSplit(desc, "DV", size - 0.4, width - 3.2 * mm)
        if len(lines) > desc_lines:
            lines = lines[:desc_lines]
            lines[-1] = lines[-1].rstrip(" .,;") + "…"
        c.setFont("DV", size - 0.4)
        c.setFillColor(colors.HexColor("#333333"))
        for ln in lines:
            y -= lead
            c.drawString(x + 1.6 * mm, y + 0.8 * mm, ln)
        c.setStrokeColor(colors.HexColor("#d9d9d9"))
        c.setLineWidth(.4)
        c.line(x, y - 0.4 * mm, x + width, y - 0.4 * mm)
    return y - (1.6 * mm if desc and desc_lines else 0.4 * mm)
