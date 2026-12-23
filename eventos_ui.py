"""Resumo no painel: critérios SMPC para eventos ao ar livre, proposta a 3 e 7 dias e quando emitir o relatório."""
from datetime import datetime, timedelta, timezone
from html import escape

import streamlit as st

import evento_report as ev

H0, H1 = 10, 21
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
COLORS = {0: ("#2e8b3d", "#ffffff"), 1: ("#f5d000", "#1d2433"), 2: ("#ef7d00", "#1d2433"), 3: ("#c8102e", "#ffffff")}


def week(report, days=7):
    """Proposta do SMPC para cada dia (horário do evento), com a mesma regra do relatório para eventos."""
    ev.set_criteria("smpc")
    now = datetime.fromisoformat(report["generatedAt"].replace("Z", "+00:00")).astimezone(ev.LISBON)
    out = []
    for k in range(days):
        d = now.date() + timedelta(days=k)
        rows = [r for r in ev.hourly(report, d, H0, H1) if r.get("gust") is not None]
        if k == 0:
            rows = [r for r in rows if r["h"] >= now.hour] or rows
        if not rows:
            continue
        dec = ev.decision(rows, ev.warnings_for(report, d), ev.antecedent_rain(report, d, rows[0]["h"]))
        temps = [r["temp"] for r in rows if r.get("temp") is not None]
        out.append({"date": d, "k": k, "dec": dec, "gust": max(r["gust"] for r in rows),
                    "rain": sum(r.get("rain") or 0 for r in rows),
                    "tmin": min(temps) if temps else None, "tmax": max(temps) if temps else None,
                    "past": k == 0 and now.hour > H1})
    return now, out


def advice(days):
    """Quando emitir o relatório para organizadores."""
    near = [d for d in days if d["k"] < 3 and d["dec"]["level"] > 0 and not d["past"]]
    far = [d for d in days if d["k"] >= 3 and d["dec"]["level"] > 0]
    name = lambda d: ("hoje" if d["k"] == 0 else "amanhã" if d["k"] == 1 else f"{DIAS[d['date'].weekday()]} {d['date']:%d/%m}")
    if near:
        top = max(d["dec"]["level"] for d in near)
        word = ev.DECISION[top][0].lower()
        kind = "error" if top >= 2 else "warning"
        return kind, (f"**Emitir o relatório para os organizadores** de eventos {', '.join(name(d) for d in near)}: "
                      f"proposta **{word}**. Enviar pelo canal único e repetir se a previsão mudar de nível.")
    if far:
        return "info", (f"Sem necessidade de relatório nos próximos 3 dias. **Acompanhar** "
                        f"{', '.join(name(d) for d in far)}: nível previsto ≥ amarelo — emitir quando entrar nos 3 dias.")
    return "success", ("Sem necessidade de relatório para organizadores: nenhum critério atingido nos próximos 7 dias "
                       "(horário 10h–21h). O relatório pode ser impresso a pedido.")


def chip(d):
    lv = d["dec"]["level"]
    bg, fg = COLORS[lv]
    word = ev.DECISION[lv][0]
    when = "hoje" if d["k"] == 0 else "amanhã" if d["k"] == 1 else DIAS[d["date"].weekday()]
    detail = (f"≋ {round(d['gust'])} km/h · ☂ {d['rain']:.1f} mm".replace(".", ",")
              + (f" · {round(d['tmin'])}–{round(d['tmax'])} °C" if d["tmin"] is not None else ""))
    period = escape(d["dec"]["period"]) if lv else "&nbsp;"
    risk = escape(d["dec"]["risk"]) if lv else "sem critérios atingidos"
    return (f"<div style='flex:1 1 118px;min-width:118px;background:{bg};color:{fg};border-radius:10px;"
            f"padding:8px 9px;opacity:{0.55 if d['past'] else 1}' title='{risk}'>"
            f"<div style='font-size:.78rem;opacity:.9'>{when} {d['date']:%d/%m}</div>"
            f"<div style='font-weight:700;font-size:.95rem;margin:1px 0 3px'>{word}</div>"
            f"<div style='font-size:.74rem'>{detail}</div>"
            f"<div style='font-size:.72rem;font-weight:600;margin-top:2px'>{period}</div></div>")


CRITERIA_MD = """
| Nível | Proposta | Rajadas | Chuva 1 h | Chuva 6 h | Trovoada |
|---|---|---|---|---|---|
| 🟢 Verde | **Manter** | < 38 km/h | < 2 mm | < 10 mm | sem trovoada |
| 🟡 Amarelo | **Condicionar** | 38–60 km/h | 2–9 mm | 10–29 mm | prevista na região |
| 🟠 Laranja | **Encerrar** | 61–90 km/h ou aviso amarelo IPMA | 10–20 mm ou aviso amarelo | 30–40 mm | primeiro trovão ou aviso amarelo |
| 🔴 Vermelho | **Encerrar** e evacuar | > 90 km/h ou aviso laranja/vermelho | > 20 mm ou aviso laranja/vermelho | > 40 mm | aviso laranja/vermelho |

Basta um critério para aplicar o nível · horário do evento 10h–21h · valor mais provável · calor e frio pelos avisos IPMA
(Leiria) · com mais de 30 mm nas 48 h anteriores a chuva em 6 h sobe um nível · vale o limite do fabricante se for mais
baixo (insufláveis 38 km/h) · medir o vento no local.

**Quando emitir o relatório:** algum dia dos próximos 3 com nível amarelo ou superior → emitir aos organizadores
(laranja/vermelho: contactar de imediato). Nível ≥ amarelo só a 4–7 dias → acompanhar e emitir quando entrar nos 3 dias.
"""


def summary(report):
    """Bloco do painel: quando emitir, 3 dias + 7 dias e critérios."""
    now, days = week(report)
    if not days:
        st.caption("Resumo para eventos indisponível nesta análise.")
        return
    kind, text = advice(days)
    getattr(st, kind)(text, icon=":material/festival:")
    near = "".join(chip(d) for d in days if d["k"] < 3)
    far = "".join(chip(d) for d in days if d["k"] >= 3)
    st.markdown(
        "<div style='display:flex;gap:14px;flex-wrap:wrap;align-items:flex-start'>"
        "<div style='flex:3 1 360px'><div style='font-size:.8rem;font-weight:600;margin-bottom:4px'>"
        "Próximos 3 dias · relatório</div>"
        f"<div style='display:flex;gap:6px;flex-wrap:wrap'>{near}</div></div>"
        "<div style='flex:4 1 460px'><div style='font-size:.8rem;font-weight:600;margin-bottom:4px'>"
        "Dias 4 a 7 · antevisão</div>"
        f"<div style='display:flex;gap:6px;flex-wrap:wrap'>{far}</div></div></div>",
        unsafe_allow_html=True)
    st.caption(f"Proposta do SMPC para o horário 10h–21h, previsão de {now:%d/%m %Hh%M}. "
               "Passe o rato sobre um dia para ver o risco.")
    with st.expander("Critérios do SMPC para eventos ao ar livre e quando emitir o relatório"):
        st.markdown(CRITERIA_MD)
