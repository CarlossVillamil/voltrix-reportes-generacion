"""Pruebas del control de sobrecarga (app/api/admision.py), sin base de datos.

    python -m pytest tests/test_admision.py
"""

from __future__ import annotations

from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient

from app.api import admision, routes_operacion, routes_reportes
from app.main import app

SOLICITUD = {"plantaIds": ["PL-001"], "desde": "2026-11-01T00:00:00-05:00",
             "hasta": "2026-11-08T00:00:00-05:00"}
RESULTADO = {"generados": 7, "metricas": {"modo": "paralelo", "workers": 2, "elementos": 100, "duracionMs": 5}}


@pytest.fixture
def llamadas():
    return []


@pytest.fixture
def cliente(monkeypatch, llamadas):
    def generar(solicitud, **opciones):
        llamadas.append(solicitud)
        return RESULTADO

    monkeypatch.setattr(routes_reportes.generacion, "generar", generar)
    monkeypatch.setattr(routes_reportes.agregados, "consultar", lambda _s, **_f: ([], 0))
    monkeypatch.setattr(routes_reportes, "transaccion", nullcontext)
    monkeypatch.setattr(routes_operacion.database, "verificar_conexion", lambda: True)
    monkeypatch.setattr(admision, "uso_memoria", lambda: 0.10)
    admision.reiniciar()
    yield TestClient(app, raise_server_exceptions=False)
    admision.reiniciar()


def es_sobrecarga(respuesta) -> dict:
    assert respuesta.status_code == 429
    cuerpo = respuesta.json()
    assert cuerpo["codigo"] == "SOBRECARGA"
    assert cuerpo["requestId"] == respuesta.headers["X-Request-Id"]
    assert int(respuesta.headers["Retry-After"]) >= 1
    return cuerpo


# ------------------------------------------------------------------ límite de tasa

class Reloj:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_limite_admite_30_y_rechaza_la_31():
    reloj = Reloj()
    limite = admision.LimiteTasa(30, reloj=reloj)
    for _ in range(30):
        assert limite.admitir("equipo-5") is None
        reloj.t += 1
    # La primera fue hace 30 s: faltan 30 s para que salga de la ventana
    assert limite.admitir("equipo-5") == 30


def test_limite_ventana_deslizante_libera_cupos():
    reloj = Reloj()
    limite = admision.LimiteTasa(2, reloj=reloj)
    assert limite.admitir("a") is None
    reloj.t += 10
    assert limite.admitir("a") is None
    assert limite.admitir("a") == 50
    reloj.t += 50  # la primera ya cumplió 60 s
    assert limite.admitir("a") is None
    assert limite.admitir("a") == 10


def test_limite_es_por_consumidor():
    limite = admision.LimiteTasa(1, reloj=Reloj())
    assert limite.admitir("equipo-5") is None
    assert limite.admitir("equipo-5") is not None
    assert limite.admitir("equipo-6") is None


def test_api_429_al_superar_30_peticiones_por_minuto(cliente):
    cabeceras = {"X-Equipo-Consumidor": "equipo-5"}
    for _ in range(30):
        assert cliente.get("/reportes/generacion", headers=cabeceras).status_code == 200
    cuerpo = es_sobrecarga(cliente.get("/reportes/generacion", headers=cabeceras))
    assert "30 peticiones por minuto" in cuerpo["mensaje"]
    # Otro equipo tiene su propio cupo
    assert cliente.get("/reportes/generacion", headers={"X-Equipo-Consumidor": "equipo-6"}).status_code == 200


def test_api_get_y_post_comparten_el_cupo(cliente):
    cabeceras = {"X-Equipo-Consumidor": "equipo-7"}
    for _ in range(15):
        assert cliente.get("/reportes/generacion", headers=cabeceras).status_code == 200
        assert cliente.post("/reportes/generar", json=SOLICITUD, headers=cabeceras).status_code == 200
    es_sobrecarga(cliente.post("/reportes/generar", json=SOLICITUD, headers=cabeceras))


def test_api_health_y_contrato_no_se_limitan(cliente):
    for _ in range(40):
        assert cliente.get("/health").status_code == 200
    assert cliente.get("/openapi.yaml").status_code == 200


def test_clave_sin_equipo_valido_usa_la_ip(cliente):
    for _ in range(30):
        cliente.get("/reportes/generacion")
    es_sobrecarga(cliente.get("/reportes/generacion"))
    # Un equipo válido no comparte el cupo de la IP
    assert cliente.get("/reportes/generacion", headers={"X-Equipo-Consumidor": "equipo-5"}).status_code == 200


# ------------------------------------------------------------------ un cálculo a la vez

def test_api_rechaza_un_segundo_calculo_simultaneo(cliente, llamadas):
    with admision.turno_calculo():  # simula un cálculo en curso
        cuerpo = es_sobrecarga(cliente.post("/reportes/generar", json=SOLICITUD))
        assert "cálculo en curso" in cuerpo["mensaje"]
    assert llamadas == []  # no se llegó a la capa de negocio
    assert cliente.post("/reportes/generar", json=SOLICITUD).status_code == 200


