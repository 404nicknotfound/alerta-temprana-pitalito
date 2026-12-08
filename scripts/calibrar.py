"""Calibra los umbrales de riesgo con la climatología local de cada punto.

Descarga el archivo histórico de pronósticos de Open-Meteo (los mismos
modelos que se usan en operación, así los umbrales y el pronóstico diario
son comparables), calcula el FWI y los indicadores de creciente para cada
día y guarda los percentiles en ``config/umbrales.json``.

Uso:
    python scripts/calibrar.py --desde 2022-01-01 --hasta 2025-12-31
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from alerta import crecientes, fwi, openmeteo  # noqa: E402
from alerta.niveles import PERCENTILES, construir_umbrales  # noqa: E402

DIAS_ARRANQUE = 60  # días que se descartan mientras los códigos del FWI se estabilizan


def tramos_anuales(desde: str, hasta: str) -> list[tuple[str, str]]:
    ini, fin, tramos = date.fromisoformat(desde), date.fromisoformat(hasta), []
    while ini <= fin:
        corte = min(date(ini.year, 12, 31), fin)
        tramos.append((str(ini), str(corte)))
        ini = date(ini.year + 1, 1, 1)
    return tramos


def percentiles(valores: list[float]) -> dict[str, float]:
    cortes = statistics.quantiles(valores, n=1000, method="inclusive")
    return {f"p{p:g}": round(cortes[int(p * 10) - 1], 2) for p in PERCENTILES}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--desde", default="2022-01-01")
    ap.add_argument("--hasta", default=str(date(date.today().year - 1, 12, 31)))
    ap.add_argument("--fuente", choices=["historico-pronostico", "reanalisis"], default="historico-pronostico")
    ap.add_argument("--salida", default=str(RAIZ / "config" / "umbrales.json"))
    ap.add_argument("--cache", default=str(RAIZ / "datos" / "cache"),
                    help="carpeta donde se guarda cada descarga para no repetirla si el proceso se interrumpe")
    ap.add_argument("--pausa", type=float, default=20.0, help="segundos entre puntos (cuida el límite de Open-Meteo)")
    args = ap.parse_args()

    config = json.loads((RAIZ / "config" / "zonas.json").read_text(encoding="utf-8"))
    zonas = config["zonas"]
    url = openmeteo.URL_HISTORICO_PRONOSTICO if args.fuente == "historico-pronostico" else openmeteo.URL_REANALISIS
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)

    horarios, celdas = {}, {}
    for n, z in enumerate(zonas):  # un punto por petición: cada año de datos horarios pesa ~26 "llamadas"
        ruta = cache / f"{args.fuente}_{z['id']}_{z['lat']}_{z['lon']}_{args.desde}_{args.hasta}.json"
        if ruta.exists():
            resp = json.loads(ruta.read_text(encoding="utf-8"))
        else:
            if n:
                time.sleep(args.pausa)
            print(f"Descargando {z['nombre']}…", file=sys.stderr)
            resp = None
            for ini, fin in tramos_anuales(args.desde, args.hasta):  # respuestas pequeñas: menos cortes de conexión
                parte = openmeteo.descargar([z], url, config["zona_horaria"], start_date=ini, end_date=fin)[0]
                if resp is None:
                    resp = parte
                else:
                    for var, valores in parte["hourly"].items():
                        resp["hourly"][var] += valores
                time.sleep(2)
            ruta.write_text(json.dumps(resp), encoding="utf-8")
        horarios[z["id"]] = resp["hourly"]
        celdas[z["id"]] = {"lat": resp["latitude"], "lon": resp["longitude"], "elevacion": resp.get("elevation")}

    diarios = {zid: openmeteo.diario_meteo(h) for zid, h in horarios.items()}
    resultado = {"incendio": {}, "creciente": {}}
    for z in zonas:
        if z["tipo"] in ("urbano", "corregimiento"):
            entradas = openmeteo.diario_para_fwi(horarios[z["id"]])
            serie = fwi.serie_fwi(entradas, lat=z["lat"])[DIAS_ARRANQUE:]
            resultado["incendio"][z["id"]] = {
                "dias": len(serie),
                "fwi": percentiles([d.fwi for d in serie]),
                "ffmc": percentiles([d.ffmc for d in serie]),
                "dc": percentiles([d.dc for d in serie]),
                "fwi_por_mes": {
                    f"{m:02d}": round(statistics.median([d.fwi for d in serie if int(d.fecha[5:7]) == m]), 2)
                    for m in range(1, 13)
                },
            }
        if z["tipo"] in ("urbano", "corregimiento", "rio"):
            lluvia = crecientes.lluvia_cuenca(diarios, z.get("cuenca", [z["id"]]))
            serie_c = crecientes.serie_indicadores(lluvia)
            resultado["creciente"][z["id"]] = {
                "dias": len(serie_c),
                **{k: percentiles([v[k] for v in serie_c.values()]) for k in ("lluvia_24h", "lluvia_72h", "ipa")},
                "lluvia_anual_media": round(sum(lluvia.values()) / (len(lluvia) / 365.25), 0),
            }

    salida = {
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fuente": f"Open-Meteo ({args.fuente}), {args.desde} a {args.hasta}",
        "celdas_modelo": celdas,
        "percentiles": resultado,
        "umbrales": construir_umbrales(resultado),
    }
    Path(args.salida).write_text(json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Umbrales guardados en {args.salida}", file=sys.stderr)


if __name__ == "__main__":
    main()
