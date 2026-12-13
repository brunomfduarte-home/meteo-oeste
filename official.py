"""Avisos oficiais do IPMA: agrupamento, regra contra repetição e mensagem bilingue.

Regra contra repetição
- Os avisos do mesmo fenómeno e nível que se sobrepõem ou se tocam (até 1 h de intervalo) são
  agrupados num único episódio. O IPMA reemite muitas vezes o mesmo aviso só com outra hora.
- Um episódio só é notificado se for NOVO: não há notificação anterior do mesmo fenómeno com nível
  igual ou superior que se sobreponha ao período ou que seja do mesmo dia.
- Ajustes de horas, prolongamentos e reemissões não geram nova notificação.
- Um AGRAVAMENTO (nível superior ao já notificado) é sempre notificado.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")


def dt(value):
    t = datetime.fromisoformat(value)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

LEVEL_N = {"Amarelo": 1, "Laranja": 2, "Vermelho": 3}
DOT = {"Amarelo": "🟡", "Laranja": "🟠", "Vermelho": "🔴"}
LEVEL_EN = {"Amarelo": "Yellow", "Laranja": "Orange", "Vermelho": "Red"}
PHEN = {  # emoji, inglês, medida de autoproteção (PT), (EN)
    "Agitação Marítima": ("🌊", "Coastal event",
                          "Afaste-se da orla costeira, molhes e arribas; não pratique pesca nem desportos náuticos.",
                          "Keep away from the shoreline, piers and cliffs; avoid fishing and water sports."),
    "Precipitação": ("🌧️", "Rain",
                     "Limpe sarjetas e caleiras só se for seguro; nunca atravesse vias inundadas; evite caves e zonas baixas.",
                     "Never drive or walk through flooded roads; stay away from low-lying areas and basements."),
    "Vento": ("💨", "Wind",
              "Fixe objetos soltos; evite circular junto a árvores, andaimes e estruturas; conduza com cuidado.",
              "Secure loose objects; keep away from trees, scaffolding and structures; drive carefully."),
    "Trovoada": ("⛈️", "Thunderstorm",
                 "Abrigue-se num edifício; evite zonas abertas, árvores isoladas e a água.",
                 "Take shelter indoors; avoid open areas, isolated trees and water."),
    "Tempo Quente": ("🌡️", "Hot weather",
                     "Beba água com frequência; evite o sol entre as 11h e as 17h; acompanhe idosos, crianças e doentes.",
                     "Drink water often; avoid the sun between 11:00 and 17:00; check on the elderly, children and the sick."),
    "Tempo Frio": ("❄️", "Cold weather",
                   "Agasalhe-se em camadas; use aquecimentos com segurança e ventile a casa; atenção aos mais vulneráveis.",
                   "Dress in layers; use heaters safely and keep rooms ventilated; check on vulnerable people."),
    "Nevoeiro": ("🌫️", "Fog",
                 "Reduza a velocidade, aumente a distância de segurança e use os médios.",
                 "Slow down, keep a safe distance and use dipped headlights."),
    "Neve": ("🌨️", "Snow",
             "Evite deslocações; se tiver de sair, leve correntes e informe-se sobre as estradas.",
             "Avoid travel; if you must go out, carry snow chains and check road conditions."),
}
TIMELINE = "https://www.ipma.pt/pt/otempo/prev-sam/timeline.jsp?p=LRA"
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def episodes(warnings):
    """Agrupa avisos do mesmo fenómeno e nível que se sobrepõem ou se tocam."""
    groups = {}
    for w in sorted(warnings or [], key=lambda w: (w["phenomenon"], w["level"], w["start"])):
        key = (w["phenomenon"], w["level"])
        start, end = dt(w["start"]), dt(w["end"])
        eps = groups.setdefault(key, [])
        if eps and start <= dt(eps[-1]["end"]) + timedelta(hours=1):
            last = eps[-1]
            last["end"] = max(dt(last["end"]), end).isoformat()
            last["description"] = w.get("description") or last["description"]
        else:
            eps.append({"phenomenon": w["phenomenon"], "level": w["level"], "start": start.isoformat(),
                        "end": end.isoformat(), "description": w.get("description") or ""})
    return [e for eps in groups.values() for e in eps]


def _day(t):
    return dt(t).astimezone(LISBON).date()


def _covers(n, e):
    """A notificação n já cobre o episódio e (mesmo fenómeno, nível igual ou superior, mesmo período ou dia)."""
    if n["phenomenon"] != e["phenomenon"]:
        return False
    overlap = dt(n["start"]) <= dt(e["end"]) and dt(e["start"]) <= dt(n["end"])
    same_day = _day(n["start"]) <= _day(e["start"]) <= _day(n["end"])
    return overlap or same_day


def diff(notified, warnings, now, min_level=1, phenomena=None):
    """Devolve (episódios a notificar, estado atualizado)."""
    state = [n for n in (notified or []) if dt(n["end"]) > now - timedelta(hours=1)]
    out = []
    for e in sorted(episodes(warnings), key=lambda e: (-LEVEL_N[e["level"]], e["start"])):
        if LEVEL_N[e["level"]] < min_level or (phenomena and e["phenomenon"] not in phenomena):
            continue
        related = [n for n in state if _covers(n, e)]
        top = max((LEVEL_N[n["level"]] for n in related), default=0)
        if top >= LEVEL_N[e["level"]]:
            for n in related:  # acompanha o ajuste de horas sem notificar
                if LEVEL_N[n["level"]] >= LEVEL_N[e["level"]]:
                    n["start"] = min(dt(n["start"]), dt(e["start"])).isoformat()
                    n["end"] = max(dt(n["end"]), dt(e["end"])).isoformat()
            continue
        out.append({**e, "change": "agravamento" if top else "novo"})
        state.append({k: e[k] for k in ("phenomenon", "level", "start", "end")})
    return out, state


def _when(t, en=False):
    x = dt(t).astimezone(LISBON)
    return f"{x.day} {(MONTHS if en else MESES)[x.month - 1]} {x:%H:%M}"


def message(items):
    """Mensagem bilingue (PT + EN) no formato do canal, com medidas de autoproteção."""
    pt = ["📢 AVISOS METEOROLÓGICOS 📢"]
    en = ["🇬🇧 WEATHER WARNINGS"]
    for e in items:
        emoji, name_en, tip_pt, tip_en = PHEN.get(e["phenomenon"], ("⚠️", e["phenomenon"], "", ""))
        up = " ⬆️ agravamento" if e.get("change") == "agravamento" else ""
        up_en = " ⬆️ upgraded" if e.get("change") == "agravamento" else ""
        pt += ["", f"{DOT[e['level']]} {emoji} {e['phenomenon']} – {e['level']}{up}",
               f"[{_when(e['start'])} – {_when(e['end'])}]"]
        if e.get("description"):
            pt.append(e["description"])
        if tip_pt:
            pt.append(f"🛡️ {tip_pt}")
        en += ["", f"{DOT[e['level']]} {emoji} {name_en} – {LEVEL_EN[e['level']]}{up_en}",
               f"[{_when(e['start'], True)} – {_when(e['end'], True)}]"]
        if tip_en:
            en.append(f"🛡️ {tip_en}")
    footer = ["", f"👉 Acompanhe os avisos meteorológicos / Follow the weather warnings: {TIMELINE}",
              "ℹ️ Informação gerada automaticamente a partir dos avisos do IPMA. / "
              "Automatically generated from IPMA warnings.",
              "💬 SMPC Óbidos"]
    top = max(LEVEL_N[e["level"]] for e in items)
    title = f"{DOT[{1: 'Amarelo', 2: 'Laranja', 3: 'Vermelho'}[top]]} Avisos meteorológicos · Óbidos"
    return title, "\n".join(pt + [""] + en + footer), {1: 3, 2: 4, 3: 5}[top]
