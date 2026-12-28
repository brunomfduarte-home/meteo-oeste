import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import time
import re

import streamlit as st

import pydeck as pdk

from smpc_meteo import CRITERIOS, ICONS, LEVELS, LIMITS, LISBON, dt, get_json, local, run
from storm import NO_STORM, OBIDOS
import mapa
import report as report_pdf
import official as official_mod
import params
import ui
import eventos_ui
import destaque
import eventos_opcoes

# O Streamlit Cloud pode manter em memória versões antigas dos módulos depois de uma atualização do código:
# se faltar algo recente, recarregam-se pela ordem das dependências.
if (not hasattr(ui, "summary_table") or getattr(ui, "UI_VERSION", 0) < 3
        or not hasattr(report_pdf, "RESUMO_SIMPLES")):
    import importlib
    import diario
    import meteogram
    for _mod in (params, diario, meteogram, report_pdf, ui):
        importlib.reload(_mod)

from pathlib import Path

ASSETS = Path(__file__).with_name("assets")
_icon = ASSETS / "logo_smpc.png"
st.set_page_config(page_title="Meteorologia · SMPC Óbidos", page_icon=str(_icon) if _icon.exists() else "🌦️",
                   layout="wide")
ui.css()
_logos = [p for p in (ASSETS / "logo_smpc.png", ASSETS / "logo_municipio.png") if p.exists()]
if _logos:
    import base64
    _imgs = "".join(f"<img src='data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}' "
                    f"style='height:64px;width:auto' alt=''>" for p in _logos)
    st.markdown(
        "<div style='display:flex;align-items:center;gap:22px;flex-wrap:wrap;margin:3.4rem 0 .4rem 0'>"
        f"{_imgs}<div><div style='font-size:2rem;font-weight:700;line-height:1.1'>Meteorologia</div>"
        "<div style='font-size:1rem;opacity:.75'>Serviço Municipal de Proteção Civil de Óbidos</div></div></div>",
        unsafe_allow_html=True)
else:
    st.title("🌦️ Meteorologia · SMPC Óbidos")
st.caption("Painel de apoio à decisão · hora de Portugal continental · próximas 72 h em destaque · "
           "mensagens sempre para validação")
WARN_URL = "https://www.ipma.pt/pt/otempo/prev-sam/"
DEFAULT_REPO = "brunomfduarte-home/meteo-oeste"
MAX_AGE = timedelta(hours=6)  # sem análise válida até 6 h → SEM DADOS


@st.cache_data(ttl=120, show_spinner=False)
def read_snapshot(repo, _token):
    if repo:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise ValueError("SMPC_REPO deve ter a forma dono/repositorio")
        if _token:
            return get_json(f"https://api.github.com/repos/{repo}/contents/snapshot.json?ref=meteo-data",
                            {"Accept": "application/vnd.github.raw+json", "Authorization": f"Bearer {_token}"})
        return get_json(f"https://raw.githubusercontent.com/{repo}/meteo-data/snapshot.json")
    return json.loads(Path("snapshot.json").read_text(encoding="utf-8"))


