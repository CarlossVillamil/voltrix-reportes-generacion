# Evidencia final · Sebastián Saldaña · Capa de datos y EC2

Prueba de carga, esquema de la base y estado del despliegue en la EC2 `3.139.135.2` (t3.micro, us-east-2).
Todo se tomó el **9 de diciembre de 2026, entre las 23:10 y las 23:20 UTC** (18:10–18:20 en Colombia), dentro de la EC2, en `~/voltrix-reportes-generacion` (commit `3ee1b03`).

## Resultado en una línea

Con una ráfaga de peticiones y dos cálculos a la vez, la API respondió **429 con `Retry-After`** donde debía, el cálculo en curso terminó bien (**200**), la memoria no pasó de **64,8 de 448 MiB** en la API y **25,9 de 256 MiB** en PostgreSQL, y el servicio **no se reinició** (7,7 días arriba).

## Archivos

| Archivo | Qué demuestra |
|---|---|
| `01-maquina.txt` | La máquina: 2 CPU, 908 MiB de RAM, 1 GiB de swap, 19 GB de disco (29 % usado), versiones de Docker y commit desplegado. |
| `02-docker-compose-ps.txt` | Los dos contenedores **Up 7 days (healthy)**. Solo la API publica puerto (8080); PostgreSQL queda en `5432/tcp`, sin publicar. |
| `03-health.txt` | `/health` → **200**, `baseDatos: ok`, `tiempoActivoSeg: 670183` (7,7 días sin reiniciarse). |
| `04-esquema-bd.txt` | Esquema de `ejecucion_calculo` y `agregado_generacion`: tipos, restricciones `CHECK`, índices, clave única `NULLS NOT DISTINCT` (sin duplicados por planta, activo, granularidad y periodo) y la clave foránea entre las dos. Conteo: 11 ejecuciones y 83 agregados antes de la prueba. |
| `05-ajustes-postgres.txt` | Ajustes para poca memoria. Los valores vienen en bloques de 8 kB: `shared_buffers` 6144 = **48 MB**, `effective_cache_size` 16384 = **128 MB**, `work_mem` **2 MB**, `maintenance_work_mem` **16 MB**, `max_connections` **20**. |
| `06-monitor-memoria.txt` | 90 muestras (una cada ~6 s) de `free -m` y `docker stats` durante toda la prueba. Picos: **API 64,8 MiB / 448 MiB (14,5 %), CPU 67 %**; **PostgreSQL 25,9 MiB / 256 MiB (10,1 %)**; RAM del sistema 438 MiB de 908; swap 175 MiB de 1023, que ya estaba en uso antes de empezar y no subió. |
| `07-limite-tasa.txt` | 40 peticiones seguidas de `equipo-4` a `GET /reportes/generacion`: **30 → 200 y 10 → 429** con `Retry-After`. Límite de 30 por minuto por equipo. |
| `08a-calculo-1.txt` | Primer `POST /reportes/generar` (80 plantas, 7 días): **200 en 2,1 s**, `modo: paralelo`, `workers: 2`. |
| `08b-calculo-2-rechazado.txt` | Segundo `POST` lanzado 1 s después, mientras el primero corría: **429 `SOBRECARGA`**, *"Ya hay un cálculo en curso"*, `Retry-After: 1`. Solo un cálculo a la vez. |
| `09-logs-429.txt` | Log de la API con los 429 y el aviso `reportes.admision cálculo rechazado: ya hay uno en curso`, cada línea con su `requestId` y `equipo`. |
| `10-ejecuciones.txt` | Últimas 10 filas de `ejecucion_calculo`: el cálculo de la prueba (id 12) quedó `completado`; el rechazado no crea fila. También aparecen cálculos pedidos por **equipo-5** y **equipo-6**. |
| `11-memoria-final.txt` | `free -m` al terminar: 432 MiB de RAM y 165 MiB de swap en uso. La máquina queda igual que antes. |
| `captura-*.png` | Capturas de la terminal (`docker compose ps`, 429 por tasa y por cálculo concurrente) y de `/health` en el navegador. |

