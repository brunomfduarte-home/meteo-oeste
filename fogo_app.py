"""Perigo de Incêndio Rural · SMPC Óbidos — painel de pirometeorologia (Streamlit).

Lê fogo.json do ramo `fogo-data` (calculado de hora a hora pelo GitHub Actions).
"""
import base64
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

import pirometeo as pm

UTC = timezone.utc
REPO = "brunomfduarte-home/meteo-oeste"
DATA_URL = f"https://raw.githubusercontent.com/{REPO}/fogo-data/fogo.json"
QUEIMAS_URL = f"https://raw.githubusercontent.com/{REPO}/queimas-data/queimas.json"
ICNF_QQ = "https://fogos.icnf.pt:8443/queimasqueimadas/"
METEO_URL = "https://meteo-oeste-smpc-obidos.streamlit.app/"
IPMA_URL = "https://www.ipma.pt/pt/riscoincendio/rcm.pt/"
ASSETS = Path(__file__).with_name("assets")
MAX_AGE = timedelta(hours=3)
MODEL_COLORS = {"ECMWF": "#1f5aa6", "GFS": "#c0392b", "ICON": "#2e8b57", "Météo-France": "#8e44ad"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

st.set_page_config(page_title="Perigo de Incêndio Rural · SMPC Óbidos",
                   page_icon=str(ASSETS / "logo_smpc.png") if (ASSETS / "logo_smpc.png").exists() else "🔥",
                   layout="wide")
st.markdown("""<style>
.block-container {padding-top: 1.2rem; max-width: 1300px;}
.hero {border-radius: 14px; padding: 16px 20px; margin: 4px 0 14px 0; border-left: 10px solid var(--c);
       background: color-mix(in srgb, var(--c) 12%, transparent);}
.hero h2 {margin: 0 0 4px 0; font-size: 1.45rem;}
.hero p {margin: 2px 0;}
.card {border-radius: 12px; padding: 12px 14px; border: 1px solid rgba(128,128,128,.25); margin-bottom: 10px;
       border-top: 7px solid var(--c); height: 100%;}
.card h4 {margin: 0 0 6px 0; font-size: 1.02rem;}
.card .big {font-size: 1.6rem; font-weight: 700; line-height: 1.1;}
.pill {display: inline-block; border-radius: 999px; padding: 2px 10px; font-weight: 600; font-size: .8rem;
       background: var(--c); color: var(--t); margin: 2px 4px 2px 0;}
.small {font-size: .85rem; opacity: .85;}
.st-key-pdf_fogo button {background:#0d2c54 !important; color:#fff !important; border:0 !important;
       font-weight:600 !important; padding:.7rem 1rem !important;}
</style>""", unsafe_allow_html=True)


def pill(name, color, text_color=None):
    t = text_color or ("#1f1f1f" if color in ("#f6d21b", "#f07f13") else "#fff")
    return f"<span class='pill' style='--c:{color};--t:{t}'>{name}</span>"


def fwi_pill(k):
    return pill(pm.CLASS_NAMES[k], pm.CLASS_COLORS[k], pm.TEXT_ON[k]) if k is not None else "—"


def rcm_pill(r):
    return pill(pm.RCM_NAMES[r], pm.RCM_COLORS[r]) if r else "<span class='small'>sem dado IPMA</span>"


def g(v, unit="", nd=0):
    if v is None:
        return "—"
    return f"{v:.{nd}f}".replace(".", ",") + (f" {unit}" if unit else "")


def day_label(iso, i):
    d = datetime.fromisoformat(iso).date()
    name = "Hoje" if i == 0 else "Amanhã" if i == 1 else DIAS[d.weekday()].capitalize()
    return f"{name} {d:%d/%m}"


def local(iso):
    from smpc_meteo import local as _l
    return _l(iso)


@st.cache_data(ttl=120, show_spinner=False)
def read():
    import os
    if os.getenv("SMPC_FOGO_FILE"):  # testes locais
        return json.loads(Path(os.environ["SMPC_FOGO_FILE"]).read_text(encoding="utf-8"))
    with urlopen(Request(DATA_URL, headers={"User-Agent": "SMPC-Obidos-fogo-app"}), timeout=20) as r:
        return json.load(r)


@st.cache_data(ttl=120, show_spinner=False)
def read_queimas():
    import os
    if os.getenv("SMPC_QUEIMAS_FILE"):
        return json.loads(Path(os.environ["SMPC_QUEIMAS_FILE"]).read_text(encoding="utf-8"))
    try:
        with urlopen(Request(QUEIMAS_URL, headers={"User-Agent": "SMPC-Obidos-fogo-app"}), timeout=20) as r:
            return json.load(r)
    except Exception:  # noqa: BLE001
        return None


@st.cache_resource
def last_good():
    return {}


@st.cache_data(show_spinner="A preparar o relatório…", max_entries=4)
def pdf(payload):
    import fogo_report
    return fogo_report.build_pdf(json.loads(payload))


# ---------- cabeçalho ----------
logos = [p for p in (ASSETS / "logo_smpc.png", ASSETS / "logo_municipio.png") if p.exists()]
imgs = "".join(f"<img src='data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}' "
               "style='height:64px;width:auto' alt=''>" for p in logos)
st.markdown("<div style='display:flex;align-items:center;gap:22px;flex-wrap:wrap;margin:3.4rem 0 .4rem 0'>"
            f"{imgs}<div><div style='font-size:2rem;font-weight:700;line-height:1.1'>Perigo de Incêndio Rural</div>"
            "<div style='font-size:1rem;opacity:.75'>Pirometeorologia · Serviço Municipal de Proteção Civil de Óbidos"
            "</div></div></div>", unsafe_allow_html=True)
st.caption("Apoio à decisão · FWI calculado com vários modelos e ensembles, RCM oficial do IPMA, observações IPMA · "
           "hora de Portugal continental")

report = None
for attempt in range(2):
    try:
        report = read()
        last_good()["r"] = report
        break
    except Exception:  # noqa: BLE001
        if attempt == 0:
            time.sleep(1.5)
report = report or last_good().get("r")
if not report:
    st.error("⛔ SEM DADOS · Não foi possível ler a análise. Consulte o perigo de incêndio no IPMA.")
    st.link_button("Abrir perigo de incêndio IPMA", IPMA_URL)
    st.stop()
age = datetime.now(UTC) - datetime.fromisoformat(report["generatedAt"])
if age > timedelta(hours=6):
    st.error(f"⛔ SEM DADOS · Última análise: {local(report['generatedAt'])} (mais de 6 h). Consulte o IPMA.")
    st.link_button("Abrir perigo de incêndio IPMA", IPMA_URL)
    st.stop()

daily = report.get("daily") or []
clima = report.get("clima")

try:
    st.download_button("Relatório executivo (PDF) · 3 dias + 7 dias", data=pdf(json.dumps(report)),
                       file_name=f"perigo-incendio-obidos-{report['today']}.pdf", mime="application/pdf",
                       key="pdf_fogo", type="primary", icon=":material/picture_as_pdf:", use_container_width=True)
except Exception as error:  # noqa: BLE001
    st.caption(f"Relatório PDF indisponível ({type(error).__name__}).")

meta = f"Análise: {local(report['generatedAt'])}"
if age > MAX_AGE:
    st.warning(f"Análise atrasada ({meta}). Confirme no IPMA.")
issues = report.get("issues") or {}
if issues:
    meta += " · sem dados: " + ", ".join(issues)
st.caption(meta + f" · [RCM/PIR IPMA]({IPMA_URL}) · [Meteorologia]({METEO_URL})")

# ---------- estado geral ----------
if daily:
    d0 = daily[0]
    top = max(daily[:3], key=lambda d: max(d.get("rcm") or 0, (d.get("classe") or 0) + 1))
    rcm_now = d0.get("rcm")
    color = pm.RCM_COLORS.get(rcm_now) or pm.CLASS_COLORS[d0.get("classe") or 0]
    headline = (f"Perigo IPMA hoje: {pm.RCM_NAMES[rcm_now]}" if rcm_now else
                f"FWI hoje: {pm.CLASS_NAMES[d0['classe']]}")
    extra = []
    if top.get("rcm") and top["rcm"] >= 4:
        extra.append(f"⚠️ {day_label(top['date'], daily.index(top))}: IPMA {pm.RCM_NAMES[top['rcm']]} — "
                     "proibidas queimas e queimadas.")
    if any(d.get("extremo") for d in daily[:3]):
        extra.append("🔥 Dia(s) de meteorologia extrema nos próximos 3 dias (DSR ≥ percentil 90 local).")
    st.markdown(
        f"<div class='hero' style='--c:{color}'><h2>{headline}</h2>"
        f"<p>FWI provável {g(d0['fwi'], nd=1)} ({pm.CLASS_NAMES[d0['classe']]}) · até {g(d0['fwi_worst'], nd=1)} "
        f"no cenário mais gravoso · humidade mínima {g(d0.get('hmin'), '%')} · rajada até {g(d0.get('gmax'), 'km/h')}</p>"
        + "".join(f"<p><b>{x}</b></p>" for x in extra)
        + f"<p class='small'>{pm.USO_FOGO.get(rcm_now or 1)}</p></div>", unsafe_allow_html=True)

tabs = st.tabs(["📋 Resumo 3 dias", "🔥 Índices FWI e consequências", "📈 Meteograma 72 h", "🎲 Ensembles",
                "🗺️ Mapa RCM Oeste", "🌡️ Observado", "🪵 Queimas e queimadas", "📚 Método e referências"])

# ---------- resumo ----------
with tabs[0]:
    cols = st.columns(3)
    for i, d in enumerate(daily[:3]):
        with cols[i]:
            k = d["classe"]
            pct = f" · P{d['fwi_pct']} local" if d.get("fwi_pct") is not None else ""
            st.markdown(
                f"<div class='card' style='--c:{pm.RCM_COLORS.get(d.get('rcm')) or pm.CLASS_COLORS[k]}'>"
                f"<h4>{day_label(d['date'], i)}</h4>"
                f"<div>IPMA (oficial): {rcm_pill(d.get('rcm'))}</div>"
                f"<div class='big'>FWI {g(d['fwi'], nd=1)}</div>"
                f"<div>{fwi_pill(k)} <span class='small'>até {g(d['fwi_worst'], nd=1)} "
                f"({pm.CLASS_NAMES[d['classe_worst']]}){pct}</span></div>"
                f"<p class='small'>🌡️ máx. {g(d.get('tmax'), '°C')} · 💧 HR mín. {g(d.get('hmin'), '%')} · "
                f"💨 vento {g(d.get('wmax'), 'km/h')}, rajada {g(d.get('gmax'), 'km/h')}<br>"
                f"Combustível fino morto: <b>{g(d.get('mfino'), '%', 1)}</b> · secura {(d.get('secura') or '—').lower()}<br>"
                f"Tipologia provável: {d.get('tipologia') or '—'}<br>"
                f"Haines {g(d.get('haines'))} · regra 30-30-30: {g(d.get('rule30'))}/3 · confiança {d['confianca']}<br>"
                f"Potencial de dimensão (Fernandes 2019): <b>{d.get('dimensao') or '—'}</b> "
                f"(gravoso {d.get('dimensao_worst') or '—'})"
                + (f"<br>FWI oficial IPMA (estações {d['ipma_fwi'].get('estacoes')}): <b>{g(d['ipma_fwi'].get('fwi'), nd=1)}</b>"
                   if d.get("ipma_fwi") else "")
                + ("<br><b>🔥 Dia extremo: DSR ≥ P90 local</b>" if d.get("extremo") else "")
                + f"</p><p class='small'><b>Uso do fogo:</b> {pm.USO_FOGO.get(d.get('rcm') or (4 if k >= 3 else 1))}</p>"
                "</div>", unsafe_allow_html=True)
    st.subheader("Antevisão a 7 dias")
    rows = []
    for i, d in enumerate(daily):
        rows.append({"Dia": day_label(d["date"], i), "IPMA": pm.RCM_NAMES.get(d.get("rcm"), "—"),
                     "FWI provável": d["fwi"], "FWI gravoso": d["fwi_worst"],
                     "Classe": pm.CLASS_NAMES[d["classe"]], "P local": d.get("fwi_pct"),
                     "Dimensão potencial": d.get("dimensao"), "Comb. fino morto (%)": d.get("mfino"),
                     "Secura": d.get("secura"), "T máx (°C)": d.get("tmax"),
                     "HR mín (%)": d.get("hmin"), "Rajada (km/h)": d.get("gmax"), "Haines": d.get("haines"),
                     "Confiança": d["confianca"]})
    df = pd.DataFrame(rows)

    def paint(col):
        out = []
        for v in col:
            if col.name == "Classe" and v in pm.CLASS_NAMES:
                k = pm.CLASS_NAMES.index(v)
                out.append(f"background-color:{pm.CLASS_COLORS[k]};color:{pm.TEXT_ON[k]}")
            elif col.name == "IPMA" and v in pm.RCM_NAMES.values():
                k = [n for n, x in pm.RCM_NAMES.items() if x == v][0]
                out.append(f"background-color:{pm.RCM_COLORS[k]};color:{'#1f1f1f' if k in (2, 3) else '#fff'}")
            else:
                out.append("")
        return out
    st.dataframe(df.style.apply(paint).format(precision=1, na_rep="—"), hide_index=True, use_container_width=True)

# ---------- índices ----------
with tabs[1]:
    st.caption("O que cada índice traduz na prática. Classes de interpretação do sistema canadiano; FWI com as "
               "classes do IPMA.")
    pick = st.radio("Dia", [day_label(d["date"], i) for i, d in enumerate(daily[:3])], horizontal=True,
                    key="dia_idx")
    d = daily[[day_label(x["date"], i) for i, x in enumerate(daily[:3])].index(pick)]
    official = d.get("ipma_fwi") or {}
    if official:
        st.caption(f"Valores oficiais do IPMA nas estações próximas ({official.get('estacoes')}) entre parênteses.")
    else:
        st.caption("Valores do IPMA por estação indisponíveis nesta análise: mostra-se o cálculo multimodelo (mediana).")
    for key in ("ffmc", "dmc", "dc", "isi", "bui", "fwi"):
        c = pm.COMPONENTS[key]
        info = pm.component(key, d.get(key))
        if not info:
            continue
        off = f" (IPMA {g(official.get(key), nd=1)})" if official.get(key) is not None else ""
        st.markdown(
            f"<div class='card' style='--c:{info['cor']}'><h4>{c['nome']} — {g(d.get(key), nd=1)}{off} "
            f"{pill(info['nome'], info['cor'])}</h4><div class='small'>{c['traduz']}</div>"
            f"<div><b>Na prática:</b> {info['efeito']}</div></div>", unsafe_allow_html=True)
    h = d.get("haines")
    ht = pm.haines_text(h)
    if ht:
        st.markdown(f"<div class='card' style='--c:#555'><h4>Índice de Haines (850–700 hPa) — {h} · {ht[0]}</h4>"
                    f"<div>{ht[1]}</div></div>", unsafe_allow_html=True)
    m = d.get("mfino")
    sc = pm.secura(m)
    if sc:
        st.markdown(f"<div class='card' style='--c:{sc['cor']}'><h4>Humidade do combustível fino morto — "
                    f"{g(m, '%', 1)} {pill('Secura ' + sc['nome'].lower(), sc['cor'])}</h4>"
                    "<div class='small'>Derivada do FFMC. Classes da AEO (ANEPC): &gt;18 % baixa · 11–18 % moderada · "
                    "8–11 % elevada · &lt;8 % muito elevada. É o que controla a probabilidade de ignição.</div>"
                    f"<div><b>Tipologia provável:</b> {d.get('tipologia')}</div></div>", unsafe_allow_html=True)
    if clima:
        st.info(f"Climatologia local (ERA5-Land {clima['years'][0]}–{clima['years'][1]}, 15 mai–31 out): "
                f"FWI P90 = {g(clima['fwi']['p90'], nd=1)}, P95 = {g(clima['fwi']['p95'], nd=1)} · "
                f"DSR P90 = {g(clima['dsr']['p90'], nd=1)}. DSR do dia: {g(d.get('dsr'), nd=1)}"
                + (f" (P{d['dsr_pct']})." if d.get("dsr_pct") is not None else "."))
    st.subheader("Evolução dos códigos de humidade (30 dias + previsão)")
    trend = []
    for name, m in (report.get("models") or {}).items():
        for r in m["days"]:
            for key in ("ffmc", "dmc", "dc", "fwi"):
                if r.get(key) is not None:
                    trend.append({"Data": r["date"], "Modelo": name, "Índice": key.upper(), "Valor": r[key]})
    if trend:
        tdf = pd.DataFrame(trend)
        tdf["Data"] = pd.to_datetime(tdf["Data"])
        today = pd.Timestamp(report["today"])
        names = {"FFMC": "FFMC · ignição", "DMC": "DMC · manta morta", "DC": "DC · seca profunda / rescaldo",
                 "FWI": "FWI · intensidade"}
        for idx, title in names.items():
            sub = tdf[tdf["Índice"] == idx]
            if sub.empty:
                continue
            base = alt.Chart(sub).mark_line().encode(
                x=alt.X("Data:T", title=None, axis=alt.Axis(format="%d/%m")), y=alt.Y("Valor:Q", title=title),
                color=alt.Color("Modelo:N", scale=alt.Scale(domain=list(MODEL_COLORS),
                                                            range=list(MODEL_COLORS.values()))),
                tooltip=["Data:T", "Modelo", alt.Tooltip("Valor:Q", format=".1f")])
            rule = alt.Chart(pd.DataFrame({"t": [today]})).mark_rule(strokeDash=[4, 4], color="#555").encode(x="t:T")
            st.altair_chart(alt.layer(base, rule).properties(height=150), use_container_width=True)
        st.caption("Linha tracejada: hoje. À esquerda, os modelos reconstroem os últimos 30 dias; à direita, previsão.")

# ---------- meteograma ----------
with tabs[2]:
    hz = report.get("hourly") or {}
    rows = []
    for name, s in (hz.get("models") or {}).items():
        for i, t in enumerate(hz["times"]):
            rows.append({"t": pd.Timestamp(t).tz_convert("Europe/Lisbon"), "Modelo": name,
                         "Temperatura (°C)": s["t"][i], "Humidade relativa (%)": s["h"][i],
                         "Vento médio (km/h)": s["w"][i], "Rajada (km/h)": s["g"][i]})
    if rows:
        mdf = pd.DataFrame(rows)
        st.caption("Linhas a tracejado: regra 30-30-30 (T ≥ 30 °C, HR ≤ 30 %, vento ≥ 30 km/h). "
                   "Banda verde: mediana dos modelos (mais provável); linha vermelha: valor mais gravoso.")
        for col, thr, low in (("Temperatura (°C)", 30, False), ("Humidade relativa (%)", 30, True),
                              ("Vento médio (km/h)", 30, False), ("Rajada (km/h)", 60, False)):
            agg = mdf.groupby("t")[col].agg(["median", "min", "max"]).reset_index()
            agg["gravoso"] = agg["min"] if low else agg["max"]
            lines = alt.Chart(mdf).mark_line(opacity=.45, strokeWidth=1).encode(
                x=alt.X("t:T", title=None, axis=alt.Axis(format="%d/%m %Hh", labelAngle=0)), y=alt.Y(f"{col}:Q", title=col),
                color=alt.Color("Modelo:N", scale=alt.Scale(domain=list(MODEL_COLORS), range=list(MODEL_COLORS.values()))),
                tooltip=["t:T", "Modelo", alt.Tooltip(f"{col}:Q", format=".0f")])
            med = alt.Chart(agg).mark_line(color="#2e9e4f", strokeWidth=3).encode(x="t:T", y="median:Q")
            worst = alt.Chart(agg).mark_line(color="#d7263d", strokeWidth=2).encode(x="t:T", y="gravoso:Q")
            ref = alt.Chart(pd.DataFrame({"y": [thr]})).mark_rule(strokeDash=[6, 4], color="#d7263d").encode(y="y:Q")
            st.altair_chart(alt.layer(lines, med, worst, ref).properties(height=190), use_container_width=True)

# ---------- ensembles ----------
with tabs[3]:
    ens = report.get("ensemble") or {}
    if not ens:
        st.info("Sem dados dos ensembles nesta análise.")
    else:
        prow = []
        for i, d in enumerate(daily):
            for k, p in (d.get("prob") or {}).items():
                prow.append({"Dia": day_label(d["date"], i), "ordem": i, "Classe": f"≥ {k}", "Probabilidade": p})
        if prow:
            pdf_ = pd.DataFrame(prow)
            order = [f"≥ {pm.CLASS_NAMES[k]}" for k in range(2, 6)]
            st.altair_chart(alt.Chart(pdf_).mark_bar().encode(
                x=alt.X("Dia:N", sort=alt.SortField("ordem"), title=None),
                y=alt.Y("Probabilidade:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
                color=alt.Color("Classe:N", scale=alt.Scale(domain=order, range=pm.CLASS_COLORS[2:6])),
                xOffset=alt.XOffset("Classe:N", sort=order),
                tooltip=["Dia", "Classe", alt.Tooltip("Probabilidade:Q", format=".0%")]).properties(height=280),
                use_container_width=True)
        st.dataframe(pd.DataFrame([{"Ensemble": n, "Dia": day, "Membros": v["n"], "FWI mediana": v["p50"],
                                    "FWI P90": v["p90"]} for n, e in ens.items() for day, v in e.items()]),
                     hide_index=True, use_container_width=True)
        st.caption("Probabilidade de o FWI atingir cada classe, média de ECMWF ENS (51 membros) e NOAA GEFS (31).")

# ---------- mapa ----------
with tabs[4]:
    rcm = [x for x in report.get("rcm") or [] if x.get("concelhos")]
    if not rcm:
        st.info("RCM do IPMA indisponível nesta análise.")
    else:
        sel = st.radio("Dia", [f"{datetime.fromisoformat(x['date']):%d/%m}" for x in rcm], horizontal=True, key="map_day")
        day = rcm[[f"{datetime.fromisoformat(x['date']):%d/%m}" for x in rcm].index(sel)]
        geo = json.loads((Path(__file__).with_name("data") / "regiao.geojson").read_text(encoding="utf-8"))
        by_name = {v["nome"]: v["rcm"] for v in day["concelhos"].values()}
        feats = []
        for f in geo["features"]:
            p = f["properties"]
            if p.get("tipo") != "concelho":
                continue
            r = by_name.get(p["nome"])
            hexc = pm.RCM_COLORS.get(r, "#999999").lstrip("#")
            rgb = [int(hexc[i:i + 2], 16) for i in (0, 2, 4)]
            feats.append({**f, "properties": {**p, "fill": rgb + [140], "line": rgb + [255],
                                              "txt": f"{p['nome']}: {pm.RCM_NAMES.get(r, '—')}",
                                              "w": 3 if p.get("obidos") else 1}})
        obs = report.get("observed") or []
        layers = [pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, pickable=True,
                            stroked=True, filled=True, get_fill_color="properties.fill",
                            get_line_color="properties.line", line_width_min_pixels=2)]
        if obs:
            layers.append(pdk.Layer("ScatterplotLayer", pd.DataFrame([{
                "lon": o["lon"], "lat": o["lat"],
                "txt": f"{o['name']}: {g(o.get('temp'), '°C', 1)}, HR {g(o.get('humidity'), '%')}, vento {g(o.get('wind'), 'km/h')}"}
                for o in obs]), get_position="[lon, lat]", get_radius=6, radius_units="'pixels'",
                get_fill_color=[13, 44, 84, 230], pickable=True))
        st.pydeck_chart(pdk.Deck(layers=layers, map_style="https://tiles.openfreemap.org/styles/liberty",
                                 initial_view_state=pdk.ViewState(latitude=39.25, longitude=-9.15, zoom=8.3),
                                 tooltip={"text": "{txt}"}), use_container_width=True)
        st.markdown(" ".join(pill(n, pm.RCM_COLORS[k]) for k, n in pm.RCM_NAMES.items()), unsafe_allow_html=True)
        st.caption(f"RCM/PIR do IPMA, previsão para {day['date']} (corrida {day.get('run')}). Pontos: estações IPMA.")

# ---------- observado ----------
with tabs[5]:
    obs = report.get("observed") or []
    if obs:
        st.dataframe(pd.DataFrame([{
            "Estação": o["name"], "km": o["km"], "Litoral": "sim" if o["coastal"] else "não", "Hora": local(o["t"]),
            "T (°C)": o.get("temp"), "HR (%)": o.get("humidity"), "Vento (km/h)": o.get("wind"),
            "Direção": o.get("dir"), "HR mín 24 h": o.get("hmin24"), "T máx 24 h": o.get("tmax24"),
            "Vento máx 24 h": o.get("wmax24"), "Regra 30 (0–3)": o.get("rule30")} for o in obs]),
            hide_index=True, use_container_width=True)
        st.caption("Observações horárias da rede IPMA num raio de 75 km. A API aberta do IPMA não publica rajadas.")
    else:
        st.info("Sem observações nesta análise.")

# ---------- queimas ----------
with tabs[6]:
    st.markdown("**Condicionantes ao uso do fogo em Óbidos (perigo IPMA)**")
    for i, d in enumerate(daily[:3]):
        r = d.get("rcm")
        st.markdown(f"{day_label(d['date'], i)}: {rcm_pill(r)} {pm.USO_FOGO.get(r or 1)}", unsafe_allow_html=True)
    st.caption("Resumo do DL 82/2021 na redação atual. Em Situação de Alerta decretada pelo Governo prevalecem as "
               "medidas aí definidas.")
    q = read_queimas()
    st.subheader("Pedidos de queimas e queimadas · Óbidos (ICNF)")
    if not q:
        st.info("Pedidos ainda não disponíveis (recolha a cada 15 min a partir da plataforma do ICNF).")
    else:
        st.caption(f"Atualizado: {local(q['gerado_em'])} · {q['fonte']} · {q['nota']} · "
                   f"[Abrir plataforma ICNF]({ICNF_QQ})")
        res = q.get("resumo") or {}
        ph, pp = res.get("pendentes_hoje") or {}, res.get("pendentes_proximos") or {}
        tot = q.get("totais") or {}
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Pendentes hoje", (ph.get("queimas") or 0) + (ph.get("queimadas") or 0))
        c2.metric("Pendentes próximos dias", (pp.get("queimas") or 0) + (pp.get("queimadas") or 0))
        c3.metric("Pedidos agendados (hoje em diante)", sum(v["total"] for v in (q.get("proximos") or {}).values()))
        c4.metric(f"Pedidos em {(q.get('ano') or {}).get('ano', '')}", (q.get("ano") or {}).get("total", 0))
        rcm_by_day = {d["date"]: d.get("rcm") for d in daily}
        rows_p = []
        for d_, v in (q.get("proximos") or {}).items():
            r_ = rcm_by_day.get(d_)
            proib = (r_ or 0) >= 4 or (v.get("rcm_max") or 0) >= 4
            rows_p.append({"Dia": d_, "Pedidos": v["total"],
                           "Estados": ", ".join(f"{k}: {n}" for k, n in v["estado"].items()),
                           "Freguesias": ", ".join(f"{k} ({n})" for k, n in v["freguesia"].items()),
                           "Perigo IPMA previsto": pm.RCM_NAMES.get(r_, "—"),
                           "RCM no pedido": v.get("rcm_max"),
                           "Situação": "⛔ Dia com queimas PROIBIDAS" if proib else "Permitido com autorização/comunicação"})
        if rows_p:
            st.markdown("**Pedidos para hoje e dias seguintes**")
            st.dataframe(pd.DataFrame(rows_p), hide_index=True, use_container_width=True)
            if any(r_["Situação"].startswith("⛔") for r_ in rows_p):
                st.error("Há pedidos para dias com perigo Muito elevado ou Máximo: as queimas estão proibidas. "
                         "Verificar e contactar os requerentes pela plataforma do ICNF.")
        else:
            st.success("Sem pedidos agendados para hoje ou dias seguintes.")
        last = q.get("ultimos_30d") or {}
        if last:
            hist_rows = [{"Dia": pd.Timestamp(d_), "Estado": k, "Pedidos": n}
                         for d_, v in last.items() for k, n in v["estado"].items()]
            st.markdown("**Últimos 30 dias**")
            order = ["Autorizado / reúne condições", "Pendente", "Não autorizado", "Problema na data", "Outro"]
            st.altair_chart(alt.Chart(pd.DataFrame(hist_rows)).mark_bar().encode(
                x=alt.X("Dia:T", title=None, axis=alt.Axis(format="%d/%m")), y=alt.Y("Pedidos:Q", title="Pedidos"),
                color=alt.Color("Estado:N", scale=alt.Scale(domain=order,
                                range=["#2e9e4f", "#f6d21b", "#d7263d", "#f07f13", "#999999"])),
                tooltip=["Dia:T", "Estado", "Pedidos"]).properties(height=220), use_container_width=True)
        ano = q.get("ano") or {}
        if ano.get("total"):
            ca, cb = st.columns(2)
            ca.markdown("**Estados no ano**")
            ca.dataframe(pd.DataFrame([{"Estado": k, "Pedidos": v} for k, v in ano["estados"].items()]),
                         hide_index=True, use_container_width=True)
            cb.markdown("**Motivos mais frequentes**")
            cb.dataframe(pd.DataFrame([{"Motivo": k, "Pedidos": v} for k, v in ano["motivos"].items()]),
                         hide_index=True, use_container_width=True)
        if q.get("issues"):
            st.caption("Listas com falha nesta recolha: " + ", ".join(q["issues"]))

# ---------- método ----------
with tabs[7]:
    st.markdown(f"""
**Cálculo do FWI.** Sistema canadiano (Van Wagner, 1987), como o IPMA: temperatura, humidade e vento às 12 UTC e
chuva das 24 h anteriores. Cada modelo (ECMWF, GFS, ICON, Météo-France) reconstrói 92 dias para estabilizar os
códigos de humidade (DMC e DC) e prevê 7 dias. Ensembles ECMWF ENS e NOAA GEFS dão a probabilidade de cada classe.

**Valores oficiais do IPMA por estação.** O IPMA calcula o FWI e todos os componentes nas estações
(previsões a 24, 48, 72 e 96 h). Quando esses ficheiros estão acessíveis, o painel mostra-os ao lado do cálculo
multimodelo. O acesso completo aos produtos de fogos rurais faz-se pela plataforma Multisites do IPMA para o SGIFR.

**Oficial vs. apoio.** O RCM/PIR do IPMA é o perigo oficial, que define as condicionantes legais. Junta o FWI à
perigosidade estrutural do território. O FWI multimodelo aqui calculado serve para antecipar e medir a incerteza.

**Leitura de analista.**
- **{pm.REF_FERNANDES}.** Com FWI ≥ 27,6, um incêndio tende a passar de 1 ha; ≥ 43,5 de 10 ha; ≥ 50,9 de 100 ha;
  ≥ 56,3 de 500 ha; ≥ 58,3 de 1000 ha.
- **{pm.REF_CALHEIROS}.** Nos concelhos do litoral e com mais floresta, como Óbidos, os grandes incêndios ocorrem
  com meteorologia mais extrema. Por isso o painel compara o DSR do dia com a climatologia local.
- **Benali et al. (2023), ESSD 15:3791 — PT-FireSprd**, base de dados da progressão de 80 grandes incêndios
  (2015–2021), útil para estudos de caso e formação.
- **Análise Estratégica Operacional (AEO) do Comando Nacional da ANEPC** — o painel usa a mesma linguagem: secura
  do combustível fino morto (a partir do FFMC), tipologia (vento, topográfico, convectivo) e leitura operacional.
  A velocidade de propagação, a intensidade (Byram) e o tamanho potencial da AEO vêm da plataforma PyroCast
  (VOST Portugal, ISA, UTAD, IPMA), de acesso reservado.
- **Índice de Haines** (instabilidade e secura entre 850 e 700 hPa) e **regra 30-30-30** como sinais de
  comportamento extremo.
""")
