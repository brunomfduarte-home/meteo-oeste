"""Mapa das observações das estações IPMA e dos avisos em curso, com zoom para a região de Óbidos.

- Estações IPMA até 75 km com os valores observados (parâmetro à escolha) escritos no mapa.
- Distritos coloridos pelo nível mais alto de aviso IPMA no período escolhido (agora, 24 h, 72 h).
- Concelhos do Oeste a cinzento e o concelho de Óbidos em destaque.
- Estações IPMA com a última observação e o ponto de previsão das ondas.
Limites: CAOP (Direção-Geral do Território), simplificados em data/regiao.geojson.
"""
import copy
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

from smpc_meteo import IPMA, LAT, LON, SEA_LAT, SEA_LON, dt, get_json, local

GEO = Path(__file__).with_name("data") / "regiao.geojson"
LEVEL_N = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
FILL = {0: [46, 157, 91, 25], 1: [242, 194, 0, 150], 2: [240, 127, 19, 170], 3: [215, 38, 61, 180]}
LINE = {0: [120, 120, 120, 160], 1: [200, 150, 0, 255], 2: [200, 95, 0, 255], 3: [170, 20, 40, 255]}
NAME = {0: "Sem aviso meteorológico IPMA", 1: "Amarelo", 2: "Laranja", 3: "Vermelho"}
ICON = {1: "🟡", 2: "🟠", 3: "🔴"}
NEAR = ["LRA", "LSB", "STM", "CBR"]  # distritos da região de Óbidos, por ordem
WINDOWS = {"Agora": 0, "Próximas 24 h": 24, "Próximas 72 h": 72}
OFFICIAL = {"yellow": "Amarelo", "orange": "Laranja", "red": "Vermelho"}


RAINVIEWER = "https://api.rainviewer.com/public/weather-maps.json"
RADAR_ZOOM = 7               # zoom máximo da API gratuita da RainViewer
RADAR_BOX = (-10.6, 38.3, -7.4, 40.5)  # região de Óbidos (oeste, sul, este, norte)


@st.cache_data(ttl=300, show_spinner=False)
def _radar_frames(stamp):
    """Imagens de radar observado das últimas 2 h (de 10 em 10 min), RainViewer."""
    data = get_json(RAINVIEWER)
    host = data["host"]
    return [(f["time"], host + f["path"]) for f in (data.get("radar") or {}).get("past", [])]


def _tile(lon, lat, z):
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def _tile_bounds(x, y, z):
    n = 2 ** z
    lat = lambda yy: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return [x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)]


