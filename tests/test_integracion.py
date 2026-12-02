"""Pruebas de la integración de energía con lecturas irregulares, como las reales del Equipo 2.

Telemetría envía una lectura por hora y activo (no alineada a la hora en punto), con huecos de
días y lecturas repetidas. Estas pruebas cubren lo que los datos simulados (cada 15 min, sin
huecos) no mostraban. Se ejecutan con:
    python -m pytest tests/test_integracion.py
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app.services.agregador_paralelo import calcular_paralelo
from app.services.agregador_secuencial import calcular_secuencial
from app.services.integracion import energia_en_periodo
from app.services.modelos import ActivoInfo, SerieLecturas
from app.services.motor_agregacion import calcular

BOGOTA = timezone(timedelta(hours=-5))
HORA = 3600.0
DOS_HORAS = 2 * HORA


def instante(dia: int, hora: int, minuto: int = 0) -> float:
    return datetime(2026, 11, dia, hora, minuto, tzinfo=BOGOTA).timestamp()


def serie(instantes, potencias, activo="PL-001-PS-01", capacidad=0.55) -> SerieLecturas:
    return SerieLecturas(
        ActivoInfo(activo, activo.rsplit("-", 2)[0], "panel_solar", capacidad),
        np.array(instantes, dtype=np.float64),
        np.array(potencias, dtype=np.float64),
    )


def por_periodo(agregados) -> dict[str, dict]:
    return {a["periodoInicio"][:13]: a for a in agregados}


# ------------------------------------------------------------------ el error reportado

def test_hueco_de_dias_no_suma_energia():
    # 4 lecturas el 18, nada hasta el 26: antes se integraban ~190 h y se asignaban al 18
    s = serie([instante(18, 10), instante(18, 11), instante(18, 12), instante(18, 13), instante(26, 10)],
              [0.25, 0.0, 0.0, 0.0, 0.25])
    agregados, _ = calcular([s], datetime(2026, 11, 18, tzinfo=BOGOTA), datetime(2026, 11, 27, tzinfo=BOGOTA),
                            "dia", "planta", "secuencial")
    dias = por_periodo(agregados)
    assert dias["2026-11-18T00"]["energiaKwh"] == pytest.approx(0.125)  # solo el tramo 10:00-11:00
    assert dias["2026-11-26T00"]["energiaKwh"] == 0.0
    assert all(a["factorPlanta"] <= 1 for a in agregados)


# ------------------------------------------------------------------ tramos que cruzan el límite

def test_tramo_que_cruza_el_limite_se_reparte_entre_periodos():
    # Lecturas a las 23:30 del 1 y a las 00:30 del 2, 10 kW constantes: 5 kWh a cada día
    s = serie([instante(1, 23, 30), instante(2, 0, 30)], [10.0, 10.0], capacidad=10.0)
    agregados, _ = calcular([s], datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 3, tzinfo=BOGOTA),
                            "dia", "planta", "secuencial")
    dias = por_periodo(agregados)
    assert dias["2026-11-01T00"]["energiaKwh"] == pytest.approx(5.0)
    assert dias["2026-11-02T00"]["energiaKwh"] == pytest.approx(5.0)


def test_interpolacion_lineal_en_el_corte():
    # De 0 kW a las 23:00 a 4 kW a la 01:00: en la medianoche hay 2 kW
    ts = np.array([instante(1, 23), instante(2, 1)])
    kw = np.array([0.0, 4.0])
    medianoche = instante(2, 0)
    assert energia_en_periodo(ts, kw, instante(1, 0), medianoche, DOS_HORAS) == pytest.approx(1.0)
    assert energia_en_periodo(ts, kw, medianoche, instante(3, 0), DOS_HORAS) == pytest.approx(3.0)


@pytest.mark.parametrize("granularidad", ["hora", "dia", "mes"])
def test_la_suma_de_los_periodos_es_la_energia_total(granularidad):
    # Lecturas horarias a los :41 (como el Equipo 2) durante 3 días, sin huecos
    rng = np.random.default_rng(3)
    ts = [instante(1, 0, 41) + i * HORA for i in range(72)]
    kw = rng.uniform(0.0, 0.5, size=len(ts))
    s = serie(ts, kw)
    desde, hasta = datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 5, tzinfo=BOGOTA)

    agregados, _ = calcular([s], desde, hasta, granularidad, "activo", "secuencial")
    total = energia_en_periodo(np.array(ts), kw, desde.timestamp(), hasta.timestamp(), DOS_HORAS)
    # Cada agregado se redondea a 3 decimales: hasta 0,0005 kWh de diferencia por periodo
    assert sum(a["energiaKwh"] for a in agregados) == pytest.approx(total, abs=0.0005 * len(agregados))


# ------------------------------------------------------------------ huecos y datos raros

def test_lecturas_horarias_si_se_integran_y_huecos_largos_no():
    # Cada hora de 10:41 a 13:41, luego un hueco de 3 h (mayor que el máximo de 2 h)
    ts = [instante(1, 10, 41), instante(1, 11, 41), instante(1, 12, 41), instante(1, 13, 41), instante(1, 16, 41)]
    kw = [1.0, 1.0, 1.0, 1.0, 1.0]
    energia = energia_en_periodo(np.array(ts), np.array(kw), instante(1, 0), instante(2, 0), DOS_HORAS)
    assert energia == pytest.approx(3.0)  # 3 tramos de 1 h a 1 kW; el de 3 h no cuenta


def test_hueco_maximo_configurable():
    ts = np.array([instante(1, 10), instante(1, 11)])
    kw = np.array([1.0, 1.0])
    assert energia_en_periodo(ts, kw, instante(1, 0), instante(2, 0), max_hueco_s=HORA) == pytest.approx(1.0)
    assert energia_en_periodo(ts, kw, instante(1, 0), instante(2, 0), max_hueco_s=HORA / 2) == 0.0


def test_lecturas_repetidas_en_el_mismo_instante():
    s = serie([instante(1, 10), instante(1, 10), instante(1, 11)], [1.0, 1.0, 1.0])
    agregados, _ = calcular([s], datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 2, tzinfo=BOGOTA),
                            "dia", "planta", "secuencial")
    assert agregados[0]["energiaKwh"] == pytest.approx(1.0)


def test_una_sola_lectura_no_genera_energia():
    s = serie([instante(1, 12)], [0.4])
    agregados, _ = calcular([s], datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 2, tzinfo=BOGOTA),
                            "dia", "planta", "secuencial")
    assert agregados[0]["energiaKwh"] == 0.0 and agregados[0]["numeroLecturas"] == 1


# ------------------------------------------------------------------ límites físicos

def datos_irregulares(semilla: int) -> list[SerieLecturas]:
    """Lecturas horarias con huecos aleatorios de hasta 10 días y potencia ≤ capacidad."""
    rng = np.random.default_rng(semilla)
    series = []
    for i in range(1, 9):
        capacidad = float(rng.uniform(0.5, 30.0))
        ts, t = [], instante(1, 0, 41)
        while t < instante(28, 0):
            ts.append(t)
            t += HORA if rng.random() < 0.9 else float(rng.uniform(2, 240)) * HORA
        kw = rng.uniform(0.0, capacidad, size=len(ts))
        series.append(serie(ts, kw, activo=f"PL-00{1 + i % 2}-PS-{i:02d}", capacidad=capacidad))
    return series


@pytest.mark.parametrize("granularidad", ["hora", "dia", "mes"])
@pytest.mark.parametrize("nivel", ["planta", "activo"])
def test_energia_nunca_supera_capacidad_por_horas(granularidad, nivel):
    desde, hasta = datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 29, tzinfo=BOGOTA)
    agregados, _ = calcular(datos_irregulares(11), desde, hasta, granularidad, nivel, "secuencial")
    assert agregados
    for a in agregados:
        horas = (datetime.fromisoformat(a["periodoFin"]) - datetime.fromisoformat(a["periodoInicio"])).total_seconds() / HORA
        assert a["energiaKwh"] <= a["capacidadNominalKw"] * horas + 1e-6
        assert 0 <= a["factorPlanta"] <= 1


@pytest.mark.parametrize("granularidad", ["hora", "dia"])
def test_secuencial_y_paralelo_coinciden_con_huecos(granularidad):
    series = datos_irregulares(5)
    desde, hasta = datetime(2026, 11, 1, tzinfo=BOGOTA), datetime(2026, 11, 29, tzinfo=BOGOTA)
    secuencial = {(a["plantaId"], a["periodoInicio"]): a for a in calcular_secuencial(series, desde, hasta, granularidad, "planta")}
    paralelo = {(a["plantaId"], a["periodoInicio"]): a for a in calcular_paralelo(series, desde, hasta, granularidad, "planta", 3)}
    assert secuencial.keys() == paralelo.keys()
    for clave, a in secuencial.items():
        assert a["energiaKwh"] == pytest.approx(paralelo[clave]["energiaKwh"], abs=1e-6)
