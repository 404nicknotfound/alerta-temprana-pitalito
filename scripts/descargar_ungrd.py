"""Descarga el consolidado de emergencias de la UNGRD para Pitalito (datos.gov.co).

Ojo con sus limitaciones (revisadas en diciembre de 2026): el conjunto
"Emergencias UNGRD" (wwkg-r6te) tiene registros de Pitalito solo entre 2020 y
2022 y no se actualiza desde septiembre de 2023; además la ubicación es solo
municipal y algunas fechas parecen ser de reporte, no de ocurrencia (varios
incendios con la misma fecha). Sirve para contexto y para validar a nivel
municipal, no para entrenar por corregimiento. Por eso el registro propio de
los bomberos (datos/plantilla_registro_emergencias.csv) es tan valioso.

Uso:
    python scripts/descargar_ungrd.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parents[1]
URL = "https://www.datos.gov.co/resource/wwkg-r6te.json"
DIVIPOLA_PITALITO = "41551"
CAMPOS = ["fecha", "evento", "hectareas", "familias", "personas", "viviendas_averiadas", "viviendas_destruidas"]
EQUIVALENCIA = {  # evento UNGRD -> amenaza de este proyecto
    "INCENDIO DE COBERTURA VEGETAL": "incendio",
    "CRECIENTE SUBITA": "creciente",
    "AVENIDA TORRENCIAL": "creciente",
    "INUNDACION": "creciente",
}


def main() -> None:
    r = requests.get(URL, params={"$where": f"divipola='{DIVIPOLA_PITALITO}'", "$select": ",".join(CAMPOS),
                                  "$order": "fecha", "$limit": 50000}, timeout=60)
    r.raise_for_status()
    filas = r.json()
    salida = RAIZ / "datos" / "ungrd_pitalito.csv"
    salida.parent.mkdir(parents=True, exist_ok=True)
    with open(salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS + ["amenaza"])
        w.writeheader()
        for f in filas:
            f["fecha"] = f["fecha"][:10]
            w.writerow({**{c: f.get(c, "") for c in CAMPOS}, "amenaza": EQUIVALENCIA.get(f["evento"], "otra")})
    print(f"{len(filas)} registros guardados en {salida}. Fuente: UNGRD, datos.gov.co (wwkg-r6te)", file=sys.stderr)


if __name__ == "__main__":
    main()
