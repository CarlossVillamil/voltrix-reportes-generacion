# Endpoints que consumimos (Equipo 4 - Reportes de Generación)

Fuente: `app/services/clientes.py` y la prueba de consumo real del 1 de diciembre de 2026 (`infra/evidencia/avance2/06-consumo-real.txt`).

| Equipo | Servicio | URL base | Método y endpoint | Parámetros que enviamos | Datos que usamos | Para qué lo usamos | Resultado en la prueba real |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Inventario de Activos | http://inventario-voltrix.duckdns.org:7060 | `GET /plantas` | `limit`, `offset` | `id` de cada planta | Saber qué plantas calcular cuando `POST /reportes/generar` llega sin `plantaIds` | 200 (80 plantas) |
| 1 | Inventario de Activos | http://inventario-voltrix.duckdns.org:7060 | `GET /activos/{id}` | - | `id`, `plantaId`, `tipo`, `capacidadNominalKw` | Conocer el tipo y la capacidad nominal de cada activo para el cálculo | 200; 404 si el activo no existe |
| 2 | Telemetría de Plantas | http://18.188.183.183:8080 | `GET /telemetria/{plantaId}` | `desde`, `hasta`, `metrica=potencia`, `limit`, `offset` (pagina con la cabecera `X-Next-Offset`) | `activoId`, `fechaHora`, `valor`, `unidad` | Traer las lecturas de potencia con las que se calcula la energía generada | 200 |

En todas las llamadas enviamos las cabeceras `X-Equipo-Consumidor: equipo-4` y `X-Request-Id`. Si el otro equipo no responde, nuestra API devuelve 502 `DEPENDENCIA_FALLIDA`.

Para mostrar que esos servicios están arriba, en la prueba también se llamó a `GET /health` de los dos equipos (respondieron 200), pero nuestra API no lo usa en los cálculos.
