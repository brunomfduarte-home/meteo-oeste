"""Relatório técnico (2 páginas A4): períodos críticos, efeitos expectáveis, cenário mais provável e pior cenário,
concordância dos modelos e comparação com o observado (nowcast)."""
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
    def __init__(self, c, report, now, title):
        self.c, self.report, self.now = c, report, now
        self.W, self.H = A4
        self.M = 13 * mm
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

    def section(self, s):
        self.y -= 1.5 * mm
        self.text(self.M, self.y, s, 10, True, NAVY)
        self.y -= 4.3 * mm

    def para(self, s, size=7.8, lead=3.4 * mm, x=None, w=None, bold=False, color="#1f1f1f"):
        x = x if x is not None else self.M
        w = w or (self.W - self.M - x)
        for ln in simpleSplit(s, "DVB" if bold else "DV", size, w):
            self.text(x, self.y, ln, size, bold, color)
            self.y -= lead

    def table(self, widths, rows, size=7.2, lead=3.05 * mm, fills=None, head=True, aligns=None):
        """rows: listas de texto; fills: {(r, c): (fundo, texto)}."""
        c, M = self.c, self.M
        pad = 1.3 * mm
        for ri, row in enumerate(rows):
            bold_row = head and ri == 0
            cells = [simpleSplit(str(v), "DVB" if bold_row or ci == 0 else "DV", size, widths[ci] - 2 * pad)
                     for ci, v in enumerate(row)]
            h = max(len(x) for x in cells) * lead + 2 * pad - 0.4 * mm
            x = M
            for ci, (lines, w) in enumerate(zip(cells, widths)):
                bg, fg = ("#0d2c54", "#ffffff") if bold_row else (fills or {}).get((ri, ci), ("#ffffff" if ci else "#f1f4f8", "#1f1f1f"))
                c.setFillColor(colors.HexColor(bg))
                c.setStrokeColor(colors.HexColor("#cfd6e0"))
                c.setLineWidth(.35)
                c.rect(x, self.y - h, w, h, stroke=1, fill=1)
                yy = self.y - pad - size * 0.3 * mm
                al = (aligns or {}).get(ci, "left" if ci == 0 else "center")
                for ln in lines:
                    xx = x + pad if al == "left" else x + w / 2
                    self.text(xx, yy, ln, size, bold_row or ci == 0, fg, al)
                    yy -= lead
                x += w
            self.y -= h
        self.y -= 2 * mm

    def footer(self, page, pages):
        c, W, M = self.c, self.W, self.M
        self.text(M, 6.5 * mm, "Fontes: IPMA (avisos e observações) · Open-Meteo (ECMWF, GFS, ICON, Météo-France, "
                  "ensembles ECMWF ENS e NOAA GEFS).", 6.4, False, "#666666")
        self.text(M, 3.5 * mm, "Apoio à decisão: os avisos oficiais são os do IPMA.", 6.4, False, "#666666")
        self.text(W - M, 3.5 * mm, f"Página {page}/{pages} · meteo-oeste-smpc-obidos.streamlit.app", 6.4, False,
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
    p = Page(c, report, now, "Relatório técnico · períodos críticos, cenários e nowcast")
    W, M = p.W, p.M

    # 1. Situação
    p.section("1. Situação e avisos")
    warns, stale = official_warnings(report)
    warns = [w for w in warns if _t(w["end"]) > now]
    if not warns:
        p.para("Sem avisos IPMA em vigor ou emitidos para o distrito de Leiria.")
    for w in warns[:4]:
        k = params.LEVELS.index(w["level"]) if w["level"] in params.LEVELS else 1
        c.setFillColor(colors.HexColor(LEVEL_COLOR[k]))
        c.circle(M + 1.6 * mm, p.y + 1 * mm, 1.5 * mm, stroke=0, fill=1)
        p.para(f"Aviso {w['level']} · {w['phenomenon']} · {when(w['start'])} → {when(w['end'])}. "
               f"{short((w.get('description') or '').strip())}", x=M + 5 * mm)
    if stale:
        p.para("IPMA indisponível nesta análise: últimos avisos conhecidos. Confirmar em ipma.pt.", color="#b03a2e")
    watch = report.get("watch") or {}
    if watch.get("active"):
        p.para("Vigilância reforçada (análise a cada 15 min): " + "; ".join(watch.get("reasons") or []) + ".",
               color="#444444")
    storm = report.get("storm") or {}
    if storm.get("agreement"):
        p.para("Depressões: " + storm["agreement"], color="#444444")

    # 2. Cenários
    p.section("2. Cenário mais provável e pior cenário · próximas 72 h")
    show = [i for i in items if i["metric"] in ("Rajada", "Vento médio", "Chuva 1h", "Chuva 6h", "Trovoada",
                                                 "Tempo Quente", "Tempo Frio", "Agitação Marítima", "Nevoeiro")]
    rows = [["Parâmetro", "Nível", "Prob. A / L / V", "Mais provável", "Pior cenário", "Membro extremo",
             "Concordância", "Início"]]
    fills = {}
    for i in show:
        pr = i.get("probability") or {}
        prob = " / ".join(f"{round(100 * (pr.get(k) or 0))}%" for k in ("1", "2", "3")) if pr else "—"
        lk, wr, ex = i.get("likely") or {}, i.get("worst") or {}, i.get("extreme") or {}
        unit = i.get("unit", "").replace("/1h", "/h").replace("/6h", "")
        nd = 1 if "Chuva" in i["metric"] else 0
        ag = i.get("agreement") or {}
        rows.append([
            params.SHORT.get(i["metric"], i["metric"]) if hasattr(params, "SHORT") else i["metric"],
            LV_NAME[i.get("level", 0)], prob,
            f"{n(lk.get('value'), nd, unit)}" + (f" · {when(lk.get('t'))}" if lk.get("t") else ""),
            f"{n(wr.get('value'), nd, unit)}" + (f" · {when(wr.get('t'))}" if wr.get("t") else "")
            + (f" ({wr['source'].split(' (')[0]})" if wr.get("source") else ""),
            n(ex.get("value"), nd, unit) if ex else "—",
            ag.get("grade", "—") if isinstance(ag, dict) else str(ag),
            i.get("onset") or "—"])
        lv = i.get("level", 0)
        fills[(len(rows) - 1, 1)] = (LV_FILL[lv], LV_TEXT[lv])
    p.table([27 * mm, 17 * mm, 22 * mm, 31 * mm, 39 * mm, 20 * mm, 18 * mm, W - 2 * M - 174 * mm], rows, fills=fills)
    p.para("Mais provável = mediana dos modelos e ensembles; pior cenário = o mais gravoso entre os modelos determinísticos "
           "e o percentil 90 dos ensembles; membro extremo = o membro mais gravoso dos 82 membros (ECMWF ENS e NOAA GEFS). "
           "Probabilidade = fração dos membros que atinge cada nível IPMA.", 6.6, 2.9 * mm, color="#555555")

    # 3. Períodos críticos e efeitos
    p.section("3. Períodos críticos e efeitos expectáveis · por dia")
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
    p.table([24 * mm, 46 * mm, 40 * mm, 18 * mm, W - 2 * M - 128 * mm], rows, fills=fills,
            aligns={4: "left"})
    act = [MEDIDAS[i["metric"]] for i in sorted(items, key=lambda i: -i.get("level", 0))
           if i.get("level") and i["metric"] in MEDIDAS][:3]
    p.para("Medidas propostas: " + ("; ".join(act) + "." if act else
           "sem medidas especiais; manter a vigilância e reavaliar a cada análise."), 7.8, bold=False)

    # 4. Modelos determinísticos
    p.section("4. O que diz cada modelo · máximo nas próximas 72 h")
    models = ["ECMWF", "GFS", "ICON", "Météo-France"]
    rows = [["Parâmetro"] + models + ["Ensembles P50", "Ensembles P90", "Concordância"]]
    for i in items:
        if i["metric"] not in ("Rajada", "Vento médio", "Chuva 1h", "Chuva 6h", "Tempo Quente", "Tempo Frio"):
            continue
        nd = 1 if "Chuva" in i["metric"] else 0
        det = i.get("deterministic") or {}
        vals = [n((det.get(m_) or {}).get("value") if isinstance(det.get(m_), dict) else det.get(m_), nd) for m_ in models]
        ag = i.get("agreement") or {}
        rows.append([{"Rajada": "Rajada máx. (km/h)", "Vento médio": "Vento médio (km/h)", "Chuva 1h": "Chuva 1 h (mm)",
                      "Chuva 6h": "Chuva 6 h (mm)", "Tempo Quente": "Temp. máxima (°C)",
                      "Tempo Frio": "Temp. mínima (°C)"}[i["metric"]]] + vals
                    + [n((i.get("likely") or {}).get("value"), nd),
                       n((i.get("worst") or {}).get("value"), nd) if "percentil" in ((i.get("worst") or {}).get("source") or "") else "—",
                       ag.get("grade", "—") if isinstance(ag, dict) else str(ag)])
    p.table([34 * mm, 19 * mm, 19 * mm, 19 * mm, 22 * mm, 23 * mm, 23 * mm, W - 2 * M - 159 * mm], rows)

    p.footer(1, 2)
    c.showPage()

    # ── Página 2 ──────────────────────────────────────────────────────────────────────────────────────────
    p = Page(c, report, now, "Relatório técnico · evolução, observado e modelos")

    # 5. Gráfico 72 h
    p.section("5. Evolução nas próximas 72 h · mais provável (verde) e pior cenário (vermelho)")
    try:
        img = ImageReader(_chart(report, now))
        iw, ih = img.getSize()
        w = W - 2 * M
        h = w * ih / iw
        if p.y - h > 14 * mm:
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
            fills[(len(rows) - 1, 5)] = ("#ffffff", col)
        p.table([46 * mm, 36 * mm, 20 * mm, 20 * mm, 18 * mm, 26 * mm, W - 2 * M - 166 * mm], rows, fills=fills)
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
    p.footer(2, 2)
    c.showPage()
    c.save()
    return buf.getvalue()
