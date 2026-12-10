# Evidencia final · Camilo Riscanevo · Consumo real de los Equipos 1 y 2

Logs de los proveedores con nuestras peticiones, prueba en vivo contra sus servicios y pruebas de los clientes HTTP.

## Resultado en una línea

Una misma ejecución de nuestro servicio (**id 12, requestId `eb84c0f5-e365-4535-90dd-69f87a8c2639`**, 9 de diciembre a las 23:16 UTC) aparece en el log del **Equipo 1** con ese mismo requestId. En el mismo segundo, el log del **Equipo 2** muestra consultas que llegan desde la IP de nuestra EC2 (`3.139.135.2`), todas como `equipo-4` y con **200**.

## Archivos

| Archivo | Qué demuestra |
|---|---|
| `01-log-inventario-equipo1.txt` | Log JSON del servicio de Inventario (Equipo 1), enviado por ese equipo. Contiene `GET /plantas` y `GET /activos/PL-001-PS-07` con `requestId: eb84c0f5-…`, `equipo: equipo-4` y estado **200**. El requestId es el mismo de la ejecución 12 en `../sebastian/10-ejecuciones.txt`. |
| `captura-log-telemetria-equipo2.png` | Log del servicio de Telemetría (Equipo 2), enviado por ese equipo. Muestra `GET /telemetria/PL-070` … `PL-080` desde `3.139.135.2` con `metrica=potencia`, `limit=200`, `desde=2026-11-18` y `hasta=2026-11-25`. Todas son de `equipoConsumidor: equipo-4`, tienen **200** y son del 9 de diciembre a las 23:16:44 UTC. |
| `02-pruebas-clientes.txt` | Las **25 pruebas** de `tests/test_clientes.py`. Cubren cabeceras `X-Equipo-Consumidor` y `X-Request-Id`, paginación con `X-Next-Offset` y el límite de 200, conversión de W a kW, y **502 `DEPENDENCIA_FALLIDA`** cuando hay timeout o respuestas mal formadas. También el modo simulado. |
| `03-probar-equipos.txt` | `infra/probar-equipos.py` contra los servicios reales el 10 de diciembre: **14 de 14 comprobaciones OK**. Comprueba el health, las 80 plantas, los activos, el 404, los filtros de telemetría, el `desde` inclusivo y el `hasta` exclusivo, y la paginación. |

## Comandos

```powershell
python -m pytest tests/test_clientes.py -v
python infra/probar-equipos.py
```
