"""Control de sobrecarga de la API.

Tres protecciones; las tres responden 429 SOBRECARGA con Retry-After, como pide el contrato:

  1. Límite de tasa: como máximo LIMITE_PETICIONES_MINUTO (30) peticiones por minuto a /reportes/*
     por cada consumidor, en ventana deslizante. El consumidor es X-Equipo-Consumidor o, si no
     viene, la IP de origen. /health y /openapi.yaml no se limitan.
  2. Un cálculo a la vez: POST /reportes/generar toma un semáforo sin esperar. Si ya hay un
     cálculo en curso se rechaza de inmediato, en lugar de encolar procesos que no caben en 1 GiB.
  3. Memoria: si el contenedor usa más de MEMORIA_MAX_PORCENTAJE (85 %) de su límite, no se
     empieza un cálculo nuevo.

El estado vive en la memoria del proceso. El Dockerfile arranca uvicorn con --workers 1, así que
hay un estado por contenedor (en Kubernetes, uno por réplica).
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import Request

from app.api.errores import sobrecarga
from app.api.schemas import PATRON_EQUIPO
from app.config import config

log = logging.getLogger("reportes.admision")

VENTANA_S = 60.0
# Tope del Retry-After estimado para un cálculo, para no pedir esperas absurdas
MAX_RETRY_AFTER_S = 60


# ------------------------------------------------------------------ 1. límite de tasa

class LimiteTasa:
    """Ventana deslizante: guarda la hora de las peticiones admitidas del último minuto."""

    def __init__(self, maximo: int, ventana_s: float = VENTANA_S,
                 reloj: Callable[[], float] = time.monotonic) -> None:
        self.maximo = maximo
        self._ventana = ventana_s
        self._reloj = reloj
        self._marcas: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def admitir(self, clave: str) -> int | None:
        """None si la petición entra; si no, los segundos que faltan para que se libere un cupo."""
        ahora = self._reloj()
        with self._lock:
            marcas = self._marcas.setdefault(clave, deque())
            while marcas and ahora - marcas[0] >= self._ventana:
                marcas.popleft()
            if len(marcas) >= self.maximo:
                return max(1, math.ceil(self._ventana - (ahora - marcas[0])))
            marcas.append(ahora)
            return None

    def reiniciar(self) -> None:
        with self._lock:
            self._marcas.clear()


_limite = LimiteTasa(config.limite_peticiones_minuto)
_PATRON_EQUIPO = re.compile(PATRON_EQUIPO)


def clave_consumidor(request: Request) -> str:
    equipo = request.headers.get("X-Equipo-Consumidor", "")
    if _PATRON_EQUIPO.fullmatch(equipo):
        return equipo
    return f"ip:{request.client.host if request.client else 'desconocida'}"


def limitar_tasa(request: Request) -> None:
    """Dependencia del router /reportes. Se evalúa antes de validar la petición."""
    if _limite.maximo <= 0:
        return
    clave = clave_consumidor(request)
    espera = _limite.admitir(clave)
    if espera is not None:
        log.warning("límite de tasa superado por %s; Retry-After=%s", clave, espera)
        raise sobrecarga(
            espera,
            f"Se superó el límite de {_limite.maximo} peticiones por minuto. "
            f"Reintente en {espera} s.",
        )


# ------------------------------------------------------------------ 2. un cálculo a la vez

_calculo = threading.BoundedSemaphore(1)
_inicio_actual: float | None = None
_ultima_duracion_s: float | None = None


def _retry_after_calculo() -> int:
    """Lo que le falta al cálculo en curso si tarda lo mismo que el anterior; si no, el valor fijo."""
    inicio, duracion = _inicio_actual, _ultima_duracion_s
    if inicio is None or duracion is None:
        return config.retry_after_calculo_s
    restante = duracion - (time.monotonic() - inicio)
    return min(MAX_RETRY_AFTER_S, max(1, math.ceil(restante)))


@contextmanager
def turno_calculo() -> Iterator[None]:
    """Ejecuta el bloque solo si no hay otro cálculo en curso; si lo hay, 429 sin esperar."""
    global _inicio_actual, _ultima_duracion_s
    if not _calculo.acquire(blocking=False):
        espera = _retry_after_calculo()
        log.warning("cálculo rechazado: ya hay uno en curso; Retry-After=%s", espera)
        raise sobrecarga(espera, "Ya hay un cálculo en curso; el servicio ejecuta uno a la vez.")
    _inicio_actual = time.monotonic()
    try:
        yield
    finally:
        _ultima_duracion_s = time.monotonic() - _inicio_actual
        _inicio_actual = None
        _calculo.release()


# ------------------------------------------------------------------ 3. memoria

def _leer(ruta: Path) -> str | None:
    try:
        return ruta.read_text().strip()
    except OSError:
        return None


def _stat(ruta: Path, campo: str) -> int:
    for linea in (_leer(ruta) or "").splitlines():
        nombre, _, valor = linea.partition(" ")
        if nombre == campo and valor.strip().isdigit():
            return int(valor)
    return 0


def _meminfo(raiz: Path) -> tuple[int, int] | None:
    """(usada, total) del sistema en bytes, según /proc/meminfo."""
    valores: dict[str, int] = {}
    for linea in (_leer(raiz / "proc/meminfo") or "").splitlines():
        nombre, _, resto = linea.partition(":")
        partes = resto.split()
        if partes and partes[0].isdigit():
            valores[nombre] = int(partes[0]) * 1024
    total, disponible = valores.get("MemTotal"), valores.get("MemAvailable")
    if not total or disponible is None:
        return None
    return total - disponible, total


def _cgroup(raiz: Path) -> tuple[int, int | None] | None:
    """(usada, límite) del contenedor; límite None si el cgroup no tiene límite.

    A la memoria usada se le resta la caché de archivos inactiva, como hace docker stats.
    """
    v2 = raiz / "sys/fs/cgroup"
    actual = _leer(v2 / "memory.current")
    if actual is not None and actual.isdigit():
        maximo = _leer(v2 / "memory.max")
        limite = int(maximo) if maximo and maximo.isdigit() else None
        return max(0, int(actual) - _stat(v2 / "memory.stat", "inactive_file")), limite

    v1 = raiz / "sys/fs/cgroup/memory"
    actual = _leer(v1 / "memory.usage_in_bytes")
    if actual is not None and actual.isdigit():
        maximo = _leer(v1 / "memory.limit_in_bytes")
        limite = int(maximo) if maximo and maximo.isdigit() else None
        return max(0, int(actual) - _stat(v1 / "memory.stat", "total_inactive_file")), limite
    return None


def uso_memoria(raiz: Path = Path("/")) -> float | None:
    """Fracción de memoria usada (0 a 1) o None si no se puede medir (p. ej. en Windows).

    Usa el límite del contenedor (cgroup, mem_limit de docker-compose o resources.limits en
    Kubernetes). Si el contenedor no tiene límite, o el límite supera la RAM física, usa la
    memoria del sistema.
    """
    sistema = _meminfo(raiz)
    contenedor = _cgroup(raiz)
    if contenedor is not None:
        usada, limite = contenedor
        if limite and (sistema is None or limite < sistema[1]):
            return usada / limite
    if sistema is not None:
        return sistema[0] / sistema[1]
    return None


def verificar_memoria() -> None:
    """429 si la memoria está por encima del umbral. Se llama antes de tomar el turno de cálculo."""
    umbral = config.memoria_max_porcentaje
    if umbral <= 0:
        return
    uso = uso_memoria()
    if uso is not None and uso * 100 > umbral:
        porcentaje = f"{uso * 100:.0f}"
        log.warning("cálculo rechazado por memoria: %s %% (umbral %g %%)", porcentaje, umbral)
        raise sobrecarga(
            config.retry_after_calculo_s,
            f"La memoria del servicio está al {porcentaje} % (umbral {umbral:g} %). "
            "Reintente en unos segundos.",
        )


def reiniciar() -> None:
    """Deja el control de admisión como al arrancar (pruebas)."""
    global _inicio_actual, _ultima_duracion_s
    _limite.reiniciar()
    _inicio_actual = None
    _ultima_duracion_s = None
