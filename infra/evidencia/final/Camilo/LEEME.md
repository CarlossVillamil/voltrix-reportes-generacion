# Evidencia: el Equipo 7 (Facturación y Liquidación) consume nuestra API

- Consumidor: Equipo 7, Facturación y Liquidación (http://13.58.94.36:8080)
- Endpoint que consume: `GET /reportes/generacion` (energía por planta, granularidad `mes` y `dia`)
- Cabecera que envía: `X-Equipo-Consumidor: equipo-7`
- Para qué lo usa: calcular la energía entregada de cada planta en la liquidación mensual (`POST /liquidaciones/generar`, periodo 2026-11)
- Fecha de la prueba: 8 de diciembre de 2026, 21:01 a 21:02 UTC (16:01 a 16:02 hora de Bogotá), contra nuestra EC2 (http://3.139.135.2:8080)

## Archivos

| Archivo | Qué muestra |
| --- | --- |
| `01-log-nuestro-servidor.txt` | Nuestro log de acceso (`reportes.acceso`): 18 peticiones con `equipo=equipo-7` a `GET /reportes/generacion`, todas con HTTP 200. |
| `01-captura-log-nuestro-servidor.png` | Captura de ese mismo log. |
| `02-log-equipo7-llamadas-ec2.txt` | El log del Equipo 7: las 16 llamadas que hizo a `equipo-4` durante dos liquidaciones (una secuencial y una paralela), con el `requestIdProveedor` que les devolvimos. |
| `03-cruce-request-ids.txt` | Cruce de los dos logs: los 16 `requestIdProveedor` del Equipo 7 aparecen en nuestro log. 16 de 16 coinciden. Las otras 2 peticiones de las 21:01 son consultas manuales que hicieron antes de las liquidaciones. |
| `04-log-equipo7-llamadas-floci.txt` | El Equipo 7 también nos consumió desde su clúster en Floci EKS (9 de diciembre, 02:07 UTC), desde dos pods distintos, y todas las respuestas fueron 200. |

## Por qué no aparece en `10-ejecuciones.txt`

La tabla `ejecucion_calculo` solo guarda los cálculos (`POST /reportes/generar`). El Equipo 7 solo lee agregados con `GET /reportes/generacion`, y esas consultas quedan en el log de acceso, no en esa tabla.

## Fuente

Los archivos 02 y 04 vienen del repositorio del Equipo 7: `Proyecto-Infra-Paralelas-Distribuidas/API_Facturacion_y_Liquidacion`, carpetas `evidencia/avance3/backend/` y `evidencia/avance3/integracion-floci/` (commit `32afc68`).
