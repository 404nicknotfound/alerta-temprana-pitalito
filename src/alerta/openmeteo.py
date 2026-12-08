"""Cliente mínimo para Open-Meteo y conversión de datos horarios a diarios.

Open-Meteo es gratuito para uso no comercial (menos de 10.000 llamadas al
día) y sus datos se publican con licencia CC BY 4.0: toda página que los
muestre debe enlazar a https://open-meteo.com/.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import date, timedelta

import requests

URL_PRONOSTICO = "https://api.open-meteo.com/v1/forecast"
URL_HISTORICO_PRONOSTICO = "https://historical-forecast-api.open-meteo.com/v1/forecast"
URL_REANALISIS = "https://archive-api.open-meteo.com/v1/archive"

VARIABLES_HORARIAS = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation")
AGENTE = "alerta-temprana-pitalito/1.0 (+https://github.com/)"


class ErrorOpenMeteo(RuntimeError):
    pass


def descargar(puntos: list[dict], url: str, zona_horaria: str, intentos: int = 4,
              **parametros) -> list[dict]:
    """Descarga datos horarios para varios puntos en una sola petición.

    Devuelve una lista (mismo orden que ``puntos``) con la respuesta de cada
    punto: llaves ``latitude``, ``longitude``, ``elevation`` y ``hourly``.
    """
    params = {
        "latitude": ",".join(f"{p['lat']:.4f}" for p in puntos),
        "longitude": ",".join(f"{p['lon']:.4f}" for p in puntos),
        "hourly": ",".join(VARIABLES_HORARIAS),
        "timezone": zona_horaria,
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        **parametros,
    }
    espera = 5.0
    for intento in range(1, intentos + 1):
        try:
            r = requests.get(url, params=params, headers={"User-Agent": AGENTE}, timeout=90)
        except requests.RequestException as exc:  # red caída, DNS, tiempo agotado
            error = f"error de red: {exc}"
        else:
            if r.status_code == 200:
                datos = r.json()
                return datos if isinstance(datos, list) else [datos]
            error = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code < 500 and r.status_code != 429:
                raise ErrorOpenMeteo(error)
        if intento < intentos:
            time.sleep(espera)
            espera *= 2
    raise ErrorOpenMeteo(f"Open-Meteo no respondió tras {intentos} intentos ({error})")


def _por_hora(hourly: dict) -> dict[str, dict[str, float | None]]:
    """Reorganiza el bloque ``hourly`` como {"AAAA-MM-DDTHH:MM": {variable: valor}}."""
    tabla: dict[str, dict[str, float | None]] = {}
    for i, marca in enumerate(hourly["time"]):
        tabla[marca] = {v: hourly[v][i] for v in VARIABLES_HORARIAS}
    return tabla


def diario_para_fwi(hourly: dict, minimo_horas_lluvia: int = 20) -> list[dict]:
    """Convierte datos horarios en las entradas diarias que exige el FWI.

    - temperatura, humedad y viento: valor de las 12:00 hora local;
    - lluvia: acumulado de 24 h que termina al mediodía (13:00 del día anterior
      a 12:00 del día). En Open-Meteo el valor horario de precipitación es la
      suma de la hora anterior a la marca de tiempo.

    Los días sin dato al mediodía o con menos de ``minimo_horas_lluvia`` horas
    de precipitación se descartan, y la serie se corta en el primer hueco
    para no inventar continuidad.
    """
    tabla = _por_hora(hourly)
    fechas = sorted({m[:10] for m in tabla})
    salida = []
    for f in fechas:
        medio_dia = tabla.get(f"{f}T12:00")
        if not medio_dia or any(medio_dia[v] is None for v in VARIABLES_HORARIAS[:3]):
            if salida:
                break
            continue
        d = date.fromisoformat(f)
        horas = [f"{d - timedelta(days=1)}T{h:02d}:00" for h in range(13, 24)] + [f"{f}T{h:02d}:00" for h in range(0, 13)]
        valores = [tabla[h]["precipitation"] for h in horas if h in tabla and tabla[h]["precipitation"] is not None]
        if len(valores) < minimo_horas_lluvia:
            if salida:
                break
            continue
        salida.append({
            "fecha": f,
            "temp": float(medio_dia["temperature_2m"]),
            "hr": float(medio_dia["relative_humidity_2m"]),
            "viento": float(medio_dia["wind_speed_10m"]),
            "lluvia": round(sum(valores) * 24 / len(valores), 2),
        })
    return salida


def diario_meteo(hourly: dict) -> dict[str, dict]:
    """Resumen diario (00:00–23:00 local) útil para mostrar y para crecientes."""
    acumulado: dict[str, dict] = defaultdict(lambda: {"lluvia": 0.0, "horas": 0, "lluvia_max_1h": 0.0,
                                                      "tmax": None, "hr_min": None, "viento_max": None})
    for i, marca in enumerate(hourly["time"]):
        f = marca[:10]
        dia = acumulado[f]
        p = hourly["precipitation"][i]
        if p is not None:
            dia["lluvia"] += p
            dia["horas"] += 1
            dia["lluvia_max_1h"] = max(dia["lluvia_max_1h"], p)
        for var, clave, fn in (("temperature_2m", "tmax", max), ("relative_humidity_2m", "hr_min", min),
                               ("wind_speed_10m", "viento_max", max)):
            v = hourly[var][i]
            if v is not None:
                dia[clave] = v if dia[clave] is None else fn(dia[clave], v)
    salida = {}
    for f, dia in sorted(acumulado.items()):
        if dia["horas"] >= 20:
            salida[f] = {
                "lluvia": round(dia["lluvia"] * 24 / dia["horas"], 2),
                "lluvia_max_1h": round(dia["lluvia_max_1h"], 2),
                "tmax": dia["tmax"],
                "hr_min": dia["hr_min"],
                "viento_max": dia["viento_max"],
            }
    return salida
