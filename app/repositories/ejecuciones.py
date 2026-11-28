"""Repositorio de ejecucion_calculo: un registro por cada POST /reportes/generar.

Flujo esperado en la capa de servicios:
    ejecucion_id = ejecuciones.iniciar(sesion, ...)     # estado en_curso
    ... cálculo Map-Reduce ...
    agregados.guardar(sesion, resultado, ejecucion_id)
    ejecuciones.completar(sesion, ejecucion_id, ...)    # estado completado
o, si algo falla:
    ejecuciones.marcar_error(sesion, ejecucion_id, str(error))
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import transaccion
from .models import EjecucionCalculo


def iniciar(
    sesion: Session,
    *,
    request_id: str,
    modo: str,
    workers: int,
    granularidad: str,
    nivel: str,
    desde: datetime,
    hasta: datetime,
    planta_ids: Sequence[str] | None = None,
    equipo_consumidor: str | None = None,
) -> int:
    """Registra el inicio de una ejecución y devuelve su id."""
    ejecucion = EjecucionCalculo(
        request_id=request_id,
        equipo_consumidor=equipo_consumidor,
        modo=modo,
        workers=workers,
        granularidad=granularidad,
        nivel=nivel,
        planta_ids=",".join(planta_ids) if planta_ids else None,
        desde=desde,
        hasta=hasta,
        estado="en_curso",
    )
    sesion.add(ejecucion)
    sesion.flush()  # asigna el id sin cerrar la transacción
    return ejecucion.id


def completar(sesion: Session, ejecucion_id: int, *, elementos: int, generados: int, duracion_ms: int) -> None:
    """Marca la ejecución como completada con sus métricas (MetricasProcesamiento)."""
    ejecucion = sesion.get(EjecucionCalculo, ejecucion_id)
    if ejecucion is None:
        raise LookupError(f"No existe la ejecución {ejecucion_id}")
    ejecucion.estado = "completado"
    ejecucion.elementos = elementos
    ejecucion.generados = generados
    ejecucion.duracion_ms = duracion_ms
    ejecucion.finalizado_en = func.now()
    sesion.flush()


def marcar_error(sesion: Session, ejecucion_id: int, mensaje: str) -> None:
    """Marca la ejecución como fallida y guarda el motivo."""
    ejecucion = sesion.get(EjecucionCalculo, ejecucion_id)
    if ejecucion is None:
        raise LookupError(f"No existe la ejecución {ejecucion_id}")
    ejecucion.estado = "error"
    ejecucion.mensaje_error = mensaje[:2000]
    ejecucion.finalizado_en = func.now()
    sesion.flush()


@contextmanager
def registrar(**datos: Any) -> Iterator[int]:
    """Registra una ejecución completa, también cuando falla. Devuelve su id.

    Usa transacciones separadas para que nada se pierda:
      1. Al entrar, guarda la ejecución en estado en_curso (commit inmediato).
      2. Dentro del bloque, quien llama calcula y, en UNA transacción, guarda los agregados
         y llama a completar(): resultados y estado quedan juntos o no queda ninguno.
      3. Si el bloque lanza una excepción, la marca como error en otra transacción
         y vuelve a lanzar la excepción.

    Uso en la capa de servicios:
        with ejecuciones.registrar(request_id=..., modo=..., workers=..., granularidad=...,
                                   nivel=..., desde=..., hasta=..., planta_ids=...) as ejecucion_id:
            resultado = calcular(...)
            with transaccion() as sesion:
                agregados.guardar(sesion, resultado, ejecucion_id)
                ejecuciones.completar(sesion, ejecucion_id, elementos=..., generados=..., duracion_ms=...)

    Los argumentos son los mismos de iniciar(), sin la sesión.
    """
    with transaccion() as sesion:
        ejecucion_id = iniciar(sesion, **datos)
    try:
        yield ejecucion_id
    except BaseException as error:
        mensaje = getattr(error, "mensaje", None) or str(error) or type(error).__name__
        try:
            with transaccion() as sesion:
                marcar_error(sesion, ejecucion_id, f"{type(error).__name__}: {mensaje}")
        except Exception:
            pass  # si la base de datos tampoco responde, prima el error original
        raise


def ultimas(sesion: Session, limit: int = 20) -> list[dict[str, Any]]:
    """Últimas ejecuciones, para revisar benchmarks y depurar."""
    filas = sesion.scalars(
        select(EjecucionCalculo).order_by(EjecucionCalculo.iniciado_en.desc(), EjecucionCalculo.id.desc()).limit(limit)
    ).all()
    return [
        {
            "id": f.id,
            "requestId": f.request_id,
            "equipoConsumidor": f.equipo_consumidor,
            "modo": f.modo,
            "workers": f.workers,
            "estado": f.estado,
            "elementos": f.elementos,
            "generados": f.generados,
            "duracionMs": f.duracion_ms,
            "iniciadoEn": f.iniciado_en,
            "finalizadoEn": f.finalizado_en,
        }
        for f in filas
    ]
