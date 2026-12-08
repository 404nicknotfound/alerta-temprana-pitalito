"""Indicadores de lluvia para crecientes súbitas e inundaciones.

Las crecientes súbitas de ríos y quebradas de montaña dependen de tres
cosas: cuánta lluvia cae en un día, cuánta se acumula en pocos días y qué
tan saturado estaba el suelo antes (si el suelo ya está lleno, casi toda la
lluvia nueva escurre). Se usan tres indicadores sencillos y explicables:

    lluvia_24h  lluvia del día sobre la cuenca (mm)
    lluvia_72h  lluvia del día y de los dos anteriores (mm)
    ipa         índice de precipitación antecedente: lluvia de los 30 días
                previos, ponderada con un factor de olvido k = 0,9 por día
                (lo de ayer pesa 1, lo de anteayer 0,9, ...). Kohler y
                Linsley (1951), muy usado en sistemas de alerta temprana.
"""

from __future__ import annotations

from datetime import date, timedelta

K_OLVIDO = 0.9
DIAS_IPA = 30


def lluvia_cuenca(diarios: dict[str, dict[str, dict]], ids: list[str]) -> dict[str, float]:
    """Promedia la lluvia diaria de los puntos de una cuenca.

    ``diarios`` = {id_punto: {fecha: {"lluvia": mm, ...}}}. Solo se devuelven
    las fechas en que todos los puntos tienen dato.
    """
    fechas = set.intersection(*(set(diarios[i]) for i in ids))
    return {f: round(sum(diarios[i][f]["lluvia"] for i in ids) / len(ids), 2) for f in sorted(fechas)}


def _dias_antes(fecha: str, n: int) -> list[str]:
    d = date.fromisoformat(fecha)
    return [str(d - timedelta(days=k)) for k in range(1, n + 1)]


def indicadores(lluvia: dict[str, float], fecha: str) -> dict | None:
    """Indicadores de creciente para ``fecha``; None si falta información."""
    if fecha not in lluvia:
        return None
    previos = _dias_antes(fecha, DIAS_IPA)
    if any(f not in lluvia for f in previos[:2]):
        return None
    disponibles = [f for f in previos if f in lluvia]
    if len(disponibles) < DIAS_IPA * 0.8:
        return None
    ipa = sum(K_OLVIDO ** (k - 1) * lluvia.get(f, 0.0) for k, f in enumerate(previos, start=1))
    return {
        "lluvia_24h": round(lluvia[fecha], 1),
        "lluvia_72h": round(lluvia[fecha] + lluvia[previos[0]] + lluvia[previos[1]], 1),
        "ipa": round(ipa, 1),
    }


def serie_indicadores(lluvia: dict[str, float]) -> dict[str, dict]:
    """Indicadores para todas las fechas posibles de una serie."""
    salida = {}
    for f in lluvia:
        valor = indicadores(lluvia, f)
        if valor is not None:
            salida[f] = valor
    return salida
