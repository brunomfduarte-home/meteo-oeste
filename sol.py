"""Nascer e pôr do sol em Óbidos (algoritmo da NOAA, erro de cerca de 1 minuto), sem consultar a Internet."""
from datetime import datetime, timedelta, timezone
from math import acos, asin, cos, degrees, radians, sin, tan
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")
LAT, LON = 39.36, -9.16


def nascer_por(dia, lat=LAT, lon=LON):
    """(nascer, pôr) do sol nesse dia, em hora de Lisboa."""
    lon_e = lon
    t = (dia.toordinal() + 1721424.5 + 0.5 - 2451545.0) / 36525  # séculos julianos ao meio-dia
    l0 = radians((280.46646 + t * (36000.76983 + t * 0.0003032)) % 360)
    m = radians(357.52911 + t * (35999.05029 - 0.0001537 * t))
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centro = (sin(m) * (1.914602 - t * (0.004817 + 0.000014 * t)) + sin(2 * m) * (0.019993 - 0.000101 * t)
              + sin(3 * m) * 0.000289)
    omega = radians(125.04 - 1934.136 * t)
    lon = radians(degrees(l0) + centro - 0.00569 - 0.00478 * sin(omega))
    obl = radians(23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60 + 0.00256 * cos(omega))
    decl = asin(sin(obl) * sin(lon))
    y = tan(obl / 2) ** 2
    eq = 4 * degrees(y * sin(2 * l0) - 2 * e * sin(m) + 4 * e * y * sin(m) * cos(2 * l0)
                     - 0.5 * y * y * sin(4 * l0) - 1.25 * e * e * sin(2 * m))
    ha = degrees(acos(cos(radians(90.833)) / (cos(radians(lat)) * cos(decl)) - tan(radians(lat)) * tan(decl)))
    base = datetime(dia.year, dia.month, dia.day, tzinfo=timezone.utc)
    meio = 720 - 4 * lon_e - eq
    return tuple((base + timedelta(minutes=meio + s * 4 * ha)).astimezone(LISBON) for s in (-1, 1))
