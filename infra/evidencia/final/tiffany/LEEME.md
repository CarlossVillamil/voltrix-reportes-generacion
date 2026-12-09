# Evidencia Entrega Final — Tiffany (Map-Reduce y benchmarks)

Todo lo de esta carpeta sale de un solo comando, corrido desde la raíz del repo con el
entorno virtual activado:

```
pip install -r requirements-dev.txt
python -m benchmark.ejecutar_benchmark
```

Corre los tres escenarios del informe (E1: 7 días, E2: 30 días, E3: 90 días; 80 plantas ×
10 activos/planta) con 1, 2, 4 y 8 workers. Cada punto es la mediana de 5 corridas medidas,
tras una corrida de calentamiento descartada. No depende de los Equipos 1 y 2 ni de la base
de datos: usa `benchmark/generador_datos.py` para generar datos sintéticos deterministas
(seed fija), así que cualquiera puede reproducir exactamente los mismos números.

## Archivos

| Archivo | Qué demuestra |
| --- | --- |
| `benchmark_entrega_final.csv` | Datos crudos: una fila por (escenario, modo, workers) con elementos procesados, duración mediana, speedup, eficiencia y las 5 duraciones individuales medidas (columna `duraciones_ms`, separadas por `;`). |
| `salida_consola.txt` | Salida completa (stdout) de la corrida real que generó el CSV y las gráficas, con fecha/hora y la Tabla 6 (procesador, núcleos, RAM, SO, Python). |
| `tiempo_vs_workers.png` | Tiempo (mediana, ms) vs. workers, una línea por escenario. |
| `speedup_vs_workers.png` | Speedup S(p) = T1/Tp vs. workers, una línea por escenario, con la línea de speedup ideal de referencia. |
| `eficiencia_vs_workers.png` | Eficiencia E(p) = S(p)/p vs. workers, una línea por escenario. |
| `informe_benchmarks.md` | Documento generado automáticamente por el mismo comando: Tabla 6, tablas de resultados por escenario, las tres gráficas embebidas y el análisis formal con la Ley de Amdahl (fracción paralelizable `p` despejada del speedup medido con 8 workers, speedup asintótico cuando `n → ∞`, y nota sobre el ajuste degenerado en E1/E2 donde el overhead de crear procesos supera la ganancia del cómputo). |

## Resultado medido (resumen)

| Escenario | Speedup máximo (8 workers) |
| --- | --- |
| E1 (7 días) | 0.27× |
| E2 (30 días) | 0.75× |
| E3 (90 días) | **1.53×** |

El speedup solo supera 1 en E3: con datasets pequeños el costo fijo de crear los procesos
(`spawn` en Windows) y serializar los lotes por IPC pesa más que la ganancia del cómputo
repartido; con más datos por worker ese costo fijo pesa menos. Medido en Windows — en Linux
(EC2 / Floci EKS) `ProcessPoolExecutor` usa `fork`, más barato, por lo que el speedup real en
el despliegue puede ser mejor que el medido aquí (ver nota en `informe_benchmarks.md`).
