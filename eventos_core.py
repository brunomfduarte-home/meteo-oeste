"""Proposta do SMPC para eventos ao ar livre a 3 e 7 dias e quando emitir o relatório (sem Streamlit:
usado pelo painel e pelo feed da Plataforma SMPC)."""
from datetime import datetime, timedelta

import evento_report as ev

H0, H1 = ev.DIA_TODO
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
        dec = ev.decision(rows, ev.period_warnings(report, d, rows[0]["h"], H1), ev.antecedent_rain(report, d, rows[0]["h"]))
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
    name = lambda d: (("hoje " if d["k"] == 0 else "amanhã " if d["k"] == 1 else f"{DIAS[d['date'].weekday()]} ")
                      + f"{d['date']:%d/%m}")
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
                       "(24 horas de cada dia). O relatório pode ser impresso a pedido.")




def feed(report):
    """Secção «eventos» do feed.json: proposta por dia, recomendação e um aviso (popup) para a Plataforma SMPC."""
    now, days = week(report)
    kind, text = advice(days)
    near = [d for d in days if d["k"] < 3 and d["dec"]["level"] > 0 and not d["past"]]
    top = max([d["dec"]["level"] for d in near] + [0])
    cor = {0: "#2e9e4f", 1: "#f6d21b", 2: "#f07f13", 3: "#d7263d"}
    plain = text.replace("**", "")
    tipo = {"error": "emitir", "warning": "emitir", "info": "acompanhar", "success": "nenhum"}[kind]
    # chave estável: muda só quando mudam os dias ou o nível (para a plataforma não repetir o mesmo popup)
    chave = "eventos-" + ("-".join(f"{d['date']:%Y%m%d}{d['dec']['level']}" for d in near) or "nenhum")
    return {
        "tipo": tipo,  # emitir · acompanhar · nenhum
        "emitir_relatorio": tipo == "emitir",
        "nivel": top, "cor": cor[top],
        "mensagem": plain,
        "horario": "0h–24h",
        "dias": [{
            "data": d["date"].isoformat(), "nivel": d["dec"]["level"], "cor": cor[d["dec"]["level"]],
            "proposta": ev.DECISION[d["dec"]["level"]][0],
            "risco": d["dec"]["risk"], "periodo_critico": d["dec"]["period"],
            "efeitos": d["dec"].get("effects"), "o_que_fazer": d["dec"]["actions"],
            "rajada_max_kmh": round(d["gust"]), "chuva_mm": round(d["rain"], 1),
            "relatorio": d["k"] < 3,
        } for d in days],
        "popup": {
            "mostrar": tipo == "emitir",
            "chave": chave,
            "titulo": ("Emitir relatório para eventos ao ar livre" if tipo == "emitir" else
                       "Eventos ao ar livre: acompanhar" if tipo == "acompanhar" else "Eventos ao ar livre: sem relatório"),
            "texto": plain,
            "cor": cor[top],
            "acao": {"texto": "Abrir painel e imprimir o relatório para eventos",
                     "url": "https://meteo-oeste-smpc-obidos.streamlit.app/"},
        },
    }
