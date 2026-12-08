"""Genera ``docs/data/riesgo.json`` con el riesgo de hoy y los dos días siguientes.

Uso:
    python -m alerta.pipeline                  # datos reales de Open-Meteo
    python -m alerta.pipeline --demo           # datos sintéticos (sin internet)

Si Open-Meteo falla, el programa termina con error y NO toca el JSON ya
publicado: el sitio sigue mostrando la última versión buena y el widget
avisa cuántas horas tiene.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import crecientes, fwi, modelo, niveles, openmeteo

RAIZ = Path(__file__).resolve().parents[2]
DIAS_PASADOS = 92        # arranque del FWI (el código de sequía tiene memoria larga) e índice antecedente
DIAS_PRONOSTICO = 4
DIAS_A_MOSTRAR = 3       # hoy, mañana y pasado mañana
LLUVIA_SIGNIFICATIVA = 1.0  # mm en 24 h

AVISO = ("Riesgo indicativo calculado automáticamente a partir de pronósticos meteorológicos. "
         "No reemplaza las alertas oficiales del IDEAM ni las instrucciones del Consejo Municipal "
         "de Gestión del Riesgo de Desastres. Ante una emergencia llame al 119.")


def dias_sin_lluvia(entradas: list[dict], hasta: str) -> int:
    """Días consecutivos, terminando en ``hasta``, con menos de 1 mm de lluvia."""
    cuenta = 0
    for dia in reversed([e for e in entradas if e["fecha"] <= hasta]):
        if dia["lluvia"] >= LLUVIA_SIGNIFICATIVA:
            break
        cuenta += 1
    return cuenta


def _resumen(zonas: list[dict], fechas: list[str]) -> dict:
    resumen = {}
    for amenaza in ("incendio", "creciente"):
        por_dia = []
        for i, f in enumerate(fechas):
            con_dato = [(z, z[amenaza]["dias"][i]) for z in zonas if amenaza in z and z[amenaza]["dias"][i]]
            maximo = max((d["nivel"] for _, d in con_dato), default=None)
            conteo = {str(n): sum(1 for _, d in con_dato if d["nivel"] == n) for n in niveles.NIVELES}
            criticas = [z["nombre"] for z, d in sorted(con_dato, key=lambda x: -x[1]["nivel"]) if d["nivel"] >= 3]
            por_dia.append({"fecha": f, "nivel_max": maximo, "conteo": conteo, "zonas_alto_o_mas": criticas})
        resumen[amenaza] = por_dia
    return resumen


def construir_reporte(config: dict, respuestas: list[dict], umbrales: dict | None,
                      ahora: datetime, demo: bool = False, modelo_incendio: dict | None = None) -> dict:
    usa_modelo = bool(modelo_incendio and modelo_incendio.get("aprobado"))
    zonas = config["zonas"]
    if len(respuestas) != len(zonas):
        raise ValueError("Open-Meteo devolvió un número de puntos distinto al configurado")
    fechas = [str(ahora.date() + timedelta(days=i)) for i in range(DIAS_A_MOSTRAR)]
    respuesta = {z["id"]: r for z, r in zip(zonas, respuestas)}
    nombres = {z["id"]: z["nombre"] for z in zonas}
    diarios = {zid: openmeteo.diario_meteo(r["hourly"]) for zid, r in respuesta.items()}

    salida = []
    for z in zonas:
        if z["tipo"] == "auxiliar":
            continue
        r = respuesta[z["id"]]
        item = {
            "id": z["id"], "nombre": z["nombre"], "tipo": z["tipo"], "lat": z["lat"], "lon": z["lon"],
            "celda_modelo": {"lat": r.get("latitude"), "lon": r.get("longitude"), "elevacion": r.get("elevation")},
        }
        if z["tipo"] in ("urbano", "corregimiento"):
            entradas = openmeteo.diario_para_fwi(r["hourly"])
            lista_fwi = fwi.serie_fwi(entradas, lat=z["lat"])
            serie = {d.fecha: d for d in lista_fwi}
            caracteristicas = modelo.tabla_caracteristicas(entradas, lista_fwi) if modelo_incendio else {}
            u, calibrado = niveles.umbral_incendio(umbrales, z["id"])
            dias = []
            for f in fechas:
                d = serie.get(f)
                if d is None:
                    dias.append(None)
                    continue
                valores = d.redondeado()
                meteo = diarios[z["id"]].get(f)
                sin_lluvia = dias_sin_lluvia(entradas, f)
                nivel_fwi = niveles.nivel_incendio(d.fwi, u)
                extra = {}
                if f in caracteristicas:
                    p = modelo.probabilidad(modelo_incendio, caracteristicas[f])
                    extra = {"probabilidad": round(p, 4), "nivel_fwi": nivel_fwi}
                nivel = modelo.nivel(modelo_incendio, extra["probabilidad"]) if usa_modelo and extra else nivel_fwi
                dias.append({
                    "fecha": f,
                    "nivel": nivel,
                    **extra,
                    **{k: valores[k] for k in ("fwi", "ffmc", "dmc", "dc", "isi", "bui")},
                    "dias_sin_lluvia": sin_lluvia,
                    "tmax": meteo and meteo["tmax"],
                    "hr_min": meteo and meteo["hr_min"],
                    "viento_max": meteo and meteo["viento_max"],
                    # con nivel bajo no se listan motivos: confundirían más de lo que explican
                    "motivos": niveles.motivos_incendio(valores, meteo, sin_lluvia) if nivel >= 2 else [],
                })
            item["incendio"] = {"calibrado": calibrado, "umbrales": u, "dias": dias}

        cuenca = z.get("cuenca", [z["id"]])
        lluvia = crecientes.lluvia_cuenca(diarios, cuenca)
        uc, calibrado_c = niveles.umbral_creciente(umbrales, z["id"])
        dias_c = []
        for f in fechas:
            ind = crecientes.indicadores(lluvia, f)
            if ind is None:
                dias_c.append(None)
                continue
            nivel, motivos = niveles.nivel_creciente(ind, uc)
            dias_c.append({"fecha": f, "nivel": nivel, **ind,
                           "lluvia_max_1h": diarios[z["id"]].get(f, {}).get("lluvia_max_1h"),
                           "motivos": motivos})
        item["creciente"] = {"calibrado": calibrado_c, "umbrales": uc,
                             "cuenca": [nombres[c] for c in cuenca], "dias": dias_c}
        salida.append(item)

    return {
        "version": 1,
        "demo": demo,
        "generado": ahora.isoformat(timespec="minutes"),
        "zona_horaria": config["zona_horaria"],
        "municipio": config["municipio"],
        "fechas": fechas,
        "fuente": {
            "meteorologia": "Open-Meteo, pronóstico (mejor combinación de modelos disponible)",
            "licencia": "CC BY 4.0",
            "url": "https://open-meteo.com/",
        },
        "metodologia": {
            "incendio": ("Modelo de probabilidad entrenado con focos de calor satelitales (NASA FIRMS) y registros de "
                         "emergencias, a partir del índice canadiense FWI." if usa_modelo else
                         "Índice canadiense FWI (Van Wagner, 1987) con datos de las 12:00 y lluvia de 24 h."),
            "creciente": "Lluvia de 24 h y 72 h sobre la cuenca e índice de precipitación antecedente (30 días, k = 0,9).",
            "umbrales": "Percentiles de la climatología local de cada punto cuando están calibrados; si no, valores provisionales.",
        },
        "niveles": {str(k): v for k, v in niveles.NIVELES.items()},
        "recomendaciones": {a: {str(k): t for k, t in r.items()} for a, r in niveles.RECOMENDACIONES.items()},
        "resumen": _resumen(salida, fechas),
        "zonas": salida,
        "aviso": AVISO,
    }


def validar(reporte: dict) -> None:
    """Comprobaciones mínimas antes de publicar."""
    con_incendio = [z for z in reporte["zonas"] if "incendio" in z and z["incendio"]["dias"][0]]
    con_creciente = [z for z in reporte["zonas"] if z["creciente"]["dias"][0]]
    if not con_incendio or not con_creciente:
        raise ValueError("El reporte no tiene datos para hoy; no se publica")
    for z in reporte["zonas"]:
        for amenaza in ("incendio", "creciente"):
            for d in z.get(amenaza, {}).get("dias", []):
                if d and d["nivel"] not in niveles.NIVELES:
                    raise ValueError(f"Nivel inválido en {z['id']}")


def escribir_json(ruta: Path, datos: dict) -> None:
    """Escritura atómica: nunca deja un JSON a medias publicado."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temporal, ruta)