def radar_layers(path, opacity=0.65):
    """Mosaicos de radar (zoom 7) que cobrem a região, como imagens com limites exatos."""
    x0, y0 = _tile(RADAR_BOX[0], RADAR_BOX[3], RADAR_ZOOM)
    x1, y1 = _tile(RADAR_BOX[2], RADAR_BOX[1], RADAR_ZOOM)
    return [pdk.Layer("BitmapLayer", None, image=f"'{path}/512/{RADAR_ZOOM}/{x}/{y}/2/1_0.png'",
                      bounds=_tile_bounds(x, y, RADAR_ZOOM), opacity=opacity)
            for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


@st.cache_data(show_spinner=False)
def _geo():
    return json.loads(GEO.read_text(encoding="utf-8"))


@st.cache_data(ttl=600, show_spinner=False)
def _live_warnings(stamp):
    """Avisos de todos os distritos lidos diretamente do IPMA (quando a análise não os traz)."""
    now = datetime.now(timezone.utc)
    out = []
    for row in get_json(IPMA):
        lv = OFFICIAL.get(row.get("awarenessLevelID"))
        if not lv or not row.get("idAreaAviso"):
            continue
        start, end = dt(row["startTime"]), dt(row["endTime"])
        if end > now:
            out.append({"area": row["idAreaAviso"], "level": lv, "phenomenon": row.get("awarenessTypeName", ""),
                        "start": start.isoformat(), "end": end.isoformat(), "description": row.get("text") or ""})
    return out


def _warnings(report):
    if report.get("region_warnings") is not None:
        return report["region_warnings"], f"análise de {local(report['generatedAt'])}"
    try:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")[:-1]  # renova de 10 em 10 min
        return _live_warnings(stamp), "IPMA em direto"
    except Exception:
        return None, None


# parâmetro observado: campo, rótulo, unidade, limiares IPMA (para a cor) ou escala neutra (mín., máx.)
OBS = {
    "Resumo (todos)": (None, "Resumo", "", None, None),
    "Vento médio": ("wind", "Vento médio", "km/h", None, (0, 60)),
    "Vento médio máx. 24 h": ("max_wind", "Vento médio máximo 24 h", "km/h", None, (0, 60)),
    "Precipitação 1 h": ("rain_1h", "Precipitação na última hora", "mm", (10, 21, 40), None),
    "Precipitação 6 h": ("rain_6h", "Precipitação nas últimas 6 h", "mm", (30, 41, 60), None),
    "Precipitação 24 h": ("rain_24h", "Precipitação nas últimas 24 h", "mm", None, (0, 50)),
    "Temperatura": ("temp", "Temperatura", "°C", None, (-2, 35)),
    "Temp. máx. 24 h": ("temp_max", "Temperatura máxima 24 h", "°C", (31, 36, 40), None),
    "Temp. mín. 24 h": ("temp_min", "Temperatura mínima 24 h", "°C", None, (-2, 20)),
    "Humidade": ("humidity", "Humidade relativa", "%", None, (30, 100)),
    "Pressão": ("pressure", "Pressão", "hPa", None, (980, 1035)),
}
RAMP = [[49, 130, 189], [107, 174, 214], [158, 202, 225], [198, 219, 239]]  # azul (valor alto → mais escuro)


def _fmt(v, unit):
    return "—" if v is None else f"{round(v) if unit in ('km/h', '%', 'hPa') else round(v, 1):g} {unit}".strip()


def _summary(s):
    parts = []
    if s.get("wind") is not None:
        parts.append(f"{round(s['wind'])} km/h {s.get('dir') or ''}".strip())
    if s.get("rain_1h") is not None:
        parts.append(f"{s['rain_1h']:g} mm/1h")
    if s.get("temp") is not None:
        parts.append(f"{s['temp']:g} °C")
    return "\n".join(parts) or "sem dados"


def _color(v, thr, scale, field):
    if v is None:
        return [150, 150, 150, 200], 0
    if thr:
        lv = 3 if v > thr[2] else 2 if v >= thr[1] else 1 if v >= thr[0] else 0
        return ([46, 157, 91, 230] if lv == 0 else LINE[lv][:3] + [235]), lv
    lo, hi = scale
    x = min(max((v - lo) / ((hi - lo) or 1), 0), 1)
    if field in ("temp", "temp_min"):  # frio azul → calor vermelho
        return [int(40 + 200 * x), int(110 - 40 * x), int(220 - 190 * x), 235], 0
    return RAMP[min(3, int((1 - x) * 4))] + [235], 0


def _station_points(report, pick):
    field, label, unit, thr, scale = OBS[pick]
    obs = report.get("observed") or {}
    stations = obs.get("map_stations") or obs.get("stations") or []
    pts = []
    for s in stations:
        if s.get("lat") is None:
            continue
        v = s.get(field) if field else None
        color, lv = _color(v, thr, scale, field) if field else ([40, 40, 40, 235], 0)
        text = _summary(s) if not field else (
            _fmt(v, unit) + (f" {s.get('dir')}" if field == "wind" and s.get("dir") and v is not None else ""))
        detail = "<br>".join(x for x in (
            f"Vento médio {_fmt(s.get('wind'), 'km/h')} {s.get('dir') or ''} · máx. 24 h {_fmt(s.get('max_wind'), 'km/h')}",
            f"Chuva 1 h {_fmt(s.get('rain_1h'), 'mm')} · 6 h {_fmt(s.get('rain_6h'), 'mm')} · 24 h {_fmt(s.get('rain_24h'), 'mm')}",
            f"Temperatura {_fmt(s.get('temp'), '°C')} (mín. {_fmt(s.get('temp_min'), '°C')} / máx. {_fmt(s.get('temp_max'), '°C')})",
            f"Humidade {_fmt(s.get('humidity'), '%')} · Pressão {_fmt(s.get('pressure'), 'hPa')}") if x)
        pts.append({"lon": s["lon"], "lat": s["lat"], "color": color, "text": text, "level": lv,
                    "tip": f"<b>Estação IPMA {s['name']}</b> ({s['km']} km de Óbidos)<br>"
                           f"Observação de {local(s['t'])}<br>{detail}<br>"
                           "<i>Rajadas: o IPMA não publica observações abertas.</i>"})
    return pts, stations


def show(report):
    st.subheader("🗺️ Mapa · observações e avisos IPMA")
    pick = st.selectbox("Parâmetro observado nas estações", list(OBS), index=0, key="map_obs")
    c1, c2, c3 = st.columns([1, 1.4, 2])
    with c1:
        show_warn = st.toggle("Avisos IPMA por distrito", value=True, key="map_warn")
    with c2:
        period = (st.segmented_control("Período dos avisos", list(WINDOWS), default="Agora", key="map_window")
                  if hasattr(st, "segmented_control") else st.radio("Período dos avisos", list(WINDOWS), horizontal=True))
    warnings, source = _warnings(report) if show_warn else ([], None)
    warnings = warnings or []
    phenomena = sorted({w["phenomenon"] for w in warnings})
    with c3:
        chosen = st.multiselect("Fenómenos", phenomena, default=phenomena, key="map_phen",
                                placeholder="Todos os fenómenos", disabled=not show_warn)
    r1, r2 = st.columns([1, 3.4])
    with r1:
        show_radar = st.toggle("Radar (últimas 2 h)", value=True, key="map_radar")
    frames, frame = [], None
    if show_radar:
        try:
            frames = _radar_frames(datetime.now(timezone.utc).strftime("%Y%m%d%H%M")[:-1])
        except Exception:
            frames = []
        with r2:
            if frames:
                labels = {datetime.fromtimestamp(t, timezone.utc).isoformat(): path for t, path in frames}
                pick_t = st.select_slider("Imagem de radar (mova para ver a deslocação da precipitação)",
                                          list(labels), value=list(labels)[-1], key="map_radar_t",
                                          format_func=lambda x: local(x).rsplit(" ", 1)[0][-5:])
                frame = (pick_t, labels[pick_t])
            else:
                st.caption("Radar indisponível de momento: use o radar do IPMA no separador «Observado e radar».")
    hours = WINDOWS.get(period or "Agora", 0)
    now = datetime.now(timezone.utc)
    until = now + timedelta(hours=hours)
    shown = [w for w in warnings if (not chosen or w["phenomenon"] in chosen)
             and dt(w["start"]) <= until and dt(w["end"]) > now]
    by_area = {}
    for w in shown:
        by_area.setdefault(w["area"], []).append(w)

    geo = copy.deepcopy(_geo())
    districts, councils = [], []
    for f in geo["features"]:
        p = f["properties"]
        ws = sorted(by_area.get(p["area"], []), key=lambda w: (-LEVEL_N[w["level"]], w["start"]))
        lv = max((LEVEL_N[w["level"]] for w in ws), default=0)
        lines = [f"{ICON[LEVEL_N[w['level']]]} {w['level']} · {w['phenomenon']} · {local(w['start'])} → {local(w['end'])}"
                 for w in ws]
        warn_txt = ("<br>".join(lines) or NAME[0]) if show_warn else ""
        if p["tipo"] == "distrito":
            # só o contorno, na cor do aviso mais alto: o interior fica livre para o radar e as estações
            p.update(fill=[0, 0, 0, 0], line=LINE[lv] if show_warn and lv else [120, 120, 120, 150], level=lv,
                     label="\n".join([p["nome"]] + [f"{w['level']} · {w['phenomenon']}" for w in ws]) if lv else "",
                     tip=f"<b>Distrito de {p['nome']}</b><br>{warn_txt}")
            f["tip"] = p["tip"]  # também no topo do objeto: o tooltip lê "{tip}"
            districts.append(f)
        else:
            p.update(fill=[30, 90, 200, 40] if p.get("obidos") else [0, 0, 0, 0],
                     line=[20, 60, 160, 255] if p.get("obidos") else [90, 90, 90, 200],
                     tip=f"<b>Concelho de {p['nome']}</b> (distrito de {p['distrito']})<br>{warn_txt}")
            f["tip"] = p["tip"]
            councils.append(f)

    pts, stations = _station_points(report, pick)
    def geo_layer(features, px):
        return pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": features}, pickable=True,
                         stroked=True, filled=True, get_fill_color="properties.fill",
                         get_line_color="properties.line", line_width_min_pixels=px)
    warned = [f for f in districts if show_warn and f["properties"]["level"]]
    labels = [{"lon": f["properties"]["lab"][0], "lat": f["properties"]["lab"][1], "text": f["properties"]["label"],
               "color": LINE[f["properties"]["level"]][:3] + [255], "tip": f["tip"]} for f in warned]
    layers = [
        geo_layer([f for f in councils if not f["properties"].get("obidos")], 1),
        *(radar_layers(frame[1]) if frame else []),
        geo_layer([f for f in districts if f not in warned], 1.2),
        geo_layer(warned, 4.5),
        geo_layer([f for f in councils if f["properties"].get("obidos")], 4),
        pdk.Layer("TextLayer", labels, get_position=["lon", "lat"], get_text="text", get_size=14,
                  get_color="color", background=True, get_background_color=[255, 255, 255, 225],
                  background_padding=[5, 3], character_set="'auto'",
                  font_family="'Helvetica Neue, Arial, sans-serif'", font_weight=700, pickable=True),
        pdk.Layer("ScatterplotLayer", pts, get_position=["lon", "lat"], get_fill_color="color", get_radius=1,
                  radius_min_pixels=9, radius_max_pixels=9, stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2,
                  pickable=True),
        pdk.Layer("TextLayer", pts, get_position=["lon", "lat"], get_text="text", get_size=13,
                  get_color=[20, 20, 20], get_pixel_offset=[0, -16], get_text_anchor="'middle'",
                  get_alignment_baseline="'bottom'", background=True, get_background_color=[255, 255, 255, 215],
                  background_padding=[4, 2], character_set="'auto'", font_family="'Helvetica Neue, Arial, sans-serif'", font_weight=600, pickable=True),
        pdk.Layer("ScatterplotLayer", [{"lon": LON, "lat": LAT, "tip": "<b>Óbidos</b> · ponto de previsão dos modelos"},
                                       {"lon": SEA_LON, "lat": SEA_LAT,
                                        "tip": "<b>Ponto de previsão das ondas</b> (ao largo da Foz do Arelho)"}],
                  get_position=["lon", "lat"], get_fill_color=[20, 60, 160], get_radius=1, radius_min_pixels=6, radius_max_pixels=6,
                  pickable=True),
        pdk.Layer("TextLayer", [{"lon": LON, "lat": LAT, "text": "Óbidos"}], get_position=["lon", "lat"],
                  get_text="text", get_size=15, get_color=[20, 60, 160], get_pixel_offset=[0, 14],
                  font_weight=700, character_set="'auto'", font_family="'Helvetica Neue, Arial, sans-serif'"),
    ]
    st.pydeck_chart(pdk.Deck(
        layers=layers, initial_view_state=pdk.ViewState(latitude=39.33, longitude=-9.12, zoom=8.4, min_zoom=5.5),
        tooltip={"html": "{tip}", "style": {"fontSize": "13px", "maxWidth": "400px"}}), height=560)
    field, label, unit, thr, scale = OBS[pick]
    latest = max((dt(s["t"]) for s in stations if s.get("t")), default=None)
    chips = ""
    if thr:
        chips = "".join(f"<span class='chip' style='border-color:rgb{tuple(LINE[k][:3])}'>"
                        f"{ICON[k]} {('>' if k == 3 else '≥')}{thr[k - 1]} {unit}</span>" for k in (1, 2, 3))
        chips += f"<span class='chip'>🟢 abaixo do Amarelo (critério IPMA)</span>"
    elif field:
        chips = f"<span class='chip'>cor: valor de {label.lower()} (mais escuro/quente = mais alto)</span>"
    if show_warn:
        chips += "".join(f"<span class='chip' style='border:3px solid rgb{tuple(LINE[k][:3])}'>contorno do distrito: "
                         f"aviso {NAME[k]}</span>" for k in (3, 2, 1))
    st.markdown(chips + "<span class='chip'>🔵 concelho de Óbidos</span>", unsafe_allow_html=True)
    st.caption((f"Observações IPMA de {local(latest.isoformat())} (publicadas com cerca de 1 h de atraso) · "
                if latest else "") + f"{len(pts)} estações até 75 km de Óbidos · toque numa estação para ver todos os "
               "valores · zoom com a roda do rato ou dois dedos."
               + (f" Avisos: {source}, nível mais alto por distrito no período escolhido." if show_warn and source else "")
               + " Limites: CAOP (Direção-Geral do Território).")
    if frame:
        st.caption(f"Radar: imagem de {local(frame[0])} (radar observado, precipitação a azul: mais intenso = mais escuro). "
                   "A RainViewer deixou de disponibilizar gratuitamente o nowcast (radar previsto) em 2026: o mapa mostra "
                   "as últimas 2 h observadas, de 10 em 10 min, para ver a deslocação da precipitação. "
                   "Weather data by [RainViewer](https://www.rainviewer.com). Fonte oficial: "
                   "[radar IPMA](https://www.ipma.pt/pt/otempo/obs.remote/).")

    st.markdown("**Valores observados nas estações IPMA**")
    rows = [{"Estação": f"{s['name']} ({s['km']} km)", "Hora": local(s["t"]),
             "Vento médio": f"{_fmt(s.get('wind'), 'km/h')} {s.get('dir') or ''}".strip(),
             "Vento máx. 24 h": _fmt(s.get("max_wind"), "km/h"),
             "Chuva 1 h": _fmt(s.get("rain_1h"), "mm"), "Chuva 6 h": _fmt(s.get("rain_6h"), "mm"),
             "Chuva 24 h": _fmt(s.get("rain_24h"), "mm"), "Temp.": _fmt(s.get("temp"), "°C"),
             "Mín./máx. 24 h": f"{_fmt(s.get('temp_min'), '')} / {_fmt(s.get('temp_max'), '°C')}",
             "Humidade": _fmt(s.get("humidity"), "%"), "Pressão": _fmt(s.get("pressure"), "hPa")}
            for s in sorted(stations, key=lambda s: s["km"])]
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    else:
        st.caption("Sem observações IPMA nesta análise.")
    if show_warn:
        rows = [{"Distrito": next((f["properties"]["nome"] for f in districts if f["properties"]["area"] == a), a),
                 "Nível": f"{ICON[LEVEL_N[w['level']]]} {w['level']}", "Fenómeno": w["phenomenon"],
                 "Início": local(w["start"]), "Fim": local(w["end"]), "Descrição": w["description"]}
                for a in NEAR for w in sorted(by_area.get(a, []), key=lambda w: (w["start"], -LEVEL_N[w["level"]]))]
        st.markdown("**Avisos IPMA na região (Leiria, Lisboa, Santarém e Coimbra)**")
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption(f"{NAME[0]} nestes distritos no período escolhido.")
    c1, c2 = st.columns(2)
    c1.link_button("Avisos no site do IPMA", "https://www.ipma.pt/pt/otempo/prev-sam/")
    c2.link_button("Observações no site do IPMA", "https://www.ipma.pt/pt/otempo/obs.superficie/")
