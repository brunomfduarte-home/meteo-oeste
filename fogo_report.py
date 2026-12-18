"""Relatório executivo (PDF, 1 página A4) do perigo de incêndio rural em Óbidos."""
import io
from datetime import datetime, timezone

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import pirometeo as pm  # noqa: E402
from report import LOGOS, NAVY, _fonts, _t  # noqa: E402
from smpc_meteo import LISBON  # noqa: E402

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
DARK_TEXT = {"#f6d21b", "#f07f13"}


def f(v, unit="", nd=0):
    if v is None:
        return "—"
    s = f"{v:.{nd}f}".replace(".", ",")
    return f"{s} {unit}".strip()


def label(iso, i, short=False):
    d = datetime.fromisoformat(iso).date()
    name = "Hoje" if i == 0 else "Amanhã" if i == 1 else DIAS[d.weekday()].capitalize()
    return f"{name[:3] if short and i > 1 else name} {d:%d/%m}"


def wrap(c, text, x, y, width, font="DV", size=8, leading=3.6 * mm):
    words, line = text.split(), ""
    c.setFont(font, size)
    for w in words:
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


def chart(daily):
    fig, ax = plt.subplots(figsize=(7.6, 2.0), dpi=200)
    xs = list(range(len(daily)))
    top = max([d["fwi_worst"] or 0 for d in daily] + [30]) * 1.25
    bounds = [0] + pm.FWI_LIMITS + [999]
    for k in range(len(bounds) - 1):
        if bounds[k] < top:
            ax.axhspan(bounds[k], min(bounds[k + 1], top), color=pm.CLASS_COLORS[k], alpha=.13, lw=0)
    ax.bar([x - .18 for x in xs], [d["fwi"] for d in daily], .34, color="#1e8e3e", label="FWI mais provável")
    ax.bar([x + .18 for x in xs], [d["fwi_worst"] for d in daily], .34, color="#d7263d", label="FWI mais gravoso")
    for x, d in zip(xs, daily):
        if d.get("rcm"):
            ax.text(x, top * .80, f"IPMA {pm.RCM_NAMES[d['rcm']]}", ha="center", fontsize=6.3,
                    color=pm.RCM_COLORS[d["rcm"]], fontweight="bold")
    ax.set_xticks(xs, [label(d["date"], i, True) for i, d in enumerate(daily)], fontsize=7)
    ax.set_ylim(0, top)
    ax.tick_params(axis="y", labelsize=7)
    ax.set_ylabel("FWI", fontsize=7.5)
    ax.legend(fontsize=6.5, loc="lower center", bbox_to_anchor=(.5, 1.0), frameon=False, ncol=2)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return ImageReader(buf)


