-- Prueba de persistencia: deja una fila marcada antes de borrar el pod (solo la primera vez)
INSERT INTO ejecucion_calculo
    (request_id, equipo_consumidor, modo, workers, granularidad, nivel, planta_ids,
     desde, hasta, estado, elementos, generados, duracion_ms, finalizado_en)
SELECT 'prueba-persistencia', 'equipo-4', 'secuencial', 1, 'dia', 'planta', 'PL-001',
       '2026-12-01T00:00:00-05:00', '2026-12-02T00:00:00-05:00', 'completado', 0, 0, 0, now()
WHERE NOT EXISTS (SELECT 1 FROM ejecucion_calculo WHERE request_id = 'prueba-persistencia');
