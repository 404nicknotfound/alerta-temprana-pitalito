import pytest

from alerta import fwi

# Datos de prueba publicados con el programa de referencia del sistema FWI
# (Van Wagner y Pickett, 1985), arrancando en FFMC 85, DMC 6, DC 15.
REFERENCIA = [
    # fecha, temp, hr, viento, lluvia -> ffmc, dmc, dc, bui, fwi
    ("1985-04-13", 17.0, 42, 25, 0.0, 87.7, 8.5, 19.0, 8.5, 10.1),
    ("1985-04-14", 20.0, 21, 25, 2.4, 86.2, 10.4, 23.6, 10.4, 9.3),
    ("1985-04-15", 8.5, 40, 17, 0.0, 87.0, 11.8, 26.1, 11.7, 7.6),
    ("1985-04-16", 6.5, 25, 6, 0.0, 88.8, 13.2, 28.2, 13.1, 6.2),
    ("1985-04-17", 13.0, 34, 24, 0.0, 89.1, 15.4, 31.5, 15.3, 14.8),
]


def test_reproduce_tabla_de_referencia():
    dias = [dict(fecha=f, temp=t, hr=h, viento=w, lluvia=r) for f, t, h, w, r, *_ in REFERENCIA]
    serie = fwi.serie_fwi(dias, lat=46.0)
    for calc, (*_, ffmc, dmc, dc, bui, valor_fwi) in zip(serie, REFERENCIA):
        assert calc.ffmc == pytest.approx(ffmc, abs=0.051)
        assert calc.dmc == pytest.approx(dmc, abs=0.051)
        assert calc.dc == pytest.approx(dc, abs=0.051)
        assert calc.bui == pytest.approx(bui, abs=0.051)
        assert calc.fwi == pytest.approx(valor_fwi, abs=0.051)


def test_factores_ecuatoriales_para_pitalito():
    for mes in range(1, 13):
        assert fwi.factor_dia_dmc(mes, 1.85) == 9.0
        assert fwi.factor_dia_dc(mes, 1.85) == 1.4


def test_lluvia_fuerte_humedece_combustibles():
    seco = fwi.ffmc(30, 30, 10, 0.0, 90)
    mojado = fwi.ffmc(30, 30, 10, 25.0, 90)
    assert mojado < seco
    assert fwi.dc(25, 40.0, 300, 1, 1.85) < fwi.dc(25, 0.0, 300, 1, 1.85)


def test_dias_secos_y_ventosos_aumentan_el_indice():
    base = [dict(fecha=f"2026-01-{d:02d}", temp=24, hr=60, viento=8, lluvia=0.0) for d in range(1, 21)]
    extremo = [dict(d, temp=31, hr=30, viento=30) for d in base]
    assert fwi.serie_fwi(extremo, 1.85)[-1].fwi > fwi.serie_fwi(base, 1.85)[-1].fwi


def test_limites_de_los_codigos():
    assert 0 <= fwi.ffmc(-5, 100, 0, 200, 101) <= 101
    assert fwi.dmc(-10, 100, 100, 0.0, 6, 1.85) >= 0
    assert fwi.bui(0.0, 0.0) == 0.0
    assert fwi.fwi(0.0, 0.0) == 0.0