**Rechazo por memoria al 85 %.** No se provocó en la EC2, porque la API nunca pasó del 15 % de su límite y forzarlo exigiría tumbar el servicio. Está cubierto por las pruebas automáticas en `tests/test_admision.py`.

## Comandos

Todos se ejecutaron en la EC2, dentro de `~/voltrix-reportes-generacion`, guardando la salida en `~/evid/`.

```bash
# 01 · máquina
{ date -u; uname -a; echo "CPUs: $(nproc)"; free -m; swapon --show; df -h /; docker --version; docker compose version; git log --oneline -1; } > 01-maquina.txt 2>&1

# 02 · contenedores
docker compose ps > 02-docker-compose-ps.txt

# 03 · health
curl -s -i localhost:8080/health > 03-health.txt

# 04 · esquema y conteo
docker compose exec -T db-reportes psql -U reportes -d reportes -c '\d ejecucion_calculo' -c '\d agregado_generacion' \
  -c "SELECT 'ejecucion_calculo' tabla, count(*) FROM ejecucion_calculo UNION ALL SELECT 'agregado_generacion', count(*) FROM agregado_generacion;" > 04-esquema-bd.txt

# 05 · ajustes de PostgreSQL
docker compose exec -T db-reportes psql -U reportes -d reportes \
  -c "SELECT name, setting, unit FROM pg_settings WHERE name IN ('shared_buffers','max_connections','work_mem','effective_cache_size','maintenance_work_mem');" > 05-ajustes-postgres.txt

# 06 · monitor de memoria en segundo plano (90 muestras)
(for i in $(seq 1 90); do echo "== $(date -u +%T)"; free -m | sed -n 2,3p; \
  docker stats --no-stream --format "{{.Name}} {{.MemUsage}} {{.MemPerc}} CPU {{.CPUPerc}}"; sleep 2; done) > 06-monitor-memoria.txt 2>&1 &

# 07 · límite de tasa: 40 peticiones seguidas
for i in $(seq 1 40); do echo "$i $(curl -s -o /dev/null -w '%{http_code} retry-after=%header{retry-after}' \
  -H 'X-Equipo-Consumidor: equipo-4' 'localhost:8080/reportes/generacion?limit=1')"; done > 07-limite-tasa.txt

# 08 · dos cálculos a la vez (tras esperar 65 s a que se libere el límite de tasa)
B='{"desde":"2026-11-18T00:00:00-05:00","hasta":"2026-11-25T00:00:00-05:00","granularidad":"dia","nivel":"planta"}'
curl -s -w '\nHTTP %{http_code} en %{time_total}s\n' -X POST localhost:8080/reportes/generar \
  -H 'Content-Type: application/json' -H 'X-Equipo-Consumidor: equipo-4' -d "$B" > 08a-calculo-1.txt &
sleep 1
curl -s -i -X POST localhost:8080/reportes/generar \
  -H 'Content-Type: application/json' -H 'X-Equipo-Consumidor: equipo-4' -d "$B" > 08b-calculo-2-rechazado.txt

# 09 · logs de la prueba
docker compose logs --no-log-prefix --since 15m api-reportes | grep -E "429|reportes.admision" > 09-logs-429.txt

# 10 · registro de ejecuciones
docker compose exec -T db-reportes psql -U reportes -d reportes \
  -c "SELECT id, request_id, equipo_consumidor, estado, elementos, generados, duracion_ms, iniciado_en FROM ejecucion_calculo ORDER BY id DESC LIMIT 10;" > 10-ejecuciones.txt

# 11 · memoria al final
free -m > 11-memoria-final.txt
```

Las horas de los archivos están en UTC (Colombia = UTC − 5). Ningún archivo contiene la contraseña de la base: el `.env` no se sube al repositorio.
