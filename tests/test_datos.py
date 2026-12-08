from datetime import date, timedelta

import pytest

from alerta import crecientes, niveles, openmeteo


def horario(dias: int, lluvia_por_hora=lambda d, h: 0.0, inicio=date(2026, 1, 1)):
    tiempos, t, hr, v, p = [], [], [], [], []
    for n in range(dias):
        d = inicio + timedelta(days=n)
        for h in range(24):
            tiempos.append(f"{d}T{h:02d}:00")
            t.append(20.0 + h / 10)
            hr.append(70.0)
            v.append(10.0)
            p.append(lluvia_por_hora(n, h))
    return {"time": tiempos, "temperature_2m": t, "relative_humidity_2m": hr,
            "wind_speed_10m": v, "precipitation": p}


def test_fwi_usa_valores_del_mediodia_y_lluvia_de_mediodia_a_mediodia():
    # 1 mm en cada hora de 13:00 a 23:00 del día 0 y de 00:00 a 12:00 del día 1 = 24 mm
    datos = horario(3, lambda d, h: 1.0 if (d == 0 and h >= 13) or (d == 1 and h <= 12) else 0.0)
    diario = openmeteo.diario_para_fwi(datos)
    assert [d["fecha"] for d in diario] == ["2026-01-02", "2026-01-03"]  # el día 1 no tiene 24 h previas
    assert diario[0]["lluvia"] == pytest.approx(24.0)
    assert diario[0]["temp"] == pytest.approx(21.2)  # valor de las 12:00
    assert diario[1]["lluvia"] == 0.0


def test_hueco_en_los_datos_corta_la_serie():
    datos = horario(5)
    i = datos["time"].index("2026-01-04T12:00")
    datos["temperature_2m"][i] = None
    fechas = [d["fecha"] for d in openmeteo.diario_para_fwi(datos)]
    assert fechas == ["2026-01-02", "2026-01-03"]


def test_resumen_diario():
    datos = horario(2, lambda d, h: 2.0 if h == 15 else 0.0)
    diario = openmeteo.diario_meteo(datos)
    assert diario["2026-01-01"]["lluvia"] == 2.0
    assert diario["2026-01-01"]["lluvia_max_1h"] == 2.0
    assert diario["2026-01-01"]["tmax"] == pytest.approx(22.3)


def test_indicadores_de_creciente():
    lluvia = {str(date(2026, 1, 1) + timedelta(days=n)): 0.0 for n in range(40)}
    lluvia["2026-02-09"] = 30.0  # día evaluado
    lluvia["2026-02-08"] = 10.0
    lluvia["2026-02-07"] = 5.0
    ind = crecientes.indicadores(lluvia, "2026-02-09")
    assert ind["lluvia_24h"] == 30.0
    assert ind["lluvia_72h"] == 45.0
    assert ind["ipa"] == pytest.approx(10.0 + 0.9 * 5.0)  # el día evaluado no cuenta en el antecedente
    assert crecientes.indicadores(lluvia, "2026-01-02") is None  # sin 30 días previos


def test_lluvia_de_cuenca_promedia_puntos():
    diarios = {"a": {"2026-01-01": {"lluvia": 10.0}}, "b": {"2026-01-01": {"lluvia": 30.0}, "2026-01-02": {"lluvia": 1.0}}}
    assert crecientes.lluvia_cuenca(diarios, ["a", "b"]) == {"2026-01-01": 20.0}


def test_niveles_de_incendio_y_creciente():
    u = niveles.UMBRALES_PROVISIONALES
    assert niveles.nivel_incendio(1.0, u["incendio"]) == 1
    assert niveles.nivel_incendio(12.0, u["incendio"]) == 3
    assert niveles.nivel_incendio(40.0, u["incendio"]) == 4
    nivel, motivos = niveles.nivel_creciente({"lluvia_24h": 20, "lluvia_72h": 20, "ipa": 10}, u["creciente"])
    assert nivel == 2 and motivos
    # el mismo aguacero sobre suelo saturado sube un nivel
    nivel_sat, motivos_sat = niveles.nivel_creciente({"lluvia_24h": 20, "lluvia_72h": 20, "ipa": 80}, u["creciente"])
    assert nivel_sat == 3 and any("saturado" in m for m in motivos_sat)
    # suelo saturado sin lluvia fuerte no genera alarma
    assert niveles.nivel_creciente({"lluvia_24h": 0, "lluvia_72h": 0, "ipa": 80}, u["creciente"])[0] == 1


def test_umbrales_calibrados_respetan_pisos():
    p = {k: 0.0 for k in ("p50", "p75", "p80", "p85", "p90", "p95", "p97", "p98", "p99", "p99.5")}
    calibrados = niveles.construir_umbrales({
        "incendio": {"x": {"fwi": p}},
        "creciente": {"x": {"lluvia_24h": p, "lluvia_72h": p, "ipa": p}},
    })
    assert calibrados["incendio"]["x"] == niveles.PISO_FWI
    assert calibrados["creciente"]["x"]["lluvia_24h"] == list(niveles.PISO_LLUVIA_24H)
