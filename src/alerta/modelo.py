"""Modelo de probabilidad de incendio (fase 2).

Las mismas funciones construyen las características para entrenar
(``scripts/entrenar_modelo.py``) y para pronosticar (``pipeline.py``). Así se
evita el error clásico de calcular las variables de una forma al entrenar y
de otra en producción.

El modelo exportado es una regresión logística guardada como JSON (medias,
desviaciones y coeficientes), de modo que el pipeline diario no necesita
scikit-learn: basta una suma ponderada y una función sigmoide.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

CARACTERISTICAS = (
    "fwi", "ffmc", "dmc", "dc", "isi", "bui",
    "temp", "hr", "viento",
    "lluvia_24h", "lluvia_7d", "lluvia_30d", "dias_sin_lluvia",
    "sin_dia", "cos_dia",
)


def tabla_caracteristicas(entradas: list[dict], serie_fwi: list) -> dict[str, dict]:
    """{fecha: {característica: valor}} a partir de las entradas diarias y su serie FWI."""
    por_fecha = {d.fecha: d for d in serie_fwi}
    lluvias: list[float] = []
    sin_lluvia = 0
    tabla = {}
    for e in entradas:
        lluvias.append(e["lluvia"])
        sin_lluvia = 0 if e["lluvia"] >= 1.0 else sin_lluvia + 1
        d = por_fecha.get(e["fecha"])
        if d is None or len(lluvias) < 30:
            continue
        dia_anio = date.fromisoformat(e["fecha"]).timetuple().tm_yday
        tabla[e["fecha"]] = {
            "fwi": d.fwi, "ffmc": d.ffmc, "dmc": d.dmc, "dc": d.dc, "isi": d.isi, "bui": d.bui,
            "temp": e["temp"], "hr": e["hr"], "viento": e["viento"],
            "lluvia_24h": e["lluvia"], "lluvia_7d": sum(lluvias[-7:]), "lluvia_30d": sum(lluvias[-30:]),
            "dias_sin_lluvia": sin_lluvia,
            "sin_dia": math.sin(2 * math.pi * dia_anio / 365.25),
            "cos_dia": math.cos(2 * math.pi * dia_anio / 365.25),
        }
    return tabla


def cargar(ruta: Path) -> dict | None:
    if not ruta.exists():
        return None
    modelo = json.loads(ruta.read_text(encoding="utf-8"))
    return modelo if set(modelo.get("caracteristicas", [])) <= set(CARACTERISTICAS) else None


def probabilidad(modelo: dict, x: dict) -> float:
    z = modelo["intercepto"]
    for nombre, media, desv, coef in zip(modelo["caracteristicas"], modelo["medias"], modelo["desviaciones"], modelo["coeficientes"]):
        z += coef * (x[nombre] - media) / desv
    return 1.0 / (1.0 + math.exp(-max(min(z, 40.0), -40.0)))


def nivel(modelo: dict, p: float) -> int:
    moderado, alto, muy_alto = modelo["umbrales_probabilidad"]
    return 4 if p >= muy_alto else 3 if p >= alto else 2 if p >= moderado else 1
