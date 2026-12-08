"""Descarga focos de calor satelitales (NASA FIRMS) sobre Pitalito.

Los focos de calor VIIRS (375 m, desde 2012) y MODIS (1 km, desde 2000) son
la mejor fuente abierta de "etiquetas" de incendios con ubicación: dicen qué
día y en qué punto hubo fuego activo. Se usan para entrenar y evaluar el
modelo de la fase 2.

Requisitos: una MAP_KEY gratuita de https://firms.modaps.eosdis.nasa.gov/api/map_key/
guardada en la variable de entorno FIRMS_MAP_KEY (en GitHub: Settings ->
Secrets and variables -> Actions -> New repository secret).

Uso:
    python scripts/descargar_firms.py --desde 2012-01-20 --hasta 2025-12-31
    python scripts/descargar_firms.py --limite datos/pitalito.geojson   # recorta al límite municipal
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parents[1]
URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{clave}/{fuente}/{area}/{dias}/{fecha}"
AREA = "-76.26,1.68,-75.93,2.03"  # oeste, sur, este, norte: Pitalito con margen
FUENTES = {  # producto de archivo (SP) y fecha desde la que existe
    "VIIRS_SNPP_SP": date(2012, 1, 20),
    "VIIRS_NOAA20_SP": date(2018, 4, 1),
    "MODIS_SP": date(2000, 11, 1),
}
DIAS_POR_PETICION = 10


def distancia_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def dentro(lat: float, lon: float, geojson: dict) -> bool:
    """Punto en polígono (trazado de rayos) para Polygon o MultiPolygon."""
    def en_anillo(anillo):
        adentro = False
        for (x1, y1), (x2, y2) in zip(anillo, anillo[1:] + anillo[:1]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
                adentro = not adentro
        return adentro

    geometrias = [f["geometry"] for f in geojson.get("features", [])] or [geojson.get("geometry", geojson)]
    for g in geometrias:
        poligonos = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for pol in poligonos:
            if en_anillo([tuple(p[:2]) for p in pol[0]]) and not any(en_anillo([tuple(p[:2]) for p in h]) for h in pol[1:]):
                return True
    return False


def descargar_fuente(clave: str, fuente: str, desde: date, hasta: date) -> list[dict]:
    filas, actual = [], max(desde, FUENTES[fuente])
    while actual <= hasta:
        url = URL.format(clave=clave, fuente=fuente, area=AREA, dias=DIAS_POR_PETICION, fecha=actual)
        for intento in range(4):
            r = requests.get(url, timeout=60)
            if r.status_code == 200 and not r.text.lower().startswith(("invalid", "error", "exceeding")):
                break
            time.sleep(10 * (intento + 1))
        else:
            raise RuntimeError(f"FIRMS no respondió para {fuente} {actual}: {r.status_code} {r.text[:200]}")
        filas += [dict(f, fuente=fuente) for f in csv.DictReader(io.StringIO(r.text))]
        print(f"{fuente} {actual}: {len(filas)} focos acumulados", file=sys.stderr)
        actual += timedelta(days=DIAS_POR_PETICION)
        time.sleep(0.4)  # límite de FIRMS: 5.000 transacciones cada 10 minutos
    return filas


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desde", default="2012-01-20")
    ap.add_argument("--hasta", default=str(date.today() - timedelta(days=120)))  # el archivo SP va con meses de rezago
    ap.add_argument("--fuentes", default="VIIRS_SNPP_SP,VIIRS_NOAA20_SP")
    ap.add_argument("--limite", help="GeoJSON del límite municipal (DANE). Sin él se usa la distancia a la zona más cercana")
    ap.add_argument("--max-km", type=float, default=7.0)
    ap.add_argument("--salida", default=str(RAIZ / "datos" / "firms_pitalito.csv"))
    args = ap.parse_args()

    clave = os.environ.get("FIRMS_MAP_KEY")
    if not clave:
        sys.exit("Falta la variable de entorno FIRMS_MAP_KEY")
    zonas = [z for z in json.loads((RAIZ / "config" / "zonas.json").read_text(encoding="utf-8"))["zonas"]
             if z["tipo"] in ("urbano", "corregimiento")]
    limite = json.loads(Path(args.limite).read_text(encoding="utf-8")) if args.limite else None

    crudas = []
    for fuente in args.fuentes.split(","):
        crudas += descargar_fuente(clave, fuente.strip(), date.fromisoformat(args.desde), date.fromisoformat(args.hasta))

    vistos, salida = set(), []
    for f in crudas:
        lat, lon = float(f["latitude"]), float(f["longitude"])
        conf = str(f.get("confidence", "")).lower()
        if conf in ("l", "low") or (conf.isdigit() and int(conf) < 30):
            continue  # detecciones de baja confianza
        if f.get("type") not in (None, "", "0"):
            continue  # 0 = incendio de vegetación; 1 volcán, 2 fuente fija (industria), 3 costa afuera
        if limite and not dentro(lat, lon, limite):
            continue
        zona, km = min(((z["id"], distancia_km(lat, lon, z["lat"], z["lon"])) for z in zonas), key=lambda t: t[1])
        if not limite and km > args.max_km:
            continue
        clave_unica = (f["acq_date"], round(lat, 3), round(lon, 3))
        if clave_unica in vistos:
            continue  # el mismo foco visto por dos satélites
        vistos.add(clave_unica)
        salida.append({"fecha": f["acq_date"], "hora_utc": f.get("acq_time", ""), "lat": lat, "lon": lon,
                       "zona": zona, "distancia_km": round(km, 2), "fuente": f["fuente"],
                       "confianza": conf, "frp": f.get("frp", "")})

    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    with open(args.salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(salida[0]) if salida else ["fecha"])
        w.writeheader()
        w.writerows(sorted(salida, key=lambda r: r["fecha"]))
    print(f"{len(salida)} focos guardados en {args.salida}", file=sys.stderr)


if __name__ == "__main__":
    main()
