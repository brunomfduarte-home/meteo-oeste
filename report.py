"""Relatório executivo (PDF, uma página A4): previsão para Óbidos nos próximos 3 dias.

Informação direta e resumida: frase de estado, avisos IPMA em vigor, quadro dia a dia (chuva, vento médio,
rajada, trovoada, temperatura) com o valor mais provável e o mais gravoso, cor pelo nível de aviso IPMA,
gráfico de 72 h e medidas a tomar. Logótipos em assets/logo_smpc.png e assets/logo_municipio.png (opcionais).
"""
import io
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.lib.utils import ImageReader  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import params  # noqa: E402
from diario import _t, daily  # noqa: E402,F401

LISBON = params.LISBON
ASSETS = Path(__file__).with_name("assets")
LOGOS = [ASSETS / "logo_smpc.png", ASSETS / "logo_municipio.png"]
# cores dos avisos como no IPMA (vivas), com texto escuro por cima (branco no vermelho)
LEVEL_COLOR = params.WARN_COLORS
LEVEL_TEXT = {0: "#111111", 1: "#111111", 2: "#111111", 3: "#ffffff"}
LEVEL_BG = {0: "#e8f5e9", 1: "#fff3b0", 2: "#ffd5a8", 3: "#f9c6cc"}  # fundo claro da caixa de estado
LEVEL_FG = {0: "#2e7d32", 1: "#111111", 2: "#b34700", 3: "#c0182e"}  # título da caixa de estado
LEVEL_NAME = {0: "Sem aviso", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
LIKELY, WORST, NAVY = "#1e8e3e", "#d7263d", "#0d2c54"
DAYS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MODELS = ("ECMWF", "GFS", "ICON", "Météo-France")
RESUMO_SIMPLES = True  # versão com «Em resumo» em linguagem simples (guarda de módulos antigos)
SHORT = {"Rajada": "rajada", "Vento médio": "vento médio", "Chuva 1h": "chuva em 1 h", "Chuva 6h": "chuva em 6 h",
         "Trovoada": "trovoada", "Neve": "neve", "Nevoeiro": "nevoeiro", "Tempo Quente": "tempo quente",
         "Tempo Frio": "tempo frio", "Agitação Marítima": "agitação marítima"}


def _fonts():
    base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, file in (("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(base / file)))


def _fmt(v, unit="", nd=0):
    if v is None:
        return "—"
    v = round(v, nd) if nd else round(v)
    return f"{v:g}{(' ' + unit) if unit else ''}".replace(".", ",")


def _lv(metric, v):
    return params.level(metric, v) if v is not None else 0


def _chart(report, now, obs=False):
    """Gráfico de 72 h: vento médio (com direção), rajada, chuva (1 h) e temperatura. Verde = mais provável, vermelho = mais gravoso."""
    mg = report["meteogram"]
    times = [_t(x) for x in mg["times"]]
    back = timedelta(hours=24 if obs else 1)
    keep = [i for i, t in enumerate(times) if now - back <= t <= now + timedelta(hours=72)]
    x = [times[i].astimezone(LISBON).replace(tzinfo=None) for i in keep]
    ens, det = mg.get("ensemble") or {}, mg.get("deterministic") or {}

    def lines(key, skip=()):
        b = ens.get(key) or {}
        if b.get("p50"):
            return [b["p50"][i] for i in keep], [b["max"][i] for i in keep]
        cols = [[(det.get(n) or {}).get(key, [None] * len(times))[i] for n in MODELS if n not in skip
                 and (det.get(n) or {}).get(key)] for i in keep]
        cols = [[v for v in c if v is not None] for c in cols]
        return ([statistics.median(c) if c else None for c in cols], [max(c) if c else None for c in cols])

    font = font_manager.FontProperties(fname=str(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf"))
    plt.rcParams.update({"font.family": font.get_name(), "font.size": 7.5})
    fig, axes = plt.subplots(1, 4, figsize=(7.4, 1.65), dpi=200)
    panels = [("Vento médio", "Vento médio (km/h)", (), []), ("Rajada", "Rajada (km/h)", (), [70, 91, 130]), ("Chuva 1h", "Chuva em 1 h (mm)", ("ECMWF",), [10, 21, 40]),
              ("Temperatura", "Temperatura (°C)", (), [])]
    for ax, (key, title, skip, thr) in zip(axes, panels):
        likely, worst = lines(key, skip)
        if key == "Chuva 1h":
            ax.bar(x, [v or 0 for v in likely], width=0.035, color=LIKELY, alpha=.85, label="mais provável")
            ax.plot(x, worst, color=WORST, lw=1, ls="--", label="mais gravoso")
        else:
            ax.plot(x, likely, color=LIKELY, lw=1.8, label="mais provável")
            ax.plot(x, worst, color=WORST, lw=1, ls="--", label="mais gravoso")
        top = max([v for v in worst + likely if v is not None] or [1])
        for k, lim in zip((1, 2, 3), thr):
            if top >= 0.7 * lim:
                ax.axhline(lim, color=LEVEL_COLOR[k], lw=1.2)
        ax.set_title(title, fontsize=8, color=NAVY, loc="left", fontweight="bold")
        # horas: 00h (com a data e linha a separar os dias) e 12h
        ax.xaxis.set_major_locator(mdates.HourLocator(byhour=[0]))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("00h\n%d/%m"))
        ax.xaxis.set_minor_locator(mdates.HourLocator(byhour=[12]))
        ax.xaxis.set_minor_formatter(mdates.DateFormatter("%Hh\n"))
        ax.tick_params(axis="x", which="major", labelsize=5.3, length=4, pad=2)
        ax.tick_params(axis="x", which="minor", labelsize=5.3, length=2, pad=2, colors="#555555")
        ax.grid(axis="x", which="major", color="#8a8a8a", lw=.8, alpha=.7)  # linha a separar os dias
        ax.grid(axis="y", lw=.3, alpha=.5)
        ax.spines[["top", "right"]].set_visible(False)
        if key != "Temperatura":
            ax.set_ylim(bottom=0)
        if key == "Vento médio":  # setas: para onde sopra o vento (média dos modelos), de 6 em 6 h
            from evento_report import circ_mean, direction
            ax.set_ylim(0, top * 1.3 + 2)
            for j in range(3, len(keep), 6):
                i = keep[j]
                _, arr = direction(circ_mean([(det.get(n) or {}).get("Direção", [None] * len(times))[i] for n in MODELS]))
                if arr:
                    ax.text(x[j], top * 1.17 + 1, arr, ha="center", va="center", fontsize=7.5, color=NAVY,
                            fontweight="bold")
    if obs:  # observado (nowcast): estação IPMA mais próxima, últimas 24 h, a azul
        hist = (report.get("observed") or {}).get("history") or {}
        rows_o = [r for r in hist.get("rows") or [] if now - back <= _t(r["t"]) <= now]
        xo = [_t(r["t"]).astimezone(LISBON).replace(tzinfo=None) for r in rows_o]
        lab = f"observado ({hist.get('station', 'IPMA')})"
        if rows_o:
            axes[0].plot(xo, [r.get("wind") for r in rows_o], color="#1f6fd1", lw=1.4, label=lab)
            axes[2].bar(xo, [r.get("rain") or 0 for r in rows_o], width=0.03, color="#1f6fd1", alpha=.9, label=lab)
            axes[3].plot(xo, [r.get("temp") for r in rows_o], color="#1f6fd1", lw=1.4, label=lab)
            axes[1].text(0.02, 0.04, "sem rajadas observadas (IPMA)", transform=axes[1].transAxes, fontsize=5.2,
                         color="#1f6fd1")
        nowx = now.astimezone(LISBON).replace(tzinfo=None)
        for ax in axes:
            ax.axvline(nowx, color="#1f6fd1", lw=.9, ls=":")
        axes[3].legend(handles=[h_ for h_ in axes[3].get_legend_handles_labels()[0]], loc="lower right",
                       fontsize=5.2, frameon=False)
    axes[1].legend(loc="upper left", fontsize=6, frameon=False)
    fig.tight_layout(pad=.4)
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf


ADVICE = {
    "Rajada": "Vento: fixar ou recolher objetos soltos, estruturas temporárias e toldos; atenção a quedas de árvores.",
    "Chuva 1h": "Chuva forte: verificar a desobstrução de sumidouros e linhas de água; atenção a passagens inferiores.",
    "Chuva 6h": "Chuva persistente: vigiar linhas de água, a lagoa e zonas baixas; preparar meios de bombagem.",
    "Trovoada": "Trovoada: suspender atividades ao ar livre ao primeiro trovão; abrigo em edifícios.",
    "Tempo Quente": "Calor: acompanhar pessoas vulneráveis; garantir água e sombra em eventos.",
    "Tempo Frio": "Frio: acompanhar pessoas sem abrigo e isoladas; atenção a gelo nas vias de manhã.",
    "Agitação Marítima": "Mar: afastar a população da orla costeira e da Foz do Arelho; suspender atividades na praia.",
}


def critical_lines(report, days, now):
    """Por dia: hora do máximo e período (janela à volta do pico) dos parâmetros que podem preocupar."""
    from evento_report import hour_of_max, hourly, peak  # import tardio (evento_report importa este módulo)
    now_l = now.astimezone(LISBON)
    out = []
    for d in days[:3]:
        day = d["date"]
        h0 = now_l.hour if day == now_l.date() else 0
        rows = [r for r in hourly(report, day, h0, 23) if r.get("gust") is not None or r.get("rain") is not None]
        items = []  # (nível, texto)
        p = peak(rows, "gust", 50, "km/h")
        if p:
            items.append((params.level("Rajada", p["value"]), f"≋ rajadas máx. {_fmt(p['value'], 'km/h')} {p['when']}"))
        p = peak(rows, "rain", 2, "mm/h", 1, ratio=0.6)
        if p:
            items.append((params.level("Chuva 1h", p["value"]), f"☂ chuva máx. {_fmt(p['value'], 'mm/h', 1)} {p['when']}"))
        storms = [r["h"] for r in rows if r.get("storm")]
        if storms:
            items.append((0, f"⚡ trovoada possível {min(storms)}h–{max(storms) + 1}h"))
        p = peak(rows, "wind", 40, "km/h")
        if p:
            items.append((0, f"➔ vento médio máx. {_fmt(p['value'], 'km/h')} {p['when']}"))
        hx, tx = hour_of_max(rows, "temp")
        if tx is not None and tx >= 30:
            items.append((params.level("Tempo Quente", tx), f"☀ calor: {_fmt(tx, '°C')} às {hx}h"))
        cold = [(r["h"], r["temp"]) for r in rows if r.get("temp") is not None]
        if cold:
            hn, tn = min(cold, key=lambda z: z[1])
            if tn <= 3:
                fe = [r.get("feels") for r in rows if r["h"] == hn and r.get("feels") is not None]
                items.append((params.level("Tempo Frio", tn), f"❄ frio: {_fmt(tn, '°C')} às {hn}h"
                              + (f" (sensação {_fmt(fe[0], '°C')})" if fe else "")))
        out.append((d, sorted(items, key=lambda z: -z[0])))
    return out


def critical_periods(c, report, days, now, M, W, y):
    lines = critical_lines(report, days, now)
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Períodos críticos · quando ocorrem os picos")
    y -= 1.5 * mm
    lw = 30 * mm
    for d, items in lines:
        rh = 5.0 * mm
        top = max([lv for lv, _ in items] + [0])
        fill = LEVEL_COLOR[top] if top else ("#eef3f8" if items else "#e8f5ec")
        c.setFillColor(colors.HexColor(fill))
        c.rect(M, y - rh, lw, rh, stroke=0, fill=1)
        c.setFillColor(colors.HexColor(LEVEL_TEXT[top] if top else "#1f1f1f"))
        c.setFont("DVB", 8.2)
        c.drawString(M + 2 * mm, y - rh / 2 - 1.1 * mm, f"{d['label']} {d['date']:%d/%m}")
        x = M + lw + 2 * mm
        if not items:
            c.setFont("DV", 8)
            c.setFillColor(colors.HexColor("#2e7d32"))
            c.drawString(x, y - rh / 2 - 1.1 * mm, "✓ sem rajadas ≥ 50 km/h, chuva ≥ 2 mm/h, trovoada ou extremos de temperatura")
        for lv, t in items:
            size = 7.8
            tw = c.stringWidth(t, "DVB" if lv else "DV", size)
            if x + tw > W - M:
                break
            if lv:
                c.setFillColor(colors.HexColor(LEVEL_COLOR[lv]))
                c.roundRect(x - 1 * mm, y - rh + 0.7 * mm, tw + 2 * mm, rh - 1.4 * mm, 1 * mm, stroke=0, fill=1)
            c.setFillColor(colors.HexColor(LEVEL_TEXT[lv] if lv else "#1f1f1f"))
            c.setFont("DVB" if lv else "DV", size)
            c.drawString(x, y - rh / 2 - 1.1 * mm, t)
            x += tw + 4 * mm
        c.setStrokeColor(colors.HexColor("#dde3ea"))
        c.setLineWidth(.4)
        c.line(M, y - rh, W - M, y - rh)
        y -= rh
    return y - 4 * mm


def official_warnings(report):
    """Avisos IPMA; se o IPMA falhou nesta análise, os últimos avisos conhecidos (com indicação)."""
    if report.get("warnings") is not None:
        return report["warnings"], False
    return report.get("last_valid_warnings") or [], True


def build_pdf(report, now=None):
    _fonts()
    now = now or datetime.now(timezone.utc)
    days = daily(report, now)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    M = 14 * mm
    c.setTitle("Relatório executivo · Previsão meteorológica · Óbidos")
    c.setAuthor("Serviço Municipal de Proteção Civil de Óbidos")

    # Cabeçalho: logótipos e datas numa linha; título por baixo
    x, logo_h = M, 15 * mm
    for logo in LOGOS:
        if logo.exists():
            img = ImageReader(str(logo))
            iw, ih = img.getSize()
            w = logo_h * iw / ih
            c.drawImage(img, x, H - M - logo_h, w, logo_h, mask="auto")
            x += w + 6 * mm
    gen = _t(report["generatedAt"]).astimezone(LISBON)
    c.setFont("DV", 8.5)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawRightString(W - M, H - M - 5 * mm, f"Emitido: {now.astimezone(LISBON):%d/%m/%Y %H:%M}")
    c.drawRightString(W - M, H - M - 9.5 * mm, f"Dados: análise de {gen:%d/%m/%Y %H:%M}")
    c.drawRightString(W - M, H - M - 14 * mm, "Área: concelho de Óbidos")
    y = H - M - logo_h - 8 * mm
    c.setFillColor(colors.HexColor(NAVY))
    c.setFont("DVB", 16)
    c.drawString(M, y, "Previsão meteorológica · 3 dias e antevisão a 7 dias")
    c.setFont("DV", 9)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawString(M, y - 5 * mm, "Serviço Municipal de Proteção Civil de Óbidos · Relatório executivo")
    y -= 8.5 * mm
    c.setStrokeColor(colors.HexColor(NAVY))
    c.setLineWidth(1.2)
    c.line(M, y, W - M, y)

    # Em resumo (linguagem simples para o executivo)
    from linguagem import resumo
    from reportlab.lib.utils import simpleSplit
    all_w0, _ = official_warnings(report)
    rs = resumo(report, days, all_w0, now, com_avisos=False)
    lv = rs["nivel"]
    tw = W - 2 * M - 9 * mm
    blocks = [("O que esperar", rs["dias"]), ("O que pode acontecer", rs["pode"]),
              ("O que propomos", [rs["propomos"]]), ("Confiança", [rs["confianca"]])]
    lines = []
    from realce import draw_rich, rich_lines
    for head, items_ in blocks:
        for j, t_ in enumerate(items_):
            for k, ln in enumerate(rich_lines(c, t_, 8.6, tw - 40 * mm)):
                lines.append((head if j == 0 and k == 0 else "", ln))
    y -= 4 * mm
    box_h = 11 * mm + 3.9 * mm * len(lines)
    edge = LEVEL_COLOR.get(lv, "#2e7d32") if lv else "#2e7d32"
    c.setFillColor(colors.HexColor(LEVEL_BG[lv]))
    c.setStrokeColor(colors.HexColor(edge))
    c.setLineWidth(1.6)
    c.roundRect(M, y - box_h, W - 2 * M, box_h, 3 * mm, stroke=1, fill=1)
    c.setFillColor(colors.HexColor(edge))
    c.roundRect(M, y - box_h, 3 * mm, box_h, 1.5 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor(LEVEL_FG[lv]))
    c.setFont("DVB", 12.5)
    c.drawString(M + 5 * mm, y - 6.5 * mm, "Em resumo · " + rs["titulo"])
    yy = y - 12 * mm
    for head, ln in lines:
        if head:
            c.setFont("DVB", 8.6)
            c.setFillColor(colors.HexColor(NAVY))
            c.drawString(M + 5 * mm, yy, head)
        draw_rich(c, M + 5 * mm + 40 * mm, yy, ln, 8.6, "#1f1f1f")
        yy -= 3.9 * mm
    y -= box_h + 5 * mm

    # Avisos IPMA em vigor (distrito de Leiria), ao estilo do IPMA
    from realce import warning_card
    all_w, stale_w = official_warnings(report)
    warnings = [w for w in all_w if _t(w["end"]) > now]
    rank = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Avisos IPMA · distrito de Leiria")
    y -= 2.5 * mm
    if not warnings:
        c.setFont("DV", 8.5)
        c.setFillColor(colors.HexColor("#333333"))
        c.drawString(M + 2 * mm, y - 2.5 * mm, "Sem avisos em vigor ou previstos.")
        y -= 5 * mm
    many = len(warnings) > 2
    for w in sorted(warnings, key=lambda w: (-rank.get(w["level"], 0), w["start"]))[:4]:
        marine = "agita" in w["phenomenon"].lower()
        y = warning_card(c, M, y, W - 2 * M, w, LISBON, desc_lines=(0 if marine else 1) if many else 2, size=7.2)
    if stale_w:
        c.setFont("DV", 7.6)
        c.setFillColor(colors.HexColor("#b03a2e"))
        c.drawString(M + 2 * mm, y - 1 * mm, "IPMA indisponível nesta análise: últimos avisos conhecidos — confirme em ipma.pt")
        y -= 4 * mm
    y -= 3 * mm

    # Quadro dia a dia
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Dia a dia · valor mais provável e, entre parênteses, o pior cenário")
    y -= 3 * mm
    label_w = 44 * mm
    col_w = (W - 2 * M - label_w) / max(len(days), 1)
    row_h = 7.7 * mm

    def rng(pair, unit, nd=0, metric=None):
        lk, wr = pair
        if lk is None:
            return "—", ""
        if nd == "auto":  # chuva: uma casa decimal abaixo de 10 mm
            nd = 1 if (wr if wr is not None else lk) < 10 else 0
        main = _fmt(lk, unit, nd)
        extra = f"(até {_fmt(wr, unit, nd)})" if wr is not None and round(wr, nd) > round(lk, nd) else ""
        if metric and extra and _lv(metric, wr) > _lv(metric, lk):
            extra = f"⚠ até {_fmt(wr, unit, nd)} · {LEVEL_NAME[_lv(metric, wr)]}"
        return main, extra

    def ipma(day, *phens):
        """Nível mais alto dos avisos IPMA (Leiria) desse fenómeno que tocam esse dia local."""
        start = datetime.combine(day, datetime.min.time(), LISBON)
        end = start + timedelta(days=1)
        lv = 0
        for w in warnings:
            if any(w["phenomenon"].strip().lower().startswith(p) for p in phens) and \
                    _t(w["start"]) < end and _t(w["end"]) > start:
                lv = max(lv, params.LEVELS.index(w["level"]) if w["level"] in params.LEVELS else 1)
        return lv

    def with_ipma(cell, model_lv, ipma_lv):
        main, extra = cell
        if ipma_lv > model_lv:
            worst = extra.split("até ", 1)[1].split(" ·")[0].rstrip(")") if "até " in extra else ""
            extra = f"IPMA {LEVEL_NAME[ipma_lv]}" + (f" · até {worst}" if worst else "")
        return main, extra

    def rain_prob(day):
        """Probabilidade de chover nesse dia (máximo horário de cenários com ≥ 0,2 mm/h)."""
        mg = report.get("meteogram") or {}
        rp = (mg.get("rain_probability") or {}).get("0.2") or []
        vals = [rp[i] for i, t in enumerate(mg.get("times") or [])
                if i < len(rp) and rp[i] is not None and _t(t).astimezone(LISBON).date() == day]
        return max(vals) if vals else None

    def rain_cell(d):
        main, extra = rng(d["rain_day"], "mm", "auto")
        pr = rain_prob(d["date"])
        if pr is not None:
            extra = (extra + " · " if extra else "") + f"prob. chuva {round(pr * 100)}%"
        return main, extra

    rows = [
        ("Chuva no dia", rain_cell, lambda d: 0),
        ("Chuva máx. em 1 h",
         lambda d: with_ipma(rng(d["rain1"], "mm", "auto", "Chuva 1h"), _lv("Chuva 1h", d["rain1"][0]),
                             ipma(d["date"], "precipita")),
         lambda d: max(_lv("Chuva 1h", d["rain1"][0]), ipma(d["date"], "precipita"))),
        ("Vento médio máx.", lambda d: rng(d["wind"], "km/h"), lambda d: 0),
        ("Rajada máx.",
         lambda d: with_ipma(rng(d["gust"], "km/h", 0, "Rajada"), _lv("Rajada", d["gust"][0]), ipma(d["date"], "vento")),
         lambda d: max(_lv("Rajada", d["gust"][0]), ipma(d["date"], "vento"))),
        ("Trovoada", lambda d: ({0: "Não prevista", 1: "Possível"}.get(d["storm"], "Provável"),
                                f"(CAPE {_fmt(d['cape'], 'J/kg')})" if d["storm"] and d["cape"] else "")
         if not ipma(d["date"], "trovoada") else ("Aviso IPMA", LEVEL_NAME[ipma(d["date"], "trovoada")]),
         lambda d: ipma(d["date"], "trovoada")),
        ("Temperatura mín. / máx.", lambda d: (f"{_fmt(d['tmin'][0])} / {_fmt(d['tmax'][0], '°C')}",
                                               f"(extremos {_fmt(d['tmin'][1])} / {_fmt(d['tmax'][1], '°C')})"),
         lambda d: max(_lv("Tempo Quente", d["tmax"][0]), _lv("Tempo Frio", d["tmin"][0]),
                       ipma(d["date"], "tempo quente", "tempo frio"))),
    ]
    # cabeçalho das colunas
    c.setFillColor(colors.HexColor(NAVY))
    c.rect(M, y - 7 * mm, W - 2 * M, 7 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("DVB", 9)
    c.drawString(M + 2 * mm, y - 4.8 * mm, "Parâmetro")
    for j, d in enumerate(days):
        cx = M + label_w + j * col_w + col_w / 2
        c.drawCentredString(cx, y - 4.8 * mm, f"{d['label']} {d['date']:%d/%m}" + (" (a partir de agora)" if d["from_now"] else ""))
    y -= 7 * mm
    for r, (name, value, level) in enumerate(rows):
        c.setFillColor(colors.HexColor("#f5f7fa" if r % 2 else "#ffffff"))
        c.rect(M, y - row_h, label_w, row_h, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#222222"))
        c.setFont("DVB", 8.8)
        c.drawString(M + 2 * mm, y - row_h / 2 - 1.2 * mm, name)
        for j, d in enumerate(days):
            k = level(d)
            x0 = M + label_w + j * col_w
            c.setFillColor(colors.HexColor(LEVEL_COLOR[k] if k else ("#f5f7fa" if r % 2 else "#ffffff")))
            c.rect(x0, y - row_h, col_w, row_h, stroke=0, fill=1)
            main, extra = value(d)
            c.setFillColor(colors.HexColor(LEVEL_TEXT[k]))
            c.setFont("DVB", 10.5)
            c.drawCentredString(x0 + col_w / 2, y - 3.9 * mm, main)
            if extra:
                c.setFont("DVB" if extra.startswith(("⚠", "Aviso", "IPMA")) else "DV", 7.2)
                c.setFillColor(colors.HexColor(LEVEL_TEXT[k] if k else WORST if ("até" in extra or "IPMA" in extra)
                                               else "#666666"))
                c.drawCentredString(x0 + col_w / 2, y - 6.8 * mm, extra)
        c.setStrokeColor(colors.HexColor("#dde3ea"))
        c.setLineWidth(.4)
        c.line(M, y - row_h, W - M, y - row_h)
        y -= row_h
    c.setFont("DV", 7)
    c.setFillColor(colors.HexColor("#555555"))
    y -= 3.6 * mm
    c.drawString(M, y, "Cor = nível mais alto entre o mais provável e o aviso IPMA do dia. ⚠ = o pior cenário "
                       "atinge um nível de aviso. Setas: sentido do vento.")
    y -= 3.2 * mm
    c.drawString(M, y, "Limiares IPMA: rajada 70 / 91 / >130 km/h; chuva em 1 h 10 / 21 / >40 mm. Trovoada estimada pela "
                       "energia convectiva (CAPE) nos modelos.")
    y -= 4 * mm

    # Períodos críticos: quando ocorrem os picos dos parâmetros mais preocupantes (hora do máximo e janela)
    # (os picos de cada dia estão no «Em resumo»; a secção detalhada passou para o relatório técnico)

    # Gráfico
    try:
        img = ImageReader(_chart(report, now))
        iw, ih = img.getSize()
        w = W - 2 * M
        h = w * ih / iw
        room = y - 50 * mm  # espaço para a antevisão a 7 dias e o rodapé
        if h > room:
            w, h = w * room / h, room
        c.drawImage(img, M + (W - 2 * M - w) / 2, y - h, w, h)
        y -= h + 3 * mm
    except Exception:
        pass

    # Antevisão a 7 dias
    week = daily(report, now, 7)
    if week:
        c.setFont("DVB", 9.5)
        c.setFillColor(colors.HexColor(NAVY))
        c.drawString(M, y, "Antevisão a 7 dias (valor mais provável; a confiança diminui com o prazo)")
        y -= 2.5 * mm
        lw = 34 * mm
        cw = (W - 2 * M - lw) / len(week)
        rh = 4.8 * mm
        c.setFillColor(colors.HexColor(NAVY))
        c.rect(M, y - 5.4 * mm, W - 2 * M, 5.4 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("DVB", 7.6)
        for j, d in enumerate(week):
            c.drawCentredString(M + lw + j * cw + cw / 2, y - 3.8 * mm,
                                f"{DAYS_PT[d['date'].weekday()][:3].capitalize()} {d['date']:%d/%m}")
        y -= 5.4 * mm
        week_rows = [
            ("Chuva no dia (mm)", lambda d: _fmt(d["rain_day"][0], "", 1 if (d["rain_day"][0] or 0) < 10 else 0), lambda d: 0),
            ("Rajada máx. (km/h)", lambda d: _fmt(d["gust"][0]), lambda d: max(_lv("Rajada", d["gust"][0]), ipma(d["date"], "vento"))),
            ("Temp. mín./máx. (°C)", lambda d: f"{_fmt(d['tmin'][0])} / {_fmt(d['tmax'][0])}", lambda d: 0),
            ("Trovoada", lambda d: {0: "—", 1: "possível"}.get(d["storm"], "provável"), lambda d: 0),
            ("Confiança", lambda d: d["confidence"], lambda d: 0),
        ]
        for r, (name, value, level) in enumerate(week_rows):
            c.setFillColor(colors.HexColor("#f5f7fa" if r % 2 else "#ffffff"))
            c.rect(M, y - rh, W - 2 * M, rh, stroke=0, fill=1)
            c.setFillColor(colors.HexColor("#222222"))
            c.setFont("DVB", 7.8)
            c.drawString(M + 2 * mm, y - rh / 2 - 1 * mm, name)
            for j, d in enumerate(week):
                k = level(d)
                x0 = M + lw + j * cw
                if k:
                    c.setFillColor(colors.HexColor(LEVEL_COLOR[k]))
                    c.rect(x0, y - rh, cw, rh, stroke=0, fill=1)
                txt = value(d)
                conf_col = {"alta": "#2e7d32", "média": "#d97a00", "baixa": "#c0182e"}.get(txt)
                c.setFillColor(colors.HexColor(LEVEL_TEXT[k] if k else conf_col or "#111111"))
                c.setFont("DVB" if k or conf_col else "DV", 8.3)
                c.drawCentredString(x0 + cw / 2, y - rh / 2 - 1.1 * mm, txt)
            y -= rh
        y -= 4.5 * mm

    # Últimas 24 h: o que se verificou (estações IPMA) e previsto vs observado
    obs = report.get("observed") or {}
    st = sorted([s_ for s_ in obs.get("stations") or []
                 if s_.get("rain_24h") is not None or s_.get("max_wind") is not None], key=lambda s_: s_.get("km") or 99)
    now_items = (report.get("nowcast") or {}).get("items") or []
    if not st and not now_items and y > 14 * mm:
        y -= 1.5 * mm
        c.setFont("DVB", 9.5)
        c.setFillColor(colors.HexColor(NAVY))
        c.drawString(M, y, "Últimas 24 h · o que se verificou")
        c.setFont("DV", 7.8)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(M + 72 * mm, y, "observações IPMA indisponíveis nesta análise (sem resposta do IPMA)")
        y -= 4 * mm
    if (st or now_items) and y > 26 * mm:
        y -= 1.5 * mm
        c.setFont("DVB", 9.5)
        c.setFillColor(colors.HexColor(NAVY))
        c.drawString(M, y, "Últimas 24 h · o que se verificou (estações IPMA)")
        y -= 4.2 * mm
        c.setFont("DV", 7.8)
        c.setFillColor(colors.HexColor("#222222"))
        for s_ in st[:2]:
            bits = []
            if s_.get("rain_24h") is not None:
                bits.append(f"chuva {_fmt(s_['rain_24h'], 'mm', 1)}"
                            + (f" (máx. {_fmt(s_['max_rain_1h'], 'mm/h', 1)})" if s_.get("max_rain_1h") is not None else ""))
            if s_.get("max_wind") is not None:
                bits.append(f"vento médio máx. {_fmt(s_['max_wind'], 'km/h')}")
            if s_.get("temp_min") is not None and s_.get("temp_max") is not None:
                bits.append(f"{_fmt(s_['temp_min'])} a {_fmt(s_['temp_max'], '°C')}")
            if bits and y > 12 * mm:
                c.drawString(M + 2 * mm, y, f"• {s_['name']}{' (litoral)' if s_.get('coastal') else ''}: " + " · ".join(bits))
                y -= 3.8 * mm
        if now_items and y > 11 * mm:
            ok = sum(1 for i in now_items if i["status"] == "a verificar-se")
            up = [i for i in now_items if i["status"] == "acima do previsto"]
            down = [i for i in now_items if i["status"] == "abaixo do previsto"]
            txt = f"Previsto vs observado (últimas 6 h): {ok} de {len(now_items)} dentro do previsto"
            if up:
                txt += " · ↑ acima: " + ", ".join(f"{i['label'].split(' (')[0].lower()} {i['station']}" for i in up[:2])
            if down:
                txt += " · ↓ abaixo: " + ", ".join(f"{i['label'].split(' (')[0].lower()} {i['station']}" for i in down[:2])
            c.setFont("DV", 7.4)
            while c.stringWidth(txt, "DV", 7.4) > W - 2 * M - 4 * mm and " · " in txt:
                txt = txt.rsplit(" · ", 1)[0]
            c.drawString(M + 2 * mm, y, txt)
            y -= 3.6 * mm
    c.setFont("DV", 6.8)
    c.setFillColor(colors.HexColor("#666666"))
    c.drawString(M, 7.5 * mm, "Fontes: IPMA (avisos e observações) e Open-Meteo (ECMWF, GFS, ICON, Météo-France e ensembles).")
    c.drawString(M, 4.5 * mm, "Documento de apoio à decisão: os avisos oficiais são os do IPMA.")
    c.showPage()
    c.save()
    return buf.getvalue()
