"""Destaque no topo do painel: avisos do IPMA emitidos, possível emissão muito provável até 7 dias.

Usa a mesma antevisão dos relatórios (antevisao_avisos.py). Sem avisos nem critérios atingidos, não ocupa espaço.
"""
from datetime import datetime, timezone
from html import escape

import streamlit as st

import antevisao_avisos as av
import tempestade

EMOJI = {"vento": "💨", "chuva": "🌧️", "trovoada": "⛈️", "mar": "🌊", "neve": "🌨️", "nevoeiro": "🌫️", "calor": "🌡️",
         "frio": "❄️", "atencao": "⚠️"}
PONTO = {1: "🟡", 2: "🟠", 3: "🔴"}


def html(report, now=None):
    """HTML do destaque, ou texto vazio se não houver nada a destacar."""
    now = now or datetime.now(timezone.utc)
    itens = av.linhas(report, now)
    tend = av.tendencias(report, now)
    if not itens and not tend:
        return ""
    storm = tempestade.atual(report.get("named_storm"), now)
    falhou = report.get("warnings") is None
    out = []
    if storm and any(i["temporal"] for i in itens):
        out.append(f"<div style='font-weight:700;margin-bottom:6px'>🌀 {escape(tempestade.frase(storm))}</div>")
    for i in itens:
        nivel, nome = av.NIVEL[i["nivel"]], i["fenomeno"].lower()
        linhas = []
        if i["emitido"]:
            titulo = f"Aviso {nivel} do IPMA para {nome}"
            linhas.append(f"🕒 {i['quando']}")
        else:
            titulo = f"Possível emissão de aviso {nivel} para {nome}"
            motivo = i["motivo"][:1].upper() + i["motivo"][1:]
            linhas.append(f"❓ Motivo: {motivo}")
            if i["quando"]:
                linhas.append(f"🕒 {i['quando']}")
        if i["valor"]:
            linhas.append(f"📏 {i['valor']}")
        if i["pico"]:
            linhas.append(f"⏱️ {i['pico']}")
        if not i["emitido"]:
            linhas.append("📢 IPMA indisponível, confirme em ipma.pt" if falhou else
                          "📢 Previsão do SMPC. Aviso do IPMA ainda não emitido")
        out.append(
            f"<div style='border-left:8px solid {av.COR[i['nivel']]};background:{av.COR[i['nivel']]}22;border-radius:8px;"
            "padding:10px 14px;margin-bottom:8px'>"
            f"<div style='font-size:1.08rem;font-weight:700'>{PONTO[i['nivel']]} {EMOJI[i['icone']]} {escape(titulo)}</div>"
            "<div style='display:flex;flex-wrap:wrap;gap:2px 18px;margin-top:4px;font-size:.95rem'>"
            + "".join(f"<span>{escape(x)}</span>" for x in linhas) + "</div></div>")
    if tend:
        out.append("<div style='font-weight:700;margin:10px 0 6px'>🔭 Depois das 72 h, muito provável</div>")
    for i in tend:
        linhas = [f"❓ Motivo: {i['motivo'][:1].upper() + i['motivo'][1:]}", f"🗓️ {i['quando']}",
                  f"📏 {i['valor']}" if i["valor"] else "", f"🎯 {i['confianca'][:1].upper() + i['confianca'][1:]}"]
        out.append(
            f"<div style='border:2px dashed {av.COR[i['nivel']]};border-radius:8px;padding:8px 14px;margin-bottom:8px'>"
            f"<div style='font-weight:700'>{PONTO[i['nivel']]} {EMOJI[i['icone']]} "
            f"Possível aviso {av.NIVEL[i['nivel']]} para {escape(i['fenomeno'].lower())}</div>"
            "<div style='display:flex;flex-wrap:wrap;gap:2px 18px;margin-top:4px;font-size:.92rem'>"
            + "".join(f"<span>{escape(x)}</span>" for x in linhas if x) + "</div></div>")
    return "".join(out)


def mostrar(report):
    texto = html(report)
    if texto:
        st.subheader("⚠️ Avisos meteorológicos · emitidos e previstos")
        st.markdown(texto, unsafe_allow_html=True)
