"""Relatório técnico (2 páginas A4): períodos críticos, efeitos expectáveis, cenário mais provável e pior cenário,
concordância dos modelos e comparação com o observado (nowcast)."""
REPORTS_VERSION = "2026-12-24a"  # tem de coincidir com app.py
import io
from datetime import datetime, timedelta, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

import params
from diario import _t, daily
from linguagem import EFEITOS, MEDIDAS, NOMES
from report import LEVEL_COLOR, LOGOS, NAVY, _chart, _fonts, official_warnings
from smpc_meteo import LISBON

DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
LV_NAME = {0: "sem aviso", 1: "amarelo", 2: "laranja", 3: "vermelho"}
LV_FILL = {0: "#e8f5e9", 1: "#ffe600", 2: "#ff9900", 3: "#e3001b"}
LV_TEXT = {0: "#2e7d32", 1: "#1f1f1f", 2: "#1f1f1f", 3: "#ffffff"}
STATUS = {"a verificar-se": ("✓ dentro", "#2e7d32"), "acima do previsto": ("↑ acima", "#c0392b"),
          "abaixo do previsto": ("↓ abaixo", "#1f5fa8")}


import re

from realce import BOLD, draw_rich, rich, rich_lines  # noqa: F401


def clean(s):
    """Retira emojis que as fontes do PDF não desenham."""
    return "".join(ch for ch in str(s) if ord(ch) < 0x2600 or ch in "↑↓→≥≤–—·°±✓").replace("  ", " ").strip()


def n(v, nd=0, unit=""):
    if v is None:
        return "—"
    s = (f"{v:.{nd}f}" if nd else f"{round(v)}").replace(".", ",")
    return f"{s} {unit}".strip()


def when(t):
    if not t:
        return ""
    t = _t(t).astimezone(LISBON)
    return f"{DIAS[t.weekday()]} {t:%d/%m %Hh}"


def short(s, k=170):
    s = s.replace(".Impactos", ". Impactos")
    return s if len(s) <= k else s[:k].rsplit(" ", 1)[0] + "…"


