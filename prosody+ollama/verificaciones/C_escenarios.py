"""
Verificación C — escenarios de ciclo de vida y autorización en el registro REST.

Complementa el smoke test A (que recorre los 23 endpoints uno a uno) con un
escenario encadenado que valida propiedades transversales:

  1. Doble alta con el mismo id devuelve 409 (no se duplican entradas).
  2. Tras una baja correcta, el id queda libre para un alta con OTRO token.
  3. Heartbeat o baja con un token distinto al usado en el alta devuelve 403.

No depende del cliente Python del registro (aquel vive en cada proyecto
cliente). Sólo necesita httpx, que ya está en las dependencias del paquete.

Uso:
    python verificaciones/C_escenarios.py [URL_BASE]
URL_BASE por defecto: http://localhost:8020
"""
from __future__ import annotations

import secrets
import sys
from typing import Any

import httpx

URL_BASE_DEFECTO = "http://localhost:8020"
PROYECTO = "villa-olivar"
GRUPO = "gtestc"
ROL = "centralita"
ID_AGENTE = f"{GRUPO}.{ROL}"


def imprimir(etiqueta: str, ok: bool, detalle: str = "") -> None:
    marca = "OK  " if ok else "FAIL"
    sufijo = f" — {detalle}" if detalle else ""
    print(f"  [{marca}] {etiqueta}{sufijo}", flush=True)


def reset(cliente: httpx.Client) -> None:
    """Limpia el proyecto antes/después del escenario."""
    cliente.post(f"/admin/proyectos/{PROYECTO}/reset")


def alta(
    cliente: httpx.Client, token: str, esperado: int
) -> tuple[bool, dict[str, Any]]:
    cuerpo = {
        "grupo": GRUPO,
        "rol": ROL,
        "url_a2a": "http://192.168.1.99:8110",
        "url_agent_card": "http://192.168.1.99:8110/.well-known/agent.json",
        "token": token,
    }
    respuesta = cliente.post(f"/proyectos/{PROYECTO}/agentes", json=cuerpo)
    return respuesta.status_code == esperado, respuesta.json() if respuesta.content else {}


def heartbeat(cliente: httpx.Client, token: str, esperado: int) -> bool:
    respuesta = cliente.post(
        f"/proyectos/{PROYECTO}/agentes/id/{ID_AGENTE}/heartbeat",
        headers={"Authorization": f"Bearer {token}"},
    )
    return respuesta.status_code == esperado


def baja(cliente: httpx.Client, token: str, esperado: int) -> bool:
    respuesta = cliente.delete(
        f"/proyectos/{PROYECTO}/agentes/id/{ID_AGENTE}",
        headers={"Authorization": f"Bearer {token}"},
    )
    return respuesta.status_code == esperado


def main(url_base: str) -> int:
    print(f"=== Verificación C — escenarios de ciclo de vida ({url_base}) ===")
    todo_ok = True
    token_a = secrets.token_urlsafe(32)
    token_b = secrets.token_urlsafe(32)

    with httpx.Client(base_url=url_base, timeout=10.0) as cliente:
        reset(cliente)

        # 1. Alta inicial con token A
        ok, _ = alta(cliente, token_a, 201)
        imprimir("alta inicial con token A → 201", ok)
        todo_ok = todo_ok and ok

        # 2. Doble alta con el mismo id → 409
        ok, _ = alta(cliente, token_a, 409)
        imprimir("doble alta con mismo id → 409", ok)
        todo_ok = todo_ok and ok

        # 3. Heartbeat con token A → 204
        ok = heartbeat(cliente, token_a, 204)
        imprimir("heartbeat con token correcto → 204", ok)
        todo_ok = todo_ok and ok

        # 4. Heartbeat con token B (incorrecto) → 403
        ok = heartbeat(cliente, token_b, 403)
        imprimir("heartbeat con token incorrecto → 403", ok)
        todo_ok = todo_ok and ok

        # 5. Baja con token B (incorrecto) → 403, no debe eliminarse
        ok = baja(cliente, token_b, 403)
        imprimir("baja con token incorrecto → 403", ok)
        todo_ok = todo_ok and ok

        # 6. Baja con token A → 204
        ok = baja(cliente, token_a, 204)
        imprimir("baja con token correcto → 204", ok)
        todo_ok = todo_ok and ok

        # 7. Tras la baja, el id queda libre: alta con token B → 201
        ok, _ = alta(cliente, token_b, 201)
        imprimir("re-alta tras baja con token B → 201", ok)
        todo_ok = todo_ok and ok

        # 8. Heartbeat con el viejo token A → 403
        ok = heartbeat(cliente, token_a, 403)
        imprimir("heartbeat con token viejo (rotado) → 403", ok)
        todo_ok = todo_ok and ok

        # 9. Baja con el nuevo token B → 204
        ok = baja(cliente, token_b, 204)
        imprimir("baja con el nuevo token B → 204", ok)
        todo_ok = todo_ok and ok

        reset(cliente)

    print("=== C: ", "OK" if todo_ok else "FAIL", "===")
    return 0 if todo_ok else 1


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else URL_BASE_DEFECTO
    sys.exit(main(url))
