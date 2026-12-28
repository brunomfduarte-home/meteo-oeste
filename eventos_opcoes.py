"""Opções do relatório de eventos ao ar livre no painel: período, local (ponto no mapa) e agitação marítima."""
REPORTS_VERSION = "2026-12-28a"  # tem de coincidir com app.py
import streamlit as st

import evento_local
from evento_report import DEFAULT_PLACE

PERIODOS = {"Horas à escolha": None, "Dia e noite": "dia_noite", "Só dia": "dia", "Só noite": "noite"}


def ler():
    """(período, local ou None para o habitual, mar) escolhidos; por defeito 10h–21h na cerca da muralha."""
    s = st.session_state
    period = PERIODOS.get(s.get("ev_periodo") or "Horas à escolha") or (s.get("ev_h0", 10), s.get("ev_h1", 21))
    place = None
    if s.get("ev_outro_local") and s.get("ev_ponto"):
        lat, lon = s["ev_ponto"]
        coords = f"{lat:.4f} N, {-lon:.4f} O".replace(".", ",").replace(", ", " · ")
        nome = (s.get("ev_nome_local") or "").strip()
        place = {"nome": f"{nome} ({coords})" if nome else coords, "lat": lat, "lon": lon}
    return period, place, bool(s.get("ev_mar"))


def _mapa():
    import folium
    from streamlit_folium import st_folium
    lat, lon = st.session_state.get("ev_ponto") or (DEFAULT_PLACE["lat"], DEFAULT_PLACE["lon"])
    m = folium.Map(location=[lat, lon], zoom_start=13)
    folium.GeoJson(evento_local.concelho(), style_function=lambda _: {"color": "#0d2c54", "weight": 2, "fill": False},
                   interactive=False).add_to(m)
    folium.Marker([lat, lon], tooltip="Local do evento").add_to(m)
    out = st_folium(m, height=380, use_container_width=True, returned_objects=["last_clicked"], key="ev_mapa")
    clique = (out or {}).get("last_clicked")
    if clique:
        ponto = (round(clique["lat"], 4), round(clique["lng"], 4))
        if ponto != st.session_state.get("ev_ponto"):
            st.session_state["ev_ponto"] = ponto
            st.rerun()


def mostrar():
    with st.expander("Opções do relatório de eventos: período, local e agitação marítima", icon=":material/tune:"):
        a, b, c = st.columns([3, 1, 1], vertical_alignment="bottom")
        with a:
            escolha = st.radio("Período do evento", list(PERIODOS), horizontal=True, key="ev_periodo",
                               help="Só dia: do nascer ao pôr do sol. Só noite: do pôr ao nascer do sol. "
                                    "Dia e noite: os dois períodos em separado.")
        if PERIODOS[escolha] is None:
            horas = list(range(24))
            with b:
                h0 = st.selectbox("Início", horas, index=10, key="ev_h0", format_func=lambda h: f"{h}h")
            with c:
                h1 = st.selectbox("Fim", horas, index=21, key="ev_h1", format_func=lambda h: f"{h}h")
            if h1 <= h0:
                st.caption(f"O evento termina às {h1}h do dia seguinte.")
        st.checkbox("Incluir agitação marítima", key="ev_mar",
                    help="Para eventos junto ao mar ou à lagoa. Passa a contar para o nível proposto.")
        if st.toggle(f"Escolher outro local (por defeito: {DEFAULT_PLACE['nome']})", key="ev_outro_local"):
            st.text_input("Nome do local", key="ev_nome_local", max_chars=30, placeholder="Ex.: Praia do Bom Sucesso")
            ponto = st.session_state.get("ev_ponto")
            if not ponto:
                st.info("Clique no mapa para marcar o local do evento. Até lá, o relatório usa a cerca da muralha.")
            elif not evento_local.no_concelho(*ponto):
                st.warning("O ponto fica fora do concelho de Óbidos. Os avisos do IPMA no relatório são os do distrito de Leiria.")
            _mapa()