class Page:
    def __init__(self, c, report, now, title, title2=None):
        self.c, self.report, self.now = c, report, now
        self.W, self.H = A4
        self.M = 13 * mm
        self.page = 1
        self.title2 = title2 or title
        self.header(title)

    def header(self, title):
        c, W, H, M = self.c, self.W, self.H, self.M
        x = M
        for logo in LOGOS:
            if logo.exists():
                img = ImageReader(str(logo))
                iw, ih = img.getSize()
                w = 12 * mm * iw / ih
                c.drawImage(img, x, H - M - 12 * mm, w, 12 * mm, mask="auto")
                x += w + 5 * mm
        gen = _t(self.report["generatedAt"]).astimezone(LISBON)
        c.setFont("DV", 8)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawRightString(W - M, H - M - 4 * mm, f"Emitido: {self.now.astimezone(LISBON):%d/%m/%Y %H:%M}")
        c.drawRightString(W - M, H - M - 8 * mm, f"Análise de {gen:%d/%m/%Y %H:%M} · concelho de Óbidos")
        self.y = H - M - 19 * mm
        self.text(M, self.y, title, 14, True, NAVY)
        self.y -= 4.6 * mm
        self.text(M, self.y, "Serviço Municipal de Proteção Civil de Óbidos · Relatório técnico · uso interno", 8.4,
                  False, "#444444")
        self.y -= 2.6 * mm
        c.setStrokeColor(colors.HexColor(NAVY))
        c.setLineWidth(1)
        c.line(M, self.y, W - M, self.y)
        self.y -= 5 * mm

    def text(self, x, y, s, size=8, bold=False, color="#1f1f1f", align="left"):
        self.c.setFont("DVB" if bold else "DV", size)
        self.c.setFillColor(colors.HexColor(color))
        {"left": self.c.drawString, "right": self.c.drawRightString, "center": self.c.drawCentredString}[align](x, y, s)

    def need(self, h):
        """Muda de página se não houver espaço para h."""
        if self.y - h < 16 * mm:
            self.footer(self.page)
            self.c.showPage()
            self.page += 1
            self.header(self.title2)

    def section(self, s, h=25 * mm):
        self.need(h + 6 * mm)
        self.y -= 6 * mm
        self.text(self.M, self.y, s, 10, True, NAVY)
        self.y -= 5.5 * mm
        self.last_section = (s, self.y, self.page)

    def keep(self, h):
        """Garante h de espaço; se o título da secção acabou de ser escrito, leva-o para a página seguinte."""
        if self.y - h >= 16 * mm:
            return
        sec = getattr(self, "last_section", None)
        orphan = sec and sec[1] == self.y and sec[2] == self.page
        if orphan:  # tapa o título na página atual e repete-o na seguinte
            self.c.setFillColor(colors.white)
            self.c.rect(self.M - 1 * mm, self.y - 0.5 * mm, self.W - 2 * self.M + 2 * mm, 11.5 * mm, stroke=0, fill=1)
        self.need(self.H)
        if orphan:
            self.y -= 1.5 * mm
            self.text(self.M, self.y, sec[0], 10, True, NAVY)
            self.y -= 5.5 * mm
            self.last_section = (sec[0], self.y, self.page)

    def para(self, s, size=7.8, lead=3.4 * mm, x=None, w=None, bold=False, color="#1f1f1f", hl=True):
        x = x if x is not None else self.M
        w = w or (self.W - self.M - x)
        if not hl:
            for ln in simpleSplit(s, "DVB" if bold else "DV", size, w):
                if self.y < 16 * mm:
                    self.need(self.H)
                self.text(x, self.y, ln, size, bold, color)
                self.y -= lead
            return
        for ln in rich_lines(self.c, s, size, w, bold):
            if self.y < 16 * mm:
                self.need(self.H)
            draw_rich(self.c, x, self.y, ln, size, color)
            self.y -= lead

    def table_height(self, widths, rows, size=7.2, lead=3.05 * mm, fills=None, head=True, bold_cols=()):
        pad = 1.3 * mm
        total = 0
        for ri, row in enumerate(rows):
            bold_row = head and ri == 0
            cells = [simpleSplit(str(v), "DVB" if bold_row or ci == 0 else "DV", size, widths[ci] - 2 * pad)
                     if bold_row or ci == 0 else rich_lines(self.c, str(v), size, widths[ci] - 2 * pad,
                                                            ci in bold_cols or len((fills or {}).get((ri, ci), ())) > 2)
                     for ci, v in enumerate(row)]
            total += max(len(x) for x in cells) * lead + 2 * pad - 0.4 * mm
        return total + 3.5 * mm

    def table(self, widths, rows, size=7.2, lead=3.05 * mm, fills=None, head=True, aligns=None, bold_cols=()):
        """rows: listas de texto; fills: {(r, c): (fundo, texto)}."""
        c, M = self.c, self.M
        pad = 1.3 * mm
        prepared = []
        for ri, row in enumerate(rows):
            bold_row = head and ri == 0
            cells = [simpleSplit(str(v), "DVB" if bold_row or ci == 0 else "DV", size, widths[ci] - 2 * pad)
                     if bold_row or ci == 0 else rich_lines(c, str(v), size, widths[ci] - 2 * pad,
                                                             ci in bold_cols or len((fills or {}).get((ri, ci), ())) > 2)
                     for ci, v in enumerate(row)]
            prepared.append((bold_row, cells, max(len(x) for x in cells) * lead + 2 * pad - 0.4 * mm))
        total = sum(h for *_, h in prepared) + 2 * mm
        if total < self.H - 60 * mm:  # a tabela não se parte: passa inteira para a página seguinte
            self.keep(total)
        for ri, (bold_row, cells, h) in enumerate(prepared):
            if self.y - h < 16 * mm:
                self.need(h + 20 * mm)
            x = M
            for ci, (lines, w) in enumerate(zip(cells, widths)):
                bg, fg = ("#0d2c54", "#ffffff") if bold_row else (fills or {}).get((ri, ci), ("#ffffff" if ci else "#f1f4f8", "#1f1f1f"))[:2]
                c.setFillColor(colors.HexColor(bg))
                c.setStrokeColor(colors.HexColor("#cfd6e0"))
                c.setLineWidth(.35)
                c.rect(x, self.y - h, w, h, stroke=1, fill=1)
                yy = self.y - pad - size * 0.3 * mm
                al = (aligns or {}).get(ci, "left" if ci == 0 else "center")
                for ln in lines:
                    xx = x + pad if al == "left" else x + w / 2
                    if isinstance(ln, str):
                        self.text(xx, yy, ln, size, bold_row or ci == 0, fg, al)
                    else:
                        draw_rich(c, xx, yy, ln, size, fg, al)
                    yy -= lead
                x += w
            self.y -= h
        self.y -= 3.5 * mm

    def footer(self, page, pages=None):
        c, W, M = self.c, self.W, self.M
        self.text(M, 6.5 * mm, "Fontes: IPMA (avisos e observações) · Open-Meteo (ECMWF, GFS, ICON, Météo-France, "
                  "ensembles ECMWF ENS e NOAA GEFS).", 6.4, False, "#666666")
        self.text(M, 3.5 * mm, "Apoio à decisão: os avisos oficiais são os do IPMA.", 6.4, False, "#666666")
        self.text(W - M, 3.5 * mm, f"Página {page}", 6.4, False,
                  "#666666", "right")


def hourly_peaks(report, day, now):
    """Picos horários (mediana dos modelos) num dia: hora e valor da rajada, chuva 1 h e temperatura."""
    from evento_report import hourly, peak
    h0 = now.astimezone(LISBON).hour if day == now.astimezone(LISBON).date() else 0
    rows = [r for r in hourly(report, day, h0, 23) if r.get("gust") is not None]
    out = {}
    for key, thr, unit, nd, ratio in (("gust", 50, "km/h", 0, 0.95), ("rain", 2, "mm/h", 1, 0.6)):
        p = peak(rows, key, 0.05, unit, nd, ratio=ratio)
        if not p:
            continue
        p["when"] = p["when"].split(" · acima de")[0]
        strong = peak(rows, key, thr, unit, nd, ratio=ratio)
        if strong and " · acima de" in strong["when"]:
            p["when"] += " ·" + strong["when"].split(" ·", 1)[1]
        elif strong:
            p["when"] += f" · acima de {thr} {unit} só nesse período"
        out[key] = p
    out["rows"] = rows
    return out


