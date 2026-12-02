#!/usr/bin/env python3
"""Prueba el consumo real de los Equipos 1 y 2 (solo biblioteca estandar).

Uso:
    python infra/probar-equipos.py                      # usa las URLs por defecto
    INVENTARIO_URL=http://... TELEMETRIA_URL=http://... python infra/probar-equipos.py
    python infra/probar-equipos.py > infra/evidencia/avance2/06-consumo-real.txt

Hace, enviando X-Equipo-Consumidor: equipo-4 y mostrando el X-Request-Id de cada respuesta:
  Equipo 1: GET /health, GET /plantas, GET /activos?plantaId=, GET /activos/{id}
  Equipo 2: GET /health, GET /telemetria/{plantaId} (con y sin filtros, y paginacion)
Termina con codigo 1 si alguna prueba falla.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

INV = os.getenv("INVENTARIO_URL", "http://inventario-voltrix.duckdns.org:7060").rstrip("/")
TEL = os.getenv("TELEMETRIA_URL", "http://18.188.183.183:8080").rstrip("/")
fallos = 0


def get(base, ruta, **params):
    url = base + ruta + ("?" + urllib.parse.urlencode(params) if params else "")
    peticion = urllib.request.Request(url, headers={"X-Equipo-Consumidor": "equipo-4", "Accept": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(peticion, timeout=15) as r:
            codigo, cab, cuerpo = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        codigo, cab, cuerpo = e.code, e.headers, e.read()
    except Exception as e:  # sin conexion, DNS, timeout
        print(f"FALLO  GET {url}\n       {e.__class__.__name__}: {e}")
        return None, None, None
    ms = int((time.perf_counter() - t0) * 1000)
    try:
        datos = json.loads(cuerpo)
    except ValueError:
        datos = cuerpo.decode(errors="replace")[:200]
    print(f"{codigo}  GET {url}  ({ms} ms)  X-Request-Id={cab.get('X-Request-Id')}"
          + (f"  X-Next-Offset={cab.get('X-Next-Offset')}" if cab.get("X-Next-Offset") else ""))
    return codigo, cab, datos


def comprobar(condicion, mensaje):
    global fallos
    print(("  OK     " if condicion else "  FALLO  ") + mensaje)
    if not condicion:
        fallos += 1


print(f"Prueba {datetime.now(timezone.utc).isoformat()}\nEquipo 1: {INV}\nEquipo 2: {TEL}\n")

print("== Equipo 1 - Inventario ==")
c, _, d = get(INV, "/health")
comprobar(c == 200, "health del Equipo 1")
c, _, d = get(INV, "/plantas", limit=5)
comprobar(c == 200 and isinstance(d, dict) and "datos" in d, "GET /plantas existe y devuelve {datos,total,limit,offset}")
planta = d["datos"][0]["id"] if c == 200 and isinstance(d, dict) and d.get("datos") else None
print(f"  total de plantas: {d.get('total') if isinstance(d, dict) else '?'}; primera: {planta}")
activo = None
if planta:
    c, _, d = get(INV, "/activos", plantaId=planta, limit=5)
    comprobar(c == 200 and isinstance(d, dict) and d.get("datos"), f"GET /activos?plantaId={planta}")
    if c == 200 and d.get("datos"):
        activo = d["datos"][0]["id"]
if activo:
    c, _, d = get(INV, f"/activos/{activo}")
    campos = {"id", "plantaId", "tipo", "capacidadNominalKw"}
    comprobar(c == 200 and isinstance(d, dict) and campos <= d.keys(), f"GET /activos/{activo} trae {sorted(campos)}")
    print("  ", d)
c, _, d = get(INV, "/activos/NO-EXISTE-999")
comprobar(c == 404, "activo inexistente responde 404")

print("\n== Equipo 2 - Telemetria ==")
c, _, d = get(TEL, "/health")
comprobar(c == 200, "health del Equipo 2")
if planta:
    c, cab, d = get(TEL, f"/telemetria/{planta}", limit=3)
    comprobar(c == 200 and isinstance(d, list), f"GET /telemetria/{planta} devuelve una lista")
    if c == 200 and d:
        campos = {"plantaId", "activoId", "fechaHora", "metrica", "valor", "unidad"}
        comprobar(campos <= d[0].keys(), f"lectura con {sorted(campos)}")
        print("  ejemplo:", d[0])
        c2, _, d2 = get(TEL, f"/telemetria/{planta}", metrica="potencia", limit=3)
        comprobar(c2 == 200 and all(x["metrica"] == "potencia" for x in d2), "filtro metrica=potencia")
        t0 = datetime.fromisoformat(d[0]["fechaHora"].replace("Z", "+00:00"))
        # desde incluido: un rango que empieza en la primera lectura la contiene
        c3, _, d3 = get(TEL, f"/telemetria/{planta}", desde=t0.isoformat().replace("+00:00", "Z"),
                        hasta=(t0 + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"), limit=3)
        comprobar(c3 == 200 and len(d3) >= 1, "desde es inclusivo (devuelve la lectura del instante inicial)")
        # hasta excluido: un rango que termina justo en la primera lectura no la contiene
        c5, _, d5 = get(TEL, f"/telemetria/{planta}", desde=(t0 - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
                        hasta=t0.isoformat().replace("+00:00", "Z"), limit=3)
        comprobar(c5 == 200 and all(x["fechaHora"] != d[0]["fechaHora"] for x in d5), "hasta es exclusivo")
        # desde debe ser anterior a hasta
        c6, _, _ = get(TEL, f"/telemetria/{planta}", desde=t0.isoformat().replace("+00:00", "Z"),
                       hasta=t0.isoformat().replace("+00:00", "Z"))
        comprobar(c6 == 400, "desde igual a hasta responde 400")
        if cab.get("X-Next-Offset"):
            c4, _, d4 = get(TEL, f"/telemetria/{planta}", limit=3, offset=cab["X-Next-Offset"])
            comprobar(c4 == 200 and isinstance(d4, list), "segunda pagina con X-Next-Offset")
    elif c == 200:
        print("  (la planta no tiene lecturas todavia: pida al Equipo 2 que cargue datos con POST /telemetria)")
    c, _, d = get(TEL, f"/telemetria/{planta}", desde="no-es-fecha")
    comprobar(c == 400, "fecha invalida responde 400 SOLICITUD_INVALIDA")

print(f"\nResultado: {'TODO OK' if not fallos else str(fallos) + ' prueba(s) fallaron'}")
sys.exit(1 if fallos else 0)
