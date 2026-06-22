# -*- coding: utf-8 -*-
"""
Tests del contrato REST multi-proyecto.

Cubren §6.1-§6.4 del plan de implementación: salud, alta, descubrimiento por
categoría, consulta por id, heartbeat, baja, reset, autorización por token y
verificaciones negativas (proyecto desconocido, rol fuera de catálogo, token
ausente o incorrecto, aislamiento entre agentes).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from registro import app as app_module


URL_A2A: str = "http://192.168.1.99:8111"
URL_AGENT_CARD: str = "http://192.168.1.99:8111/.well-known/agent.json"
TOKEN_DEFECTO: str = "a" * 32
OTRO_TOKEN: str = "b" * 32


@pytest.fixture
def cliente(ruta_proyectos_valida: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """
    Arranca el servicio con un proyectos.yaml temporal y devuelve un
    TestClient. El uso del context manager activa el lifespan (carga de
    proyectos, arranque del purgador).
    """
    monkeypatch.setenv(app_module.ENV_RUTA_PROYECTOS, str(ruta_proyectos_valida))
    with TestClient(app_module.app) as c:
        yield c


def _payload_alta(grupo: str = "g1", rol: str = "bomberos", token: str = TOKEN_DEFECTO) -> dict:
    return {
        "grupo": grupo,
        "rol": rol,
        "url_a2a": URL_A2A,
        "url_agent_card": URL_AGENT_CARD,
        "token": token,
    }


# ─── Salud y descubrimiento global ─────────────────────────────────────────

def test_salud_devuelve_proyectos_hospedados(cliente: TestClient) -> None:
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["status"] == "ok"
    assert "villa-olivar" in cuerpo["proyectos_hospedados"]
    assert "tic-tac-toe" in cuerpo["proyectos_hospedados"]


def test_listado_proyectos_incluye_descripcion_y_categorias(cliente: TestClient) -> None:
    respuesta = cliente.get("/proyectos")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    ids = [p["id"] for p in cuerpo["proyectos"]]
    assert "villa-olivar" in ids
    villa = next(p for p in cuerpo["proyectos"] if p["id"] == "villa-olivar")
    assert "centralita" in villa["categorias"]


# ─── Alta ───────────────────────────────────────────────────────────────────

def test_alta_correcta_devuelve_201_y_no_expone_token(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(),
    )
    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["id"] == "g1.bomberos"
    assert "token" not in cuerpo
    assert "token_hash" not in cuerpo


def test_alta_sin_token_devuelve_422(cliente: TestClient) -> None:
    payload = _payload_alta()
    del payload["token"]
    respuesta = cliente.post("/proyectos/villa-olivar/agentes", json=payload)
    assert respuesta.status_code == 422


def test_alta_con_token_demasiado_corto_devuelve_422(cliente: TestClient) -> None:
    payload = _payload_alta(token="corto")
    respuesta = cliente.post("/proyectos/villa-olivar/agentes", json=payload)
    assert respuesta.status_code == 422


def test_alta_proyecto_no_hospedado_devuelve_404(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/proyectos/desconocido/agentes",
        json=_payload_alta(),
    )
    assert respuesta.status_code == 404


def test_alta_rol_fuera_de_catalogo_devuelve_400(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(rol="categoria_inventada"),
    )
    assert respuesta.status_code == 400
    detalle = respuesta.json()["detail"]
    assert "categorias_validas" in detalle
    assert "centralita" in detalle["categorias_validas"]


def test_alta_id_duplicado_en_mismo_proyecto_devuelve_409(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(token=OTRO_TOKEN),
    )
    assert respuesta.status_code == 409


def test_mismo_id_en_proyectos_distintos_se_aceptan(cliente: TestClient) -> None:
    """Aislamiento: un id puede repetirse en proyectos diferentes."""
    r_villa = cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(rol="centralita"),
    )
    r_tres = cliente.post(
        "/proyectos/tic-tac-toe/agentes",
        json=_payload_alta(rol="arbitro", token=OTRO_TOKEN),
    )
    assert r_villa.status_code == 201
    assert r_tres.status_code == 201


# ─── Descubrimiento por categoría ──────────────────────────────────────────

def test_descubrimiento_devuelve_lista_correcta(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta(grupo="g1"))
    cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(grupo="g2", token=OTRO_TOKEN),
    )
    respuesta = cliente.get("/proyectos/villa-olivar/agentes/bomberos")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert len(cuerpo) == 2
    assert {agente["id"] for agente in cuerpo} == {"g1.bomberos", "g2.bomberos"}
    # Verificar que NINGUNO expone el token.
    for agente in cuerpo:
        assert "token" not in agente
        assert "token_hash" not in agente


def test_descubrimiento_sin_agentes_devuelve_lista_vacia(cliente: TestClient) -> None:
    respuesta = cliente.get("/proyectos/villa-olivar/agentes/policia")
    assert respuesta.status_code == 200
    assert respuesta.json() == []


def test_descubrimiento_proyecto_desconocido_devuelve_404(cliente: TestClient) -> None:
    respuesta = cliente.get("/proyectos/desconocido/agentes/bomberos")
    assert respuesta.status_code == 404


def test_descubrimiento_rol_fuera_de_catalogo_devuelve_400(cliente: TestClient) -> None:
    respuesta = cliente.get("/proyectos/villa-olivar/agentes/categoria_inventada")
    assert respuesta.status_code == 400


# ─── Heartbeat (autenticado) ───────────────────────────────────────────────

def test_heartbeat_sin_authorization_devuelve_403(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes/id/g1.bomberos/heartbeat"
    )
    assert respuesta.status_code == 403


def test_heartbeat_con_token_incorrecto_devuelve_403(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes/id/g1.bomberos/heartbeat",
        headers={"Authorization": f"Bearer {OTRO_TOKEN}"},
    )
    assert respuesta.status_code == 403


def test_heartbeat_con_token_correcto_devuelve_204(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes/id/g1.bomberos/heartbeat",
        headers={"Authorization": f"Bearer {TOKEN_DEFECTO}"},
    )
    assert respuesta.status_code == 204


def test_heartbeat_id_inexistente_devuelve_404(cliente: TestClient) -> None:
    respuesta = cliente.post(
        "/proyectos/villa-olivar/agentes/id/g99.bomberos/heartbeat",
        headers={"Authorization": f"Bearer {TOKEN_DEFECTO}"},
    )
    assert respuesta.status_code == 404


# ─── Baja (autenticado) ────────────────────────────────────────────────────

def test_baja_sin_authorization_devuelve_403(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.delete("/proyectos/villa-olivar/agentes/id/g1.bomberos")
    assert respuesta.status_code == 403


def test_baja_con_token_correcto_elimina_agente(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta())
    respuesta = cliente.delete(
        "/proyectos/villa-olivar/agentes/id/g1.bomberos",
        headers={"Authorization": f"Bearer {TOKEN_DEFECTO}"},
    )
    assert respuesta.status_code == 204
    descubrimiento = cliente.get("/proyectos/villa-olivar/agentes/bomberos")
    assert descubrimiento.json() == []


def test_aislamiento_entre_agentes_token_no_sirve_para_otro(cliente: TestClient) -> None:
    """El token del agente A no autoriza la baja del agente B."""
    token_a = "a" * 40
    token_b = "b" * 40
    cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(grupo="g1", rol="bomberos", token=token_a),
    )
    cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(grupo="g1", rol="sanitario", token=token_b),
    )
    # El token de A no debe servir para hacer baja de B.
    respuesta = cliente.delete(
        "/proyectos/villa-olivar/agentes/id/g1.sanitario",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert respuesta.status_code == 403
    # Y A sigue intacto.
    descubrimiento = cliente.get("/proyectos/villa-olivar/agentes/sanitario")
    ids = [a["id"] for a in descubrimiento.json()]
    assert "g1.sanitario" in ids


# ─── Reset administrativo ──────────────────────────────────────────────────

def test_reset_proyecto_vacia_solo_ese_proyecto(cliente: TestClient) -> None:
    cliente.post(
        "/proyectos/villa-olivar/agentes",
        json=_payload_alta(rol="centralita"),
    )
    cliente.post(
        "/proyectos/tic-tac-toe/agentes",
        json=_payload_alta(rol="arbitro", token=OTRO_TOKEN),
    )

    respuesta = cliente.post("/admin/proyectos/villa-olivar/reset")
    assert respuesta.status_code == 204

    catalogo_villa = cliente.get("/proyectos/villa-olivar/agentes").json()
    assert all(len(lista) == 0 for lista in catalogo_villa.values())
    catalogo_tres = cliente.get("/proyectos/tic-tac-toe/agentes").json()
    assert sum(len(lista) for lista in catalogo_tres.values()) == 1


def test_reset_proyecto_desconocido_devuelve_404(cliente: TestClient) -> None:
    respuesta = cliente.post("/admin/proyectos/desconocido/reset")
    assert respuesta.status_code == 404


# ─── Catálogo completo ─────────────────────────────────────────────────────

def test_catalogo_completo_agrupa_por_categoria(cliente: TestClient) -> None:
    cliente.post("/proyectos/villa-olivar/agentes", json=_payload_alta(grupo="g1"))
    catalogo = cliente.get("/proyectos/villa-olivar/agentes").json()
    assert set(catalogo.keys()) == {
        "centralita", "bomberos", "sanitario", "policia", "municipal",
    }
    assert len(catalogo["bomberos"]) == 1
    assert catalogo["policia"] == []
