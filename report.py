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

LISBON = params.LISBON
ASSETS = Path(__file__).with_name("assets")
LOGOS = [ASSETS / "logo_smpc.png", ASSETS / "logo_municipio.png"]
# cores dos avisos como no IPMA (vivas), com texto escuro por cima (branco no vermelho)
LEVEL_COLOR = {1: "#f6d21b", 2: "#f07f13", 3: "#d7263d"}
LEVEL_TEXT = {0: "#111111", 1: "#111111", 2: "#111111", 3: "#ffffff"}
LEVEL_BG = {0: "#e8f5e9", 1: "#fff3b0", 2: "#ffd5a8", 3: "#f9c6cc"}  # fundo claro da caixa de estado
LEVEL_FG = {0: "#2e7d32", 1: "#111111", 2: "#b34700", 3: "#c0182e"}  # título da caixa de estado
LEVEL_NAME = {0: "Sem aviso", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
LIKELY, WORST, NAVY = "#1e8e3e", "#d7263d", "#0d2c54"
DAYS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MODELS = ("ECMWF", "GFS", "ICON", "Météo-France")
SHORT = {"Rajada": "rajada", "Vento médio": "vento médio", "Chuva 1h": "chuva em 1 h", "Chuva 6h": "chuva em 6 h",
         "Trovoada": "trovoada", "Neve": "neve", "Nevoeiro": "nevoeiro", "Tempo Quente": "tempo quente",
         "Tempo Frio": "tempo frio", "Agitação Marítima": "agitação marítima"}


def _fonts():
    base = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    for name, file in (("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf")):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(base / file)))


def _t(x):
    t = datetime.fromisoformat(x)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _fmt(v, unit="", nd=0):
    if v is None:
        return "—"
    v = round(v, nd) if nd else round(v)
    return f"{v:g}{(' ' + unit) if unit else ''}".replace(".", ",")


def daily(report, now=None, ndays=3):
    """Valores por dia local (hoje a partir de agora, amanhã, ...), para ndays dias."""
    mg = report.get("meteogram") or {}
    if not mg.get("times"):
        return []
    now = now or datetime.now(timezone.utc)
    times = [_t(x) for x in mg["times"]]
    det = mg.get("deterministic") or {}
    ens = mg.get("ensemble") or {}
    today = now.astimezone(LISBON).date()
    out = []
    for d in range(ndays):
        day = today + timedelta(days=d)
        idx = [i for i, t in enumerate(times) if t.astimezone(LISBON).date() == day and t >= now - timedelta(hours=1)]
        if not idx:
            continue

        def per_model(key, fn, skip=()):
            vals = {}
            for name in MODELS:
                if name in skip:
                    continue
                s = (det.get(name) or {}).get(key)
                xs = [s[i] for i in idx if s and s[i] is not None] if s else []
                if len(xs) >= 0.8 * len(idx):
                    vals[name] = fn(xs)
            return vals

        def band(key, field, fn):
            s = (ens.get(key) or {}).get(field)
            xs = [s[i] for i in idx if s and s[i] is not None] if s else []
            return fn(xs) if xs else None

        def summary(models, ens_likely=None, ens_worst=None, low=False):
            vals = list(models.values()) + ([ens_likely] if ens_likely is not None else [])
            if not vals:
                return None, None
            likely = statistics.median(vals)
            worst_c = list(models.values()) + ([ens_worst] if ens_worst is not None else [])
            worst = (min if low else max)(worst_c) if worst_c else None
            return likely, worst

        rain_day = summary(per_model("Chuva 1h", sum, skip=("ECMWF",)) or per_model("Chuva 1h", sum))
        rain1 = summary(per_model("Chuva 1h", max, skip=("ECMWF",)))
        rain6 = summary(per_model("Chuva 6h", max), band("Chuva 6h", "p50", max), band("Chuva 6h", "p90", max))
        wind = summary(per_model("Vento médio", max), band("Vento médio", "p50", max), band("Vento médio", "p90", max))
        gust = summary(per_model("Rajada", max), band("Rajada", "p50", max), band("Rajada", "p90", max))
        tmax = summary(per_model("Temperatura", max), band("Temperatura", "p50", max), band("Temperatura", "p90", max))
        tmin = summary(per_model("Temperatura", min), band("Temperatura", "p50", min), band("Temperatura", "p10", min),
                       low=True)
        # trovoada: modelos com CAPE ≥ 400 J/kg em hora com chuva ≥ 1 mm ou rajada ≥ 50 km/h
        storm = 0
        for name in MODELS:
            s = det.get(name) or {}
            cape, rain, g = s.get("CAPE"), s.get("Chuva 1h"), s.get("Rajada")
            if cape and any((cape[i] or 0) >= params.CAPE_MIN and (((rain or [0] * len(times))[i] or 0) >= 1
                                                                   or ((g or [0] * len(times))[i] or 0) >= 50)
                            for i in idx):
                storm += 1
        cape_max = max((v for v in per_model("CAPE", max).values()), default=None)
        label = "Hoje" if d == 0 else "Amanhã" if d == 1 else DAYS_PT[day.weekday()].capitalize()
        spread = (gust[1] - gust[0]) if gust[0] is not None and gust[1] is not None else None
        n_src = len(per_model("Rajada", max)) + (1 if band("Rajada", "p50", max) is not None else 0)
        conf = "alta" if d <= 2 else "média" if d <= 4 else "baixa"
        if spread is not None and spread > 25 and conf != "baixa":
            conf = "média" if conf == "alta" else "baixa"
        if n_src < 2:
            conf = "baixa"
        out.append({"label": label, "date": day, "from_now": d == 0, "rain_day": rain_day, "rain1": rain1,
                    "confidence": conf,
                    "rain6": rain6, "wind": wind, "gust": gust, "tmax": tmax, "tmin": tmin,
                    "storm": storm, "cape": cape_max})
    return out


