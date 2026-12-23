"""Texto com negrito automático em valores, intensidades e horas (PDF)."""
from reportlab.lib import colors
import re

BOLD = re.compile(
    r"((?:[Vv]ento|[Cc]huva)\s(?:muito forte|forte|moderad[oa]|fraca|fraco)(?:\s\d+(?:[,.]\d+)?\s?mm)?"
    r"|-?\d+(?:[,.]\d+)?\s?[–-]\s?-?\d+(?:[,.]\d+)?\s?°C"
    r"|\d+(?:[,.]\d+)?\s?(?:(?:km/h|mm/h|mm|°C|m)\b|%)"
    r"|\d{1,2}h\s?[–-]\s?\d{1,2}h"
    r"|(?:às|das|até às)\s\d{1,2}h"
    r"|\d{2}/\d{2}\s\d{2}h"
    r"|\b(?:muito forte|forte|moderad[oa]|fraco|fraca|amarelo|laranja|vermelho|Amarelo|Laranja|Vermelho)\b)")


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
    for seg, b in rich(s):
        for k, w_ in enumerate(re.split(r"(\s+)", seg)):
            if not w_ or w_.isspace():
                if words:
                    words[-1] = (words[-1][0], words[-1][1], True)
                continue
            words.append((w_, b or base_bold, False))
    lines, line, lw = [], [], 0
    sp = c.stringWidth(" ", "DV", size)
    for w_, b, space_after in words:
        ww = c.stringWidth(w_, "DVB" if b else "DV", size)
        add = ww + (sp if line and line[-1][2] else 0)
        if line and lw + add > width and line[-1][2]:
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


