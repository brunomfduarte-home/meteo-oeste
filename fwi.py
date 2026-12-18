"""Índice Meteorológico de Incêndio (FWI) — sistema canadiano (Van Wagner, 1987), usado pelo IPMA.

Entradas diárias às 12 UTC: temperatura a 2 m (°C), humidade relativa (%), vento a 10 m (km/h)
e precipitação acumulada nas 24 h anteriores (mm).
"""
import math

# Fatores de duração do dia (hemisfério norte, tabelas de Van Wagner usadas na Europa)
LE = [6.5, 7.5, 9.0, 12.8, 13.9, 13.9, 12.4, 10.9, 9.4, 8.0, 7.0, 6.0]   # DMC
LF = [-1.6, -1.6, -1.6, 0.9, 3.8, 5.8, 6.4, 5.0, 2.4, 0.4, -1.6, -1.6]   # DC

START = {"ffmc": 85.0, "dmc": 6.0, "dc": 15.0}  # valores iniciais padrão (arranque)


def ffmc(t, h, w, r, prev):
    mo = 147.2 * (101.0 - prev) / (59.5 + prev)
    if r > 0.5:
        rf = r - 0.5
        if mo > 150.0:
            mo = (mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo)) * (1.0 - math.exp(-6.93 / rf))
                  + 0.0015 * (mo - 150.0) ** 2 * math.sqrt(rf))
        else:
            mo = mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo)) * (1.0 - math.exp(-6.93 / rf))
        mo = min(mo, 250.0)
    ed = 0.942 * h ** 0.679 + 11.0 * math.exp((h - 100.0) / 10.0) + 0.18 * (21.1 - t) * (1.0 - math.exp(-0.115 * h))
    if mo > ed:
        ko = 0.424 * (1.0 - (h / 100.0) ** 1.7) + 0.0694 * math.sqrt(w) * (1.0 - (h / 100.0) ** 8)
        kd = ko * 0.581 * math.exp(0.0365 * t)
        m = ed + (mo - ed) * 10.0 ** (-kd)
    else:
        ew = (0.618 * h ** 0.753 + 10.0 * math.exp((h - 100.0) / 10.0)
              + 0.18 * (21.1 - t) * (1.0 - math.exp(-0.115 * h)))
        if mo < ew:
            k1 = 0.424 * (1.0 - ((100.0 - h) / 100.0) ** 1.7) + 0.0694 * math.sqrt(w) * (1.0 - ((100.0 - h) / 100.0) ** 8)
            kw = k1 * 0.581 * math.exp(0.0365 * t)
            m = ew - (ew - mo) * 10.0 ** (-kw)
        else:
            m = mo
    return max(0.0, min(101.0, 59.5 * (250.0 - m) / (147.2 + m)))


def dmc(t, h, r, prev, month):
    t = max(t, -1.1)
    rk = 1.894 * (t + 1.1) * (100.0 - h) * LE[month - 1] * 1e-6
    if r > 1.5:
        re = 0.92 * r - 1.27
        mo = 20.0 + math.exp(5.6348 - prev / 43.43)
        if prev <= 33.0:
            b = 100.0 / (0.5 + 0.3 * prev)
        elif prev <= 65.0:
            b = 14.0 - 1.3 * math.log(prev)
        else:
            b = 6.2 * math.log(prev) - 17.2
        mr = mo + 1000.0 * re / (48.77 + b * re)
        pr = max(244.72 - 43.43 * math.log(mr - 20.0), 0.0)
    else:
        pr = prev
    return max(0.0, pr + 100.0 * rk)


def dc(t, r, prev, month):
    t = max(t, -2.8)
    pe = max((0.36 * (t + 2.8) + LF[month - 1]) / 2.0, 0.0)
    if r > 2.8:
        rd = 0.83 * r - 1.27
        qo = 800.0 * math.exp(-prev / 400.0)
        qr = qo + 3.937 * rd
        dr = max(400.0 * math.log(800.0 / qr), 0.0)
    else:
        dr = prev
    return max(0.0, dr + pe)


def isi(w, ffmc_v):
    mo = 147.2 * (101.0 - ffmc_v) / (59.5 + ffmc_v)
    ff = 19.115 * math.exp(-0.1386 * mo) * (1.0 + mo ** 5.31 / 4.93e7)
    return ff * math.exp(0.05039 * w)


def bui(dmc_v, dc_v):
    if dmc_v <= 0.4 * dc_v:
        u = 0.8 * dmc_v * dc_v / (dmc_v + 0.4 * dc_v) if dmc_v + dc_v > 0 else 0.0
    else:
        u = dmc_v - (1.0 - 0.8 * dc_v / (dmc_v + 0.4 * dc_v)) * (0.92 + (0.0114 * dmc_v) ** 1.7)
    return max(u, 0.0)


def fwi(isi_v, bui_v):
    fd = 0.626 * bui_v ** 0.809 + 2.0 if bui_v <= 80.0 else 1000.0 / (25.0 + 108.64 * math.exp(-0.023 * bui_v))
    b = 0.1 * isi_v * fd
    return math.exp(2.72 * (0.434 * math.log(b)) ** 0.647) if b > 1.0 else b


def step(state, t, h, w, r, month):
    """Avança um dia. Devolve o novo estado com todos os índices."""
    h = max(0.0, min(100.0, h))
    w = max(0.0, w)
    r = max(0.0, r)
    f = ffmc(t, h, w, r, state["ffmc"])
    d = dmc(t, h, r, state["dmc"], month)
    c = dc(t, r, state["dc"], month)
    i = isi(w, f)
    u = bui(d, c)
    x = fwi(i, u)
    return {"ffmc": f, "dmc": d, "dc": c, "isi": i, "bui": u, "fwi": x, "dsr": 0.0272 * x ** 1.77}


def run(days, state=None):
    """days: lista de dicts {date, t, h, w, r}. Devolve a lista de estados diários."""
    state = dict(state or START)
    out = []
    for d in days:
        if None in (d.get("t"), d.get("h"), d.get("w"), d.get("r")):
            out.append(None)  # dia sem dados: mantém o estado anterior
            continue
        state = step(state, d["t"], d["h"], d["w"], d["r"], d["date"].month)
        out.append(dict(state))
    return out
