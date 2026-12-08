"""Niveles de riesgo, umbrales y recomendaciones al público.

Se usan cuatro niveles de RIESGO INDICATIVO (no son alertas oficiales):
1 Bajo, 2 Moderado, 3 Alto, 4 Muy alto. A propósito no se usan los nombres
"alerta amarilla/naranja/roja", que en Colombia corresponden a las alertas
oficiales que declaran el IDEAM y los consejos de gestión del riesgo
(Ley 1523 de 2012).

Umbrales:
- Calibrados (``config/umbrales.json``): percentiles de la climatología local
  de cada punto, con pisos absolutos para no marcar "alto" en lugares donde
  el índice casi siempre es mínimo.
- Provisionales (``UMBRALES_PROVISIONALES``): se usan mientras no exista la
  calibración local. Los de incendio corresponden a los cortes de clase del
  FWI que usa EFFIS/GWIS, desplazados un nivel hacia abajo para un clima
  húmedo andino; los de lluvia son conservadores para cuencas de montaña.
"""

from __future__ import annotations

PERCENTILES = (50, 75, 80, 85, 90, 95, 97, 98, 99, 99.5)

NIVELES = {
    1: {"etiqueta": "Bajo", "color": "#2E7D32"},
    2: {"etiqueta": "Moderado", "color": "#F9A825"},
    3: {"etiqueta": "Alto", "color": "#EF6C00"},
    4: {"etiqueta": "Muy alto", "color": "#C62828"},
}

# Pisos absolutos que acompañan a los percentiles.
PISO_FWI = {"moderado": 2.0, "alto": 5.2, "muy_alto": 11.2}
PISO_LLUVIA_24H = (10.0, 20.0, 30.0)
PISO_LLUVIA_72H = (25.0, 45.0, 65.0)

UMBRALES_PROVISIONALES = {
    "incendio": {"moderado": 5.2, "alto": 11.2, "muy_alto": 21.3},
    "creciente": {
        "lluvia_24h": [15.0, 30.0, 45.0],
        "lluvia_72h": [35.0, 60.0, 85.0],
        # Con ~1.260 mm/año el IPA (k = 0,9) promedia unos 34 mm; "saturado" ≈ el doble.
        "ipa_saturado": 70.0,
    },
}

RECOMENDACIONES = {
    "incendio": {
        1: "Condiciones poco favorables para incendios. Mantenga las precauciones de siempre.",
        2: "La vegetación empieza a secarse. No haga quemas y no deje fogatas ni colillas encendidas.",
        3: "Vegetación seca: un descuido puede iniciar un incendio que se propague rápido. "
           "No queme basuras ni rastrojos y reporte cualquier humo de inmediato.",
        4: "Peligro muy alto de incendio de la cobertura vegetal. Evite cualquier uso de fuego al "
           "aire libre y tenga identificada una ruta de salida si vive cerca de zonas boscosas.",
    },
    "creciente": {
        1: "Lluvias sin señales de crecientes importantes.",
        2: "Lluvias fuertes posibles. Esté atento al nivel de ríos y quebradas cercanos.",
        3: "Probabilidad de crecientes súbitas. No cruce ríos ni quebradas crecidas y aléjese de las orillas.",
        4: "Riesgo muy alto de crecientes e inundaciones. Si vive en la ribera, prepare su plan "
           "familiar de emergencia y siga las indicaciones de los organismos de socorro.",
    },
}


def construir_umbrales(percentiles: dict) -> dict:
    """Convierte los percentiles de ``calibrar.py`` en umbrales por punto."""
    umbrales = {"incendio": {}, "creciente": {}}
    for zid, p in percentiles.get("incendio", {}).items():
        f = p["fwi"]
        umbrales["incendio"][zid] = {
            "moderado": round(max(f["p75"], PISO_FWI["moderado"]), 2),
            "alto": round(max(f["p90"], PISO_FWI["alto"]), 2),
            "muy_alto": round(max(f["p97"], PISO_FWI["muy_alto"]), 2),
        }
    for zid, p in percentiles.get("creciente", {}).items():
        umbrales["creciente"][zid] = {
            "lluvia_24h": [round(max(p["lluvia_24h"][k], piso), 1)
                           for k, piso in zip(("p95", "p99", "p99.5"), PISO_LLUVIA_24H)],
            "lluvia_72h": [round(max(p["lluvia_72h"][k], piso), 1)
                           for k, piso in zip(("p95", "p99", "p99.5"), PISO_LLUVIA_72H)],
            "ipa_saturado": round(p["ipa"]["p90"], 1),
        }
    return umbrales


def umbral_incendio(umbrales: dict | None, zid: str) -> tuple[dict, bool]:
    """Umbrales de incendio del punto y si son calibrados (True) o provisionales."""
    if umbrales and zid in umbrales.get("incendio", {}):
        return umbrales["incendio"][zid], True
    return UMBRALES_PROVISIONALES["incendio"], False


def umbral_creciente(umbrales: dict | None, zid: str) -> tuple[dict, bool]:
    if umbrales and zid in umbrales.get("creciente", {}):
        return umbrales["creciente"][zid], True
    return UMBRALES_PROVISIONALES["creciente"], False


def nivel_incendio(valor_fwi: float, u: dict) -> int:
    if valor_fwi >= u["muy_alto"]:
        return 4
    if valor_fwi >= u["alto"]:
        return 3
    if valor_fwi >= u["moderado"]:
        return 2
    return 1


def _nivel_por_cortes(valor: float, cortes: list[float]) -> int:
    nivel = 1
    for i, corte in enumerate(cortes, start=2):
        if valor >= corte:
            nivel = i
    return nivel


def nivel_creciente(ind: dict, u: dict) -> tuple[int, list[str]]:
    """Nivel de creciente y los motivos que lo explican."""
    n24 = _nivel_por_cortes(ind["lluvia_24h"], u["lluvia_24h"])
    n72 = _nivel_por_cortes(ind["lluvia_72h"], u["lluvia_72h"])
    nivel = max(n24, n72)
    motivos = []  # sin cifras: los milímetros ya se muestran aparte
    if n24 >= 2:
        motivos.append("lluvia fuerte en el día")
    if n72 >= 2:
        motivos.append("mucha lluvia acumulada en tres días")
    if ind["ipa"] >= u["ipa_saturado"]:
        motivos.append("suelo saturado por lluvias de días anteriores")
        if nivel >= 2:
            nivel = min(nivel + 1, 4)
    return nivel, motivos


def motivos_incendio(dia_fwi: dict, meteo: dict | None, dias_sin_lluvia: int) -> list[str]:
    """Explicación corta y legible del nivel de incendio.

    Los días sin lluvia no se repiten aquí porque el widget los muestra siempre.
    """
    motivos = []
    if dias_sin_lluvia >= 10 and dia_fwi["dc"] < 150:
        motivos.append("más de una semana sin lluvia")
    if dia_fwi["ffmc"] >= 85:
        motivos.append("hojarasca y pasto muy secos")
    if dia_fwi["dc"] >= 150:
        motivos.append("sequía acumulada en el suelo")
    if meteo:
        if meteo.get("hr_min") is not None and meteo["hr_min"] <= 45:
            motivos.append(f"humedad mínima de {meteo['hr_min']:.0f} %")
        if meteo.get("viento_max") is not None and meteo["viento_max"] >= 20:
            motivos.append(f"viento de hasta {meteo['viento_max']:.0f} km/h")
        if meteo.get("tmax") is not None and meteo["tmax"] >= 28:
            motivos.append(f"temperatura máxima de {meteo['tmax']:.0f} °C")
    return motivos