def _lv(metric, v):
    return params.level(metric, v) if v is not None else 0


def _chart(report, now):
    """Gráfico de 72 h: rajada, chuva (1 h) e temperatura. Verde = mais provável, vermelho = mais gravoso."""
    mg = report["meteogram"]
    times = [_t(x) for x in mg["times"]]
    keep = [i for i, t in enumerate(times) if now - timedelta(hours=1) <= t <= now + timedelta(hours=72)]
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
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.05), dpi=200)
    panels = [("Rajada", "Rajada (km/h)", (), [70, 91, 130]), ("Chuva 1h", "Chuva em 1 h (mm)", ("ECMWF",), [10, 21, 40]),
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
    axes[0].legend(loc="upper left", fontsize=6.5, frameon=False)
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

    # Estado geral
    risk = report.get("risk") or {}
    items = [i for i in risk.get("items", []) if "error" not in i]
    lv = risk.get("level", 0)
    top = max(items, key=lambda i: i.get("level", 0), default=None)
    y -= 4 * mm
    box_h = 15 * mm
    c.setFillColor(colors.HexColor(LEVEL_BG[lv]))
    c.setStrokeColor(colors.HexColor(LEVEL_COLOR.get(lv, "#2e7d32")))
    c.setLineWidth(1.6)
    c.roundRect(M, y - box_h, W - 2 * M, box_h, 3 * mm, stroke=1, fill=1)
    c.setFillColor(colors.HexColor(LEVEL_COLOR.get(lv, "#2e7d32")))
    c.roundRect(M, y - box_h, 3 * mm, box_h, 1.5 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor(LEVEL_FG[lv]))
    c.setFont("DVB", 12.5)
    title = ("Sem aviso meteorológico IPMA nas próximas 72 h" if not lv else
             f"Nível {LEVEL_NAME[lv]} nas próximas 72 h · {SHORT.get(top['metric'], top['metric'])}")
    c.drawString(M + 4 * mm, y - 6.5 * mm, title)
    c.setFont("DV", 8.5)
    c.setFillColor(colors.HexColor("#222222"))
    if top and lv:
        w = top.get("worst") or {}
        lk = top.get("likely") or {}
        f = lambda v: params.fmt(top["metric"], v).replace(".", ",")
        line = (f"Mais provável: {f(lk.get('value'))} · mais gravoso: {f(w.get('value'))}"
                + (f" · início dentro de {top['onset']}" if top.get("onset") else ""))
    else:
        line = "Nenhum parâmetro atinge o nível Amarelo do IPMA com probabilidade relevante."
    c.drawString(M + 4 * mm, y - 11.5 * mm, line)
    y -= box_h + 5 * mm

    # Avisos IPMA em vigor (distrito de Leiria)
    warnings = [w for w in (report.get("warnings") or []) if _t(w["end"]) > now]
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Avisos IPMA · distrito de Leiria")
    c.setFont("DV", 8.5)
    y -= 4.8 * mm
    if not warnings:
        c.setFillColor(colors.HexColor("#333333"))
        c.drawString(M + 2 * mm, y, "Sem avisos em vigor ou previstos.")
        y -= 4.5 * mm
    for w in warnings[:5]:
        k = params.LEVELS.index(w["level"]) if w["level"] in params.LEVELS else 1
        c.setFillColor(colors.HexColor(LEVEL_COLOR[k]))
        c.setStrokeColor(colors.HexColor("#555555"))
        c.setLineWidth(.4)
        c.circle(M + 3.5 * mm, y + 1.1 * mm, 1.6 * mm, stroke=1, fill=1)
        c.setFillColor(colors.HexColor("#222222"))
        c.drawString(M + 6.5 * mm, y, f"{w['level']} · {w['phenomenon']} · "
                                      f"{_t(w['start']).astimezone(LISBON):%d/%m %Hh} → {_t(w['end']).astimezone(LISBON):%d/%m %Hh}")
        y -= 4.5 * mm
    y -= 2 * mm

    # Quadro dia a dia
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "Óbidos · dia a dia (valor mais provável e, entre parênteses, o mais gravoso)")
    y -= 3 * mm
    label_w = 44 * mm
    col_w = (W - 2 * M - label_w) / max(len(days), 1)
    row_h = 8.3 * mm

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

    rows = [
        ("Chuva no dia", lambda d: rng(d["rain_day"], "mm", "auto"), lambda d: 0),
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
            c.drawCentredString(x0 + col_w / 2, y - 4.4 * mm, main)
            if extra:
                c.setFont("DVB" if extra.startswith(("⚠", "Aviso", "IPMA")) else "DV", 7.2)
                c.setFillColor(colors.HexColor(LEVEL_TEXT[k] if k else WORST if ("até" in extra or "IPMA" in extra)
                                               else "#666666"))
                c.drawCentredString(x0 + col_w / 2, y - 7.6 * mm, extra)
        c.setStrokeColor(colors.HexColor("#dde3ea"))
        c.setLineWidth(.4)
        c.line(M, y - row_h, W - M, y - row_h)
        y -= row_h
    c.setFont("DV", 7)
    c.setFillColor(colors.HexColor("#555555"))
    y -= 3.6 * mm
    c.drawString(M, y, "Cor = nível mais alto entre o valor mais provável e o aviso IPMA do dia. ⚠ = o cenário mais gravoso "
                       "atinge um nível de aviso.")
    y -= 3.2 * mm
    c.drawString(M, y, "Limiares IPMA: rajada 70 / 91 / >130 km/h; chuva em 1 h 10 / 21 / >40 mm. Trovoada estimada pela "
                       "energia convectiva (CAPE) nos modelos.")
    y -= 4 * mm

    # Gráfico
    try:
        img = ImageReader(_chart(report, now))
        iw, ih = img.getSize()
        w = W - 2 * M
        h = w * ih / iw
        c.drawImage(img, M, y - h, w, h)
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
        rh = 5.3 * mm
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

    # Medidas
    c.setFont("DVB", 9.5)
    c.setFillColor(colors.HexColor(NAVY))
    c.drawString(M, y, "O que fazer")
    y -= 4.8 * mm
    c.setFont("DV", 8.5)
    c.setFillColor(colors.HexColor("#222222"))
    acts = [ADVICE[i["metric"]] for i in sorted(items, key=lambda i: -i.get("level", 0))
            if i.get("level") and i["metric"] in ADVICE]
    acts += [ADVICE["Agitação Marítima"]] if any("agita" in w["phenomenon"].lower() for w in warnings) and \
        ADVICE["Agitação Marítima"] not in acts else []
    for a in (acts or ["Sem medidas especiais: manter a vigilância habitual e acompanhar os avisos do IPMA."])[:3]:
        c.drawString(M + 2 * mm, y, "• " + a)
        y -= 4.2 * mm

    # Nowcast e rodapé
    now_items = (report.get("nowcast") or {}).get("items") or []
    if now_items:
        ok = sum(1 for i in now_items if i["status"] == "a verificar-se")
        y -= 1 * mm
        c.setFont("DV", 7.8)
        c.setFillColor(colors.HexColor("#333333"))
        c.drawString(M, y, f"Verificação (nowcast, últimas 6 h): {ok} de {len(now_items)} comparações nas estações IPMA "
                           "próximas estão dentro do previsto.")
    c.setFont("DV", 6.8)
    c.setFillColor(colors.HexColor("#666666"))
    c.drawString(M, 10 * mm, "Fontes: IPMA (avisos e observações) e Open-Meteo (ECMWF, GFS, ICON, Météo-France e ensembles).")
    c.drawString(M, 6.5 * mm, "Documento de apoio à decisão: os avisos oficiais são os do IPMA.")
    c.drawRightString(W - M, 6.5 * mm, "meteo-oeste-smpc-obidos.streamlit.app")
    c.showPage()
    c.save()
    return buf.getvalue()
