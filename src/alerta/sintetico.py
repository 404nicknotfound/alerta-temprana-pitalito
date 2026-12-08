"""Datos meteorológicos sintéticos con la forma de una respuesta de Open-Meteo.

Sirven para las pruebas automáticas y para ver el widget sin conexión. El
escenario es inventado pero plausible para el Valle de Laboyos: un veranillo
de dos semanas en el norte del municipio (riesgo de incendio) y un aguacero
fuerte pronosticado sobre la cuenca alta del Guarapas (riesgo de creciente).
NUNCA se publican como datos reales: el JSON lleva ``"demo": true``.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

NORTE_SECO = {"regueros", "guacacallo", "la_laguna", "chillurco", "pitalito", "calamo_urbano"}
SUR_LLUVIOSO = {"guarapas_palestina", "guarapas_quebradon", "charguayaco", "palmarito", "guarapas_urbano", "bruselas"}


def _serie_punto(zid: str, inicio: date, dias: int, hoy: date) -> dict:
    rng = random.Random(zid)
    desfase_t = rng.uniform(-1.5, 1.5)
    tiempos, temp, hr, viento, lluvia = [], [], [], [], []
    for n in range(dias):
        d = inicio + timedelta(days=n)
        dias_a_hoy = (d - hoy).days
        seco = zid in NORTE_SECO and -14 <= dias_a_hoy <= 2
        aguacero = zid in SUR_LLUVIOSO and dias_a_hoy in (0, 1)
        prob_lluvia = 0.08 if seco else 0.55
        lluvia_dia = rng.gammavariate(0.9, 7.0) if rng.random() < prob_lluvia else 0.0
        if seco:
            lluvia_dia = min(lluvia_dia, 0.6)
        if aguacero:
            lluvia_dia = 38.0 + rng.uniform(0, 14) if dias_a_hoy == 1 else 24.0 + rng.uniform(0, 8)
        horas_lluvia = rng.sample(range(13, 22), k=4)  # aguaceros de la tarde
        for h in range(24):
            ciclo = math.sin((h - 9) / 24 * 2 * math.pi)
            t = 19.5 + desfase_t + 5.5 * ciclo + (2.5 if seco else 0.0) + rng.gauss(0, 0.6)
            humedad = 78 - 20 * ciclo - (14 if seco else 0) + rng.gauss(0, 3)
            tiempos.append(f"{d}T{h:02d}:00")
            temp.append(round(t, 1))
            hr.append(int(min(max(humedad, 25), 100)))
            viento.append(round(max(4 + 6 * max(ciclo, 0) + (5 if seco else 0) + rng.gauss(0, 1.5), 0.5), 1))
            lluvia.append(round(lluvia_dia / 4, 1) if h in horas_lluvia else 0.0)
    return {"time": tiempos, "temperature_2m": temp, "relative_humidity_2m": hr,
            "wind_speed_10m": viento, "precipitation": lluvia}


def respuestas_sinteticas(zonas: list[dict], hoy: date, dias_pasados: int, dias_pronostico: int) -> list[dict]:
    inicio = hoy - timedelta(days=dias_pasados)
    total = dias_pasados + dias_pronostico
    return [{
        "latitude": z["lat"], "longitude": z["lon"], "elevation": 1300.0,
        "hourly": _serie_punto(z["id"], inicio, total, hoy),
    } for z in zonas]
