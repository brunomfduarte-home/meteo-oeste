"""Componentes visuais do painel: resumo de risco, meteogramas, eventos passados e comunicados."""
from datetime import datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st

import events
from smpc_meteo import ICONS, LEVELS, LIMITS, LISBON, dt, local

COLORS = {0: "#2e9d5b", 1: "#f2c200", 2: "#f07f13", 3: "#d7263d"}
SOFT = {0: "rgba(46,157,91,.12)", 1: "rgba(242,194,0,.16)", 2: "rgba(240,127,19,.18)", 3: "rgba(215,38,61,.18)"}
NAMES = {0: "Sem risco relevante", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
MODEL_COLORS = {"ECMWF": "#1f6fd1", "GFS": "#c0392b", "ICON": "#16a085", "Météo-France": "#8e44ad"}
WARN_URL = "https://www.ipma.pt/pt/otempo/prev-sam/"

CSS = """
<style>
.block-container {padding-top: 1.2rem; max-width: 1300px;}
.hero {border-radius: 14px; padding: 16px 20px; margin: 4px 0 14px 0; border-left: 8px solid var(--c);
       background: var(--bg);}
.hero h2 {margin: 0 0 4px 0; font-size: 1.45rem;}
.hero p {margin: 2px 0; opacity: .9;}
.card {border-radius: 12px; padding: 14px 16px; border: 1px solid rgba(128,128,128,.25);
       border-top: 6px solid var(--c); background: var(--bg); height: 100%;}
.card h4 {margin: 0 0 6px 0; font-size: 1.05rem;}
.badge {display: inline-block; border-radius: 999px; padding: 2px 10px; font-weight: 600; font-size: .8rem;
        background: var(--c); color: #111;}
.kv {display: flex; justify-content: space-between; gap: 8px; font-size: .9rem; margin: 3px 0;}
.kv b {font-weight: 600;}
.bar {height: 8px; border-radius: 4px; background: rgba(128,128,128,.25); overflow: hidden; margin: 2px 0 6px 0;}
.bar > div {height: 100%; background: var(--c);}
.small {font-size: .8rem; opacity: .8;}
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
        lines.append(f"<b>{top['metric']}</b>" + (f" · a partir de {top['onset']}" if top.get("onset") else "") +
                     (f" · probabilidade ≥{LEVELS[lv]}: <b>{p:.0%}</b>" if p is not None else "") +
                     f" · concordância <b>{top['agreement']['grade']}</b>")
        if top.get("worst"):
            lines.append(f"Cenário mais gravoso: <b>{top['worst']['value']:g} {top['unit']}</b> "
                         f"({LEVELS[top['worst']['level']]}) · mais provável: "
                         f"{top['likely']['value']:g} {top['unit']} ({LEVELS[top['likely']['level']]})")
        comp = (events.compare(risk).get(top["metric"]) or [None])[0]
        if comp:
            lines.append("Referência histórica: " + events.phrase(comp))
    else:
        lines.append("Nenhum parâmetro com critério IPMA atinge Amarelo com probabilidade relevante.")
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


def cards(report):
    items = (report.get("risk") or {}).get("items", [])
    cols = st.columns(len(items) or 1)
    for col, item in zip(cols, items):
        with col:
            if "error" in item:
                st.warning(f"{item['metric']}: avaliação indisponível.")
                continue
            lv, u = item["level"], item["unit"]
            p = item.get("probability")
            bars = ""
            for k in (1, 2, 3):
                v = _p(p, k)
                if v is None:
                    continue
                bars += (f"<div class='kv'><span>≥ {LEVELS[k]}</span><b>{v:.0%}</b></div>"
                         f"<div class='bar' style='--c:{COLORS[k]}'><div style='width:{v*100:.0f}%'></div></div>")
            if not bars:
                bars = "<div class='small'>Sem ensembles para este parâmetro: avaliação pelos modelos determinísticos.</div>"
            lk, wr = item.get("likely"), item.get("worst")
            body = ""
            if lk:
                body += (f"<div class='kv'><span>Mais provável</span><b>{lk['value']:g} {u} · "
                         f"{LEVELS[lk['level']]}</b></div>" +
                         (f"<div class='small'>pico ~{local(lk['t'])}</div>" if lk["value"] > 0 else ""))
            if wr:
                body += (f"<div class='kv'><span>Mais gravoso</span><b style='color:{COLORS[wr['level']]}'>"
                         f"{wr['value']:g} {u} · {LEVELS[wr['level']]}</b></div>"
                         f"<div class='small'>{wr['source']}</div>")
            a = item["agreement"]
            tgt = LEVELS[a["target"]]
            if not a["agree"]:
                who = f"Todas as fontes abaixo de {tgt}."
            elif not a["disagree"]:
                who = f"Todas as fontes indicam {tgt} ou superior."
            else:
                who = f"Indicam ≥ {tgt}: {', '.join(a['agree'])} · abaixo: {', '.join(a['disagree'])}"
            body += (f"<div class='kv' style='margin-top:6px'><span>Concordância</span><b>{a['grade']}</b></div>"
                     f"<div class='small'>{who}</div>")
            if item.get("nowcast"):
                body += f"<div class='small' style='margin-top:4px'>📡 {item['nowcast']}</div>"
            lim = LIMITS[item["metric"]]
            html(f"<div class='card' style='--c:{COLORS[lv]};--bg:{SOFT[lv] if lv else 'transparent'}'>"
                 f"<h4>{item['metric']} <span class='badge' style='--c:{COLORS[lv]}'>{NAMES[lv] if lv else 'Sem risco'}</span></h4>"
                 f"<div class='small'>Limiares IPMA: {lim[1]} / {lim[2]} / {lim[3]} {lim[0]}"
                 + (f" · início {item['onset']}" if item.get("onset") else "") + "</div>"
                 f"{bars}{body}</div>")


# ---------------------------------------------------------------- meteogramas

def _frame(mg, horizon):
    times = pd.to_datetime(mg["times"], utc=True).tz_convert(LISBON).tz_localize(None)
    now = pd.Timestamp(dt(mg["now"])).tz_convert(LISBON).tz_localize(None)
    keep = (times >= now - pd.Timedelta(hours=24)) & (times <= now + pd.Timedelta(hours=horizon))
    return times, now, keep


def meteogram(report, metric, horizon):
    mg = report.get("meteogram")
    if not mg:
        st.info("Meteograma indisponível nesta análise.")
        return
    times, now, keep = _frame(mg, horizon)
    unit, yellow, orange, red = LIMITS[metric]
    rows = []
    band = (mg.get("ensemble") or {}).get(metric)
    if band:
        for i, t in enumerate(times):
            if keep[i] and band["p10"][i] is not None:
                rows.append({"t": t, "p10": band["p10"][i], "p50": band["p50"][i], "p90": band["p90"][i],
                             "max": band["max"][i]})
    ens = pd.DataFrame(rows)
    det = pd.DataFrame([{"t": t, "Modelo": name, "v": series[metric][i]}
                        for name, series in mg.get("deterministic", {}).items()
                        if not (metric == "Chuva 1h" and name == "ECMWF")
                        for i, t in enumerate(times) if keep[i] and series[metric][i] is not None])
    obs = pd.DataFrame()
    hist = ((report.get("observed") or {}).get("history") or {})
    if hist.get("rows") and metric.startswith("Chuva"):
        h = pd.DataFrame(hist["rows"])
        h["t"] = pd.to_datetime(h["t"], utc=True).dt.tz_convert(LISBON).dt.tz_localize(None)
        h = h.sort_values("t")
        h["v"] = h["rain"] if metric == "Chuva 1h" else h["rain"].rolling(6, min_periods=6).sum()
        obs = h.dropna(subset=["v"])[["t", "v"]]
        obs["Fonte"] = f"Observado · {hist['station']}"
    peak = max([x for x in ([ens["max"].max()] if not ens.empty else []) +
                ([det["v"].max()] if not det.empty else []) +
                ([obs["v"].max()] if not obs.empty else []) if pd.notna(x)] or [0])
    near = [(k, lim) for k, lim in ((1, yellow), (2, orange), (3, red)) if peak >= 0.7 * lim]
    top_y = max([peak] + [lim for _, lim in near]) * 1.15 or 1
    yscale = alt.Scale(domain=[0, top_y], nice=False)
    layers = []
    x = alt.X("t:T", title=None, axis=alt.Axis(format="%d/%m %Hh", labelAngle=0, tickCount=8))
    if not ens.empty:
        layers.append(alt.Chart(ens).mark_area(opacity=.22, color="#4a90d9").encode(
            x=x, y=alt.Y("p10:Q", title=unit, scale=yscale), y2="p90:Q",
            tooltip=[alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("p10:Q", title="p10"),
                     alt.Tooltip("p50:Q", title="mediana"), alt.Tooltip("p90:Q", title="p90"),
                     alt.Tooltip("max:Q", title="máximo")]))
        layers.append(alt.Chart(ens).mark_line(color="#1f4e99", strokeWidth=3).encode(x=x, y="p50:Q"))
        layers.append(alt.Chart(ens).mark_line(color="#d7263d", strokeDash=[5, 4], strokeWidth=1.6).encode(x=x, y="max:Q"))
    if not det.empty:
        layers.append(alt.Chart(det).mark_line(strokeWidth=1.4, opacity=.9).encode(
            x=x, y=alt.Y("v:Q", title=unit, scale=yscale),
            color=alt.Color("Modelo:N", scale=alt.Scale(domain=list(MODEL_COLORS), range=list(MODEL_COLORS.values())),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["Modelo:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("v:Q", title=unit)]))
    if not obs.empty:
        layers.append(alt.Chart(obs).mark_bar(color="#555", opacity=.7, width=4).encode(
            x=x, y="v:Q", tooltip=["Fonte:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("v:Q", title=unit)]))
    # limiares IPMA só quando a previsão se aproxima (≥ 70 % do limiar)
    for k, lim in near:
        rule = pd.DataFrame({"y": [lim], "label": [f"{LEVELS[k]} {lim} {unit}"]})
        layers.append(alt.Chart(rule).mark_rule(color=COLORS[k], strokeWidth=2).encode(y=alt.Y("y:Q", scale=yscale)))
        layers.append(alt.Chart(rule).mark_text(align="left", dx=4, dy=-7, color=COLORS[k], fontWeight="bold").encode(
            x=alt.value(0), y=alt.Y("y:Q", scale=yscale), text="label:N"))
    layers.append(alt.Chart(pd.DataFrame({"t": [now]})).mark_rule(color="#888", strokeDash=[2, 2]).encode(x="t:T"))
    if not layers:
        st.info("Sem dados para este parâmetro.")
        return
    st.altair_chart(alt.layer(*layers).properties(height=280).interactive(bind_y=False), width="stretch", height=300)
    legend = "Faixa azul: 80 % dos membros dos ensembles · linha azul: mais provável (mediana) · tracejado vermelho: membro mais gravoso"
    if not obs.empty:
        legend += f" · barras cinzentas: observado em {hist['station']}"
    if not near:
        legend += f" · limiar Amarelo ({yellow} {unit}) longe da previsão, não desenhado"
    st.caption(legend)


def probability_chart(report, metric, horizon):
    mg = report.get("meteogram") or {}
    probs = mg.get("probability") or {}
    if not probs:
        return
    times, now, keep = _frame(mg, horizon)
    rows = []
    for i, t in enumerate(times):
        if not keep[i] or t < now:
            continue
        vals = [p[metric][i] for p in probs.values() if p.get(metric) and p[metric][i] is not None]
        if not vals:
            continue
        for k in (1, 2, 3):
            rows.append({"t": t, "Nível": f"≥ {LEVELS[k]}", "p": sum(v[k - 1] for v in vals) / len(vals)})
    df = pd.DataFrame(rows)
    if df.empty or df["p"].max() < 0.05:
        st.caption("Probabilidade de atingir o limiar Amarelo inferior a 5 % em todo o período.")
        return
    chart = alt.Chart(df).mark_area(opacity=.55, interpolate="monotone").encode(
        x=alt.X("t:T", title=None, axis=alt.Axis(format="%d/%m %Hh", labelAngle=0)),
        y=alt.Y("p:Q", title="Probabilidade", axis=alt.Axis(format="%", tickCount=4), scale=alt.Scale(domain=[0, 1]),
                stack=None),
        color=alt.Color("Nível:N", scale=alt.Scale(domain=[f"≥ {LEVELS[k]}" for k in (1, 2, 3)],
                                                   range=[COLORS[1], COLORS[2], COLORS[3]]),
                        legend=alt.Legend(orient="bottom", title=None)),
        tooltip=["Nível:N", alt.Tooltip("t:T", format="%d/%m %H:%M"), alt.Tooltip("p:Q", format=".0%")])
    st.altair_chart(chart.properties(height=160), width="stretch", height=200)


def meteograms(report):
    options = {"72 h": 72, "7 dias": 168}
    pick = (st.segmented_control("Horizonte", list(options), default="72 h", key="horizon")
            if hasattr(st, "segmented_control") else st.radio("Horizonte", list(options), horizontal=True))
    horizon = options.get(pick or "72 h", 72)
    for metric in LIMITS:
        st.markdown(f"#### {metric}")
        meteogram(report, metric, horizon)
        if metric != "Chuva 1h":
            probability_chart(report, metric, horizon)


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
                                "Previsão (mais gravoso)": f"{item['worst']['value']:g} {item['unit']}",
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
    html(f"<span class='chip' style='border-color:#f2c200'>👀 Vigilância reforçada desde {local(w['since'])} · "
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
    lv = LEVELS.index(summary["max_level"])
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
