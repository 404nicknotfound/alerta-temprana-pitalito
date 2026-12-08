"""Sistema canadiense de Índices Meteorológicos de Peligro de Incendio (FWI).

Implementación de las ecuaciones de Van Wagner (1987), "Development and
structure of the Canadian Forest Fire Weather Index System", Canadian
Forestry Service, Forestry Technical Report 35. Es el mismo sistema que usan
el Global Wildfire Information System (GWIS) y el servicio europeo EFFIS.

Los factores de duración del día se ajustan por latitud igual que el paquete
de referencia ``cffdrs`` (Servicio Forestal Canadiense). Para Pitalito
(1,85° N) se usa el factor ecuatorial: 9,0 para el DMC y 1,4 para el DC.

Entradas diarias, observadas o pronosticadas a las 12:00 hora local:
    temp  temperatura del aire (°C)
    hr    humedad relativa (%)
    viento velocidad del viento a 10 m (km/h)
    lluvia precipitación acumulada en las 24 h anteriores al mediodía (mm)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict

# Valores de arranque estándar (Van Wagner 1987) cuando no hay historia previa.
FFMC_INICIAL = 85.0
DMC_INICIAL = 6.0
DC_INICIAL = 15.0

# Factores de duración del día para latitudes > 30° N (tabla original).
_LE_NORTE = (6.5, 7.5, 9.0, 12.8, 13.9, 13.9, 12.4, 10.9, 9.4, 8.0, 7.0, 6.0)
_LE_10_30_N = (7.9, 8.4, 8.9, 9.5, 9.9, 10.2, 10.1, 9.7, 9.1, 8.6, 8.1, 7.8)
_LE_10_30_S = (10.1, 9.6, 9.1, 8.5, 8.1, 7.8, 7.9, 8.3, 8.9, 9.4, 9.9, 10.2)
_LE_SUR = (11.5, 10.5, 9.2, 7.9, 6.8, 6.2, 6.5, 7.4, 8.7, 10.0, 11.2, 11.8)
_LF_NORTE = (-1.6, -1.6, -1.6, 0.9, 3.8, 5.8, 6.4, 5.0, 2.4, 0.4, -1.6, -1.6)
_LF_SUR = (6.4, 5.0, 2.4, 0.4, -1.6, -1.6, -1.6, -1.6, -1.6, 0.9, 3.8, 5.8)


def factor_dia_dmc(mes: int, lat: float) -> float:
    """Factor efectivo de duración del día para el DMC."""
    if lat > 30:
        return _LE_NORTE[mes - 1]
    if lat > 10:
        return _LE_10_30_N[mes - 1]
    if lat > -10:
        return 9.0
    if lat > -30:
        return _LE_10_30_S[mes - 1]
    return _LE_SUR[mes - 1]


def factor_dia_dc(mes: int, lat: float) -> float:
    """Factor de ajuste por duración del día para el DC."""
    if lat > 20:
        return _LF_NORTE[mes - 1]
    if lat <= -20:
        return _LF_SUR[mes - 1]
    return 1.4


def ffmc(temp: float, hr: float, viento: float, lluvia: float, ffmc_ayer: float) -> float:
    """Código de humedad del combustible fino (hojarasca, pasto seco)."""
    hr = min(max(hr, 0.0), 100.0)
    mo = 147.2 * (101.0 - ffmc_ayer) / (59.5 + ffmc_ayer)
    if lluvia > 0.5:
        rf = lluvia - 0.5
        humedecimiento = 42.5 * rf * math.exp(-100.0 / (251.0 - mo)) * (1.0 - math.exp(-6.93 / rf))
        if mo > 150.0:
            humedecimiento += 0.0015 * (mo - 150.0) ** 2 * math.sqrt(rf)
        mo = min(mo + humedecimiento, 250.0)

    ed = (0.942 * hr ** 0.679 + 11.0 * math.exp((hr - 100.0) / 10.0)
          + 0.18 * (21.1 - temp) * (1.0 - math.exp(-0.115 * hr)))
    if mo > ed:  # el combustible se seca
        kl = (0.424 * (1.0 - (hr / 100.0) ** 1.7)
              + 0.0694 * math.sqrt(viento) * (1.0 - (hr / 100.0) ** 8))
        kd = kl * 0.581 * math.exp(0.0365 * temp)
        m = ed + (mo - ed) / 10.0 ** kd
    else:
        ew = (0.618 * hr ** 0.753 + 10.0 * math.exp((hr - 100.0) / 10.0)
              + 0.18 * (21.1 - temp) * (1.0 - math.exp(-0.115 * hr)))
        if mo < ew:  # el combustible absorbe humedad del aire
            kl = (0.424 * (1.0 - ((100.0 - hr) / 100.0) ** 1.7)
                  + 0.0694 * math.sqrt(viento) * (1.0 - ((100.0 - hr) / 100.0) ** 8))
            kw = kl * 0.581 * math.exp(0.0365 * temp)
            m = ew - (ew - mo) / 10.0 ** kw
        else:
            m = mo
    return min(max(59.5 * (250.0 - m) / (147.2 + m), 0.0), 101.0)


def dmc(temp: float, hr: float, lluvia: float, dmc_ayer: float, mes: int, lat: float) -> float:
    """Código de humedad del humus (capa orgánica poco compacta)."""
    hr = min(max(hr, 0.0), 100.0)
    temp = max(temp, -1.1)
    rk = 1.894 * (temp + 1.1) * (100.0 - hr) * factor_dia_dmc(mes, lat) * 1e-4
    if lluvia > 1.5:
        rw = 0.92 * lluvia - 1.27
        wmi = 20.0 + 280.0 / math.exp(0.023 * dmc_ayer)
        if dmc_ayer <= 33.0:
            b = 100.0 / (0.5 + 0.3 * dmc_ayer)
        elif dmc_ayer <= 65.0:
            b = 14.0 - 1.3 * math.log(dmc_ayer)
        else:
            b = 6.2 * math.log(dmc_ayer) - 17.2
        wmr = wmi + 1000.0 * rw / (48.77 + b * rw)
        pr = max(43.43 * (5.6348 - math.log(wmr - 20.0)), 0.0)
    else:
        pr = dmc_ayer
    return max(pr + rk, 0.0)


def dc(temp: float, lluvia: float, dc_ayer: float, mes: int, lat: float) -> float:
    """Código de sequía (capas orgánicas profundas y troncos)."""
    temp = max(temp, -2.8)
    pe = max((0.36 * (temp + 2.8) + factor_dia_dc(mes, lat)) / 2.0, 0.0)
    if lluvia > 2.8:
        rd = 0.83 * lluvia - 1.27
        qr = 800.0 * math.exp(-dc_ayer / 400.0) + 3.937 * rd
        base = max(400.0 * math.log(800.0 / qr), 0.0)
    else:
        base = dc_ayer
    return max(base + pe, 0.0)


def isi(ffmc_hoy: float, viento: float) -> float:
    """Índice de propagación inicial."""
    fm = 147.2 * (101.0 - ffmc_hoy) / (59.5 + ffmc_hoy)
    f_viento = math.exp(0.05039 * viento)
    f_fino = 91.9 * math.exp(-0.1386 * fm) * (1.0 + fm ** 5.31 / 4.93e7)
    return 0.208 * f_viento * f_fino


def bui(dmc_hoy: float, dc_hoy: float) -> float:
    """Índice de combustible disponible."""
    if dmc_hoy == 0.0 and dc_hoy == 0.0:
        return 0.0
    if dmc_hoy <= 0.4 * dc_hoy:
        valor = 0.8 * dc_hoy * dmc_hoy / (dmc_hoy + 0.4 * dc_hoy)
    else:
        valor = dmc_hoy - (1.0 - 0.8 * dc_hoy / (dmc_hoy + 0.4 * dc_hoy)) * (0.92 + (0.0114 * dmc_hoy) ** 1.7)
    return max(valor, 0.0)


def fwi(isi_hoy: float, bui_hoy: float) -> float:
    """Índice meteorológico de peligro de incendio (intensidad del frente)."""
    if bui_hoy <= 80.0:
        fd = 0.626 * bui_hoy ** 0.809 + 2.0
    else:
        fd = 1000.0 / (25.0 + 108.64 * math.exp(-0.023 * bui_hoy))
    b = 0.1 * isi_hoy * fd
    if b <= 1.0:
        return b
    return math.exp(2.72 * (0.434 * math.log(b)) ** 0.647)


@dataclass
class DiaFWI:
    fecha: str
    ffmc: float
    dmc: float
    dc: float
    isi: float
    bui: float
    fwi: float

    def redondeado(self) -> dict:
        return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in asdict(self).items()}


def serie_fwi(dias: list[dict], lat: float,
              ffmc0: float = FFMC_INICIAL, dmc0: float = DMC_INICIAL, dc0: float = DC_INICIAL) -> list[DiaFWI]:
    """Calcula la serie diaria completa.

    ``dias`` es una lista ordenada de diccionarios con las llaves
    ``fecha`` (AAAA-MM-DD), ``temp``, ``hr``, ``viento`` y ``lluvia``.
    Los códigos tienen memoria (el DC necesita ~50 días para estabilizarse),
    por eso conviene pasar al menos 60 días previos al periodo de interés.
    """
    salida: list[DiaFWI] = []
    f, d, s = ffmc0, dmc0, dc0
    for dia in dias:
        mes = int(dia["fecha"][5:7])
        f = ffmc(dia["temp"], dia["hr"], dia["viento"], dia["lluvia"], f)
        d = dmc(dia["temp"], dia["hr"], dia["lluvia"], d, mes, lat)
        s = dc(dia["temp"], dia["lluvia"], s, mes, lat)
        i = isi(f, dia["viento"])
        b = bui(d, s)
        salida.append(DiaFWI(dia["fecha"], f, d, s, i, b, fwi(i, b)))
    return salida
