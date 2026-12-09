# Voltrix Energy · Equipo 4 · Reportes de Generación

Este repositorio contiene el servicio de **Reportes de Generación** de la plataforma Voltrix Energy, el proyecto del curso Infraestructuras Paralelas y Distribuidas de la Universidad del Valle (2026-2).

El servicio toma la telemetría de potencia de las plantas y calcula la energía generada por planta, por activo y por periodo: hora, día o mes. El cálculo se hace con una versión secuencial y con otra paralela, que usa un **Map-Reduce simplificado**, y los agregados se exponen en una API REST que consumen otros equipos.

- **Contrato OpenAPI (documentación):** https://carlossvillamil.github.io/voltrix-reportes-generacion/
- **Archivo del contrato:** https://carlossvillamil.github.io/voltrix-reportes-generacion/openapi.yaml

## Integrantes

| Integrante | Responsabilidad principal |
| --- | --- |
| Carlos Manuel Villamil Grisales | Coordinación, arquitectura, contrato OpenAPI y capa de presentación |
| Tiffany Torres Figueroa | Motor de agregación secuencial y paralelo (Map-Reduce) y benchmarks |
| Sebastián Saldaña Olmos | Capa de acceso a datos, PostgreSQL y docker-compose en EC2 |
| Hector Daniel Carabali Valencia | Clúster Floci EKS, manifiestos de Kubernetes e IaC |
| Camilo Riscanevo | Clientes hacia los Equipos 1 y 2, pruebas de integración y directorio de servicios |

## Integración con otros equipos

| Dirección | Equipo | Servicio | Operación |
| --- | --- | --- | --- |
| Consumimos | 1 | Inventario de Activos | `GET /activos/{id}`: capacidad nominal y tipo de cada activo |
| Consumimos | 2 | Telemetría de Plantas | `GET /telemetria/{plantaId}`: lecturas de potencia |
| Nos consume | 5 | Pronóstico de Generación | `GET /reportes/generacion` |
| Nos consume | 6 | Mantenimiento Predictivo | `GET /reportes/generacion` |
| Nos consume | 7 | Facturación y Liquidación | `GET /reportes/generacion` |

En cada llamada entre servicios se envían las cabeceras `X-Equipo-Consumidor: equipo-<N>` y `X-Request-Id`, y ambas se registran en los logs.

## Endpoints

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/reportes/generacion` | Consulta los agregados, con filtros por planta, activo, fechas y granularidad, y paginación `limit`/`offset` |
| POST | `/reportes/generar` | Calcula los agregados de un rango de hasta 31 días. Acepta `modo` (`secuencial` \| `paralelo`) y `workers`, y devuelve `MetricasProcesamiento` |
| GET | `/health` | Estado del servicio y de la base de datos |
| GET | `/openapi.yaml` | Contrato del servicio |

El detalle completo está en [`openapi.yaml`](openapi.yaml).

## Tecnologías

- Python 3.12, FastAPI y Uvicorn
- Pydantic, SQLAlchemy 2 y psycopg 3
- httpx para los clientes de los Equipos 1 y 2
- NumPy y `ProcessPoolExecutor` para el Map-Reduce
- PostgreSQL 16 (alpine)
- Docker y docker-compose en EC2, y Kubernetes en Floci EKS

## Estructura del repositorio

```
app/
  api/            capa de presentación (rutas y esquemas Pydantic)
  services/       capa de negocio (Map-Reduce, admisión y clientes de los Equipos 1 y 2)
  repositories/   capa de acceso a datos
benchmark/        generador de datos sintéticos y scripts de medición
tests/            pruebas unitarias y de integración
db/               script de creación de la base de datos (init.sql)
k8s/              manifiestos para Floci EKS
infra/            IaC de la instancia EC2 y del clúster
docker-compose.yml
openapi.yaml
index.html        página del contrato publicada en GitHub Pages
```

## Ejecución local

> Estado del Avance 2: `POST /reportes/generar` calcula de verdad. Obtiene capacidades (Equipo 1) y lecturas (Equipo 2), ejecuta el Map-Reduce en modo secuencial o paralelo y guarda los agregados, que quedan disponibles en `GET /reportes/generacion`. Mientras los Equipos 1 y 2 no publiquen su servicio, se puede probar con `MODO_SIMULADO=true`.

1. Crear un archivo `.env` en la raíz con estas variables (no se sube al repositorio):

   ```
   DB_USER=reportes
   DB_PASSWORD=<contraseña>
   INVENTARIO_URL=http://<host-equipo-1>:<puerto>
   TELEMETRIA_URL=http://<host-equipo-2>:<puerto>
   # MODO_SIMULADO=true   # trabajar sin los Equipos 1 y 2 (ver "Clientes de los Equipos 1 y 2")
   ```

   URLs vigentes (también en el ConfigMap de `k8s/`): Equipo 1 `http://inventario-voltrix.duckdns.org:7060`, Equipo 2 `http://18.188.183.183:8080`. Para comprobar el consumo real y guardar la evidencia: `python infra/probar-equipos.py > infra/evidencia/avance2/06-consumo-real.txt`.

