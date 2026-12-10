# Evidencia final · Carlos Villamil · API, contrato y control de sobrecarga

Pruebas automáticas del proyecto completo, estado de la API publicada en la EC2 `3.139.135.2:8080` y verificación en vivo de los Equipos 1 y 2.
Se tomó el **10 de diciembre de 2026** sobre la rama `main` (commit `082463d`).

## Resultado en una línea

Las **128 pruebas automáticas pasan** con una base PostgreSQL 16 real, y las 14 comprobaciones en vivo contra los Equipos 1 y 2 salen OK. Las 19 pruebas de control de sobrecarga pasan, incluido el rechazo por memoria al 85 %. La API en la EC2 responde `/health` con **200** y valida el rango con **400 `RANGO_EXCEDIDO`**.

## Archivos

| Archivo | Qué demuestra |
|---|---|
| `01-pruebas-automaticas.txt` | Corrida completa de `pytest -v`: **128 passed**. Usa `TEST_DATABASE_URL` apuntando a un contenedor `postgres:16-alpine` creado con `db/init.sql`, así que también corren las 18 pruebas de `test_repositorios.py` contra una base real. |
| `02-api-en-ec2.txt` | `GET /health` → **200** con `estado: disponible` y `baseDatos: ok`. Un `POST /reportes/generar` con 44 días de rango → **400 `RANGO_EXCEDIDO`** con el formato de error común y su `requestId`. |
| `03-pruebas-sobrecarga.txt` | Las **19 pruebas** de `tests/test_admision.py`: límite de 30 peticiones por minuto por consumidor con ventana deslizante, un cálculo a la vez, **rechazo por memoria por encima del 85 %** leyendo el cgroup v1 y v2, y 429 con `Retry-After`. |
| `04-pruebas-clientes.txt` | Las **25 pruebas** de `tests/test_clientes.py` (clientes HTTP de los Equipos 1 y 2): cabeceras `X-Equipo-Consumidor` y `X-Request-Id`, paginación con `X-Next-Offset` y límite de 200, conversión de W a kW, y **502 `DEPENDENCIA_FALLIDA`** si hay timeout o respuestas mal formadas. |
| `05-probar-equipos.txt` | `infra/probar-equipos.py` contra los servicios reales de los Equipos 1 y 2: **14 de 14 comprobaciones OK**. Revisa health, las 80 plantas, los activos, el 404, los filtros de telemetría, el `desde` inclusivo y el `hasta` exclusivo, y la paginación. |

**Por qué el rechazo por memoria se prueba aquí y no en la EC2.** En la prueba de carga la API no pasó del 15 % de su límite (ver `../sebastian/06-monitor-memoria.txt`). Llevarla al 85 % habría tumbado el servicio en producción. Las pruebas simulan la lectura del cgroup y comprueban que `POST /reportes/generar` responde **429** sin ejecutar el cálculo (`test_api_rechaza_calculo_con_memoria_alta`).

## Comandos

```powershell
# Base de pruebas temporal con el esquema del proyecto
docker run -d --name pruebas-reportes-db -e POSTGRES_USER=reportes -e POSTGRES_PASSWORD=pruebas -e POSTGRES_DB=reportes -p 127.0.0.1:55432:5432 -v "${PWD}/db/init.sql:/docker-entrypoint-initdb.d/init.sql:ro" postgres:16-alpine

# 01 · todas las pruebas
$env:TEST_DATABASE_URL = "postgresql+psycopg://reportes:pruebas@localhost:55432/reportes"
python -m pytest -v

# 03 · control de sobrecarga
python -m pytest tests/test_admision.py -v

# 04 · clientes HTTP y 05 · servicios reales de los Equipos 1 y 2
python -m pytest tests/test_clientes.py -v
python infra/probar-equipos.py

# 02 · API en la EC2
curl -i http://3.139.135.2:8080/health

docker rm -f pruebas-reportes-db
```