def mini_chart(report, now, w_in, h_in):
    """Gráfico pequeno de 72 h: rajada (mais provável e pior cenário) e chuva por hora, com limiares."""
    import statistics
    from pathlib import Path
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    mg = report["meteogram"]
    times = [_t(x) for x in mg["times"]]
    keep = [i for i, t in enumerate(times) if now - timedelta(hours=1) <= t <= now + timedelta(hours=72)]
    x = [times[i].astimezone(LISBON).replace(tzinfo=None) for i in keep]
    ens, det = mg.get("ensemble") or {}, mg.get("deterministic") or {}

    def series(key):
        b = ens.get(key) or {}
        if b.get("p50"):
            return [b["p50"][i] for i in keep], [b["max"][i] for i in keep]
        cols = [[v for v in ((det.get(m_) or {}).get(key) or [None] * len(times))[i:i + 1] if v is not None]
                for i in keep for m_ in [None]] if False else None
        vals = []
        for i in keep:
            col = [((det.get(m_) or {}).get(key) or [None] * len(times))[i] for m_ in det]
            col = [v for v in col if v is not None]
            vals.append(col)
        return [statistics.median(c_) if c_ else None for c_ in vals], [max(c_) if c_ else None for c_ in vals]
    gl, gw = series("Rajada")
    rl, rw = series("Chuva 1h")
    font = font_manager.FontProperties(fname=str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"))
    plt.rcParams.update({"font.family": font.get_name(), "font.size": 6.5})
    fig, ax = plt.subplots(figsize=(w_in, h_in), dpi=220)
    ax2 = ax.twinx()
    ax2.bar(x, [v or 0 for v in rl], width=0.035, color="#4a90d9", alpha=.55, label="chuva 1 h (mm)")
    ax2.set_ylim(0, max(4, max([v or 0 for v in rw] + [0]) * 2.2))
    ax2.set_ylabel("chuva mm/h", color="#4a90d9", fontsize=6)
    ax2.tick_params(axis="y", colors="#4a90d9", labelsize=5.5)
    ax.plot(x, gl, color="#1e8e3e", lw=1.8, label="rajada · mais provável")
    ax.plot(x, gw, color="#d7263d", lw=1, ls="--", label="rajada · pior cenário")
    top = max([v for v in gw + gl if v is not None] or [1])
    ymax = max(top * 1.25, 30)
    ax.set_ylim(0, ymax)
    for lim, col, lab in ((50, "#8a8a8a", "50"), (70, "#e0b800", "aviso amarelo 70")):
        if lim < ymax:
            ax.axhline(lim, color=col, lw=.9, ls=":" if lim == 50 else "-")
            ax.text(x[-1], lim + 1, lab + " km/h", fontsize=5.3, color=col, ha="right", va="bottom")
    ax.set_zorder(ax2.get_zorder() + 1)
    ax.patch.set_visible(False)
    ax.set_ylabel("rajada km/h", fontsize=6)
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=[6, 12, 18]))
    ax.xaxis.set_minor_formatter(mdates.DateFormatter("%Hh"))
    ax.tick_params(axis="x", which="both", labelsize=5.3)
    ax.grid(axis="x", which="major", color="#9a9a9a", lw=.7)
    ax.grid(axis="y", lw=.3, alpha=.5)
    for a_ in (ax, ax2):
        a_.spines[["top"]].set_visible(False)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=5.5, frameon=False, ncol=3)
    fig.tight_layout(pad=.3)
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


TIMELINE = [("⚡ Trovoada", "trovoada"), ("≋ Agitação marítima", "agita"), ("☂ Precipitação", "precip"),
            ("➔ Vento", "vento"), ("❄ Neve", "neve"), ("Tempo frio", "frio"), ("Tempo quente", "quente"),
            ("Nevoeiro", "nevoeiro")]
TL_GREEN = "#2ecc71"


def warn_timeline(p, warns, now):
    """Quadro de avisos ao estilo do IPMA: uma linha por fenómeno, 72 h em blocos horários coloridos."""
    c, W, M = p.c, p.W, p.M
    rank = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
    start = datetime.combine(now.astimezone(LISBON).date(), datetime.min.time()).replace(tzinfo=LISBON)
    hours = 72
    lw = 40 * mm
    gw = W - 2 * M - lw
    cw = gw / hours
    rh = 6.2 * mm
    top = p.y
    # escala das horas
    for hh in range(0, hours + 1, 6):
        x = M + lw + hh * cw
        if hh < hours:
            p.text(x + 0.5 * mm, top - 3.2 * mm, f"{hh % 24:02d}h", 7.6, hh % 24 == 0, NAVY)
    y = top - 5 * mm
    for name, key in TIMELINE:
        p.text(M + 1 * mm, y - rh + 1.9 * mm, name, 8.6, False, "#1f1f1f")
        for hh in range(hours):
            t0 = start + timedelta(hours=hh)
            lv = 0
            for w in warns:
                if key in (w.get("phenomenon") or "").lower() and _t(w["start"]) < t0 + timedelta(hours=1) and _t(w["end"]) > t0:
                    lv = max(lv, rank.get(w["level"], 1))
            c.setFillColor(colors.HexColor(LV_FILL[lv] if lv else TL_GREEN))
            c.setStrokeColor(colors.HexColor("#ffffff"))
            c.setLineWidth(.25)
            c.rect(M + lw + hh * cw, y - rh + 0.7 * mm, cw, rh - 1.4 * mm, stroke=1, fill=1)
        y -= rh
    # agora e separação dos dias
    nowx = M + lw + (now - start).total_seconds() / 3600 * cw
    for d in range(4):
        x = M + lw + d * 24 * cw
        c.setStrokeColor(colors.HexColor("#1f1f1f"))
        c.setLineWidth(.8)
        c.line(x, top - 4.2 * mm, x, y)
        if d < 3:
            day = (start + timedelta(days=d)).date()
            p.text(x + 1 * mm, y - 4 * mm, f"{DIAS[day.weekday()]} {day:%d/%m}", 8.6, True, NAVY)
    if M + lw <= nowx <= W - M:
        c.setStrokeColor(colors.HexColor("#1f6fd1"))
        c.setLineWidth(1)
        c.setDash(2, 1.5)
        c.line(nowx, top - 4.2 * mm, nowx, y)
        c.setDash()
        p.text(nowx, top + 1 * mm, "agora", 7, True, "#1f6fd1", "center")
    p.y = y - 10 * mm