2. Levantar los servicios:

   ```
   docker compose up -d --build
   ```

3. Cargar los datos de ejemplo (se puede repetir, no duplica filas):

   ```
   docker compose exec -T db-reportes sh -c 'psql -U "$POSTGRES_USER" -d reportes' < db/datos_ejemplo.sql
   ```

4. Comprobar que responde:

   ```
   curl http://localhost:8080/health
   curl "http://localhost:8080/reportes/generacion?plantaId=PL-001&limit=5" -H "X-Equipo-Consumidor: equipo-5"
   ```

La API queda publicada en el puerto **8080**. La base de datos no publica puertos: solo se puede llegar a ella desde la red interna `voltrix-reportes-net`.

## Despliegue en EC2

La API y PostgreSQL corren en una EC2 **t3.micro** (us-east-2, 1 GiB de RAM + 1 GiB de swap, Ubuntu 26.04) como dos contenedores del `docker-compose.yml`, en la red interna `voltrix-reportes-net`. Solo se publica el puerto **8080**; PostgreSQL no publica puertos.

| | |
| --- | --- |
| API | `http://3.139.135.2:8080` (IP elástica) |
| Salud | `http://3.139.135.2:8080/health` |
| Contrato | `http://3.139.135.2:8080/openapi.yaml` |
| Responsable | Sebastián Saldaña |

### Opción A · Desde cero con Terraform (sin pasos manuales)

Requisitos: Terraform ≥ 1.6, AWS CLI con credenciales de la cuenta del equipo y el key pair `voltrix-reportes-llave` creado en us-east-2.

```
cd infra\terraform\ec2
copy terraform.tfvars.example terraform.tfvars   # poner la IP propia en cidrs_ssh
terraform init
terraform plan
terraform apply
```

En el primer arranque, `user_data.sh.tftpl` deja todo listo sin intervención: crea la swap de 1 GiB, instala Docker, clona este repositorio, genera el `.env` con una contraseña aleatoria y las URL de los Equipos 1 y 2 (variables `inventario_url` y `telemetria_url`), ejecuta `docker compose up -d --build` y espera a que `/health` responda. Tarda unos 5 minutos; la salida `url_health` dice dónde comprobarlo y el progreso se ve en la instancia con `sudo tail -f /var/log/cloud-init-output.log`.

`apply` crea una instancia **nueva**; no toca la que está en producción.

### Opción B · En una instancia existente

```bash
git clone https://github.com/CarlossVillamil/voltrix-reportes-generacion.git
cd voltrix-reportes-generacion
P=$(openssl rand -hex 16)
printf 'DB_USER=reportes\nDB_PASSWORD=%s\nINVENTARIO_URL=http://inventario-voltrix.duckdns.org:7060\nTELEMETRIA_URL=http://18.188.183.183:8080\n' "$P" > .env
chmod 600 .env
docker compose up -d --build
```

La instancia necesita Docker con el plugin compose, swap habilitada y un Security Group con solo el 8080 abierto a todos y el 22 para las IP del equipo.

### Actualizar a una versión nueva

```bash
cd ~/voltrix-reportes-generacion
git pull
docker compose up -d --build
docker compose ps
curl -s localhost:8080/health
```

Los datos se conservan porque viven en el volumen `pgdata-reportes`.

### Cuidados

- **Nunca** `docker compose down -v`: el `-v` borra el volumen con la base de datos.
- El `.env` no se sube al repositorio ni se muestra (`cat .env`) en capturas o videos.
- Si cambia la URL de un equipo, se edita solo esa línea del `.env` y se repite `docker compose up -d`.
- La evidencia de la prueba de carga (memoria, swap y respuestas 429) está en `infra/evidencia/final/sebastian/`.

## Clientes de los Equipos 1 y 2

`app/services/clientes.py` contiene los clientes httpx de Inventario (Equipo 1) y Telemetría (Equipo 2). Cada llamada envía `X-Equipo-Consumidor: equipo-4` y `X-Request-Id`.

| Variable | Por defecto | Descripción |
| --- | --- | --- |
| `INVENTARIO_URL` | (vacía) | URL base del servicio del Equipo 1 |
| `TELEMETRIA_URL` | (vacía) | URL base del servicio del Equipo 2 |
| `MODO_SIMULADO` | `false` | Con `true` no se hace ninguna llamada HTTP: se usan datos sintéticos deterministas (6 activos por planta, lecturas cada 15 min) |
| `CLIENTES_TIMEOUT_S` | `10` | Tiempo máximo de cada llamada |
| `CLIENTES_REINTENTOS` | `2` | Reintentos si falla la conexión |
| `MAX_HUECO_LECTURAS_MIN` | `120` | Hueco máximo entre dos lecturas de un activo que todavía se integra. Uno mayor se toma como falta de datos y no suma energía (Telemetría envía una lectura por hora) |

