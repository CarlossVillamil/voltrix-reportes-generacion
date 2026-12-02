from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from app.services.modelos import ActivoInfo, SerieLecturas

_DURACION_FIJA = {
    "hora": timedelta(hours=1),
    "dia": timedelta(days=1),
}


@dataclass(frozen=True)
class Particion:
    """Lecturas de un activo en un periodo [periodo_inicio, periodo_fin).

    timestamps_epoch/potencias_kw traen, además de las lecturas del periodo, las de borde: la
    última anterior al periodo (si existe, y entonces desfase = 1) y la primera posterior (si
    existe). Las de borde solo sirven para estimar la potencia justo en el inicio y el fin del
    periodo; no se cuentan en los estadísticos. Las lecturas reales son
    potencias_kw[desfase:desfase + n_reales].
    """

    activo: ActivoInfo
    periodo_inicio: datetime
    periodo_fin: datetime
    timestamps_epoch: np.ndarray
    potencias_kw: np.ndarray
    n_reales: int
    desfase: int = 0


def _siguiente_periodo(inicio: datetime, granularidad: str) -> datetime:
    if granularidad == "mes":
        if inicio.month == 12:
            return inicio.replace(year=inicio.year + 1, month=1)
        return inicio.replace(month=inicio.month + 1)
    return inicio + _DURACION_FIJA[granularidad]


def _periodos(desde: datetime, hasta: datetime, granularidad: str) -> list[tuple[datetime, datetime]]:
    periodos = []
    inicio = desde
    while inicio < hasta:
        fin = min(_siguiente_periodo(inicio, granularidad), hasta)
        periodos.append((inicio, fin))
        inicio = fin
    return periodos


def particionar_serie(
    serie: SerieLecturas,
    desde: datetime,
    hasta: datetime,
    granularidad: str,
) -> list[Particion]:
    timestamps = serie.timestamps_epoch
    potencias = serie.potencias_kw

    particiones = []
    for periodo_inicio, periodo_fin in _periodos(desde, hasta, granularidad):
        inicio_epoch = periodo_inicio.timestamp()
        fin_epoch = periodo_fin.timestamp()
        a = int(np.searchsorted(timestamps, inicio_epoch, side="left"))
        b = int(np.searchsorted(timestamps, fin_epoch, side="left"))
        n_reales = b - a
        if n_reales == 0:
            continue

        # Lecturas de borde: la anterior al periodo (a - 1) y la siguiente (b), si existen
        desde_i = max(a - 1, 0)
        hasta_i = min(b + 1, timestamps.shape[0])

        particiones.append(
            Particion(
                activo=serie.activo,
                periodo_inicio=periodo_inicio,
                periodo_fin=periodo_fin,
                timestamps_epoch=timestamps[desde_i:hasta_i],
                potencias_kw=potencias[desde_i:hasta_i],
                n_reales=n_reales,
                desfase=a - desde_i,
            )
        )
    return particiones