def quick_read(p, report, items, days, now, title="LEITURA EM 30 SEGUNDOS", executive=False):
    """Leitura em 30 segundos: indicadores, mensagens-chave e gráfico (meia página).
    executive=True: versão para o relatório executivo (sem nowcast nem gráfico, menos texto)."""
    from linguagem import resumo
    c, W, M = p.c, p.W, p.M
    warns, _ = official_warnings(report)
    rs = resumo(report, days, warns, now)
    land = [i for i in items if i["metric"] not in ("Agitação Marítima", "Vento médio")]
    get = {i["metric"]: i for i in items}
    # faixa de título
    c.setFillColor(colors.HexColor(NAVY))
    c.rect(M, p.y - 6.5 * mm, W - 2 * M, 6.5 * mm, stroke=0, fill=1)
    p.text(M + 3 * mm, p.y - 4.6 * mm, title, 9.5, True, "#ffffff")
    p.text(W - M - 3 * mm, p.y - 4.6 * mm, rs["titulo"], 8.5, True, "#ffd54f", "right")
    p.y -= 9 * mm

    # indicadores
    def val(m, key, nd=0, unit=""):
        i = get.get(m) or {}
        return n((i.get(key) or {}).get("value"), nd, unit)
    rain72 = sum((d["rain_day"][0] or 0) for d in days[:3])
    rain72w = sum((d["rain_day"][1] or 0) for d in days[:3])
    probs = [((i.get("probability") or {}).get("1") or 0, i["metric"]) for i in land if i.get("probability")]
    pmax, pm = max(probs) if probs else (0, "")
    nitems = (report.get("nowcast") or {}).get("items") or []
    ok = sum(1 for i in nitems if i["status"] == "a verificar-se")
    lv = rs["nivel"]
    g = get.get("Rajada") or {}
    tiles = [
        ("Nível em terra · 72 h", LV_NAME[lv].upper(), (rs["titulo"].split("(")[0].replace("Atenção: ", "").strip()[:26] if lv else "nenhum aviso previsto"),
         LV_FILL[lv] if lv else "#e8f5e9", LV_TEXT[lv]),
        ("Rajada máxima", val("Rajada", "likely", 0, "km/h"), f"pior cenário {val('Rajada', 'worst', 0, 'km/h')}",
         LV_FILL[g.get("level", 0)] if g.get("level") else "#f1f4f8", "#1f1f1f"),
        ("Chuva em 3 dias", n(rain72, 0, "mm"), f"pior cenário {n(rain72w, 0, 'mm')}", "#eaf2fb", "#1f1f1f"),
        ("Chuva máx. em 1 h", val("Chuva 1h", "likely", 1, "mm"), f"pior cenário {val('Chuva 1h', 'worst', 1, 'mm')}",
         "#eaf2fb", "#1f1f1f"),
        ("Prob. de aviso amarelo", f"{round(pmax * 100)}%", (pm or "—").lower() if pmax else "em nenhum parâmetro",
         "#fff3b0" if pmax >= 0.3 else "#f1f4f8", "#1f1f1f"),
        ("Previsão a verificar-se", f"{ok}/{len(nitems)}" if nitems else "—", "comparações dentro (6 h)",
         "#e8f5e9" if nitems and ok / len(nitems) >= 0.7 else "#fde7e4" if nitems else "#f1f4f8", "#1f1f1f"),
    ]
    if executive:
        temps = [d["tmin"][0] for d in days[:3] if d["tmin"][0] is not None] + \
                [d["tmax"][0] for d in days[:3] if d["tmax"][0] is not None]
        rank_ = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
        sea = [w for w in warns if "agita" in (w.get("phenomenon") or "").lower() and _t(w["end"]) > now]
        slv = max([rank_.get(w["level"], 0) for w in sea] + [0])
        tiles = tiles[:3] + [("Temperatura · 3 dias", f"{n(min(temps))} a {n(max(temps), 0, '°C')}" if temps else "—",
                              "mínima e máxima", "#fff4e5", "#1f1f1f"), tiles[4],
                             ("Agitação marítima · costa", LV_NAME[slv].upper(), "aviso IPMA" if slv else "sem aviso",
                              LV_FILL[slv] if slv else "#e8f5e9", LV_TEXT[slv])]
    gap = 2 * mm
    tw = (W - 2 * M - (len(tiles) - 1) * gap) / len(tiles)
    th = 17 * mm
    for k, (lab, big, sub, bg, fg) in enumerate(tiles):
        x = M + k * (tw + gap)
        c.setFillColor(colors.HexColor(bg))
        c.roundRect(x, p.y - th, tw, th, 1.8 * mm, stroke=0, fill=1)
        p.text(x + tw / 2, p.y - 4 * mm, lab, 6.3, False, "#444444" if fg != "#ffffff" else fg, "center")
        p.text(x + tw / 2, p.y - 10.3 * mm, big, 12.5 if len(big) < 9 else 10, True, fg, "center")
        p.text(x + tw / 2, p.y - 14.6 * mm, sub[:30], 6, False, "#444444" if fg != "#ffffff" else fg, "center")
    p.y -= th + 4 * mm

    # mensagens-chave
    top = max(land, key=lambda i: (i.get("level", 0), (i.get("probability") or {}).get("1") or 0)) if land else None
    crit = []
    for d in days[:3]:
        pk = hourly_peaks(report, d["date"], now)
        gg, rr = pk.get("gust"), pk.get("rain")
        bits = []
        if gg and gg["value"] >= 50:
            bits.append(f"rajadas {n(gg['value'], 0, 'km/h')} {gg['from']}h–{gg['to']}h")
        if rr and rr["value"] >= 2:
            bits.append(f"chuva {n(rr['value'], 1, 'mm/h')} {rr['from']}h–{rr['to']}h")
        if bits:
            crit.append(f"{d['label'] if d['label'] in ('Hoje', 'Amanhã') else DIAS[d['date'].weekday()]} "
                        f"{d['date']:%d/%m}: " + ", ".join(bits))
    msgs = []
    if top and (top.get("level") or (top.get("probability") or {}).get("1")):
        lk, wr = top.get("likely") or {}, top.get("worst") or {}
        nd = 1 if "Chuva" in top["metric"] else 0
        msgs.append(("Mais crítico", f"{NOMES.get(top['metric'], top['metric'])}: mais provável "
                     f"{n(lk.get('value'), nd, top.get('unit', ''))} ({when(lk.get('t'))}); pior cenário "
                     f"{n(wr.get('value'), nd, top.get('unit', ''))} ({when(wr.get('t'))})."))
    msgs.append(("Quando", "; ".join(crit) + "." if crit else "sem períodos críticos em terra nos próximos 3 dias."))
    if executive:
        land_eff = [x for x in rs["pode"] if "agitação marítima" not in x.lower()]
        msgs.append(("Efeitos", land_eff[0] if land_eff else "sem efeitos relevantes em terra."))
        rank_ = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
        sea = sorted([w for w in warns if "agita" in (w.get("phenomenon") or "").lower() and _t(w["end"]) > now],
                     key=lambda w: (-rank_.get(w["level"], 0), w["start"]))
        if sea:
            parts = []
            for w in sea[:3]:
                desc = (w.get("description") or "").split(".")[0]
                h_ = re.findall(r"\d+(?:,\d+)?\s?a\s\d+(?:,\d+)?\s?metros|\d+(?:,\d+)?\s?metros", desc)
                parts.append(f"aviso {w['level'].lower()} {when(w['start'])}–{when(w['end'])}"
                             + (f" (ondas {h_[0].replace('metros', 'm')})" if h_ else ""))
            msgs.append(("Mar · costa", "Agitação marítima: " + "; ".join(parts)
                         + ". Evitar a orla costeira, a barra da lagoa e os paredões."))
    else:
        msgs.append(("Efeitos", " ".join(rs["pode"][:2])))
    up = [i for i in nitems if i["status"] == "acima do previsto"]
    conf = rs["confianca"].rstrip(".")
    if nitems:
        conf += f"; observado {ok} de {len(nitems)} dentro do previsto" + (
            " (acima em " + ", ".join(sorted({i['label'].split(' (')[0].lower() for i in up})) + ")" if up else "")

    lw = 24 * mm
    for head, body in msgs:
        p.text(M, p.y, head, 8.8, True, NAVY)
        for ln in rich_lines(c, body, 8.8, W - 2 * M - lw)[:3]:
            draw_rich(c, M + lw, p.y, ln, 8.8, "#1f1f1f")
            p.y -= 4.1 * mm
        p.y -= 1.2 * mm

    if executive:
        p.y -= 1 * mm
        return
    # gráfico
    try:
        img = ImageReader(mini_chart(report, now, 7.4, 1.95))
        iw, ih = img.getSize()
        w = W - 2 * M
        h = w * ih / iw
        c.drawImage(img, M, p.y - h, w, h)
        p.y -= h + 1.5 * mm
    except Exception:  # noqa: BLE001
        pass
    c.setStrokeColor(colors.HexColor(NAVY))
    c.setLineWidth(.8)
    c.line(M, p.y, W - M, p.y)
    p.y -= 4 * mm