Si no es modo simulado y falta una URL, o si un equipo no responde, la API devuelve `502 DEPENDENCIA_FALLIDA`. Uso desde la capa de negocio:

```python
from app.services.clientes import crear_fuente

with crear_fuente() as fuente:
    series = fuente.obtener_series(["PL-001"], desde, hasta)   # list[SerieLecturas]
```

## Control de sobrecarga

`app/api/admision.py` protege la instancia de 1 GiB. Los tres casos responden `429 SOBRECARGA` con la cabecera `Retry-After`, como pide el contrato:

| Protección | Dónde aplica | Retry-After |
| --- | --- | --- |
| Máximo 30 peticiones por minuto por consumidor (`X-Equipo-Consumidor` o, si no viene, la IP), en ventana deslizante | `GET /reportes/generacion` y `POST /reportes/generar` | Segundos hasta que se libera un cupo |
| Un solo cálculo a la vez (semáforo sin espera) | `POST /reportes/generar` | Lo que le falta al cálculo en curso, estimado con la duración del anterior |
| Rechazo si la memoria del contenedor supera el 85 % de su límite (cgroup) | `POST /reportes/generar` | `RETRY_AFTER_CALCULO_S` |

`/health` y `/openapi.yaml` no se limitan. El estado es por proceso (uvicorn corre con un solo worker), así que en Kubernetes cada réplica lleva su propio control.

| Variable | Por defecto | Descripción |
| --- | --- | --- |
| `LIMITE_PETICIONES_MINUTO` | `30` | Peticiones por minuto por consumidor (`0` lo desactiva) |
| `MEMORIA_MAX_PORCENTAJE` | `85` | Umbral de memoria para aceptar un cálculo (`0` lo desactiva) |
| `RETRY_AFTER_CALCULO_S` | `5` | Retry-After cuando no hay una duración previa para estimarlo |

## Pruebas

```
python -m venv .venv
.venv\Scripts\activate          # en Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
```

`tests/test_api.py`, `test_admision.py`, `test_generacion.py`, `test_clientes.py`, `test_agregador.py` y `test_integracion.py` no necesitan base de datos. `tests/test_repositorios.py` se omite si no está definida `TEST_DATABASE_URL` (ver el encabezado del archivo).

## Benchmarks (secuencial vs. paralelo)

`benchmark/ejecutar_benchmark.py` mide el motor de agregación de principio a fin: genera datos sintéticos para los tres escenarios del informe (E1: 7 días, E2: 30 días, E3: 90 días; 80 plantas × 10 activos/planta), corre el modo secuencial y el paralelo con 1, 2, 4 y 8 workers (una corrida de calentamiento descartada + 5 corridas medidas, reportando la mediana), y calcula speedup y eficiencia.

```
pip install -r requirements-dev.txt   # incluye matplotlib, solo para las gráficas
python -m benchmark.ejecutar_benchmark
```

Cada corrida crea una carpeta con fecha y hora en `benchmark/resultados/` con:

- `benchmark_entrega_final.csv`: una fila por (escenario, modo, workers), con la mediana, las 5 duraciones individuales, speedup y eficiencia.
- `tiempo_vs_workers.png`, `speedup_vs_workers.png`, `eficiencia_vs_workers.png`: una gráfica por métrica, con una línea por escenario.
- `informe_benchmarks.md`: Tabla 6 (procesador, núcleos, RAM y sistema operativo del equipo de medición), las tablas de resultados y el análisis formal con la Ley de Amdahl (fracción paralelizable `p` despejada del speedup medido con 8 workers, y el speedup asintótico cuando `n → ∞`).

El benchmark se corre en el entorno local de quien mide, no en EC2 (el informe debe declarar núcleos, RAM y sistema operativo, que el script ya detecta e incluye).

## Ver el contrato en local

La página `index.html` carga `openapi.yaml` por HTTP, así que no funciona si se abre con doble clic. Se puede servir con:

```
python -m http.server 8765
```

y abrir http://localhost:8765.

## Cronograma

| Fecha | Entrega | Contenido |
| --- | --- | --- |
| 19 nov 2026 | Diseño y contrato | Informe de diseño y archivo OpenAPI |
| 26 nov 2026 | Avance 1 | API en EC2 con datos de ejemplo, clúster en Floci EKS y registro en el directorio de servicios |
| 3 dic 2026 | Avance 2 | Versiones secuencial y paralela, benchmark preliminar, 2 réplicas en Floci EKS y consumo real de los Equipos 1 y 2 |
| 16 dic 2026 | Entrega final | Sistema completo, IaC, benchmark final con gráficas y sustentación |

## Forma de trabajo

- Cada integrante trabaja en su propia rama y abre un pull request hacia `main`.
- Ningún pull request se integra sin la revisión de otro integrante.
- Los cambios en `openapi.yaml` se avisan antes al grupo y a los equipos que nos consumen.