@st.cache_data(ttl=300, show_spinner=False)
def read_archive(repo, _token, path):
    """Ficheiros do arquivo de episódios (ramo meteo-arquivo)."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
        raise ValueError("Repositório inválido")
    if _token:
        return get_json(f"https://api.github.com/repos/{repo}/contents/{path}?ref=meteo-arquivo",
                        {"Accept": "application/vnd.github.raw+json", "Authorization": f"Bearer {_token}"})
    return get_json(f"https://raw.githubusercontent.com/{repo}/meteo-arquivo/{path}")


@st.cache_data(ttl=900, show_spinner="A recalcular a análise com os dados mais recentes…")
def live_report(_previous, stamp):
    """Recalcula no painel quando a tarefa agendada está atrasada (sem trajetórias, que são pesadas)."""
    return run(_previous, tracks=False)


SCENARIO_COLORS = {"Passagem a norte / noroeste": [31, 119, 180], "Passagem a oeste / sudoeste": [148, 103, 189],
                   "Passagem a sul / interior": [214, 39, 40], "Sobre a região": [255, 127, 14]}
MODEL_COLORS = {"ECMWF": [0, 90, 200], "GFS": [200, 30, 30], "ICON": [20, 140, 60]}


def show_storm(storm):
    st.subheader("🌀 Depressões · trajetórias prováveis")
    if not storm:
        st.caption("Sem sinal de vento forte nos modelos nem aviso IPMA de vento/agitação: trajetórias não calculadas.")
        return
    st.caption(f"Cálculo: {local(storm['generatedAt'])} · Motivo: {'; '.join(storm['reasons'])} · "
               "Centro de baixa pressão seguido de 6 em 6 h, grelha de 3° (ECMWF, GFS, ICON, ECMWF ENS, NOAA GEFS).")
    for name, error in storm.get("issues", {}).items():
        st.warning(f"{name}: sem dados para trajetórias ({error[:80]}).")
    if storm.get("error"):
        st.warning(storm["error"])
    scenarios = storm.get("scenarios", [])
    if scenarios:
        top = scenarios[0]
        if top["scenario"] == NO_STORM:
            st.info(storm["agreement"])
        else:
            st.markdown(f"**Cenário mais provável: {top['scenario']}** · máxima aproximação "
                        f"~{local(top['t_median'])} (entre {local(top['t_early'])} e {local(top['t_late'])}) · "
                        f"~{top['km_median']} km de Óbidos · pressão central ~{top['p_median']:g} hPa")
            st.write(storm["agreement"])
        st.dataframe([{
            "Cenário": s["scenario"], "Membros": f"{s['n']}/{storm['n_members']} ({s['share']:.0%})",
            "Máxima aproximação (mediana)": local(s["t_median"]) if "t_median" in s else "—",
            "Intervalo (10–90 %)": f"{local(s['t_early'])} – {local(s['t_late'])}" if "t_early" in s else "—",
            "Distância mediana": f"{s['km_median']} km" if "km_median" in s else "—",
            "Pressão central (mediana / mín.)": f"{s['p_median']:g} / {s['p_min']:g} hPa" if "p_median" in s else "—",
            "Modelos determinísticos": ", ".join(s["models"]) or "—",
        } for s in scenarios], hide_index=True)
    det = storm.get("deterministic", {})
    if det:
        st.caption("Determinísticos: " + " · ".join(
            f"{k}: {v['closest']['sector'].lower()}, {local(v['closest']['t'])}, {v['closest']['km']} km, "
            f"{v['closest']['p']:g} hPa" if v else f"{k}: sem depressão relevante" for k, v in det.items()))
    layers = [pdk.Layer("PathLayer", data=[{"path": m["path"], "color": SCENARIO_COLORS.get(m["scenario"], [120, 120, 120]) + [60],
                                            "name": f"{m['source']} · {m['scenario']}"} for m in storm.get("members", [])],
                        get_path="path", get_color="color", width_min_pixels=1, pickable=True)]
    layers.append(pdk.Layer("PathLayer", data=[{"path": [[p["lon"], p["lat"]] for p in v["points"]],
                                                "color": MODEL_COLORS.get(k, [0, 0, 0]), "name": k}
                                               for k, v in det.items() if v],
                            get_path="path", get_color="color", width_min_pixels=3, pickable=True))
    best = [s for s in scenarios if s.get("path")]
    if best:
        layers.append(pdk.Layer("PathLayer", data=[{"path": [[p["lon"], p["lat"]] for p in best[0]["path"]],
                                                    "name": f"Mais provável · {best[0]['scenario']}"}],
                                get_path="path", get_color=[0, 0, 0], width_min_pixels=5, pickable=True))
        layers.append(pdk.Layer("ScatterplotLayer", data=[{"lon": p["lon"], "lat": p["lat"],
                                                           "name": f"{local(p['t'])} · {p['p']:g} hPa"} for p in best[0]["path"]],
                                get_position=["lon", "lat"], get_fill_color=[0, 0, 0], radius_min_pixels=4, pickable=True))
    layers.append(pdk.Layer("ScatterplotLayer", data=[{"lon": OBIDOS[1], "lat": OBIDOS[0], "name": "Óbidos"}],
                            get_position=["lon", "lat"], get_fill_color=[255, 200, 0], radius_min_pixels=7, pickable=True))
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=pdk.ViewState(latitude=42, longitude=-14, zoom=3.2),
                             tooltip={"text": "{name}"}))
    st.caption("Linhas finas: membros dos ensembles, coloridos por cenário. Linhas grossas: ECMWF (azul), GFS (vermelho), "
               "ICON (verde). Preto: trajetória mediana do cenário mais provável. Nenhum modelo é destacado como "
               "preferencial: o painel ainda não compara os modelos com observações.")


RADAR_URL = ("https://embed.windy.com/embed2.html?lat=39.36&lon=-9.16&detailLat=39.36&detailLon=-9.16"
             "&zoom=8&level=surface&overlay=radar&product=radar&menu=&message=true&marker=true&type=map"
             "&location=coordinates&metricWind=km%2Fh&metricTemp=%C2%B0C&radarRange=-1")
IPMA_RADAR = "https://www.ipma.pt/pt/otempo/obs.remote/"


def fmt(v, unit=""):
    return "—" if v is None else f"{v:g}{unit}"


def show_observed(observed):
    st.subheader("📡 Observações em tempo real")
    if not observed:
        st.warning("Sem observações IPMA disponíveis nesta análise.")
    else:
        latest = max(dt(s["t"]) for s in observed["stations"])
        age = datetime.now(timezone.utc) - latest
        st.caption(f"Estações IPMA até {40} km de Óbidos · última observação {local(latest.isoformat())} "
                   "(o IPMA publica com cerca de 1 h de atraso; não publica rajadas, só vento médio).")
        if age > timedelta(hours=3):
            st.warning("As observações têm mais de 3 h: confirme diretamente no IPMA.")
        st.dataframe([{
            "Estação": f"{s['name']} ({s['km']} km)", "Hora": local(s["t"]),
            "Vento médio": f"{fmt(s['wind'], ' km/h')} {s['dir'] or ''}".strip(),
            "Máx. vento 24 h": fmt(s["max_wind"], " km/h"),
            "Chuva 1 h": fmt(s["rain_1h"], " mm"), "Chuva 6 h": fmt(s["rain_6h"], " mm"),
            "Chuva 24 h": fmt(s["rain_24h"], " mm"), "Máx. 1 h (24 h)": fmt(s["max_rain_1h"], " mm"),
            "Pressão": fmt(s["pressure"], " hPa"), "Temp.": fmt(s["temp"], " °C"),
            "Temp. mín./máx. 24 h": (f"{fmt(s.get('temp_min'))} / {fmt(s.get('temp_max'), ' °C')}"
                                     if s.get("temp_max") is not None else "—"),
            "Humidade": fmt(s.get("humidity"), " %"),
        } for s in observed["stations"]], hide_index=True)
        v = observed.get("verification")
        if v:
            where = ", ".join(v["stations"]) if "stations" in v else v.get("station", "")
            st.markdown(f"**Modelos vs. observado** · {where} · últimas {v['hours']} h")
            st.dataframe([{
                "Modelo": ("⭐ " if k == v["preferred"] else "") + k, "Horas × estações": sc["hours"],
                "Erro médio vento": fmt(sc["wind_mae"], " km/h"), "Erro médio pressão": fmt(sc["pressure_mae"], " hPa"),
                "Chuva prevista / observada (soma)": (f"{sc['rain_model']:g} / {sc['rain_obs']:g} mm"
                                               if sc["rain_obs"] is not None else "—"),
            } for k, sc in v["scores"].items()], hide_index=True)
            (st.success if v["preferred"] else st.info)(v["note"])
    with st.expander("Radar de precipitação (tempo real)", expanded=False):
        if hasattr(st, "iframe"):
            st.iframe(RADAR_URL, height=420)
        else:  # versões antigas do Streamlit
            import streamlit.components.v1 as components
            components.iframe(RADAR_URL, height=420)
        st.link_button("Radar oficial IPMA", IPMA_RADAR)
    c1, c2, c3 = st.columns(3)
    c1.link_button("⚡ Descargas elétricas · IPMA", "https://www.ipma.pt/pt/otempo/obs.dea/")
    c2.link_button("⚡ Descargas em tempo real · Blitzortung", "https://map.blitzortung.org/#8/39.36/-9.16")
    c3.link_button("🌊 Boias MONICAN · Instituto Hidrográfico", "https://monican.hidrografico.pt/")
    st.caption("A API aberta do IPMA não publica rajadas, visibilidade, descargas elétricas nem ondas observadas: "
               "confirme-as nas ligações acima. O quadro-resumo compara o previsto com o observado para vento médio, "
               "precipitação e temperatura.")


def setting(key):
    if os.getenv(key):
        return os.environ[key]
    try:
        return st.secrets.get(key, "")
    except FileNotFoundError:
        return ""


REPORTS_VERSION = "2026-12-28a"  # mudar sempre que os relatórios mudam


def _fresh(*mods):
    """Recarrega módulos de relatório que estejam numa versão antiga em memória (Streamlit Cloud)."""
    import importlib
    for m in mods:
        if getattr(m, "REPORTS_VERSION", None) != REPORTS_VERSION:
            importlib.reload(m)


@st.cache_data(ttl=3600, show_spinner="A obter a previsão para o local do evento…", max_entries=8)
def event_forecast(generated_at, payload, lat, lon):
    """Análise com a previsão do ponto escolhido, pedida uma vez por análise e local."""
    import evento_local
    return evento_local.previsao(json.loads(payload), lat, lon)


@st.cache_data(show_spinner="A preparar o relatório para eventos…", max_entries=12)
def event_pdf(generated_at, payload, version=None, period=(10, 21), place=None, sea=False):
    """PDF para organizadores de eventos ao ar livre, gerado uma vez por análise e por opções escolhidas."""
    import evento_report
    import antevisao_avisos, realce, linguagem
    _fresh(antevisao_avisos, realce, linguagem, evento_report)
    data = json.loads(payload)
    if place:
        data = event_forecast(generated_at, payload, place["lat"], place["lon"])
    return evento_report.build_pdf(data, period=period, place=place, sea=sea)


@st.cache_data(show_spinner="A preparar o relatório técnico…", max_entries=4)
def technical_pdf(generated_at, payload, version=None):
    """PDF técnico, gerado uma vez por análise."""
    import antevisao_avisos, realce, linguagem, tecnico_report
    _fresh(antevisao_avisos, realce, linguagem, report_pdf, tecnico_report)
    return tecnico_report.build_pdf(json.loads(payload))


@st.cache_data(show_spinner="A preparar o relatório…", max_entries=4)
def executive_pdf(generated_at, payload, version=None):
    """PDF do relatório executivo, gerado uma vez por análise."""
    import antevisao_avisos, realce, linguagem, tecnico_report
    _fresh(antevisao_avisos, realce, linguagem, tecnico_report, report_pdf)
    return report_pdf.build_pdf(json.loads(payload))


@st.cache_resource
def last_good():
    """Guarda em memória a última análise lida, partilhada por todas as sessões."""
    return {}


def panel():
    if st.button("↻ Verificar atualização"):
        read_snapshot.clear()
    report = None
    for attempt in range(2):  # uma falha passageira do GitHub não deve deixar o painel sem dados
        try:
            report = read_snapshot(setting("SMPC_REPO") or DEFAULT_REPO, setting("SMPC_GITHUB_TOKEN"))
            dt(report["generatedAt"])
            last_good()["report"] = report
            break
        except (OSError, ValueError, KeyError):
            report = None
            if attempt == 0:
                time.sleep(1.5)
    if report is None and last_good().get("report"):
        report = last_good()["report"]  # última análise lida com sucesso (as regras de idade aplicam-se)
    if report is None or datetime.now(timezone.utc) - dt(report["generatedAt"]) > timedelta(minutes=95):
        try:
            live = live_report(report or {}, report["generatedAt"] if report else "")
            if live["rows"] or live["warnings"] is not None:
                st.info("A tarefa agendada está atrasada; esta análise foi recalculada no painel. "
                        + (f"Última análise agendada: {local(report['generatedAt'])}." if report else ""))
                report = live
        except Exception:
            pass
    if report is None:
        st.error("⛔ SEM DADOS · Não foi possível ler nem recalcular a análise. Consulte diretamente os avisos do IPMA.")
        st.link_button("Abrir avisos IPMA", WARN_URL)
        return
    age = datetime.now(timezone.utc) - dt(report["generatedAt"])
    if age > MAX_AGE:
        st.error(f"⛔ SEM DADOS · Última análise válida: {local(report['generatedAt'])} (mais de 6 h). "
                 "Não use estes valores para decisão; consulte diretamente o IPMA.")
        st.link_button("Abrir avisos IPMA", WARN_URL)
        return
    st.caption(f"Reanálise: {local(report['generatedAt'])} · Critérios configurados: 08/11/2026 · "
               "Ciclos dos modelos: não indicados pelo endpoint.")
    st.markdown(f"[Critérios IPMA]({CRITERIOS}) · [Avisos IPMA]({WARN_URL}) · "
                "[Open-Meteo — modelos](https://open-meteo.com/en/docs)")
    stale = age > timedelta(minutes=95) or age < timedelta(minutes=-5)
    if stale:
        st.warning("Análise fora do prazo esperado. Consulte diretamente o IPMA. Rascunhos bloqueados.")
    failures = {k: v for k, v in report.get("consecutive_failures", {}).items() if v}
    if failures:
        st.warning("Falhas consecutivas por fonte: " +
                   " · ".join(f"{k}: {v}" for k, v in sorted(failures.items())))

    warnings = report["warnings"]
    stamp = f"{dt(report['generatedAt']).astimezone(LISBON):%Y%m%d-%H%M}"
    try:
        destaque.mostrar(report)
    except Exception as error:  # noqa: BLE001 - o destaque não pode parar o painel
        st.warning(f"Antevisão de avisos indisponível nesta análise ({type(error).__name__}). Consulte o IPMA.")
    col_exec, col_event, col_tec = st.columns(3, vertical_alignment="center")
    with col_exec:
        try:
            pdf = executive_pdf(report["generatedAt"], json.dumps(report, default=str), REPORTS_VERSION)
            st.download_button("Relatório executivo (PDF)", pdf,
                               f"relatorio-meteorologico-obidos-{stamp}.pdf",
                               mime="application/pdf", key="pdf_exec", type="primary",
                               icon=":material/picture_as_pdf:", width="stretch",
                               help="Uma página para o executivo municipal, em linguagem simples: em resumo (o que esperar, "
                                    "o que pode acontecer, o que propomos), avisos IPMA, dia a dia, gráfico de 72 h, "
                                    "antevisão a 7 dias e últimas 24 h observadas.")
        except Exception as error:  # o relatório não pode parar o painel
            st.caption(f"Relatório executivo indisponível nesta análise ({type(error).__name__}).")
    with col_event:
        try:
            period, place, sea = eventos_opcoes.ler()
            pdf_ev = event_pdf(report["generatedAt"], json.dumps(report, default=str), REPORTS_VERSION, period, place, sea)
            name = period.replace("_", "-e-") if isinstance(period, str) else f"{period[0]}h-{period[1]}h"
            st.download_button("Eventos ao ar livre (PDF)", pdf_ev,
                               f"eventos-ar-livre-obidos-{stamp}-{name}.pdf",
                               mime="application/pdf", key="pdf_evento", type="primary",
                               icon=":material/festival:", width="stretch",
                               help="Uma página para organizadores: comunicação do SMPC (manter / condicionar / encerrar) "
                                    "com risco, período crítico e o que fazer, e antevisão a 7 dias, segundo a grelha do "
                                    "SMPC. O período, o local e a agitação marítima escolhem-se nas opções, abaixo.")
        except Exception as error:  # noqa: BLE001
            st.caption("Não foi possível obter a previsão para o local escolhido. Tente de novo dentro de minutos."
                       if eventos_opcoes.ler()[1] else
                       f"Relatório para eventos indisponível nesta análise ({type(error).__name__}).")
    with col_tec:
        try:
            pdf_tec = technical_pdf(report["generatedAt"], json.dumps(report, default=str), REPORTS_VERSION)
            st.download_button("Relatório técnico SMPC (PDF)", pdf_tec,
                               f"relatorio-tecnico-obidos-{stamp}.pdf",
                               mime="application/pdf", key="pdf_tecnico", type="primary",
                               icon=":material/analytics:", width="stretch",
                               help="Duas páginas para a equipa técnica: períodos críticos e efeitos expectáveis, "
                                    "cenário mais provável e pior cenário com probabilidades, o que diz cada modelo, "
                                    "evolução a 72 h e comparação com o observado (nowcast).")
        except Exception as error:  # noqa: BLE001
            st.caption(f"Relatório técnico indisponível nesta análise ({type(error).__name__}).")
    eventos_opcoes.mostrar()

    def events_summary():
        try:
            if not hasattr(eventos_ui.ev, "set_criteria"):  # módulo antigo em memória no Streamlit Cloud
                import importlib
                importlib.reload(eventos_ui.ev)
            eventos_ui.summary(report)
        except Exception as error:  # noqa: BLE001 - o resumo não pode parar o painel
            st.caption(f"Resumo para eventos indisponível nesta análise ({type(error).__name__}).")
    st.subheader("🎪 Eventos ao ar livre · quando emitir o relatório")
    events_summary()
    ui.hero(report)
    active = ui.official(report)
    ui.watch_banner(report)
    st.subheader("📋 Quadro-resumo · previsto e observado")
    try:
        ui.summary_table(report)
    except Exception as error:  # uma falha no quadro não pode parar o painel
        st.warning(f"Quadro-resumo indisponível nesta análise ({type(error).__name__}). "
                   "Os restantes separadores continuam válidos.")
    st.subheader("📅 Antevisão a 7 dias")
    try:
        ui.week_table(report)
    except Exception as error:
        st.caption(f"Antevisão indisponível ({type(error).__name__}).")
    with st.expander("Detalhe por parâmetro (probabilidades, concordância, critérios IPMA)", expanded=False):
        try:
            ui.cards(report)
        except Exception as error:
            st.warning(f"Detalhe indisponível ({type(error).__name__}).")

    ADVICE = {  # efeitos, autoproteção (população), medidas (eventos ao ar livre)
        "Rajada": ("Possíveis quedas de ramos e deslocação de objetos ou estruturas leves.",
                   "Recolha objetos soltos e evite zonas arborizadas durante as rajadas.",
                   "Confirme os limites do fabricante para tendas e palcos; reveja o plano de suspensão."),
        "Chuva 1h": ("Possível acumulação rápida de água em ruas e passagens baixas.",
                     "Evite atravessar vias inundadas e ajuste o trajeto.",
                     "Verifique escoamento, acessos e abrigos; reveja o plano de interrupção."),
        "Chuva 6h": ("Possível acumulação de água em zonas baixas e condicionamentos nas vias.",
                     "Evite atravessar vias inundadas e acompanhe a informação oficial.",
                     "Verifique drenagem, acessos e abrigos; reveja o plano de interrupção."),
        "Trovoada": ("Possíveis descargas elétricas, aguaceiros fortes, granizo e rajadas localizadas.",
                     "Abrigue-se num edifício; evite zonas abertas, árvores isoladas e a água.",
                     "Defina abrigo para o público e critério de interrupção ao primeiro trovão (regra dos 30 min)."),
        "Neve": ("Possível queda de neve e piso escorregadio.",
                 "Evite deslocações; se tiver de sair, informe-se sobre as estradas.",
                 "Reveja acessos, aquecimento e plano de cancelamento."),
        "Nevoeiro": ("Visibilidade muito reduzida durante um período prolongado.",
                     "Reduza a velocidade, aumente a distância de segurança e use os médios.",
                     "Reforce sinalização e iluminação de acessos e estacionamentos."),
        "Tempo Quente": ("Temperaturas máximas elevadas durante vários dias.",
                         "Beba água com frequência; evite o sol entre as 11h e as 17h; acompanhe os mais vulneráveis.",
                         "Garanta sombra, água e posto de primeiros socorros; evite horários de maior calor."),
        "Tempo Frio": ("Temperaturas mínimas muito baixas durante vários dias.",
                       "Agasalhe-se em camadas; use aquecimentos com segurança e ventile a casa.",
                       "Garanta espaços aquecidos e atenção a pessoas vulneráveis."),
        "Agitação Marítima": ("Ondulação forte na costa, com galgamentos possíveis.",
                              "Afaste-se da orla costeira, molhes e arribas; não pratique pesca nem desportos náuticos.",
                              "Suspenda atividades na praia e na Foz do Arelho; afaste o público da linha de costa."),
    }


    def peak_text(row):
        return (f"{row['source']}: {params.fmt(row['metric'], row['value'])} · "
                f"{local(row['start'])} → {local(row['end'])}")


    def message(metric, row, audience):
        effects, protect, event = ADVICE[metric]
        risk = LEVELS[row["level"]]
        label = f"{ICONS.get(risk, 'ℹ️')} Previsão · {metric} · Óbidos"
        lines = [label, f"Atualização: {local(report['generatedAt'])}",
                 f"🕒 Pico estimado: {local(row['start'])}–{local(row['end'])} · "
                 f"{params.fmt(metric, row['value'])} ({row['source']}).",
                 f"⚠️ {effects}",
                 f"✅ {event if audience == 'eventos' else protect}",
                 f"📡 Pico estimado por modelo; hora e intensidade podem variar. Avisos IPMA: {WARN_URL}"]
        matching = [w for w in active if params.matches(metric, w["phenomenon"])
                    and dt(w["start"]) < dt(row["end"]) and dt(w["end"]) > dt(row["start"])]
        if warnings is None:
            lines.append("Estado oficial indisponível no painel; confirme na fonte.")
        elif matching:
            lines.extend(f"IPMA (Leiria): {w['level']} · {w['phenomenon']} · "
                         f"{local(w['start'])}–{local(w['end'])}." for w in matching)
        else:
            lines.append("Sem aviso IPMA correspondente ao pico no feed consultado.")
        for e in report["rows"]:
            if (e["window"] == "0–24 h" and e["metric"] == metric and
                    "probability" in e and e["probability"] is not None):
                k = e["probability"][risk]
                lines.append(f"{e['source']}: {k}/{e['n']} membros ({k/e['n']:.0%}) atingem o limiar "
                             f"de referência {risk.lower()} em algum momento da janela de 24 h.")
        return "\n".join(lines)


    def table(rows):
        data = []
        for r in rows:
            if "value" in r:
                result = peak_text(r)
                note = " / ".join((ICONS.get(LEVELS[r["level"]], ""), LEVELS[r["level"]])).strip(" /")
            else:
                result = f"{r['n']}/{r['N']} membros válidos"
                p = r["probability"]
                note = "Não quantificável" if p is None else "; ".join(
                    f"{k}: {x}/{r['n']} ({x/r['n']:.0%})" for k,x in p.items())
            data.append({"Janela": r["window"], "Fenómeno": r["metric"], "Fonte": r["source"],
                         "Pico / amostra": result, "Sinal / frequência no ensemble": note})
        if data:
            st.dataframe(data, hide_index=True)
        else:
            st.info("Dados insuficientes para esta janela.")


    t_map, t_meteo, t_traj, t_obs, t_hist, t_ep, public, events, tech = st.tabs(
        ["🗺️ Mapa · observações e avisos", "📈 Meteogramas", "🌀 Trajetórias", "📡 Observado e radar", "📚 Eventos passados",
         "🗂️ Histórico de episódios", "🏠 Comunicado à população", "🎪 Eventos ao ar livre", "⚙️ Detalhe técnico"])
    with t_ep:
        repo, token = setting("SMPC_REPO") or DEFAULT_REPO, setting("SMPC_GITHUB_TOKEN")
        ui.episodes(lambda path: read_archive(repo, token, path))
    with t_map:
        try:
            mapa.show(report)
        except Exception as error:  # o mapa não pode parar o painel
            st.warning(f"Mapa indisponível ({type(error).__name__}). Consulte os avisos no IPMA.")
            st.link_button("Avisos IPMA", WARN_URL)
    with t_meteo:
        ui.meteograms(report)
    with t_traj:
        show_storm(report.get("storm"))
    with t_obs:
        show_observed(report.get("observed"))
    with t_hist:
        ui.past_events(report)
    short = [r for r in report["rows"] if r["window"] != "+72 a +168 h"]
    with tech:
        st.subheader("Notificações desta análise")
        for alert in report.get("alerts", []):
            st.code(alert, language=None)
        if not report.get("alerts"):
            st.caption("Nenhuma notificação: notifica-se risco Amarelo ou superior nas próximas 72 h "
                       "(uma vez por subida de nível) e o fim de um risco Laranja ou superior.")
        st.subheader("Alterações detetadas para revisão")
        for change in report["changes"]:
            st.write(change)
        if not report["changes"]:
            st.caption("Sem alteração detetada pelas regras implementadas.")
        st.caption("A janela 0–6 h é previsão; as observações IPMA e o radar estão no separador «Observado e radar».")
        table(short)
        if report["changes"] and not stale:
            draft = (f"🧭 SMPC Óbidos · {local(report['generatedAt'])}\n" +
                     "\n".join(report["changes"]) +
                     f"\nConfirmar validade, exposição local e medidas. Fonte oficial: {WARN_URL}")
            st.text_area("Rascunho técnico · WhatsApp / Telegram", draft, height=180)
        st.subheader("Cenários a 3–7 dias")
        stamp = report.get("extendedAt")
        if stamp:
            st.caption(f"Última avaliação alargada: {local(stamp)}. Percentagens: membros válidos que atingem o limiar.")
            if datetime.now(timezone.utc) - dt(stamp) > timedelta(hours=7):
                st.warning("Avaliação alargada antiga.")
        table(report.get("extendedRows", []))
        for name in sorted(set(report["issues"]) | set(report.get("extendedIssues", {}))):
            st.warning(f"{name}: dados indisponíveis numa das últimas avaliações; consultar o registo da execução.")

    def channel_message(audience):
        """Mensagem que os canais de notificação (Telegram / ntfy) publicam: avisos IPMA, PT + EN."""
        st.subheader("📢 Notificação de avisos · Telegram / ntfy")
        if warnings is None:
            st.warning("Avisos IPMA indisponíveis nesta análise: não há mensagem para mostrar.")
            return
        items = official_mod.episodes(active)
        if audience == "eventos":  # a agitação marítima aplica-se à costa, não aos eventos ao ar livre
            items = [e for e in items if "agita" not in (e.get("phenomenon") or "").lower()]
        if not items:
            st.caption("Sem avisos IPMA em terra em vigor ou previstos para Leiria." if audience == "eventos" else
                       "Sem avisos IPMA em vigor ou previstos para Leiria: os canais não publicam nada.")
            return
        sent = {(e["phenomenon"], e["level"]) for e in report.get("public_items") or []}
        for e in items:
            if (e["phenomenon"], e["level"]) in sent:
                e["change"] = next(x.get("change") for x in report["public_items"]
                                   if (x["phenomenon"], x["level"]) == (e["phenomenon"], e["level"]))
        title, body, _ = official_mod.message(items)
        st.caption(f"{title} · mesma mensagem nos separadores «Comunicado à população» e «Eventos ao ar livre» · "
                   + (f"enviada nesta análise: {', '.join(f'{p} {l}' for p, l in sorted(sent))}" if sent else
                      "nada de novo enviado nesta análise (os canais não repetem o mesmo nível no mesmo período ou dia)"))
        st.text_area("Mensagem (português e inglês) · validar antes de reenviar", body, height=320,
                     key=f"channel-{audience}")
        st.download_button("Descarregar mensagem (.txt)", body, "avisos-meteorologicos-obidos.txt",
                           key=f"channel-dl-{audience}")
        st.divider()

    for tab, audience in [(public, "população"), (events, "eventos")]:
        with tab:
            if audience == "eventos":
                events_summary()
                st.divider()
            channel_message(audience)
            st.subheader("Picos previstos para as próximas 24 horas")
            options = [r for r in short if r["window"] == "0–24 h" and "value" in r and r["level"] > 0
                       and dt(r["end"]) > datetime.now(timezone.utc)
                       and not (audience == "eventos" and r["metric"] == "Agitação Marítima")]
            for row in sorted(options, key=lambda r: (-r["level"], r["end"])):
                st.markdown(f"**{ICONS[LEVELS[row['level']]]} Sinal de modelo · {row['metric']} · {peak_text(row)}**")
                effects, protect, event = ADVICE[row["metric"]]
                st.write(effects)
                st.write(event if audience == "eventos" else protect)
            if not options:
                st.caption("Sem pico acima dos limiares calculados nos dados disponíveis.")
            if options and not stale:
                selected = st.selectbox("Pico para o rascunho", options, key=audience,
                                        format_func=lambda r: f"{r['metric']} · {peak_text(r)}")
                draft = message(selected["metric"], selected, audience)
                st.text_area("Rascunho para WhatsApp / Telegram · validar antes de usar",
                             value=draft, height=240)
                st.download_button("Descarregar texto", draft, f"meteo-{audience}.txt")

            land = (lambda ws: [w for w in ws if audience != "eventos" or "agita" not in (w.get("phenomenon") or "").lower()])
            if (land(active) or land(report.get("withdrawn") or [])) and not stale:
                choices = [(w, False) for w in land(active)] + [(w, True) for w in land(report.get("withdrawn") or [])]
                w, removed = st.selectbox("Aviso IPMA ou atualização", choices, key=f"official-{audience}",
                    format_func=lambda item: ("Anterior · " if item[1] else "") +
                    f"{item[0]['level']} · {item[0]['phenomenon']} · {local(item[0]['start'])}")
                header = ("ℹ️ Atualização de aviso anterior" if removed else
                          f"{ICONS[w['level']]} Aviso IPMA {w['level']}")
                text = [f"{header} · {w['phenomenon']} · Leiria / Óbidos",
                        f"Atualização: {local(report['generatedAt'])}.",
                        f"Validade {'anterior' if removed else 'indicada'}: {local(w['start'])}–{local(w['end'])}."]
                if removed:
                    text.append("O aviso anterior já não consta com os mesmos dados. Consulte os avisos em vigor antes de alterar medidas.")
                else:
                    metric = params.metric_for(w["phenomenon"])
                    if metric == "Chuva 1h":
                        metric = "Chuva 6h"
                    if w["description"]:
                        text.append(w["description"])
                    if metric in ADVICE:
                        effects, protect, event = ADVICE[metric]
                        text += [f"⚠️ {effects}", f"✅ {event if audience == 'eventos' else protect}"]
                    else:
                        text.append("✅ Siga as indicações da Proteção Civil e confirme as medidas para este fenómeno.")
                text.append(f"Fonte: IPMA · {WARN_URL}")
                st.text_area("Rascunho de aviso ou atualização · validar antes de usar", "\n".join(text), height=220,
                             key=f"draft-{audience}-{w['start']}-{w['level']}-{removed}")


panel()
