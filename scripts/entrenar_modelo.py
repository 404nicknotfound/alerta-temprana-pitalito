"""Fase 2: entrena un modelo de probabilidad de incendio y lo compara con el FWI.

Etiqueta: 1 si ese día hubo al menos un foco de calor satelital (FIRMS) o un
incendio forestal registrado por los bomberos en la zona; 0 si no.

Se comparan tres modelos sobre un periodo de PRUEBA que el entrenamiento
nunca ve (los últimos años: así se simula usar el modelo en el futuro):
    base       solo el FWI (lo que ya usa el sistema)
    logistica  regresión logística con todas las características
    arboles    gradient boosting, como referencia de lo que se puede ganar
El modelo logístico se aprueba para producción solo si le gana al FWI con
margen en precisión promedio (AP) y en AUC. Si no le gana, se queda el FWI:
un modelo más complejo que no mejora no vale la pena.

Uso:
    python scripts/entrenar_modelo.py --firms datos/firms_pitalito.csv \
        [--registros datos/registros_bomberos.csv] --desde 2013-01-01 --hasta 2025-12-31
    python scripts/entrenar_modelo.py --demo      # datos sintéticos, sin internet
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from alerta import fwi, modelo, niveles, openmeteo  # noqa: E402

MEJORA_MINIMA_AP = 0.10   # el modelo debe mejorar la AP del FWI en al menos 10 %
MEJORA_MINIMA_AUC = 0.01
MINIMO_POSITIVOS = 20


def leer_etiquetas(firms: str | None, registros: str | None) -> set[tuple[str, str]]:
    etiquetas = set()
    if firms:
        with open(firms, encoding="utf-8") as fh:
            etiquetas |= {(f["zona"], f["fecha"]) for f in csv.DictReader(fh)}
    if registros:
        with open(registros, encoding="utf-8") as fh:
            etiquetas |= {(f["zona"], f["fecha"]) for f in csv.DictReader(fh) if f["tipo"] == "incendio_forestal"}
    return etiquetas


def meteo_historica(zonas: list[dict], desde: str, hasta: str, zona_horaria: str) -> dict[str, dict]:
    """Datos horarios de reanálisis (ERA5) por zona, guardados en caché local."""
    cache = RAIZ / "datos" / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    horarios = {}
    for z in zonas:
        ruta = cache / f"era5_{z['id']}_{desde}_{hasta}.json"
        if not ruta.exists():
            print(f"Descargando reanálisis para {z['nombre']}…", file=sys.stderr)
            r = openmeteo.descargar([z], openmeteo.URL_REANALISIS, zona_horaria, start_date=desde, end_date=hasta)[0]
            ruta.write_text(json.dumps(r["hourly"]), encoding="utf-8")
        horarios[z["id"]] = json.loads(ruta.read_text(encoding="utf-8"))
    return horarios


def entradas_demo(zid: str, desde: date, hasta: date) -> list[dict]:
    """Clima sintético con dos temporadas secas (dic-feb y jul-ago) para probar el flujo."""
    rng = random.Random(zid)
    salida, d = [], desde
    while d <= hasta:
        seco = d.month in (12, 1, 2, 7, 8)
        lluvia = rng.gammavariate(0.8, 8.0) if rng.random() < (0.25 if seco else 0.6) else 0.0
        salida.append({"fecha": str(d), "temp": rng.gauss(25 if seco else 22, 2), "hr": min(max(rng.gauss(55 if seco else 72, 10), 15), 100),
                       "viento": abs(rng.gauss(12 if seco else 8, 4)), "lluvia": lluvia})
        d += timedelta(days=1)
    return salida


def construir_dataset(zonas, entradas_por_zona, etiquetas, demo=False):
    filas = []
    rng = random.Random(42)
    for z in zonas:
        entradas = entradas_por_zona[z["id"]]
        serie = fwi.serie_fwi(entradas, lat=z["lat"])
        tabla = modelo.tabla_caracteristicas(entradas, serie)
        for i, (fecha, x) in enumerate(sorted(tabla.items())):
            if i < 60:
                continue  # arranque del FWI
            if demo:  # etiqueta sintética: más probable con FWI alto y muchos días secos
                p = 1 / (1 + math.exp(-(-6.0 + 0.18 * x["fwi"] + 0.08 * x["dias_sin_lluvia"] - 0.02 * x["hr"])))
                y = int(rng.random() < p)
            else:
                y = int((z["id"], fecha) in etiquetas)
            filas.append((z["id"], fecha, x, y))
    return filas


def metricas(y, p) -> dict:
    return {"auc": round(float(roc_auc_score(y, p)), 3), "ap": round(float(average_precision_score(y, p)), 3),
            "brier": round(float(brier_score_loss(y, p)), 4)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--firms")
    ap.add_argument("--registros")
    ap.add_argument("--desde", default="2013-01-01")
    ap.add_argument("--hasta", default="2025-12-31")
    ap.add_argument("--inicio-prueba", help="primer día del periodo de prueba (por defecto, los dos últimos años)")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--salida", default=str(RAIZ / "modelos"))
    args = ap.parse_args()

    config = json.loads((RAIZ / "config" / "zonas.json").read_text(encoding="utf-8"))
    zonas = [z for z in config["zonas"] if z["tipo"] in ("urbano", "corregimiento")]
    desde, hasta = date.fromisoformat(args.desde), date.fromisoformat(args.hasta)
    inicio_prueba = args.inicio_prueba or str(date(hasta.year - 1, 1, 1))

    if args.demo:
        entradas = {z["id"]: entradas_demo(z["id"], desde, hasta) for z in zonas}
        etiquetas = set()
    else:
        if not args.firms and not args.registros:
            sys.exit("Indique --firms y/o --registros (o use --demo)")
        horarios = meteo_historica(zonas, args.desde, args.hasta, config["zona_horaria"])
        entradas = {zid: openmeteo.diario_para_fwi(h) for zid, h in horarios.items()}
        etiquetas = leer_etiquetas(args.firms, args.registros)

    filas = construir_dataset(zonas, entradas, etiquetas, demo=args.demo)
    nombres = list(modelo.CARACTERISTICAS)
    X = np.array([[x[n] for n in nombres] for _, _, x, _ in filas])
    y = np.array([f[3] for f in filas])
    prueba = np.array([f[1] >= inicio_prueba for f in filas])
    ent = ~prueba
    print(f"{len(y)} días-zona, {y.sum()} con incendio ({y[ent].sum()} entrenamiento / {y[prueba].sum()} prueba)", file=sys.stderr)
    if y[ent].sum() < MINIMO_POSITIVOS or y[prueba].sum() < 5:
        sys.exit("Muy pocos incendios para entrenar con confianza. Amplíe el periodo o sume los registros de los bomberos.")

    medias, desv = X[ent].mean(axis=0), X[ent].std(axis=0)
    desv[desv == 0] = 1.0
    Z = (X - medias) / desv
    i_fwi = nombres.index("fwi")

    base = LogisticRegression(max_iter=2000).fit(Z[ent][:, [i_fwi]], y[ent])
    logistica = LogisticRegression(max_iter=5000, C=0.5).fit(Z[ent], y[ent])
    arboles = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=300,
                                             l2_regularization=1.0, random_state=0).fit(X[ent], y[ent])
    resultados = {
        "base_fwi": metricas(y[prueba], base.predict_proba(Z[prueba][:, [i_fwi]])[:, 1]),
        "logistica": metricas(y[prueba], logistica.predict_proba(Z[prueba])[:, 1]),
        "arboles": metricas(y[prueba], arboles.predict_proba(X[prueba])[:, 1]),
    }
    b, l = resultados["base_fwi"], resultados["logistica"]
    aprobado = bool(l["ap"] >= b["ap"] * (1 + MEJORA_MINIMA_AP) and l["auc"] >= b["auc"] + MEJORA_MINIMA_AUC)

    # Umbrales de probabilidad con la misma frecuencia de días en cada nivel que hoy da el FWI
    p_ent = logistica.predict_proba(Z[ent])[:, 1]
    u = niveles.UMBRALES_PROVISIONALES["incendio"]
    niveles_fwi = np.array([niveles.nivel_incendio(v, u) for v in X[ent][:, i_fwi]])
    cortes = []
    for nivel, respaldo in ((2, 0.75), (3, 0.90), (4, 0.97)):
        frac = float((niveles_fwi >= nivel).mean())
        q = 1 - frac if 0.005 < frac < 0.6 else respaldo
        cortes.append(round(float(np.quantile(p_ent, q)), 4))
    cortes = [max(c, cortes[i - 1] + 1e-4) if i else c for i, c in enumerate(cortes)]

    salida = Path(args.salida)
    salida.mkdir(parents=True, exist_ok=True)
    exportado = {
        "tipo": "regresion_logistica",
        "aprobado": aprobado and not args.demo,
        "demo": args.demo,
        "entrenado_con": {"desde": args.desde, "hasta": args.hasta, "inicio_prueba": inicio_prueba,
                          "dias_zona": int(len(y)), "positivos": int(y.sum()),
                          "fuentes_etiquetas": [s for s in ("NASA FIRMS" if args.firms else "", "registros bomberos" if args.registros else "") if s]},
        "caracteristicas": nombres,
        "medias": [round(float(v), 6) for v in medias],
        "desviaciones": [round(float(v), 6) for v in desv],
        "coeficientes": [round(float(v), 6) for v in logistica.coef_[0]],
        "intercepto": round(float(logistica.intercept_[0]), 6),
        "umbrales_probabilidad": cortes,
        "metricas_prueba": resultados,
    }
    (salida / "modelo_incendio.json").write_text(json.dumps(exportado, ensure_ascii=False, indent=1), encoding="utf-8")

    pesos = sorted(zip(nombres, logistica.coef_[0]), key=lambda t: -abs(t[1]))
    reporte = [
        "# Reporte del modelo de probabilidad de incendio", "",
        f"- Periodo: {args.desde} a {args.hasta}; prueba desde {inicio_prueba}" + (" (DATOS SINTÉTICOS)" if args.demo else ""),
        f"- Días-zona: {len(y)}; con incendio: {int(y.sum())}", "",
        "| Modelo | AUC | Precisión promedio (AP) | Brier |", "|---|---|---|---|",
        *[f"| {k} | {v['auc']} | {v['ap']} | {v['brier']} |" for k, v in resultados.items()], "",
        f"**Decisión:** {'APROBADO: la logística supera al FWI' if exportado['aprobado'] else 'NO aprobado: se mantiene el FWI'} "
        f"(se exige +{MEJORA_MINIMA_AP:.0%} de AP y +{MEJORA_MINIMA_AUC} de AUC).", "",
        "Coeficientes estandarizados (mayor valor absoluto = más influencia):", "",
        *[f"- {n}: {c:+.3f}" for n, c in pesos],
    ]
    (salida / "reporte_modelo.md").write_text("\n".join(reporte) + "\n", encoding="utf-8")
    print("\n".join(reporte[6:11]))


if __name__ == "__main__":
    main()
