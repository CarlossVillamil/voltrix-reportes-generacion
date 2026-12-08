# Benchmark Entrega Final — Equipo 4, Reportes de Generación

Generado automáticamente el 2026-12-08T16:52:13 por `benchmark/ejecutar_benchmark.py`. Cada punto es la **mediana** de 5 corridas medidas, tras una corrida de calentamiento descartada.

## Tabla 6 — Equipo de medición

| Procesador | Núcleos lógicos | RAM | Sistema operativo | Python |
| --- | --- | --- | --- | --- |
| AMD64 Family 23 Model 160 Stepping 0, AuthenticAMD | 8 | 7.2 GiB | Windows 11 | 3.13.1 |

> Nota: esta medición se hizo en Windows, que crea procesos con el método `spawn` (más costoso que `fork`). La instancia EC2 y los contenedores de Floci EKS corren Linux, donde `ProcessPoolExecutor` usa `fork` por defecto; el speedup real en el despliegue puede ser mejor que el medido aquí.

## E1_7dias (7 días, 80 plantas × 10 activos/planta, 537600 lecturas procesadas)

| Modo | Workers | Mediana (ms) | Speedup | Eficiencia | Corridas medidas (ms) |
| --- | --- | --- | --- | --- | --- |
| secuencial | 1 | 385.0 | 1.000 | 1.000 | 370, 379, 385, 420, 509 |
| paralelo | 1 | 1299.0 | 0.296 | 0.296 | 1443, 1263, 1296, 1393, 1299 |
| paralelo | 2 | 1157.0 | 0.333 | 0.166 | 1035, 1157, 1078, 1253, 1379 |
| paralelo | 4 | 1123.0 | 0.343 | 0.086 | 1188, 1059, 1158, 1123, 1115 |
| paralelo | 8 | 1439.0 | 0.268 | 0.033 | 1434, 1431, 1462, 1474, 1439 |

## E2_30dias (30 días, 80 plantas × 10 activos/planta, 2304000 lecturas procesadas)

| Modo | Workers | Mediana (ms) | Speedup | Eficiencia | Corridas medidas (ms) |
| --- | --- | --- | --- | --- | --- |
| secuencial | 1 | 1549.0 | 1.000 | 1.000 | 1496, 1600, 1659, 1489, 1549 |
| paralelo | 1 | 2772.0 | 0.559 | 0.559 | 2792, 2755, 2772, 2779, 2761 |
| paralelo | 2 | 2204.0 | 0.703 | 0.351 | 2224, 2204, 2367, 1951, 1851 |
| paralelo | 4 | 1898.0 | 0.816 | 0.204 | 1805, 1898, 1928, 1881, 1920 |
| paralelo | 8 | 2070.0 | 0.748 | 0.093 | 1821, 1973, 2070, 2458, 2081 |

## E3_90dias (90 días, 80 plantas × 10 activos/planta, 6912000 lecturas procesadas)

| Modo | Workers | Mediana (ms) | Speedup | Eficiencia | Corridas medidas (ms) |
| --- | --- | --- | --- | --- | --- |
| secuencial | 1 | 4624.0 | 1.000 | 1.000 | 4611, 4743, 4613, 4624, 4646 |
| paralelo | 1 | 6681.0 | 0.692 | 0.692 | 6792, 6612, 6889, 6681, 6490 |
| paralelo | 2 | 4108.0 | 1.126 | 0.563 | 4092, 4108, 4079, 4217, 4613 |
| paralelo | 4 | 3234.0 | 1.430 | 0.357 | 3111, 3312, 3434, 3234, 3218 |
| paralelo | 8 | 3024.0 | 1.529 | 0.191 | 3024, 3014, 2932, 3114, 3083 |

## Gráficas

### Tiempo (mediana) vs. workers

![Tiempo (mediana) vs. workers](tiempo_vs_workers.png)

### Speedup vs. workers

![Speedup vs. workers](speedup_vs_workers.png)

### Eficiencia vs. workers

![Eficiencia vs. workers](eficiencia_vs_workers.png)

## Análisis con la Ley de Amdahl

La Ley de Amdahl predice el speedup máximo alcanzable con `n` procesos cuando una fracción `p` del trabajo es paralelizable y `1-p` es estrictamente secuencial:

```
S(n) = 1 / ((1 - p) + p/n)
```

Para cada escenario se despeja `p` a partir del speedup medido con n=8 workers (`p = (1 - 1/S) / (1 - 1/n)`), y con ese `p` se calcula el speedup asintótico cuando `n → ∞` (`1 / (1 - p)`), es decir, el techo que ningún número de workers adicionales puede superar.

| Escenario | Speedup medido (n=8) | Fracción paralela p | Fracción secuencial (1-p) | Speedup asintótico (n→∞) |
| --- | --- | --- | --- | --- |
| E1_7dias | 0.268 ¹ | 0.0 | 1.0 | 1.0 |
| E2_30dias | 0.748 ¹ | 0.0 | 1.0 | 1.0 |
| E3_90dias | 1.529 | 0.3955 | 0.6045 | 1.654 |

La fracción no paralelizable `1-p` corresponde principalmente a: (1) la fase Reduce (`fusionar_resultados`), que siempre corre en el proceso principal y nunca se reparte entre workers; y (2) el overhead fijo de `ProcessPoolExecutor` — crear los procesos (método `spawn` en Windows) y serializar/deserializar (`pickle`) los lotes de entrada y los resultados parciales por IPC. Ninguna de las dos partes se reduce al agregar más workers, por lo que el speedup se acerca asintóticamente al valor de la última columna sin importar cuántos procesos se usen. A mayor tamaño de escenario (más lecturas por worker), ese overhead fijo pesa menos frente al cómputo real, por lo que `p` y el speedup medido suben de E1 a E3.

¹ **Ajuste degenerado (p=0).** El modelo clásico de Amdahl asume que el speedup siempre crece con `n` porque no incluye un término de overhead fijo por proceso; cuando el speedup medido es menor que 1 (el modo paralelo tardó más que el secuencial, como en E1 y E2), la fórmula despeja `p=0` de forma degenerada — **no** significa que el 0% del trabajo sea paralelizable. En esos escenarios el dataset es tan pequeño que el costo fijo de crear los procesos y serializar los lotes por IPC supera la ganancia del cómputo repartido; es un problema limitado por movimiento de datos y arranque de procesos, no por CPU (ver E3, donde con un dataset ~12.8× más grande el mismo diseño sí da speedup > 1). El ajuste de Amdahl solo es representativo del paralelismo real en escenarios donde el speedup medido supera 1.