def test_el_turno_se_libera_aunque_el_calculo_falle(cliente, monkeypatch):
    def falla(*_a, **_k):
        raise RuntimeError("fallo en el cálculo")

    monkeypatch.setattr(routes_reportes.generacion, "generar", falla)
    assert cliente.post("/reportes/generar", json=SOLICITUD).status_code == 500
    monkeypatch.setattr(routes_reportes.generacion, "generar", lambda *_a, **_k: RESULTADO)
    assert cliente.post("/reportes/generar", json=SOLICITUD).status_code == 200


def test_get_no_usa_el_turno_de_calculo(cliente):
    with admision.turno_calculo():
        assert cliente.get("/reportes/generacion").status_code == 200


def test_retry_after_estimado_con_la_duracion_anterior(monkeypatch):
    admision.reiniciar()
    assert admision._retry_after_calculo() == admision.config.retry_after_calculo_s
    monkeypatch.setattr(admision, "_ultima_duracion_s", 20.0)
    monkeypatch.setattr(admision, "_inicio_actual", admision.time.monotonic() - 5)
    assert admision._retry_after_calculo() == 15
    monkeypatch.setattr(admision, "_ultima_duracion_s", 500.0)
    assert admision._retry_after_calculo() == admision.MAX_RETRY_AFTER_S


# ------------------------------------------------------------------ memoria

def test_api_rechaza_calculo_con_memoria_alta(cliente, monkeypatch, llamadas):
    monkeypatch.setattr(admision, "uso_memoria", lambda: 0.91)
    cuerpo = es_sobrecarga(cliente.post("/reportes/generar", json=SOLICITUD))
    assert "91 %" in cuerpo["mensaje"]
    assert llamadas == []
    # Las consultas siguen funcionando
    assert cliente.get("/reportes/generacion").status_code == 200


def test_api_acepta_con_memoria_en_el_umbral(cliente, monkeypatch):
    monkeypatch.setattr(admision, "uso_memoria", lambda: 0.85)
    assert cliente.post("/reportes/generar", json=SOLICITUD).status_code == 200


def test_api_sin_medicion_de_memoria_no_rechaza(cliente, monkeypatch):
    monkeypatch.setattr(admision, "uso_memoria", lambda: None)
    assert cliente.post("/reportes/generar", json=SOLICITUD).status_code == 200


def escribir(raiz, ruta: str, contenido: str) -> None:
    archivo = raiz / ruta
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(contenido)


MEMINFO = "MemTotal:        1000000 kB\nMemFree:          100000 kB\nMemAvailable:     400000 kB\n"


def test_memoria_cgroup_v2_descuenta_cache_inactiva(tmp_path):
    escribir(tmp_path, "proc/meminfo", MEMINFO)
    escribir(tmp_path, "sys/fs/cgroup/memory.max", "1000")
    escribir(tmp_path, "sys/fs/cgroup/memory.current", "900")
    escribir(tmp_path, "sys/fs/cgroup/memory.stat", "anon 700\ninactive_file 100\nactive_file 50\n")
    assert admision.uso_memoria(tmp_path) == pytest.approx(0.8)


def test_memoria_cgroup_v2_sin_limite_usa_el_sistema(tmp_path):
    escribir(tmp_path, "proc/meminfo", MEMINFO)
    escribir(tmp_path, "sys/fs/cgroup/memory.max", "max")
    escribir(tmp_path, "sys/fs/cgroup/memory.current", "900")
    assert admision.uso_memoria(tmp_path) == pytest.approx(0.6)


def test_memoria_cgroup_v1(tmp_path):
    escribir(tmp_path, "proc/meminfo", MEMINFO)
    escribir(tmp_path, "sys/fs/cgroup/memory/memory.limit_in_bytes", "2000")
    escribir(tmp_path, "sys/fs/cgroup/memory/memory.usage_in_bytes", "1500")
    escribir(tmp_path, "sys/fs/cgroup/memory/memory.stat", "total_inactive_file 300\n")
    assert admision.uso_memoria(tmp_path) == pytest.approx(0.6)


def test_memoria_cgroup_v1_limite_mayor_que_la_ram_usa_el_sistema(tmp_path):
    escribir(tmp_path, "proc/meminfo", MEMINFO)
    escribir(tmp_path, "sys/fs/cgroup/memory/memory.limit_in_bytes", "9223372036854771712")
    escribir(tmp_path, "sys/fs/cgroup/memory/memory.usage_in_bytes", "1500")
    assert admision.uso_memoria(tmp_path) == pytest.approx(0.6)


def test_memoria_sin_datos_devuelve_none(tmp_path):
    assert admision.uso_memoria(tmp_path) is None
