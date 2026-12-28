"""Parâmetros dos avisos meteorológicos do IPMA (Portugal continental, distrito de Leiria).

Critérios: https://www.ipma.pt/pt/enciclopedia/otempo/sam/index.html?page=criterios.xml
(confirmados a 28/12/2026)

- Vento: o critério do continente é a RAJADA MÁXIMA (70–90 / 91–130 / >130 km/h, litoral).
  O vento médio é mostrado à parte, só como informação (não há critério IPMA no continente).
- Precipitação: 10–20 / 21–40 / >40 mm em 1 h; 30–40 / 41–60 / >60 mm em 6 h.
- Trovoada: critério qualitativo do IPMA (condições favoráveis a fenómenos localizados, severos ou
  extremos, com chuva 10–20 / 20–40 / ≥40 mm/1 h e rajadas 70–90 / ≥90 km/h). Aqui é estimada com
  CAPE ≥ 400 J/kg (ambiente convectivo) combinado com a chuva em 1 h e a rajada dessa hora.
- Neve (cota abaixo de 1000 m): 1–5 / 6–15 / >15 cm de acumulação (aqui em 24 h).
- Nevoeiro: duração ≥ 48 / ≥ 72 / ≥ 96 h (aqui horas seguidas com visibilidade < 1000 m).
- Tempo quente (Leiria): Tmax 31–35 / 36–40 / >40 °C durante pelo menos 48 h.
- Tempo frio (Leiria): Tmin −1 a −3 / −4 a −6 / < −6 °C durante pelo menos 48 h.
- Agitação marítima (critério de 17/12/2026): potência das ondas, Hs² × T/2, com T = período de pico.
  Costa ocidental: 80–150 / 150–350 / >350 kW/m. O IPMA baixa o vermelho para 300 kW/m quando a maré
  passa de 3,5 m em Cascais; aqui isso não é calculado.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

H = timedelta(hours=1)
LISBON = ZoneInfo("Europe/Lisbon")
# cores dos avisos (iguais em todo o painel, mapa e relatório): amarelo, laranja, vermelho
WARN_COLORS = {1: "#f6d21b", 2: "#f07f13", 3: "#d7263d"}
LEVELS = ["Sem aviso meteorológico IPMA", "Amarelo", "Laranja", "Vermelho"]
CAPE_MIN = 400      # J/kg: ambiente favorável a convecção (indicativo)
FOG_VIS = 1000      # m: definição de nevoeiro

# chave: rótulo, unidade, tipo de agregação, limiares (Amarelo, Laranja, Vermelho), comparações,
# fenómeno IPMA, grupo de fontes (atm/marine), ensembles, critério em texto, valor de vigilância
METRICS = {
    "Rajada": dict(label="Vento · rajada máxima", unit="km/h", kind="max", var="wind_gusts_10m",
                   thr=(70, 91, 130), cmp=("ge", "ge", "gt"), phen=("vento",), group="atm", ens=True,
                   crit="Rajada máxima: 70–90 / 91–130 / >130 km/h", watch=49),
    "Vento médio": dict(label="Vento · velocidade média", unit="km/h", kind="max", var="wind_speed_10m",
                        thr=None, phen=(), group="atm", ens=True,
                        crit="Sem critério IPMA no continente (os avisos de vento usam a rajada máxima)"),
    "Chuva 1h": dict(label="Precipitação em 1 h", unit="mm/1h", kind="max", var="precipitation",
                     thr=(10, 21, 40), cmp=("ge", "ge", "gt"), phen=("precipitação", "precipitacao"),
                     group="atm", ens=False, skip=("ECMWF",), crit="10–20 / 21–40 / >40 mm em 1 h", watch=7),
    "Chuva 6h": dict(label="Precipitação em 6 h", unit="mm/6h", kind="sum6", var="precipitation",
                     thr=(30, 41, 60), cmp=("ge", "ge", "gt"), phen=("precipitação", "precipitacao"),
                     group="atm", ens=True, crit="30–40 / 41–60 / >60 mm em 6 h", watch=21),
    "Trovoada": dict(label="Trovoada", unit="nível", kind="trov", var="cape",
                     thr=(1, 2, 3), cmp=("ge", "ge", "ge"), phen=("trovoada",), group="atm", ens=True,
                     crit=f"Estimada: CAPE ≥ {CAPE_MIN} J/kg com chuva ≥10/20/40 mm/1h ou rajada ≥70/90 km/h",
                     watch=1),
    "Neve": dict(label="Neve · acumulação em 24 h", unit="cm", kind="sum24", var="snowfall",
                 thr=(1, 6, 15), cmp=("ge", "ge", "gt"), phen=("neve",), group="atm", ens=True,
                 crit="Cota < 1000 m: 1–5 / 6–15 / >15 cm", watch=0.5),
    "Nevoeiro": dict(label="Nevoeiro · duração", unit="h", kind="fog", var="visibility",
                     thr=(48, 72, 96), cmp=("ge", "ge", "ge"), phen=("nevoeiro",), group="atm", ens=True,
                     crit=f"Horas seguidas com visibilidade < {FOG_VIS} m: ≥48 / ≥72 / ≥96 h", watch=24),
    "Tempo Quente": dict(label="Tempo quente · Tmax (48 h)", unit="°C", kind="tmax2", var="temperature_2m",
                         thr=(31, 36, 40), cmp=("ge", "ge", "gt"), phen=("tempo quente",), group="atm",
                         ens=True, crit="Tmax ≥ 48 h: 31–35 / 36–40 / >40 °C (Leiria)", watch=29),
    "Tempo Frio": dict(label="Tempo frio · Tmin (48 h)", unit="°C", kind="tmin2", var="temperature_2m",
                       thr=(-1, -4, -6), cmp=("ge", "ge", "gt"), down=True, phen=("tempo frio",),
                       group="atm", ens=True, crit="Tmin ≥ 48 h: −1 a −3 / −4 a −6 / < −6 °C (Leiria)",
                       watch=1),
    "Agitação Marítima": dict(label="Agitação marítima · potência das ondas", unit="kW/m", kind="max",
                              var="wave_power", thr=(80, 150, 350), cmp=("ge", "gt", "gt"),
                              phen=("agitação", "agitacao"), group="marine", ens=False,
                              crit="Potência das ondas (Hs² × T/2): 80–150 / 150–350 / >350 kW/m", watch=60),
}

# Variáveis pedidas ao Open-Meteo e unidades esperadas
ATM_VARS = {"precipitation": "mm", "wind_gusts_10m": "km/h", "wind_speed_10m": "km/h", "temperature_2m": "°C",
            "snowfall": "cm", "visibility": "m", "cape": "J/kg", "wind_direction_10m": "°",
            "apparent_temperature": "°C"}
MARINE_VARS = {"wave_height": "m", "swell_wave_height": "m", "wave_period": "s", "wave_peak_period": "s",
               "wave_direction": "°"}
SIGNED = {"temperature_2m", "apparent_temperature"}  # variáveis que podem ser negativas

# Séries dos meteogramas: chave, título, unidade, variável, transformação, métrica associada, referência
SERIES = [
    ("Rajada", "💨 Vento · rajada máxima (critério IPMA)", "km/h", "wind_gusts_10m", "raw", ("Rajada",), None),
    ("Vento médio", "🌬️ Vento · velocidade média (sem critério IPMA)", "km/h", "wind_speed_10m", "raw", (), None),
    ("Chuva 1h", "🌧️ Precipitação em 1 h", "mm/1h", "precipitation", "raw", ("Chuva 1h",), None),
    ("Chuva 6h", "🌧️ Precipitação em 6 h", "mm/6h", "precipitation", "sum6", ("Chuva 6h",), None),
    ("CAPE", "⛈️ Trovoada · energia convectiva (CAPE)", "J/kg", "cape", "raw", (),
     (CAPE_MIN, "favorável a trovoada")),
    ("Temperatura", "🌡️ Temperatura a 2 m", "°C", "temperature_2m", "raw", ("Tempo Quente", "Tempo Frio"), None),
    ("Visibilidade", "🌫️ Nevoeiro · visibilidade", "m", "visibility", "raw", (), (FOG_VIS, "nevoeiro (< 1 km)")),
    ("Neve 24h", "🌨️ Neve · acumulação em 24 h", "cm", "snowfall", "sum24", ("Neve",), None),
    ("Potência das ondas", "🌊 Agitação marítima · potência das ondas (critério IPMA)", "kW/m", "wave_power", "raw",
     ("Agitação Marítima",), None),
    ("Ondas", "🌊 Ondas · altura significativa (sem critério próprio)", "m", "wave_height", "raw", (), None),
]
PROB_SERIES = {"Rajada": "Rajada", "Chuva 6h": "Chuva 6h", "Neve 24h": "Neve"}  # probabilidade horária


def peak_period(name, data, t):
    """Período de pico (s). Só o ECMWF WAM o publica com esse nome. O período do GFS-Wave (PERPW) já é o de
    pico; os do MF-Wave (VTM10) e do ECMWF (mwp) são de energia, cerca de 0,9 vezes o de pico (JONSWAP)."""
    tp = ((data.get("wave_peak_period") or {}).get(0) or {}).get(t)
    if tp:
        return tp
    tm = ((data.get("wave_period") or {}).get(0) or {}).get(t)
    return None if not tm else tm if name == "GFS-Wave" else tm / 0.9


def wave_power(name, data):
    """Potência das ondas (kW/m) hora a hora, pela fórmula do IPMA: Hs² × T/2."""
    heights = (data.get("wave_height") or {}).get(0) or {}
    out = {t: h * h * tp / 2 for t, h in heights.items() if (tp := peak_period(name, data, t))}
    return {0: out} if out else {}


def has_levels(key):
    return bool(METRICS[key].get("thr"))


def level(key, v):
    m = METRICS[key]
    thr = m.get("thr")
    if not thr or v is None:
        return 0
    s = -1 if m.get("down") else 1
    out = 0
    for k, (t, op) in enumerate(zip(thr, m.get("cmp", ("ge", "ge", "gt"))), 1):
        if (s * v >= s * t) if op == "ge" else (s * v > s * t):
            out = k
    return out


def sign(key):
    return -1 if METRICS[key].get("down") else 1


def fmt(key, v):
    """Valor com unidade, para texto."""
    if v is None:
        return "—"
    unit = METRICS[key]["unit"]
    if unit == "nível":
        return LEVELS[int(v)] if v else "sem trovoada prevista"
    return f"{v:g} {unit}"


def matches(key, phenomenon):
    """O aviso IPMA (fenómeno) corresponde ao parâmetro? «Neve» não pode apanhar «Nevoeiro»."""
    p = (phenomenon or "").strip().lower()
    return any(p == x or (p.startswith(x) and x != "neve") for x in METRICS[key]["phen"])


def metric_for(phenomenon):
    return next((k for k in METRICS if METRICS[k]["phen"] and matches(k, phenomenon)), None)


def applies(key, name, sources):
    """A fonte serve para este parâmetro?"""
    service, _, ensemble = sources[name]
    m = METRICS[key]
    if (service == "marine") != (m["group"] == "marine"):
        return False
    if ensemble and not m["ens"]:
        return False
    return name not in m.get("skip", ())


def members(data):
    """{var: {membro: série}} → lista de membros {var: série}."""
    ids = sorted({i for per in data.values() for i in per})
    return [{var: per.get(i, {}) for var, per in data.items()} for i in ids]


def rolling(values, t, n):
    xs = [values.get(t - i * H) for i in range(n)]
    return None if any(x is None for x in xs) else sum(xs)


def _local_days(series, start, end):
    days = {}
    for t, v in series.items():
        if start - 24 * H <= t <= end + 24 * H:
            days.setdefault(t.astimezone(LISBON).date(), []).append(v)
    return {d: vs for d, vs in days.items() if len(vs) >= 20}  # dia quase completo


def windows(key, member, start, end):
    """Valores candidatos (valor, início, fim) de um membro na janela ]start, end]."""
    m = METRICS[key]
    kind, series = m["kind"], member.get(m["var"]) or {}
    if kind == "max":
        for t, v in series.items():
            if start < t <= end:
                yield v, t - H, t
    elif kind in ("sum6", "sum24"):
        n = 6 if kind == "sum6" else 24
        for t in series:
            # janelas alinhadas com as saídas de 6 h (UTC); não soma períodos sobrepostos de 1 h
            if start <= t - n * H and t <= end and t.hour % 6 == 0:
                v = rolling(series, t, n)
                if v is not None:
                    yield round(v, 2), t - n * H, t
    elif kind == "trov":
        rain, gust = member.get("precipitation") or {}, member.get("wind_gusts_10m") or {}
        for t, cape in series.items():
            if not start < t <= end:
                continue
            lv = 0
            if cape >= CAPE_MIN:
                lv = max(level("Chuva 1h", rain.get(t)), level("Rajada", gust.get(t)))
            yield lv, t - H, t
    elif kind == "fog":
        run, first = 0, None
        for t in sorted(series):
            if not start < t <= end:
                continue
            if series[t] < FOG_VIS:
                run, first = run + 1, first or t
                yield run, first - H, t
            else:
                run, first = 0, None
        if not any(start < t <= end for t in series):
            return
        yield 0, start, start  # há dados, sem nevoeiro
    elif kind in ("tmax2", "tmin2"):
        days = _local_days(series, start, end)
        agg = max if kind == "tmax2" else min
        daily = {d: agg(vs) for d, vs in days.items()}
        first_day, last_day = start.astimezone(LISBON).date(), end.astimezone(LISBON).date()
        for d in sorted(daily):
            nxt = d + timedelta(days=1)
            if nxt not in daily or d < first_day or nxt > last_day:
                continue
            # persistência de 48 h: o pior valor que se mantém nos dois dias seguidos
            v = min(daily[d], daily[nxt]) if kind == "tmax2" else max(daily[d], daily[nxt])
            t0 = datetime.combine(d, datetime.min.time(), LISBON).astimezone(timezone.utc)
            yield round(v, 1), t0, t0 + 48 * H


def peak(key, member, start, end):
    """Pior valor (mais gravoso) do membro na janela."""
    s = sign(key)
    found = list(windows(key, member, start, end))
    return max(found, key=lambda x: s * x[0]) if found else None


def series_value(values, t, transform):
    if transform == "raw":
        return values.get(t)
    return rolling(values, t, 6 if transform == "sum6" else 24)
