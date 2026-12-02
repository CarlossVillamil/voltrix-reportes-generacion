from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.config import config

SEGUNDOS_POR_HORA = 3600.0


@dataclass(frozen=True)
class ResultadoParcial:
    suma_potencias_kw: float
    numero_lecturas: int
    potencia_minima_kw: float
    potencia_maxima_kw: float
    energia_kwh: float


def energia_en_periodo(
    timestamps_epoch: np.ndarray,
    potencias_kw: np.ndarray,
    inicio_epoch: float,
    fin_epoch: float,
    max_hueco_s: float,
) -> float:
    """Energía (kWh) entre inicio y fin por la regla del trapecio.

    Cada tramo entre dos lecturas consecutivas se recorta al periodo; la potencia en el corte
    se estima con interpolación lineal entre esas dos lecturas. Así un tramo que cruza el
    límite entre dos periodos se reparte entre ambos en vez de sumarse completo a uno.

    Un tramo más largo que max_hueco_s no suma energía: es falta de datos (el activo no
    reportó), no generación continua. Lecturas repetidas en el mismo instante tampoco suman.
    """
    if timestamps_epoch.shape[0] < 2:
        return 0.0

    t0, t1 = timestamps_epoch[:-1], timestamps_epoch[1:]
    p0, p1 = potencias_kw[:-1], potencias_kw[1:]
    duracion = t1 - t0

    a = np.maximum(t0, inicio_epoch)
    b = np.minimum(t1, fin_epoch)
    valido = (duracion > 0) & (duracion <= max_hueco_s) & (b > a)
    if not np.any(valido):
        return 0.0

    t0, p0, p1, duracion, a, b = (x[valido] for x in (t0, p0, p1, duracion, a, b))
    pendiente = (p1 - p0) / duracion
    potencia_a = p0 + pendiente * (a - t0)
    potencia_b = p0 + pendiente * (b - t0)
    return float(np.sum((potencia_a + potencia_b) / 2.0 * (b - a)) / SEGUNDOS_POR_HORA)


def integrar_particion(
    timestamps_epoch: np.ndarray,
    potencias_kw: np.ndarray,
    n_reales: int,
    *,
    inicio_epoch: float,
    fin_epoch: float,
    desfase: int = 0,
    max_hueco_s: float | None = None,
) -> ResultadoParcial:
    """Estadísticos y energía de una partición (activo, periodo).

    timestamps_epoch/potencias_kw van ordenados y pueden traer una lectura de borde al
    principio (la última del periodo anterior; entonces desfase = 1) y otra al final (la
    primera del siguiente). Las de borde solo se usan para estimar la potencia en el inicio y
    el fin del periodo; los estadísticos se calculan con las n_reales lecturas del periodo.
    """
    if n_reales == 0:
        return ResultadoParcial(0.0, 0, 0.0, 0.0, 0.0)

    reales = potencias_kw[desfase : desfase + n_reales]
    energia_kwh = energia_en_periodo(
        timestamps_epoch,
        potencias_kw,
        inicio_epoch,
        fin_epoch,
        config.max_hueco_lecturas_s if max_hueco_s is None else max_hueco_s,
    )

    return ResultadoParcial(
        suma_potencias_kw=float(np.sum(reales)),
        numero_lecturas=int(n_reales),
        potencia_minima_kw=float(np.min(reales)),
        potencia_maxima_kw=float(np.max(reales)),
        energia_kwh=energia_kwh,
    )