def resumen_historial(reporte: dict) -> dict:
    """Versión compacta que se guarda un archivo por día (sirve para evaluar el sistema)."""
    return {
        "generado": reporte["generado"],
        "fecha": reporte["fechas"][0],
        "zonas": {
            z["id"]: {
                amenaza: [d and {"nivel": d["nivel"], **{k: d[k] for k in d if k in
                          ("fwi", "ffmc", "dc", "lluvia_24h", "lluvia_72h", "ipa")}}
                          for d in z[amenaza]["dias"]]
                for amenaza in ("incendio", "creciente") if amenaza in z
            }
            for z in reporte["zonas"]
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Calcula el riesgo de incendio y creciente para Pitalito")
    ap.add_argument("--config", default=str(RAIZ / "config" / "zonas.json"))
    ap.add_argument("--umbrales", default=str(RAIZ / "config" / "umbrales.json"))
    ap.add_argument("--salida", default=str(RAIZ / "docs" / "data" / "riesgo.json"))
    ap.add_argument("--historial", default=str(RAIZ / "docs" / "data" / "historial"))
    ap.add_argument("--modelo", default=str(RAIZ / "modelos" / "modelo_incendio.json"))
    ap.add_argument("--demo", action="store_true", help="usar datos sintéticos (para probar sin internet)")
    args = ap.parse_args(argv)

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    ruta_umbrales = Path(args.umbrales)
    umbrales = json.loads(ruta_umbrales.read_text(encoding="utf-8"))["umbrales"] if ruta_umbrales.exists() else None
    ahora = datetime.now(ZoneInfo(config["zona_horaria"]))

    try:
        if args.demo:
            from .sintetico import respuestas_sinteticas
            respuestas = respuestas_sinteticas(config["zonas"], ahora.date(), DIAS_PASADOS, DIAS_PRONOSTICO)
        else:
            respuestas = openmeteo.descargar(config["zonas"], openmeteo.URL_PRONOSTICO, config["zona_horaria"],
                                             past_days=DIAS_PASADOS, forecast_days=DIAS_PRONOSTICO)
        reporte = construir_reporte(config, respuestas, umbrales, ahora, demo=args.demo,
                                    modelo_incendio=modelo.cargar(Path(args.modelo)))
        validar(reporte)
    except Exception as exc:  # cualquier falla: no se publica nada nuevo
        print(f"ERROR: {exc}. Se conserva el último riesgo.json publicado.", file=sys.stderr)
        return 1

    escribir_json(Path(args.salida), reporte)
    escribir_json(Path(args.historial) / f"{reporte['fechas'][0]}.json", resumen_historial(reporte))
    hoy = reporte["resumen"]
    print(f"OK {reporte['generado']}: incendio máx. {hoy['incendio'][0]['nivel_max']}, "
          f"creciente máx. {hoy['creciente'][0]['nivel_max']}, "
          f"umbrales {'calibrados' if umbrales else 'provisionales'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
