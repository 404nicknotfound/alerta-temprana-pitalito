import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from alerta import openmeteo, pipeline
from alerta.sintetico import respuestas_sinteticas

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = json.loads((RAIZ / "config" / "zonas.json").read_text(encoding="utf-8"))
AHORA = datetime(2026, 12, 8, 15, 0, tzinfo=ZoneInfo("America/Bogota"))


@pytest.fixture
def reporte():
    respuestas = respuestas_sinteticas(CONFIG["zonas"], AHORA.date(), pipeline.DIAS_PASADOS, pipeline.DIAS_PRONOSTICO)
    return pipeline.construir_reporte(CONFIG, respuestas, None, AHORA, demo=True)


def test_estructura_del_reporte(reporte):
    pipeline.validar(reporte)
    assert reporte["fechas"] == ["2026-12-08", "2026-12-09", "2026-12-10"]
    visibles = [z for z in CONFIG["zonas"] if z["tipo"] != "auxiliar"]
    assert [z["id"] for z in reporte["zonas"]] == [z["id"] for z in visibles]
    for z in reporte["zonas"]:
        assert len(z["creciente"]["dias"]) == 3
        assert ("incendio" in z) == (z["tipo"] in ("urbano", "corregimiento"))
    assert "IDEAM" in reporte["aviso"] and "open-meteo.com" in reporte["fuente"]["url"]


def test_escenario_sintetico_produce_riesgos_esperados(reporte):
    zonas = {z["id"]: z for z in reporte["zonas"]}
    assert zonas["regueros"]["incendio"]["dias"][0]["nivel"] >= 3          # veranillo del norte
    assert zonas["guarapas_urbano"]["creciente"]["dias"][1]["nivel"] >= 3  # aguacero en la cuenca alta
    assert zonas["bruselas"]["incendio"]["dias"][0]["nivel"] == 1
    assert reporte["resumen"]["creciente"][1]["nivel_max"] >= 3


def test_reporte_es_json_serializable(reporte):
    texto = json.dumps(reporte, ensure_ascii=False)
    assert len(texto) < 200_000


def test_main_no_publica_si_open_meteo_falla(tmp_path, monkeypatch):
    salida = tmp_path / "riesgo.json"
    salida.write_text('{"anterior": true}', encoding="utf-8")

    def falla(*a, **k):
        raise openmeteo.ErrorOpenMeteo("HTTP 429")

    monkeypatch.setattr(openmeteo, "descargar", falla)
    codigo = pipeline.main(["--salida", str(salida), "--historial", str(tmp_path / "h"),
                            "--umbrales", str(tmp_path / "no_existe.json")])
    assert codigo == 1
    assert json.loads(salida.read_text(encoding="utf-8")) == {"anterior": True}


def test_modelo_solo_cambia_niveles_si_esta_aprobado():
    respuestas = respuestas_sinteticas(CONFIG["zonas"], AHORA.date(), pipeline.DIAS_PASADOS, pipeline.DIAS_PRONOSTICO)
    from alerta.modelo import CARACTERISTICAS
    m = {"caracteristicas": list(CARACTERISTICAS), "medias": [0.0] * len(CARACTERISTICAS),
         "desviaciones": [1.0] * len(CARACTERISTICAS), "coeficientes": [0.0] * len(CARACTERISTICAS),
         "intercepto": 10.0, "umbrales_probabilidad": [0.1, 0.2, 0.3], "aprobado": False}
    no_aprobado = pipeline.construir_reporte(CONFIG, respuestas, None, AHORA, modelo_incendio=m)
    regueros = next(z for z in no_aprobado["zonas"] if z["id"] == "regueros")["incendio"]["dias"][0]
    assert regueros["probabilidad"] > 0.99 and regueros["nivel"] == regueros["nivel_fwi"]
    aprobado = pipeline.construir_reporte(CONFIG, respuestas, None, AHORA, modelo_incendio=dict(m, aprobado=True))
    bruselas = next(z for z in aprobado["zonas"] if z["id"] == "bruselas")["incendio"]["dias"][0]
    assert bruselas["nivel"] == 4 and bruselas["nivel_fwi"] == 1
    assert "FIRMS" in aprobado["metodologia"]["incendio"]


def test_main_demo_escribe_archivos(tmp_path):
    salida = tmp_path / "riesgo.json"
    assert pipeline.main(["--demo", "--salida", str(salida), "--historial", str(tmp_path / "h"),
                          "--umbrales", str(tmp_path / "no_existe.json")]) == 0
    datos = json.loads(salida.read_text(encoding="utf-8"))
    assert datos["demo"] is True
    assert len(list((tmp_path / "h").glob("*.json"))) == 1