def build_pdf(report, now=None):
    _fonts()
    now = now or datetime.now(timezone.utc)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Relatório técnico · Previsão meteorológica · Óbidos")
    c.setAuthor("Serviço Municipal de Proteção Civil de Óbidos")
    risk = report.get("risk") or {}
    items = [i for i in risk.get("items", []) if "error" not in i]
    days = daily(report, now)

    # ── Página 1 ──────────────────────────────────────────────────────────────────────────────────────────
    p = Page(c, report, now, "Relatório técnico · períodos críticos, cenários e nowcast",
             "Relatório técnico · continuação")
    W, M = p.W, p.M
    quick_read(p, report, items, days, now)

    # 1. Situação
    p.section("1. Situação e avisos IPMA · distrito de Leiria · próximos 3 dias", h=75 * mm)
    p.y -= 4 * mm
    warns, stale = official_warnings(report)
    warn_timeline(p, warns, now)
    if stale:
        p.para("IPMA indisponível nesta análise: últimos avisos conhecidos. Confirmar em ipma.pt.", color="#b03a2e")
    rank = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
    active = [w for w in warns if _t(w["end"]) > now]
    for w in sorted(active, key=lambda w: (-rank.get(w["level"], 0), w["start"]))[:5]:
        desc = (w.get("description") or "").split(".")[0].strip()
        nums = re.findall(r"\d+(?:,\d+)?\s?(?:a\s\d+(?:,\d+)?\s?)?(?:km/h|metros|mm|°C|ºC)", desc)
        k = rank.get(w["level"], 1)
        c.setFillColor(colors.HexColor(LV_FILL[k]))
        c.rect(M, p.y - 0.9 * mm, 4 * mm, 4 * mm, stroke=0, fill=1)
        p.para(f"{w['phenomenon']} {w['level'].lower()} · {when(w['start'])}–{when(w['end'])}"
               + (f" · {', '.join(nums[:2]).replace('metros', 'm')}" if nums else ""), 8.8, 5.2 * mm, x=M + 6.5 * mm)
    if not active:
        p.para("Sem avisos IPMA para o distrito de Leiria nos próximos dias.", 7.6)
    p.y -= 1 * mm

    # 2. Cenários
    show = [i for i in items if i["metric"] in ("Rajada", "Vento médio", "Chuva 1h", "Chuva 6h", "Trovoada",
                                                 "Tempo Quente", "Tempo Frio", "Agitação Marítima", "Nevoeiro")]
    rows = [["Parâmetro", "Nível previsto", "Probabilidade de aviso", "Mais provável", "Pior cenário"]]
    fills = {}
    for i in show:
        pr = i.get("probability") or {}
        # probabilidade do nível de aviso mais alto que tem probabilidade (ensembles), na cor desse aviso;
        # sem ensembles para o parâmetro, diz-se de onde vem o nível (aviso IPMA ou modelos determinísticos)
        plv = max([int(k) for k in ("1", "2", "3") if (pr.get(k) or 0) >= 0.005] + [0]) if pr else 0
        rank_ = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
        off_lv = max([rank_.get(w.get("level"), 0) for w in i.get("official") or []] + [0])
        if pr:
            prob = f"{round(100 * pr[str(plv)])}% {LV_NAME[plv]}" if plv else "0%"
        elif i["metric"] == "Vento médio":
            prob = "não é critério de aviso (usa-se a rajada)"
        elif off_lv:
            prob, plv = f"aviso IPMA {LV_NAME[off_lv]} emitido · sem ensembles", off_lv
        elif i.get("level"):
            prob, plv = "modelos determinísticos · sem ensembles", i["level"]
        else:
            prob = "sem ensembles para este parâmetro"
        lk, wr, ex = i.get("likely") or {}, i.get("worst") or {}, i.get("extreme") or {}
        unit = i.get("unit", "").replace("/1h", "/h").replace("/6h", "")
        nd = 1 if "Chuva" in i["metric"] else 0
        ag = i.get("agreement") or {}
        rows.append([
            params.SHORT.get(i["metric"], i["metric"]) if hasattr(params, "SHORT") else i["metric"],
            LV_NAME[i.get("level", 0)], prob,
            f"{n(lk.get('value'), nd, unit)}" + (f" · {when(lk.get('t'))}" if lk.get("t") else ""),
            f"{n(wr.get('value'), nd, unit)}" + (f" · {when(wr.get('t'))}" if wr.get("t") else "")
            + (f" ({wr['source'].split(' (')[0]})" if wr.get("source") else "")])
        lv = i.get("level", 0)
        fills[(len(rows) - 1, 1)] = (LV_FILL[lv], LV_TEXT[lv])
        if plv:
            fills[(len(rows) - 1, 2)] = (LV_FILL[plv], LV_TEXT[plv])
    p.section("2. Cenário mais provável e pior cenário · próximas 72 h", h=p.table_height([30 * mm, 20 * mm, 38 * mm, 44 * mm, W - 2 * M - 132 * mm], rows, fills=fills))
    p.table([30 * mm, 20 * mm, 38 * mm, 44 * mm, W - 2 * M - 132 * mm], rows, fills=fills)
    p.para("Mais provável = mediana dos modelos e ensembles; pior cenário = o mais gravoso entre os modelos determinísticos "
           "e o percentil 90 dos ensembles. Probabilidade de aviso = percentagem dos 82 membros dos ensembles (ECMWF ENS e "
           "NOAA GEFS) que atinge o nível de aviso IPMA indicado (o mais alto com probabilidade), na cor desse aviso. Agitação "
           "marítima e chuva em 1 h não têm ensembles: o nível vem do aviso IPMA ou dos modelos determinísticos.", 6.6, 2.9 * mm, color="#555555", hl=False)

    # 3. Períodos críticos e efeitos
    rows = [["Dia", "Rajada máx. (hora · período)", "Chuva máx. 1 h (hora · período)", "Nível IPMA", "Efeitos expectáveis"]]
    fills = {}
    for d in days[:3]:
        pk = hourly_peaks(report, d["date"], now)
        g, r = pk.get("gust"), pk.get("rain")
        lvg = params.level("Rajada", g["value"]) if g else 0
        lvr = params.level("Chuva 1h", r["value"]) if r else 0
        lv_off, off_m = 0, {}
        for w in warns:
            ph = w["phenomenon"].lower()
            if "agita" in ph:
                continue
            if _t(w["start"]).astimezone(LISBON).date() <= d["date"] <= _t(w["end"]).astimezone(LISBON).date():
                k = params.LEVELS.index(w["level"]) if w["level"] in params.LEVELS else 1
                lv_off = max(lv_off, k)
                m_ = ("Rajada" if "vento" in ph else "Chuva 1h" if ("precip" in ph or "chuva" in ph) else
                      "Trovoada" if "trovoada" in ph else "Tempo Quente" if "quente" in ph else
                      "Tempo Frio" if "frio" in ph else None)
                if m_:
                    off_m[m_] = max(off_m.get(m_, 0), k)
        lv = max(lvg, lvr, lv_off)
        eff = []
        lw = max(lvg, off_m.pop("Rajada", 0))
        lr = max(lvr, off_m.pop("Chuva 1h", 0))
        if lw:
            eff.append(EFEITOS["Rajada"][lw] + (" (aviso IPMA)" if lw > lvg else ""))
        if lr:
            eff.append(EFEITOS["Chuva 1h"][lr] + (" (aviso IPMA)" if lr > lvr else ""))
        for m_, k in off_m.items():
            eff.append(EFEITOS[m_][k] + " (aviso IPMA)")
        if not eff:
            eff.append("sem efeitos relevantes previstos" + ("" if (g or {}).get("value", 0) < 50 else
                       "; rajadas acima de 50 km/h podem deslocar objetos soltos e estruturas ligeiras"))
        rows.append([f"{d['label']} {d['date']:%d/%m}",
                     f"{n(g['value'], 0, 'km/h')} {g['when']}" if g else "—",
                     f"{n(r['value'], 1, 'mm')} {r['when']}" if r else "sem chuva",
                     LV_NAME[lv], (lambda t_: t_[:1].upper() + t_[1:])("; ".join(eff)) + "."])
        fills[(len(rows) - 1, 3)] = (LV_FILL[lv], LV_TEXT[lv])
    p.section("3. Períodos críticos e efeitos expectáveis · por dia", h=p.table_height([24 * mm, 46 * mm, 40 * mm, 18 * mm, W - 2 * M - 128 * mm], rows, fills=fills))
    p.table([24 * mm, 46 * mm, 40 * mm, 18 * mm, W - 2 * M - 128 * mm], rows, fills=fills,
            aligns={4: "left"})
    act = [MEDIDAS[i["metric"]] for i in sorted(items, key=lambda i: -i.get("level", 0))
           if i.get("level") and i["metric"] in MEDIDAS][:3]
    p.y -= 1 * mm
    p.para("Medidas propostas: " + ("; ".join(act) + "." if act else
           "sem medidas especiais; manter a vigilância e reavaliar a cada análise."), 7.8, bold=False)

    # 4. Modelos determinísticos
    models = ["ECMWF", "GFS", "ICON", "Météo-France"]
    rows = [["Parâmetro"] + models + ["Ensembles P50", "Ensembles P90", "Concordância"]]
    fills4 = {}
    import statistics
    for i in items:
        if i["metric"] not in ("Rajada", "Vento médio", "Chuva 1h", "Chuva 6h", "Tempo Quente", "Tempo Frio"):
            continue
        nd = 1 if "Chuva" in i["metric"] else 0
        det = i.get("deterministic") or {}
        raw = [(det.get(m_) or {}).get("value") if isinstance(det.get(m_), dict) else det.get(m_) for m_ in models]
        vals = [n(v, nd) for v in raw]
        nums = [v for v in raw if v is not None]
        if len(nums) >= 2:
            med = statistics.median(nums)
            tol = max(abs(med) * 0.10, 0.5 if nd else 1)  # mais de 10 % da mediana dos modelos
            for k, v in enumerate(raw):
                if v is not None and abs(v - med) > tol:
                    up = v > med
                    fills4[(len(rows), k + 1)] = ("#fde2dc" if up else "#dfeafa", "#b3261e" if up else "#1f5fa8", True)
                    vals[k] = ("↑ " if up else "↓ ") + vals[k]
        ag = i.get("agreement") or {}
        rows.append([{"Rajada": "Rajada máx. (km/h)", "Vento médio": "Vento médio (km/h)", "Chuva 1h": "Chuva 1 h (mm)",
                      "Chuva 6h": "Chuva 6 h (mm)", "Tempo Quente": "Temp. máxima (°C)",
                      "Tempo Frio": "Temp. mínima (°C)"}[i["metric"]]] + vals
                    + [n((i.get("likely") or {}).get("value"), nd),
                       n((i.get("worst") or {}).get("value"), nd) if "percentil" in ((i.get("worst") or {}).get("source") or "") else "—",
                       ag.get("grade", "—") if isinstance(ag, dict) else str(ag)])
    p.section("4. O que diz cada modelo · máximo nas próximas 72 h", h=p.table_height([34 * mm, 19 * mm, 19 * mm, 19 * mm, 22 * mm, 23 * mm, 23 * mm, W - 2 * M - 159 * mm], rows, fills=fills4))
    p.table([34 * mm, 19 * mm, 19 * mm, 19 * mm, 22 * mm, 23 * mm, 23 * mm, W - 2 * M - 159 * mm], rows, fills=fills4)
    p.para("↑ / ↓ = modelo mais de 10 % acima / abaixo da mediana dos quatro modelos (fora da concordância).",
           6.6, 2.9 * mm, color="#555555", hl=False)


    # 5. Gráfico 72 h
    p.section("5. Evolução nas próximas 72 h · mais provável (verde) e pior cenário (vermelho)")
    try:
        img = ImageReader(_chart(report, now))
        iw, ih = img.getSize()
        w = W - 2 * M
        h = w * ih / iw
        p.need(h + 4 * mm)
        c.drawImage(img, M, p.y - h, w, h)
        p.y -= h + 2 * mm
    except Exception:  # noqa: BLE001
        p.para("Gráfico indisponível nesta análise.")
    # 6. Nowcast
    nc = report.get("nowcast") or {}
    nitems = nc.get("items") or []
    p.section(f"6. Previsto vs observado (nowcast) · últimas {nc.get('window_h', 6)} h nas estações IPMA")
    if not nitems:
        p.para("Observações IPMA indisponíveis nesta análise.")
    else:
        ok = sum(1 for i in nitems if i["status"] == "a verificar-se")
        p.para(f"{ok} de {len(nitems)} comparações dentro do previsto. A previsão está a verificar-se quando a diferença "
               "fica dentro da margem do parâmetro; acima/abaixo indica desvio a acompanhar.", 7.6)
        rows = [["Estação", "Parâmetro", "Observado", "Previsto", "Diferença", "Estado", "Modelo mais próximo"]]
        fills = {}
        for i in nitems:
            unit = i.get("unit", "")
            nd = 1 if unit == "mm" else 0
            lab, col = STATUS.get(i["status"], (i["status"], "#1f1f1f"))
            rows.append([f"{i['station'].replace(' (Aeródromo)', '')}{' (litoral)' if i.get('coastal') else ''} · {i.get('km', '—')} km",
                         i["label"], n(i.get("observed"), nd, unit), n(i.get("forecast"), nd, unit),
                         (("+" if (i.get("diff") or 0) > 0 else "") + n(i.get("diff"), nd)), lab,
                         i.get("closest") or "—"])
            fills[(len(rows) - 1, 5)] = ({"#2e7d32": "#e8f5e9", "#c0392b": "#fde7e4", "#1f5fa8": "#e3eefb"}.get(col, "#ffffff"), col)
        p.table([46 * mm, 36 * mm, 20 * mm, 20 * mm, 18 * mm, 26 * mm, W - 2 * M - 166 * mm], rows, fills=fills, bold_cols={5})
    for m in nc.get("missing") or []:
        p.para(f"• {m['metric']}: {m['note']}", 7, 3.1 * mm, color="#555555")

    # 7. Verificação por parâmetro
    p.section("7. Verificação por parâmetro (último observado)")
    seen = set()
    for i in items:
        v = i.get("verification")
        t = v.get("text") if isinstance(v, dict) else v
        if t and t not in seen:
            seen.add(t)
            p.para(f"• {i['metric']}: {clean(t)}", 7.4, 3.2 * mm)
        if i.get("nowcast"):
            p.para(f"  Agora: {clean(i['nowcast'])}", 7, 3 * mm, color="#555555")

    # 8. Leitura técnica
    p.section("8. Leitura técnica")
    up = [i for i in nitems if i["status"] == "acima do previsto"]
    down = [i for i in nitems if i["status"] == "abaixo do previsto"]
    best = {}
    for i in nitems:
        if i.get("closest"):
            best[i["closest"]] = best.get(i["closest"], 0) + 1
    lines = []
    if up:
        lines.append("Observado acima do previsto em " + ", ".join(f"{i['label'].lower()} ({i['station']})" for i in up[:4])
                     + ": admitir que o cenário mais provável pode estar subestimado e dar mais peso ao pior cenário.")
    if down:
        lines.append("Observado abaixo do previsto em " + ", ".join(f"{i['label'].lower()} ({i['station']})" for i in down[:4]) + ".")
    if best:
        top = sorted(best.items(), key=lambda z: -z[1])
        lines.append(f"Modelo mais próximo do observado nas últimas horas: {top[0][0]} ({top[0][1]} de {len(nitems)} comparações)"
                     + ("; não destacar um modelo sem confirmação nas próximas análises." if top[0][1] < len(nitems) / 2 else "."))
    grades = [(i["metric"], (i.get("agreement") or {}).get("grade")) for i in items if isinstance(i.get("agreement"), dict)]
    weak = [m_ for m_, g in grades if g in ("baixa", "média")]
    lines.append("Concordância entre modelos: " + ("alta em todos os parâmetros." if not weak else
                 "baixa ou média em " + ", ".join(weak) + " — reavaliar nas próximas análises."))
    for ln in lines:
        p.para("• " + ln, 7.8)
    p.footer(p.page)
    c.showPage()
    c.save()
    return buf.getvalue()
