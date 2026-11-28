"""Orquestación de POST /reportes/generar.

Esta es la interfaz entre la capa de presentación y el resto de la capa de negocio. La ruta
ya validó la solicitud (rango, fechas, granularidad, nivel) y pasó el control de sobrecarga
(un cálculo a la vez, memoria), y llama a generar(), que hace:

  1. Registra la ejecución en ejecucion_calculo (en_curso; si algo falla, queda en error).
  2. Obtiene capacidades (Equipo 1) y lecturas (Equipo 2) con los clientes de clientes.py.
     Si la solicitud no trae plantaIds, pide a Inventario la lista de todas las plantas.
  3. Calcula con el motor de agregación: línea base secuencial o Map-Reduce en paralelo.
  4. Guarda los agregados y completa la ejecución en UNA transacción: resultados y estado
     quedan juntos o no queda ninguno.

Un fallo de los Equipos 1 o 2 llega como ErrorApi 502 DEPENDENCIA_FALLIDA, y uno de la base de
datos como OperationalError (503); en ambos casos registrar() marca la ejecución como error.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from app.config import config
from app.repositories import agregados, ejecuciones
from app.repositories.database import transaccion
from app.services import motor_agregacion
from app.services.clientes import crear_fuente

log = logging.getLogger("reportes.generacion")


def workers_efectivos(modo: str, workers: int | None) -> int:
    """La línea base secuencial usa siempre 1 proceso; en paralelo, lo pedido o MAX_WORKERS."""
    if modo == "secuencial":
        return 1
    return workers or config.max_workers


def generar(
    solicitud: dict[str, Any],
    *,
    modo: str,
    workers: int | None,
    request_id: str,
    equipo_consumidor: str | None,
) -> dict[str, Any]:
    """Ejecuta un cálculo y devuelve el cuerpo de ResultadoGeneracion.

    solicitud tiene las claves de SolicitudGeneracion: plantaIds, desde, hasta, granularidad, nivel.
    """
    n_workers = workers_efectivos(modo, workers)
    desde, hasta = solicitud["desde"], solicitud["hasta"]
    granularidad, nivel = solicitud["granularidad"], solicitud["nivel"]
    planta_ids = solicitud.get("plantaIds")
    inicio = time.perf_counter()

    with ejecuciones.registrar(
        request_id=request_id,
        equipo_consumidor=equipo_consumidor,
        modo=modo,
        workers=n_workers,
        granularidad=granularidad,
        nivel=nivel,
        desde=desde,
        hasta=hasta,
        planta_ids=planta_ids,
    ) as ejecucion_id:

        # 2. Datos de los Equipos 1 y 2 (o simulados con MODO_SIMULADO=true)
        with crear_fuente() as fuente:
            plantas = planta_ids or fuente.listar_plantas()
            series = fuente.obtener_series(plantas, desde, hasta)
        obtencion_ms = int((time.perf_counter() - inicio) * 1000)

        # 3. Cálculo. duracionMs es solo el del motor, para comparar secuencial contra paralelo
        #    sin que cuente la red.
        resultado, metricas = motor_agregacion.calcular(
            series, desde, hasta, granularidad, nivel, modo, n_workers
        )

        # 4. Agregados y estado de la ejecución en la misma transacción
        with transaccion() as sesion:
            generados = agregados.guardar(sesion, resultado, ejecucion_id)
            ejecuciones.completar(sesion, ejecucion_id, elementos=metricas["elementos"],
                                  generados=generados, duracion_ms=metricas["duracionMs"])

    log.info(
        "ejecución %s: %s plantas, %s series, %s lecturas, %s agregados; modo=%s workers=%s "
        "obtención=%s ms cálculo=%s ms total=%s ms",
        ejecucion_id, len(plantas), len(series), metricas["elementos"], generados, modo,
        metricas["workers"], obtencion_ms, metricas["duracionMs"],
        int((time.perf_counter() - inicio) * 1000),
    )
    return {"generados": generados, "metricas": metricas}
