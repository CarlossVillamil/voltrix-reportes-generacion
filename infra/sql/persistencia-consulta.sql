-- Conteo de filas y fila marcada (se compara antes y despues de borrar el pod)
SELECT 'ejecucion_calculo' AS tabla, count(*) AS filas FROM ejecucion_calculo
UNION ALL
SELECT 'agregado_generacion', count(*) FROM agregado_generacion;

SELECT id, request_id, estado, iniciado_en FROM ejecucion_calculo
WHERE request_id = 'prueba-persistencia';
