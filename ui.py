"""Componentes visuais do painel: resumo de risco, quadro previsto vs observado, meteogramas, eventos
passados e histórico.

Cores fixas em todos os gráficos: verde = cenário mais provável, vermelho = cenário mais gravoso,
cinzento = observado; amarelo/laranja/vermelho nas linhas de limiar = níveis de aviso IPMA.
"""
from datetime import datetime, timedelta, timezone

UI_VERSION = 3  # aumentar quando o painel precisar de funções/estilos novos deste módulo

import altair as alt
import pandas as pd
import streamlit as st

import events
import params
from smpc_meteo import ICONS, LEVELS, LISBON, dt, local

COLORS = {0: "#2e9d5b", **params.WARN_COLORS}
SOFT = {0: "rgba(46,157,91,.12)", 1: "rgba(242,194,0,.16)", 2: "rgba(240,127,19,.18)", 3: "rgba(215,38,61,.18)"}
NAMES = {0: "Sem aviso meteorológico IPMA", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
LIKELY, WORST, OBS, BAND = "#1e8e3e", "#d7263d", "#212121", "#7fa7d6"
# modelos em cores que não se confundem com o verde (provável) nem com o vermelho (gravoso)
MODEL_COLORS = {"ECMWF": "#1f6fd1", "GFS": "#8e44ad", "ICON": "#a0522d", "Météo-France": "#0097a7",
                "MF-Wave": "#0097a7", "ECMWF WAM": "#1f6fd1", "GFS-Wave": "#8e44ad"}
WARN_URL = "https://www.ipma.pt/pt/otempo/prev-sam/"
L_BAND = "Intervalo provável (80 % dos membros)"
L_LIKELY = "Mais provável (mediana dos ensembles)"
L_LIKELY_DET = "Mais provável (mediana dos modelos)"
# eixo do tempo: 00h (com a data por baixo), 06h, 12h, 18h
HOUR_LABEL = ("hours(datum.value) == 0 ? timeFormat(datum.value, '%d/%m 00h') : "
              "hours(datum.value) == 12 ? '12h' : ''")


def day_lines(t0, t1):
    """Linhas verticais à meia-noite (hora local) a separar os dias."""
    days = pd.date_range(pd.Timestamp(t0).ceil("D"), pd.Timestamp(t1), freq="D")
    return alt.Chart(pd.DataFrame({"t": days})).mark_rule(color="#8a8a8a", strokeWidth=1, opacity=.55).encode(x="t:T")


def time_axis(t0, t1, title=None):
    """Eixo do tempo: marcas de 6 em 6 h, com texto às 00h (com a data) e às 12h (hora local)."""
    t = pd.Timestamp(t0).ceil("6h")
    values = []
    while t <= pd.Timestamp(t1):
        values.append(alt.DateTime(year=t.year, month=t.month, date=t.day, hours=t.hour))
        t += pd.Timedelta(hours=6)
    return alt.Axis(values=values, labelAngle=0, labelOverlap=True, labelFontSize=10, labelExpr=HOUR_LABEL,
                    title=title)
STATUS_ICON = {"a verificar-se": "✅", "acima do previsto": "🔺", "abaixo do previsto": "🔻"}

CSS = """
<style>
.block-container {padding-top: 1.2rem; max-width: 1300px;}
.hero {border-radius: 14px; padding: 16px 20px; margin: 4px 0 14px 0; border-left: 8px solid var(--c);
       background: var(--bg);}
.hero h2 {margin: 0 0 4px 0; font-size: 1.45rem;}
.hero p {margin: 2px 0; opacity: .9;}
.card {border-radius: 12px; padding: 14px 16px; border: 1px solid rgba(128,128,128,.25); margin-bottom: 12px;
       border-top: 6px solid var(--c); background: var(--bg); height: 100%;}
.card h4 {margin: 0 0 6px 0; font-size: 1.0rem;}
.badge {display: inline-block; border-radius: 999px; padding: 2px 10px; font-weight: 600; font-size: .78rem;
        background: var(--c); color: #111;}
.kv {display: flex; justify-content: space-between; gap: 8px; font-size: .9rem; margin: 3px 0;}
.kv b {font-weight: 600;}
.likely {color: #1e8e3e; font-weight: 600;}
.worst {color: #d7263d; font-weight: 600;}
.bar {height: 8px; border-radius: 4px; background: rgba(128,128,128,.25); overflow: hidden; margin: 2px 0 6px 0;}
.bar > div {height: 100%; background: var(--c);}
.small {font-size: .8rem; opacity: .8;}
.st-key-pdf_exec, .st-key-pdf_evento, .st-key-pdf_tecnico {margin: 0 !important;}
.st-key-pdf_exec button, .st-key-pdf_evento button, .st-key-pdf_tecnico button {
       color: #fff !important; height: 3.4rem !important; min-height: 3.4rem !important; padding: 0 1rem !important;
       border-radius: 10px !important; box-shadow: 0 2px 6px rgba(0,0,0,.18) !important;}
.st-key-pdf_exec button p, .st-key-pdf_evento button p, .st-key-pdf_tecnico button p {
       font-size: 1.02rem !important; font-weight: 700 !important; white-space: nowrap;}
.st-key-pdf_exec button {background: #0d2c54 !important; border-color: #0d2c54 !important;}
.st-key-pdf_exec button:hover {background: #16427a !important; border-color: #16427a !important;}
.st-key-pdf_evento button {background: #1e6b4f !important; border-color: #1e6b4f !important;}
.st-key-pdf_evento button:hover {background: #26855f !important; border-color: #26855f !important;}
.st-key-pdf_tecnico button {background: #d9650b !important; border-color: #d9650b !important;}
.st-key-pdf_tecnico button:hover {background: #ef7a1a !important; border-color: #ef7a1a !important;}
.chip {display: inline-block; border-radius: 8px; padding: 3px 9px; margin: 2px 4px 2px 0; font-size: .82rem;
       border: 1px solid rgba(128,128,128,.35);}
</style>
"""


def css():
    st.html(CSS) if hasattr(st, "html") else st.markdown(CSS, unsafe_allow_html=True)


def html(s):
    st.markdown(s, unsafe_allow_html=True)


def _p(prob, k):
    """Probabilidades guardadas em JSON têm chaves de texto."""
    if not prob:
        return None
    return prob.get(k, prob.get(str(k)))


def _fmt(item, v):
    return params.fmt(item["metric"], v) if item["metric"] in params.METRICS else f"{v:g} {item.get('unit', '')}"


def _label(item):
    return item.get("label") or (params.METRICS.get(item["metric"]) or {}).get("label") or item["metric"]


# ---------------------------------------------------------------- resumo

def hero(report):
    risk = report.get("risk") or {}
    items = [i for i in risk.get("items", []) if "error" not in i]
    lv = risk.get("level", 0)
    top = max(items, key=lambda i: (i["level"], (_p(i.get("probability"), max(i["level"], 1)) or 0)), default=None)
    title = f"{ICONS.get(LEVELS[lv], '🟢')} {NAMES[lv]} nas próximas 72 h"
    lines = []
    if top and lv:
        p = _p(top.get("probability"), lv)
        lines.append(f"<b>{_label(top)}</b>" + (f" · a partir de {top['onset']}" if top.get("onset") else "") +
                     (f" · probabilidade ≥{LEVELS[lv]}: <b>{p:.0%}</b>" if p is not None else "") +
                     f" · concordância <b>{top['agreement']['grade']}</b>")
        off = [w for w in top.get("official") or [] if dt(w["end"]) > datetime.now(timezone.utc)]
        if off:
            w0 = max(off, key=lambda w: LEVELS.index(w["level"]) if w["level"] in LEVELS else 0)
            lines.append(f"<b>Aviso IPMA {w0['level'].lower()} emitido</b> · {w0['phenomenon']} · "
                         f"{dt(w0['start']).astimezone(LISBON):%d/%m %Hh}–{dt(w0['end']).astimezone(LISBON):%d/%m %Hh}")
        thr = (params.METRICS.get(top["metric"]) or {}).get("thr")

        def lvl_txt(k):
            if k:
                return f"nível {LEVELS[k].lower()} pelo valor"
            return (f"abaixo do limiar amarelo de {_fmt(top, thr[0])}" if thr else "abaixo do limiar de aviso")
        if top.get("worst"):
            lines.append(f"<span class='worst'>🔴 Mais gravoso: {_fmt(top, top['worst']['value'])} "
                         f"({lvl_txt(top['worst']['level'])})</span> · <span class='likely'>🟢 Mais provável: "
                         f"{_fmt(top, top['likely']['value'])} ({lvl_txt(top['likely']['level'])})</span>")
        if off and not top["worst"]["level"] and top["metric"] == "Agitação Marítima":
            lines.append("<span class='small'>O aviso do IPMA tem em conta também o período da ondulação "
                         "(ondas longas, mais energéticas) e não só a altura: por isso pode haver aviso com alturas "
                         "abaixo do limiar.</span>")
        if (top.get("verification") or {}).get("text"):
            lines.append("Nowcast: " + top["verification"]["text"])
        comp = (events.compare(risk).get(top["metric"]) or [None])[0]
        if comp:
            lines.append("Referência histórica: " + events.phrase(comp))
    else:
        lines.append("Nenhum parâmetro dos avisos IPMA atinge Amarelo com probabilidade relevante.")
    html(f"<div class='hero' style='--c:{COLORS[lv]};--bg:{SOFT[lv]}'><h2>{title}</h2>" +
         "".join(f"<p>{x}</p>" for x in lines) + "</div>")


def official(report):
    warnings = report.get("warnings")
    now = datetime.now(timezone.utc)
    if warnings is None:
        st.warning("Avisos IPMA indisponíveis nesta execução: confirme diretamente no IPMA.")
        return []
    active = [w for w in warnings if dt(w["end"]) > now]
    if not active:
        html("<span class='chip'>IPMA · Leiria: sem avisos em vigor ou previstos</span>")
    for w in active:
        lv = LEVELS.index(w["level"])
        html(f"<span class='chip' style='border-color:{COLORS[lv]}'>{ICONS[w['level']]} IPMA · "
             f"{w['level']} · {w['phenomenon']} · {local(w['start'])} → {local(w['end'])}</span>")
    return active


def _card(item):
    if "error" in item:
        return f"<div class='card' style='--c:#999;--bg:transparent'><h4>{_label(item)}</h4>" \
               f"<div class='small'>Avaliação indisponível nesta análise.</div></div>"
    lv = item["level"]
    has_levels = item["metric"] in params.METRICS and params.has_levels(item["metric"])
    p = item.get("probability")
    bars = ""
    for k in (1, 2, 3):
        v = _p(p, k)
        if v is None:
            continue
        bars += (f"<div class='kv'><span>≥ {LEVELS[k]}</span><b>{v:.0%}</b></div>"
                 f"<div class='bar' style='--c:{COLORS[k]}'><div style='width:{v*100:.0f}%'></div></div>")
    if not bars and has_levels:
        bars = "<div class='small'>Sem ensembles para este parâmetro: avaliação pelos modelos determinísticos.</div>"
    lk, wr = item.get("likely"), item.get("worst")
    show_lv = has_levels and item.get("unit") != "nível"  # na trovoada o valor já é o nível
    LV_VAL = ["abaixo do limiar", "nível Amarelo", "nível Laranja", "nível Vermelho"]  # o que o valor atinge
    body = ""
    off = [w for w in item.get("official") or [] if dt(w["end"]) > datetime.now(timezone.utc)]
    if off:
        w0 = max(off, key=lambda w: LEVELS.index(w["level"]) if w["level"] in LEVELS else 0)
        body += (f"<div class='kv'><span>Aviso IPMA</span><b>{w0['level']} emitido</b></div>"
                 f"<div class='small'>{dt(w0['start']).astimezone(LISBON):%d/%m %Hh}–"
                 f"{dt(w0['end']).astimezone(LISBON):%d/%m %Hh}</div>")
    if lk:
        body += (f"<div class='kv'><span class='likely'>🟢 Mais provável</span><b class='likely'>{_fmt(item, lk['value'])}"
                 + (f" · {LV_VAL[lk['level']]}" if show_lv else "") + "</b></div>"
                 + (f"<div class='small'>pico ~{local(lk['t'])}</div>" if lk.get("t") and lk["value"] else ""))
    if wr:
        body += (f"<div class='kv'><span class='worst'>🔴 Mais gravoso</span><b class='worst'>{_fmt(item, wr['value'])}"
                 + (f" · {LV_VAL[wr['level']]}" if show_lv else "") + f"</b></div><div class='small'>{wr['source']}</div>")
    if has_levels:
        a = item["agreement"]
        tgt = LEVELS[a["target"]]
        if not a["agree"] and not a["disagree"]:
            who = "Sem fontes suficientes."
        elif not a["agree"]:
            who = f"Todos os modelos abaixo do limiar de {tgt}" + (" (o nível vem do aviso IPMA)." if off else ".")
        elif not a["disagree"]:
            who = f"Todas as fontes indicam {tgt} ou superior."
        else:
            who = f"Indicam ≥ {tgt}: {', '.join(a['agree'])} · abaixo: {', '.join(a['disagree'])}"
        body += (f"<div class='kv' style='margin-top:6px'><span>Concordância</span><b>{a['grade']}</b></div>"
                 f"<div class='small'>{who}</div>")
    if item.get("info"):
        body += f"<div class='small' style='margin-top:4px'>ℹ️ {item['info']}</div>"
    if item.get("nowcast"):
        body += f"<div class='small' style='margin-top:4px'>📡 {item['nowcast']}</div>"
    if item.get("verification"):
        body += f"<div class='small' style='margin-top:2px'>🔎 {item['verification']['text']}</div>"
    crit = item.get("criterion") or (params.METRICS.get(item["metric"]) or {}).get("crit", "")
    badge = (f"<span class='badge' style='--c:{COLORS[lv]}'>{NAMES[lv]}</span>"
             if has_levels else "<span class='badge' style='--c:#ccc'>informativo</span>")
    return (f"<div class='card' style='--c:{COLORS[lv] if has_levels else '#9e9e9e'};"
            f"--bg:{SOFT[lv] if lv else 'transparent'}'><h4>{_label(item)} {badge}</h4>"
            f"<div class='small'>IPMA: {crit}" + (f" · início {item['onset']}" if item.get("onset") else "") + "</div>"
            f"{bars}{body}</div>")


def cards(report, per_row=4):
    items = (report.get("risk") or {}).get("items", [])
    # parâmetros com risco primeiro, depois a ordem dos avisos IPMA
    order = list(params.METRICS)
    items = sorted(items, key=lambda i: (-i.get("level", 0), order.index(i["metric"]) if i["metric"] in order else 99))
    for row in range(0, len(items), per_row):
        cols = st.columns(per_row)
        for col, item in zip(cols, items[row:row + per_row]):
            with col:
                html(_card(item))


# ---------------------------------------------------------------- quadro previsto vs observado

def summary_table(report):
    """Quadro-resumo: previsto (72 h) e observado/nowcast lado a lado, por parâmetro."""
    items = [i for i in (report.get("risk") or {}).get("items", []) if "error" not in i]
    if not items:
        st.info("Avaliação indisponível nesta análise.")
        return
    now = report.get("nowcast") or {}
    missing = {m["metric"]: m for m in now.get("missing", [])}
    rows = []
    for i in items:
        has = i["metric"] in params.METRICS and params.has_levels(i["metric"])
        v = i.get("verification") or {}
        p1 = _p(i.get("probability"), 1)
        rows.append({
            "Parâmetro": _label(i),
            "Nível 72 h": (f"{ICONS.get(LEVELS[i['level']], '🟢')} {LEVELS[i['level']]}" if i["level"] else
                           "🟢 " + NAMES[0]) if has else "ℹ️ informativo",
            "🟢 Mais provável": _fmt(i, i["likely"]["value"]) if i.get("likely") else "—",
            "🔴 Mais gravoso": _fmt(i, i["worst"]["value"]) if i.get("worst") else "—",
            "Prob. ≥ Amarelo": f"{p1:.0%}" if p1 is not None else "—",
            "📡 Observado agora": i.get("nowcast") or (missing.get(i["metric"]) or {}).get("note", "—"),
            "🔎 Previsto vs observado (últimas 6 h)": v.get("text", "—"),
        })
    df = pd.DataFrame(rows)

    def style(col):
        if col.name == "🟢 Mais provável":
            return [f"color:{LIKELY};font-weight:600"] * len(col)
        if col.name == "🔴 Mais gravoso":
            return [f"color:{WORST};font-weight:600"] * len(col)
        return [""] * len(col)
    try:
        st.dataframe(df.style.apply(style), hide_index=True, width="stretch")
    except Exception:
        st.dataframe(df, hide_index=True, width="stretch")
    if now.get("items"):
        st.markdown(f"**Nowcast · as previsões estão a verificar-se?** · últimas {now.get('window_h', 6)} h · "
                    "cada estação comparada com a previsão dos modelos para o seu local")
        st.dataframe(pd.DataFrame([{
            "Estação": f"{'🌊 ' if c.get('coastal') else '🏞️ '}{c.get('station', now.get('station', ''))}"
                       + (f" ({c['km']} km)" if c.get("km") is not None else ""),
            "Variável": c["label"], "Observado": f"{c['observed']:g} {c['unit']}",
            "Previsto (mesmas horas)": f"{c['forecast']:g} {c['unit']}",
            "Diferença": f"{'+' if c['diff'] > 0 else ''}{c['diff']:g} {c['unit']}",
            "Estado": f"{STATUS_ICON.get(c['status'], '')} {c['status']}",
            "Dentro da dispersão dos modelos": {True: "sim", False: "não", None: "—"}[c["inside"]],
            "Modelo mais próximo do observado": c.get("closest") or "—",
            "Por modelo": " · ".join(f"{k} {x:g}" for k, x in sorted(c["models"].items())) or "—",
        } for c in sorted(now["items"], key=lambda c: (["wind", "rain", "temp"].index(c["field"]) if c.get("field") in ("wind", "rain", "temp") else 9, not c.get("coastal"), c.get("km") or 0))]),
            hide_index=True, width="stretch")
        st.caption("🌊 litoral · 🏞️ interior. Vento e temperatura: média horária; precipitação: soma. "
                   "«A verificar-se» = diferença dentro da tolerância (vento ±5 km/h ou 25 %, chuva ±2 mm ou 30 %, "
                   "temperatura ±1,5 °C). O previsto para horas passadas vem da corrida atual dos modelos.")
    else:
        st.caption("Nowcast indisponível nesta análise (sem observações IPMA recentes na estação de referência).")
    links = [m for m in now.get("missing", []) if m.get("link")]
    if links:
        cols = st.columns(len(links))
        for c, m in zip(cols, links):
            c.link_button(f"Confirmar {m['metric'].lower()}", m["link"])


# ---------------------------------------------------------------- antevisão a 7 dias

def week_table(report):
    """Antevisão a 7 dias: valor mais provável e mais gravoso por dia, com a confiança."""
    import report as report_pdf  # mesmo cálculo do relatório executivo
    days = report_pdf.daily(report, None, 7)
    if not days:
        st.caption("Antevisão indisponível nesta análise.")
        return
    warnings = report.get("warnings") or []

    def ipma_wind(day):
        lv = 0
        for w in warnings:
            if w["phenomenon"].strip().lower().startswith("vento"):
                a, b = dt(w["start"]).astimezone(LISBON).date(), dt(w["end"]).astimezone(LISBON).date()
                if a <= day <= b:
                    lv = max(lv, LEVELS.index(w["level"]) if w["level"] in LEVELS else 1)
        return lv

    def pair(p, unit, nd=0):
        lk, wr = p
        if lk is None:
            return "—"
        f = lambda v: f"{round(v, nd) if nd else round(v):g}".replace(".", ",")
        return f"{f(lk)} {unit}" + (f" (até {f(wr)})" if wr is not None and round(wr, nd) > round(lk, nd) else "")

    rows, levels = [], []
    for d in days:
        lv = max(params.level("Rajada", d["gust"][0]) if d["gust"][0] is not None else 0, ipma_wind(d["date"]))
        levels.append(lv)
        rows.append({
            "Dia": f"{d['label']} {d['date']:%d/%m}",
            "Chuva no dia": pair(d["rain_day"], "mm", 1 if (d["rain_day"][1] or 0) < 10 else 0),
            "Rajada máx.": pair(d["gust"], "km/h"),
            "Vento médio máx.": pair(d["wind"], "km/h"),
            "Temp. mín. / máx.": (f"{round(d['tmin'][0]):g} / {round(d['tmax'][0]):g} °C"
                                  if d["tmin"][0] is not None and d["tmax"][0] is not None else "—"),
            "Trovoada": {0: "—", 1: "possível"}.get(d["storm"], "provável"),
            "Confiança": {"alta": "🟢 alta", "média": "🟡 média", "baixa": "🔴 baixa"}[d["confidence"]],
        })
    df = pd.DataFrame(rows)

    def style(row):
        k = levels[row.name]
        bg = params.WARN_COLORS.get(k)  # cores dos avisos IPMA
        fg = "#ffffff" if k == 3 else "#111111"
        return [f"background-color:{bg};color:{fg};font-weight:700" if bg and c == "Rajada máx." else "" for c in row.index]
    try:
        st.dataframe(df.style.apply(style, axis=1), hide_index=True, width="stretch")
    except Exception:
        st.dataframe(df, hide_index=True, width="stretch")
    st.caption("Valor mais provável e, entre parênteses, o mais gravoso. Rajada a cor quando o valor mais provável ou o "
               "aviso IPMA desse dia atingem um nível de aviso. A confiança diminui com o prazo e com o desacordo entre "
               "os modelos.")


# ---------------------------------------------------------------- meteogramas

OBS_FIELD = {"Vento médio": ("wind", "raw", "vento médio"), "Rajada": ("wind", "raw", "vento médio, sem rajadas"),
             "Chuva 1h": ("rain", "raw", "chuva"), "Chuva 6h": ("rain", "sum6", "chuva em 6 h"),
             "Temperatura": ("temp", "raw", "temperatura")}
WORST_LINES = {"Temperatura": [("max", "Mais gravoso · calor (membro mais quente)"),
                               ("min", "Mais gravoso · frio (membro mais frio)")],
               "Visibilidade": [("min", "Mais gravoso (menor visibilidade de um membro)")]}


HOUR_PARAMS = [  # chave da série, nome, unidade, mais gravoso é o mínimo?, métrica IPMA para a cor
    ("Rajada", "Rajada", "km/h", False, "Rajada"),
    ("Vento médio", "Vento médio", "km/h", False, None),
    ("Chuva 1h", "Chuva em 1 h", "mm", False, "Chuva 1h"),
    ("Chuva 6h", "Chuva em 6 h", "mm", False, "Chuva 6h"),
    ("Temperatura", "Temperatura", "°C", None, None),
    ("CAPE", "Trovoada (energia CAPE)", "J/kg", False, None),
    ("Visibilidade", "Visibilidade", "m", True, None),
    ("Ondas", "Ondas (altura significativa)", "m", False, "Agitação Marítima"),
]


def _num(v, unit):
    if v is None:
        return "—"
    nd = 1 if unit in ("mm", "m", "°C") and unit != "m" or (unit == "m" and abs(v) < 100) else 0
    return f"{round(v, nd) if nd else round(v):g} {unit}".replace(".", ",")


def hour_summary(report, i):
    """Todos os parâmetros numa hora: mais provável (mediana dos ensembles ou dos modelos) e mais gravoso."""
    mg = report.get("meteogram") or {}
    det, ens = mg.get("deterministic") or {}, mg.get("ensemble") or {}
    rows = []
    for key, name, unit, low, metric in HOUR_PARAMS:
        b = ens.get(key) or {}
        models = [s[key][i] for n, s in det.items() if s.get(key) and s[key][i] is not None
                  and not (key == "Chuva 1h" and n == "ECMWF")]
        likely = (b.get("p50") or [None] * (i + 1))[i] if b.get("p50") else (
            float(pd.Series(models).median()) if models else None)
        if likely is None:
            continue
        if low is None:  # temperatura: intervalo provável
            lo = (b.get("p10") or [None] * (i + 1))[i] if b.get("p10") else (min(models) if models else None)
            hi = (b.get("p90") or [None] * (i + 1))[i] if b.get("p90") else (max(models) if models else None)
            worst = f"{_num(lo, '').strip()} a {_num(hi, unit)}" if lo is not None and hi is not None else "—"
        else:
            cands = models + [x for x in ((b.get("min" if low else "max") or [None] * (i + 1))[i],) if x is not None]
            worst = _num((min if low else max)(cands), unit) if cands else "—"
        lv = params.level(metric, likely) if metric else 0
        rows.append({"Parâmetro": name, "Mais provável": _num(likely, unit),
                     "Mais gravoso": worst, "Aviso": f"{ICONS.get(LEVELS[lv], '')} {LEVELS[lv]}" if lv else "—"})
    return rows


def _hour_panel(report, key, unit, i, lines, obs):
    """Quadro com os valores da hora escolhida no gráfico."""
    mg = report["meteogram"]
    t = pd.Timestamp(dt(mg["times"][i])).tz_convert(LISBON)
    dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    st.markdown(f"**🕐 {dias[t.weekday()].capitalize()} {t:%d/%m} às {t:%H}h** · valores desta hora")
    tl = t.tz_localize(None)
    here = []
    if not lines.empty:
        for _, r in lines[lines["t"] == tl].iterrows():
            here.append({"Série": r["Série"], "Valor": _num(r["v"], unit)})
    if not obs.empty:
        o = obs[obs["t"] == tl]
        if not o.empty:
            here.append({"Série": o["Série"].iloc[0], "Valor": _num(float(o["v"].iloc[0]), unit)})
    c1, c2 = st.columns([1, 1.4])
    with c1:
        st.caption("Neste gráfico")
        if here:
            st.dataframe(pd.DataFrame(here), hide_index=True, width="stretch")
        else:
            st.caption("Sem valores nesta hora.")
    with c2:
        st.caption("Todos os parâmetros nesta hora (Óbidos)")
        rows = hour_summary(report, i)
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _frame(mg, horizon):
    times = pd.to_datetime(mg["times"], utc=True).tz_convert(LISBON).tz_localize(None)
    now = pd.Timestamp(dt(mg["now"])).tz_convert(LISBON).tz_localize(None)
    keep = (times >= now - pd.Timedelta(hours=24)) & (times <= now + pd.Timedelta(hours=horizon))
    return times, now, keep


def meteogram(report, key, title, unit, linked, ref, horizon):
    mg = report.get("meteogram")
    if not mg:
        st.info("Meteograma indisponível nesta análise.")
        return
    times, now, keep = _frame(mg, horizon)
    band = (mg.get("ensemble") or {}).get(key) or {}
    worst_lines = WORST_LINES.get(key, [("max", "Mais gravoso (membro mais extremo)")])
    area, lines = [], []
    for i, t in enumerate(times):
        if not keep[i]:
            continue
        if band.get("p10") and band["p10"][i] is not None:
            area.append({"t": t, "lo": band["p10"][i], "hi": band["p90"][i], "Série": L_BAND})
            lines.append({"t": t, "v": band["p50"][i], "Série": L_LIKELY})
            for field, label in worst_lines:
                if (band.get(field) or [None] * len(times))[i] is not None:
                    lines.append({"t": t, "v": band[field][i], "Série": label})
        for name, series in (mg.get("deterministic") or {}).items():
            if key == "Chuva 1h" and name == "ECMWF":
                continue  # grelha horária interpolada
            vals = series.get(key)
            if vals and vals[i] is not None:
                lines.append({"t": t, "v": vals[i], "Série": name})
    if not area and lines:
        # sem ensembles (ex.: ondas): mais provável = mediana dos modelos, mais gravoso = modelo mais extremo
        by_t = {}
        for r in lines:
            by_t.setdefault(r["t"], []).append(r["v"])
        fn = min if key == "Visibilidade" else max
        worst_lines = [("det", "Mais gravoso (modelo mais extremo)")]
        for t, vs in by_t.items():
            if len(vs) >= 2:
                lines.append({"t": t, "v": float(pd.Series(vs).median()), "Série": L_LIKELY_DET})
                lines.append({"t": t, "v": fn(vs), "Série": worst_lines[0][1]})
    area, lines = pd.DataFrame(area), pd.DataFrame(lines)
    obs = pd.DataFrame()
    hist = (report.get("observed") or {}).get("history") or {}
    if key in OBS_FIELD and hist.get("rows"):
        field, how, what = OBS_FIELD[key]
        h = pd.DataFrame(hist["rows"])
        if field in h:
            h["t"] = pd.to_datetime(h["t"], utc=True).dt.tz_convert(LISBON).dt.tz_localize(None)
            h = h.sort_values("t")
            h["v"] = h[field] if how == "raw" else h[field].rolling(6, min_periods=6).sum()
            obs = h.dropna(subset=["v"])[["t", "v"]].copy()
            obs["Série"] = f"Observado · {hist['station']} ({what})"
    if area.empty and lines.empty and obs.empty:
        st.caption(f"{title}: sem dados nesta análise.")
        return
    st.markdown(f"#### {title}")
    vals = [x for df, cols in ((area, ["lo", "hi"]), (lines, ["v"]), (obs, ["v"])) if not df.empty
            for c in cols for x in df[c].dropna().tolist()]
    hi, lo = max(vals), min(vals)
    # limiares IPMA só quando a previsão se aproxima
    rules = []
    for metric in linked:
        P = params.METRICS[metric]
        for k, lim in zip((1, 2, 3), P["thr"]):
            near = (lo <= lim + 2) if P.get("down") else (hi >= (lim - 3 if P["unit"] == "°C" else 0.7 * lim))
            if near:
                prefix = {"Tempo Quente": "Tmax ", "Tempo Frio": "Tmin "}.get(metric, "")
                op = P.get("cmp", ("ge", "ge", "gt"))[k - 1]
                sym = ("<" if P.get("down") else ">") if op == "gt" else ""
                rules.append((lim, f"{prefix}{LEVELS[k]} {sym}{params.fmt(metric, lim)}", COLORS[k]))
    if ref and (lo <= ref[0] * 1.5 if key == "Visibilidade" else hi >= 0.5 * ref[0]):
        rules.append((ref[0], f"{ref[1]} ({ref[0]:g} {unit})", "#607d8b"))
    if key == "Temperatura":
        domain = [min([lo] + [r[0] for r in rules]) - 2, max([hi] + [r[0] for r in rules]) + 2]
    elif key == "Visibilidade":
        domain = [0, min(max(hi, 2000), 10000)]
    else:
        domain = [0, (max([hi] + [r[0] for r in rules]) * 1.15) or 1]
    yscale = alt.Scale(domain=domain, nice=False, clamp=True)
    # legenda única: mesma escala de cores para todas as camadas
    present = set(lines["Série"]) if not lines.empty else set()
    names = ([L_BAND] if not area.empty else []) + [n for n in (L_LIKELY, L_LIKELY_DET) if n in present]
    names += [l for _, l in worst_lines if not lines.empty and l in set(lines["Série"])]
    models = [n for n in (mg.get("deterministic") or {}) if not lines.empty and n in set(lines["Série"])]
    names += models + ([obs["Série"].iloc[0]] if not obs.empty else [])
    palette = {L_BAND: BAND, L_LIKELY: LIKELY, L_LIKELY_DET: LIKELY, **{l: WORST for _, l in worst_lines},
               **{m: MODEL_COLORS.get(m, "#455a64") for m in models}}
    if not obs.empty:
        palette[obs["Série"].iloc[0]] = OBS
    dashes = {n: ([7, 4] if n in {l for _, l in worst_lines} else [1, 3] if n in models else [1, 0]) for n in names}
    widths = {n: (3.4 if n in (L_LIKELY, L_LIKELY_DET) else 2.2 if n in {l for _, l in worst_lines} else 1.1) for n in names}
    color = alt.Color("Série:N", scale=alt.Scale(domain=names, range=[palette[n] for n in names]),
                      legend=alt.Legend(orient="bottom", title=None, columns=2, labelLimit=360, symbolType="stroke",
                                         symbolStrokeWidth=4, symbolSize=300, symbolOpacity=1, labelFontSize=12))
    t_all = pd.concat([df["t"] for df in (area, lines, obs) if not df.empty])
    x = alt.X("t:T", title=None, axis=time_axis(t_all.min(), t_all.max()))
    layers = []
    if not area.empty:
        layers.append(alt.Chart(area).mark_area(opacity=.3).encode(
            x=x, y=alt.Y("lo:Q", title=unit, scale=yscale), y2="hi:Q", color=color,
            tooltip=[alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("lo:Q", title="p10"),
                     alt.Tooltip("hi:Q", title="p90")]))
    if not lines.empty:
        layers.append(alt.Chart(lines).mark_line().encode(
            x=x, y=alt.Y("v:Q", title=unit, scale=yscale), color=color,
            strokeDash=alt.StrokeDash("Série:N", scale=alt.Scale(domain=names, range=[dashes[n] for n in names]),
                                      legend=None),
            strokeWidth=alt.StrokeWidth("Série:N", scale=alt.Scale(domain=names, range=[widths[n] for n in names]),
                                        legend=None),
            tooltip=["Série:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("v:Q", title=unit)]))
    if not obs.empty:
        mark = (alt.Chart(obs).mark_bar(opacity=.75, width=4) if key.startswith("Chuva")
                else alt.Chart(obs).mark_line(point=alt.OverlayMarkDef(size=28), strokeWidth=2))
        layers.append(mark.encode(x=x, y=alt.Y("v:Q", title=unit, scale=yscale), color=color,
                                  tooltip=["Série:N", alt.Tooltip("t:T", format="%d/%m %H:%M"),
                                           alt.Tooltip("v:Q", title=unit)]))
    for lim, text, c in rules:
        rule = pd.DataFrame({"y": [lim], "label": [text]})
        layers.append(alt.Chart(rule).mark_rule(color=c, strokeWidth=2).encode(y=alt.Y("y:Q", scale=yscale)))
        layers.append(alt.Chart(rule).mark_text(align="left", dx=4, dy=-7, color=c, fontWeight="bold").encode(
            x=alt.value(0), y=alt.Y("y:Q", scale=yscale), text="label:N"))
    layers.insert(0, day_lines(t_all.min(), t_all.max()))
    nowdf = pd.DataFrame({"t": [now], "label": ["agora"]})
    layers.append(alt.Chart(nowdf).mark_rule(color="#888", strokeDash=[2, 2]).encode(x="t:T"))
    layers.append(alt.Chart(nowdf).mark_text(dy=-6, dx=3, align="left", color="#888").encode(
        x="t:T", y=alt.value(10), text="label:N"))
    # tocar/clicar no gráfico: linha vertical na hora escolhida e quadro com os valores dessa hora
    idx = [i for i in range(len(times)) if keep[i]]
    hover = pd.DataFrame({"t": [times[i] for i in idx], "i": idx})
    if not lines.empty:
        wide = lines.pivot_table(index="t", columns="Série", values="v", aggfunc="first").reset_index()
        hover = hover.merge(wide, on="t", how="left")
    if not obs.empty:
        hover = hover.merge(obs[["t", "v"]].rename(columns={"v": "Observado"}), on="t", how="left")
    hover["Hora"] = hover["t"].dt.strftime("%d/%m %Hh")
    cols = [c for c in hover.columns if c not in ("t", "i", "Hora")]
    pick = alt.selection_point(name="hora", fields=["i"], nearest=True, on="click", empty=False, clear="dblclick")
    tips = [alt.Tooltip("Hora:N")] + [alt.Tooltip(f"{c}:Q", title=c, format=".1f") for c in cols]
    layers.append(alt.Chart(hover).mark_point(size=60).encode(
        x="t:T", y=alt.value(0), opacity=alt.value(0), tooltip=tips).add_params(pick))
    layers.append(alt.Chart(hover).mark_rule(color="#1f2937", strokeWidth=2).encode(x="t:T").transform_filter(pick))
    event = st.altair_chart(alt.layer(*layers).properties(height=280).interactive(bind_y=False), width="stretch",
                            height=330, on_select="rerun", selection_mode=["hora"], key=f"mg_{key}_{horizon}")
    try:
        chosen = (event.selection.get("hora") or []) if event else []
        if chosen and chosen[0].get("i") is not None:
            _hour_panel(report, key, unit, int(chosen[0]["i"]), lines, obs)
        else:
            st.caption("👆 Toque ou clique no gráfico para ver os valores dessa hora (duplo toque para limpar).")
    except Exception:
        pass
    note = ("À esquerda de «agora»: observado (cinzento) e previsto para as mesmas horas — se as linhas "
            "coincidem, a previsão está a verificar-se.") if not obs.empty else ""
    if key == "Rajada":
        note += " O IPMA não publica rajadas observadas: o observado é o vento médio, sempre inferior à rajada."
    if not rules and linked:
        note += " Limiares IPMA longe da previsão, não desenhados."
    if note:
        st.caption(note.strip())


def probability_chart(report, key, horizon):
    mg = report.get("meteogram") or {}
    probs = mg.get("probability") or {}
    if not probs:
        return
    times, now, keep = _frame(mg, horizon)
    rows = []
    for i, t in enumerate(times):
        if not keep[i] or t < now:
            continue
        vals = [p[key][i] for p in probs.values() if p.get(key) and p[key][i] is not None]
        if not vals:
            continue
        for k in (1, 2, 3):
            rows.append({"t": t, "Nível": f"≥ {LEVELS[k]}", "p": sum(v[k - 1] for v in vals) / len(vals)})
    df = pd.DataFrame(rows)
    if df.empty or df["p"].max() < 0.05:
        st.caption("Probabilidade de atingir o limiar Amarelo inferior a 5 % em todo o período.")
        return
    chart = alt.Chart(df).mark_area(opacity=.55, interpolate="monotone").encode(
        x=alt.X("t:T", title=None, axis=time_axis(df["t"].min(), df["t"].max())),
        y=alt.Y("p:Q", title="Probabilidade", axis=alt.Axis(format="%", tickCount=4), scale=alt.Scale(domain=[0, 1]),
                stack=None),
        color=alt.Color("Nível:N", scale=alt.Scale(domain=[f"≥ {LEVELS[k]}" for k in (1, 2, 3)],
                                                   range=[COLORS[1], COLORS[2], COLORS[3]]),
                        legend=alt.Legend(orient="bottom", title="Probabilidade de atingir o nível IPMA")),
        tooltip=["Nível:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("p:Q", format=".0%")])
    chart = alt.layer(day_lines(df["t"].min(), df["t"].max()), chart)
    st.altair_chart(chart.properties(height=150), width="stretch", height=200)


GROUPS = {"Vento": ["Rajada", "Vento médio"], "Precipitação e trovoada": ["Chuva 1h", "Chuva 6h", "CAPE"],
          "Temperatura, nevoeiro e neve": ["Temperatura", "Visibilidade", "Neve 24h"], "Mar": ["Ondas"]}


def meteograms(report):
    options = {"72 h": 72, "7 dias": 168}
    c1, c2 = st.columns([1, 2])
    with c1:
        pick = (st.segmented_control("Horizonte", list(options), default="72 h", key="horizon")
                if hasattr(st, "segmented_control") else st.radio("Horizonte", list(options), horizontal=True))
    with c2:
        groups = st.multiselect("Parâmetros", list(GROUPS), default=list(GROUPS), key="mg_groups")
    horizon = options.get(pick or "72 h", 72)
    html(f"<span class='chip' style='border-color:{LIKELY}'><b style='color:{LIKELY}'>━━</b> mais provável</span>"
         f"<span class='chip' style='border-color:{WORST}'><b style='color:{WORST}'>╍╍</b> mais gravoso</span>"
         f"<span class='chip'><b style='color:{BAND}'>██</b> 80 % dos membros</span>"
         f"<span class='chip'><b style='color:{OBS}'>●━</b> observado (nowcast)</span>"
         "<span class='chip'>┈┈ modelos determinísticos</span>")
    wanted = {k for g in groups for k in GROUPS[g]}
    for key, title, unit, var, transform, linked, ref in params.SERIES:
        if key not in wanted:
            continue
        meteogram(report, key, title, unit, linked, ref, horizon)
        if key in params.PROB_SERIES:
            probability_chart(report, key, horizon)


# ---------------------------------------------------------------- eventos passados

def past_events(report):
    catalog = events.load()
    comps = events.compare(report.get("risk"), catalog)
    st.caption("Valores de referência medidos em estações IPMA (p. ex. Cabo Carvoeiro, mais exposto do que o "
               "concelho). A comparação com a previsão para Óbidos é indicativa.")
    items = {i["metric"]: i for i in (report.get("risk") or {}).get("items", []) if "error" not in i}
    summary = []
    for metric, matches in comps.items():
        item = items.get(metric)
        if item and item.get("worst"):
            for mt in matches[:2]:
                summary.append({"Parâmetro": metric,
                                "Previsão (mais gravoso)": _fmt(item, item["worst"]["value"]),
                                "Evento": f"{mt['nome']} ({mt['inicio'][:7]})",
                                "Comparação": events.phrase(mt).split(": ", 1)[1]})
    if summary:
        st.dataframe(pd.DataFrame(summary), hide_index=True, width="stretch")
    for e in catalog:
        ref = e.get("referencia")
        head = f"{e['nome']} · {e['inicio']}" + (f" · {ref['valor']:g} {ref['unidade']} ({ref['estacao']})" if ref else "")
        with st.expander(head):
            if e.get("outros_valores"):
                st.write(e["outros_valores"])
            if e["consequencias_obidos"]:
                st.markdown("**Em Óbidos**")
                for c in e["consequencias_obidos"]:
                    st.markdown(f"- {c}")
            if e["consequencias_regiao"]:
                st.markdown("**Na região**")
                for c in e["consequencias_regiao"]:
                    st.markdown(f"- {c}")
            st.markdown("**Fontes:** " + " · ".join(f"[{f['titulo']}]({f['url']})" for f in e["fontes"]))
    st.caption("Para acrescentar ocorrências registadas pelo SMPC, edite events.json no repositório.")


def watch_banner(report):
    w = report.get("watch") or {}
    if not w.get("active"):
        html("<span class='chip'>🟢 Vigilância normal · análise de hora a hora</span>")
        return
    html(f"<span class='chip' style='border-color:#f6d21b'>👀 Vigilância reforçada desde {local(w['since'])} · "
         f"análise a cada {w['interval_min']} min</span>")
    st.caption("Motivos: " + " · ".join(w["reasons"]))


# ---------------------------------------------------------------- histórico de episódios

def episodes(read):
    try:
        index = read("episodios/index.json")
    except Exception:
        st.info("Ainda não há episódios arquivados. O arquivo começa automaticamente na próxima vigilância reforçada.")
        return
    if not index:
        st.info("Ainda não há episódios arquivados.")
        return
    labels = {f"{'🔴 ' if e['open'] else ''}{local(e['start'])} · {e['title']}": e["id"] for e in index}
    pick = st.selectbox("Episódio", list(labels), help="🔴 = episódio em curso")
    ep_id = labels[pick]
    try:
        summary = read(f"episodios/{ep_id}/resumo.json")
        records = read(f"episodios/{ep_id}/registos.json")
    except Exception:
        st.warning("Não foi possível ler este episódio.")
        return
    lv = LEVELS.index(summary["max_level"]) if summary.get("max_level") in LEVELS else 0  # arquivos antigos: «Sem sinal»
    html(f"<div class='hero' style='--c:{COLORS[lv]};--bg:{SOFT[lv]}'><h2>{summary['title']}</h2>"
         f"<p>{local(summary['start'])} → {local(summary['end'])} · {summary['records']} análises"
         f"{' · em curso' if summary.get('open') else ''}</p></div>")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Antecedência dos alertas**")
        rows = [{"Parâmetro": f["metric"], "Nível": f["level"], "Primeira previsão": local(f["at"]),
                 "Pico previsto": local(f["peak_forecast"]) if f.get("peak_forecast") else "—",
                 "Antecedência": f"{f['lead_hours']} h" if f.get("lead_hours") is not None else "—"}
                for f in summary["first_alerts"]]
        rows += [{"Parâmetro": f"{e.get('metric', '')} (pré-aviso)", "Nível": f"possível {e.get('level', '')}",
                  "Primeira previsão": local(e["at"]), "Pico previsto": "—", "Antecedência": "—"}
                 for e in summary["early_warnings"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch") if rows else st.caption("Sem alertas.")
        if summary["official"]:
            st.markdown("**Avisos IPMA**")
            for w in summary["official"]:
                st.markdown(f"- {ICONS.get(w['level'], '')} {w['level']} · {w['phenomenon']} · "
                            f"{local(w['start'])} → {local(w['end'])}")
    with c2:
        st.markdown("**Previsto vs. observado**")
        rows = []
        for v in summary["verification"]:
            o = v["observed"]
            rows.append({"Parâmetro": v["metric"], "Observado": f"{o['value']:g} ({o['station']}, {local(o['t'])})",
                         "Mais provável": v["likely"], "Mais gravoso": v["worst"],
                         "Modelos": ", ".join(f"{k} {x:g}" for k, x in (v["deterministic"] or {}).items())})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch") if rows else st.caption("Sem observações.")
        if any(v.get("note") for v in summary["verification"]):
            st.caption("Vento: o observado é vento médio (o IPMA não publica rajadas).")
    st.markdown("**Evolução da probabilidade ao longo do episódio**")
    prob_rows = []
    for r in records:
        for i in r["risk"]:
            p = i.get("probability") or {}
            for k in (1, 2, 3):
                v = p.get(str(k), p.get(k))
                if v is not None:
                    prob_rows.append({"t": r["t"], "Parâmetro": i["metric"], "Nível": f"≥ {LEVELS[k]}", "p": v})
    df = pd.DataFrame(prob_rows)
    if not df.empty:
        df["t"] = pd.to_datetime(df["t"], utc=True).dt.tz_convert(LISBON).dt.tz_localize(None)
        chart = alt.Chart(df).mark_line(point=True).encode(
            x=alt.X("t:T", title="Hora da análise", axis=alt.Axis(format="%d/%m %Hh", labelAngle=0)),
            y=alt.Y("p:Q", title="Probabilidade", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("Nível:N", scale=alt.Scale(domain=[f"≥ {LEVELS[k]}" for k in (1, 2, 3)],
                                                       range=[COLORS[1], COLORS[2], COLORS[3]]),
                            legend=alt.Legend(orient="bottom", title=None)),
            facet=alt.Facet("Parâmetro:N", columns=1, title=None),
            tooltip=["Parâmetro:N", "Nível:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("p:Q", format=".0%")])
        st.altair_chart(chart.properties(height=110), width="stretch")
    st.markdown("**Consequências registadas**")
    if summary.get("consequencias"):
        for c in summary["consequencias"]:
            st.markdown(f"- {c}")
    else:
        st.caption(f"Sem registo. Para acrescentar, edite episodios/{ep_id}/resumo.json no ramo meteo-arquivo "
                   "(campo «consequencias»); o arquivo mantém o que lá escrever.")
