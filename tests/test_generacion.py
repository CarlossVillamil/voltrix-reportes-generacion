"""Pruebas de la orquestación de POST /reportes/generar (app/services/generacion.py).

Usa el modo simulado de los clientes y el motor de agregación real; solo la base de datos se
reemplaza por dobles que registran lo que se guardaría. Se ejecutan con:
    python -m pytest tests/test_generacion.py
"""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone

import pytest

from app.api.errores import dependencia_fallida
from app.config import Configuracion
from app.services import clientes, generacion

BOGOTA = timezone(timedelta(hours=-5))
DESDE = datetime(2026, 11, 1, tzinfo=BOGOTA)
HASTA = datetime(2026, 11, 3, tzinfo=BOGOTA)
LECTURAS_POR_DIA = 24 * 4  # simulado: una lectura cada 15 min por activo


def solicitud(**cambios) -> dict:
    base = {"plantaIds": ["PL-001", "PL-002"], "desde": DESDE, "hasta": HASTA,
            "granularidad": "dia", "nivel": "planta"}
    return {**base, **cambios}


@pytest.fixture
def bd(monkeypatch):
    """Doble de la base de datos: guarda lo que generar() le pide a los repositorios."""
    estado = {"guardados": [], "completada": None, "registro": None, "error": None}

    @contextmanager
    def registrar(**datos):
        estado["registro"] = datos
        try:
            yield 42
        except BaseException as error:
            estado["error"] = error
            raise

    def guardar(_sesion, agregados, ejecucion_id):
        agregados = list(agregados)
        estado["guardados"].append((ejecucion_id, agregados))
        return len(agregados)

    def completar(_sesion, ejecucion_id, **metricas):
        estado["completada"] = (ejecucion_id, metricas)

    monkeypatch.setattr(generacion.ejecuciones, "registrar", registrar)
    monkeypatch.setattr(generacion.ejecuciones, "completar", completar)
    monkeypatch.setattr(generacion.agregados, "guardar", guardar)
    monkeypatch.setattr(generacion, "transaccion", nullcontext)
    monkeypatch.setattr(generacion, "crear_fuente",
                        lambda: clientes.crear_fuente(Configuracion(modo_simulado=True)))
    return estado


def ejecutar(sol: dict, modo: str = "secuencial", workers: int | None = None) -> dict:
    return generacion.generar(sol, modo=modo, workers=workers, request_id="req-1",
                              equipo_consumidor="equipo-7")


def test_generar_calcula_guarda_y_completa(bd):
    r = ejecutar(solicitud())

    # 2 plantas x 2 días, agregados de planta
    assert r["generados"] == 4
    lecturas = 2 * clientes.ACTIVOS_POR_PLANTA_SIMULADOS * 2 * LECTURAS_POR_DIA
    assert r["metricas"]["elementos"] == lecturas
    assert r["metricas"]["modo"] == "secuencial" and r["metricas"]["workers"] == 1

    ejecucion_id, guardados = bd["guardados"][0]
    assert ejecucion_id == 42
    assert {(a["plantaId"], a["activoId"]) for a in guardados} == {("PL-001", None), ("PL-002", None)}
    assert all(a["energiaKwh"] > 0 and 0 < a["factorPlanta"] <= 1 for a in guardados)

    assert bd["completada"] == (42, {"elementos": lecturas, "generados": 4,
                                     "duracion_ms": r["metricas"]["duracionMs"]})
    assert bd["registro"]["request_id"] == "req-1"
    assert bd["registro"]["equipo_consumidor"] == "equipo-7"
    assert bd["registro"]["planta_ids"] == ["PL-001", "PL-002"]


def test_generar_por_activo_y_hora(bd):
    r = ejecutar(solicitud(plantaIds=["PL-001"], granularidad="hora", nivel="activo",
                           hasta=DESDE + timedelta(hours=3)))
    assert r["generados"] == clientes.ACTIVOS_POR_PLANTA_SIMULADOS * 3
    _, guardados = bd["guardados"][0]
    assert all(a["activoId"].startswith("PL-001-") and a["tipoActivo"] for a in guardados)


def test_generar_sin_planta_ids_usa_todas_las_de_inventario(bd):
    r = ejecutar(solicitud(plantaIds=None))
    assert r["generados"] == len(clientes.PLANTAS_SIMULADAS) * 2
    assert bd["registro"]["planta_ids"] is None  # se registra como "todas"


def test_paralelo_da_los_mismos_agregados_que_secuencial(bd):
    secuencial = ejecutar(solicitud(), modo="secuencial")
    paralelo = ejecutar(solicitud(), modo="paralelo", workers=2)
    assert paralelo["metricas"]["workers"] == 2
    assert paralelo["metricas"]["elementos"] == secuencial["metricas"]["elementos"]

    def sin_hora(agregados):
        return sorted((a["plantaId"], a["periodoInicio"], a["energiaKwh"], a["factorPlanta"]) for a in agregados)

    assert sin_hora(bd["guardados"][0][1]) == sin_hora(bd["guardados"][1][1])


def test_sin_lecturas_no_genera_nada(bd, monkeypatch):
    monkeypatch.setattr(clientes.ClienteTelemetriaSimulado, "obtener_lecturas", lambda *_a: {})
    r = ejecutar(solicitud())
    assert r["generados"] == 0 and r["metricas"]["elementos"] == 0
    assert bd["completada"][1]["generados"] == 0


def test_fallo_de_otro_equipo_marca_error_y_no_guarda(bd, monkeypatch):
    def caido(*_a):
        raise dependencia_fallida("equipo-2", "GET /telemetria/PL-001 respondió 503", "Telemetría no respondió.")

    monkeypatch.setattr(clientes.ClienteTelemetriaSimulado, "obtener_lecturas", caido)
    with pytest.raises(Exception) as error:
        ejecutar(solicitud())
    assert error.value.status == 502
    assert bd["error"] is error.value
    assert bd["guardados"] == [] and bd["completada"] is None