def build_pdf(report, now=None):
    _fonts()
    now = now or datetime.now(timezone.utc)
    daily = report.get("daily") or []
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    M = 14 * mm
    c.setTitle("Relatório executivo · Perigo de incêndio rural · Óbidos")
    c.setAuthor("Serviço Municipal de Proteção Civil de Óbidos")

    x, logo_h = M, 15 * mm
    for logo in LOGOS:
        if logo.exists():
            img = ImageReader(str(logo))
            iw, ih = img.getSize()
            c.drawImage(img, x, H - M - logo_h, logo_h * iw / ih, logo_h, mask="auto")
            x += logo_h * iw / ih + 6 * mm
    gen = _t(report["generatedAt"]).astimezone(LISBON)
    c.setFont("DV", 8.5)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawRightString(W - M, H - M - 5 * mm, f"Emitido: {now.astimezone(LISBON):%d/%m/%Y %H:%M}")
    c.drawRightString(W - M, H - M - 9.5 * mm, f"Dados: análise de {gen:%d/%m/%Y %H:%M}")
    c.drawRightString(W - M, H - M - 14 * mm, "Área: concelho de Óbidos")
    y = H - M - logo_h - 8 * mm
    c.setFillColor(colors.HexColor(NAVY))
    c.setFont("DVB", 16)
    c.drawString(M, y, "Perigo de incêndio rural · 3 dias e antevisão a 7 dias")
    c.setFont("DV", 9)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawString(M, y - 5 * mm, "Serviço Municipal de Proteção Civil de Óbidos · Relatório executivo de pirometeorologia")
    y -= 8.5 * mm
    c.setStrokeColor(colors.HexColor(NAVY))
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)

    # Estado
    if daily:
        d0 = daily[0]
        r = d0.get("rcm")
        col = pm.RCM_COLORS.get(r) or pm.CLASS_COLORS[d0["classe"]]
        y -= 4 * mm
        bh = 20 * mm
        c.setFillColor(colors.HexColor(col))
        c.setFillAlpha(.13)
        c.roundRect(M, y - bh, W - 2 * M, bh, 3 * mm, stroke=0, fill=1)
        c.setFillAlpha(1)
        c.roundRect(M, y - bh, 3 * mm, bh, 1.5 * mm, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#111111"))
        c.setFont("DVB", 12.5)
        c.drawString(M + 5 * mm, y - 6.5 * mm,
                     (f"Perigo IPMA hoje: {pm.RCM_NAMES[r]}" if r else "Perigo IPMA hoje: sem dado")
                     + f" · FWI {f(d0['fwi'], nd=1)} ({pm.CLASS_NAMES[d0['classe']]})")
        wrap(c, pm.USO_FOGO.get(r or 1), M + 5 * mm, y - 10.5 * mm, W - 2 * M - 8 * mm, size=7.6, leading=3.1 * mm)
        c.setFont("DV", 8)
        ext = [label(d["date"], i) for i, d in enumerate(daily[:3]) if d.get("extremo")]
        c.drawString(M + 5 * mm, y - 17.8 * mm,
                     ("Dias de meteorologia extrema (DSR ≥ P90 local): " + ", ".join(ext)) if ext else
                     "Sem dias de meteorologia extrema nos próximos 3 dias (DSR abaixo do P90 local).")
        y -= bh + 5 * mm

    # Tabela 3 dias
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Próximos 3 dias · mais provável (até mais gravoso)")
    y -= 3 * mm
    rows = [("Perigo IPMA (oficial)", lambda d: (pm.RCM_NAMES.get(d.get("rcm"), "—"), pm.RCM_COLORS.get(d.get("rcm")))),
            ("FWI", lambda d: (f"{f(d['fwi'], nd=1)} (até {f(d['fwi_worst'], nd=1)})", None)),
            ("Classe FWI", lambda d: (pm.CLASS_NAMES[d["classe"]], pm.CLASS_COLORS[d["classe"]])),
            ("Dimensão potencial*", lambda d: (f"{d.get('dimensao') or '—'} (até {d.get('dimensao_worst') or '—'})", None)),
            ("Temperatura máxima", lambda d: (f(d.get("tmax"), "°C"), None)),
            ("Humidade mínima", lambda d: (f(d.get("hmin"), "%"), None)),
            ("Vento · rajada", lambda d: (f"{f(d.get('wmax'), 'km/h')} · {f(d.get('gmax'), 'km/h')}", None)),
            ("Haines · regra 30", lambda d: (f"{f(d.get('haines'))} · {f(d.get('rule30'))}/3", None)),
            ("Comb. fino morto", lambda d: (f"{f(d.get('mfino'), '%', 1)} · secura {(d.get('secura') or '—').lower()}",
                                            (pm.secura(d.get("mfino")) or {}).get("cor"))),
            ("Tipologia provável", lambda d: ((d.get("tipologia") or "—").split(" (")[0], None)),
            ("Rescaldo (DC)", lambda d: (pm.component("dc", d.get("dc"))["nome"] if d.get("dc") is not None else "—", None)),
            ("Confiança", lambda d: (d["confianca"], None))]
    cw0, n = 42 * mm, min(3, len(daily))
    cw = (W - 2 * M - cw0) / max(n, 1)
    rh = 5.6 * mm
    c.setFillColor(colors.HexColor(NAVY))
    c.rect(M, y - rh, W - 2 * M, rh, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("DVB", 8.5)
    for i, d in enumerate(daily[:n]):
        c.drawCentredString(M + cw0 + cw * (i + .5), y - rh + 1.8 * mm, label(d["date"], i))
    y -= rh
    for j, (name, fn) in enumerate(rows):
        if j % 2:
            c.setFillColor(colors.HexColor("#f3f5f8"))
            c.rect(M, y - rh, W - 2 * M, rh, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#222222"))
        c.setFont("DVB", 8)
        c.drawString(M + 2 * mm, y - rh + 1.8 * mm, name)
        for i, d in enumerate(daily[:n]):
            text, bg = fn(d)
            cx = M + cw0 + cw * i
            if bg:
                c.setFillColor(colors.HexColor(bg))
                c.roundRect(cx + 2 * mm, y - rh + .8 * mm, cw - 4 * mm, rh - 1.6 * mm, 1.2 * mm, stroke=0, fill=1)
                c.setFillColor(colors.HexColor("#1f1f1f" if bg in DARK_TEXT else "#ffffff"))
                c.setFont("DVB", 8)
            else:
                c.setFillColor(colors.HexColor("#222222"))
                c.setFont("DV", 8)
            c.drawCentredString(cx + cw / 2, y - rh + 1.8 * mm, text)
        y -= rh
    c.setFont("DV", 6.8)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawString(M, y - 3 * mm, "* Dimensão que um incêndio tende a atingir com este FWI — Fernandes (2019), "
                 "limiares do distrito de Leiria.")
    y -= 7 * mm

    # Gráfico 7 dias
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Antevisão a 7 dias · FWI (faixas: classes IPMA)")
    if daily:
        img = chart(daily)
        ch = (W - 2 * M) * 2.0 / 7.6
        c.drawImage(img, M, y - 2 * mm - ch, W - 2 * M, ch)
        y -= ch + 5 * mm

    # O que significa
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "O que significa na prática (hoje e amanhã)")
    y -= 4.5 * mm
    c.setFillColor(colors.HexColor("#222222"))
    for i, d in enumerate(daily[:2]):
        parts = []
        for key in ("ffmc", "isi", "bui", "dc"):
            info = pm.component(key, d.get(key))
            if info:
                parts.append(info["efeito"])
        y = wrap(c, f"{label(d['date'], i)}: " + " ".join(parts), M, y, W - 2 * M, size=8)
        y -= 1 * mm

    # Rodapé
    c.setFont("DV", 6.8)
    c.setFillColor(colors.HexColor("#555555"))
    foot = ("Fontes: IPMA (RCM/PIR oficial e observações), Open-Meteo (ECMWF, GFS, ICON, Météo-France, ECMWF ENS, "
            "NOAA GEFS, ERA5-Land). FWI de Van Wagner (1987) com classes IPMA. Referências: Fernandes (2019) Forests "
            "10:838; Calheiros, Benali et al. (2022) NHESS 22:4019. Apoio à decisão: o perigo oficial é o do IPMA.")
    wrap(c, foot, M, 16 * mm, W - 2 * M, size=6.8, leading=3 * mm)
    c.showPage()
    c.save()
    return buf.getvalue()
