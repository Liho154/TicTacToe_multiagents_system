"""
Verificación D — autenticación XMPP con auto_register.

Ejercita el camino más usado por los niveles 1 y 2 del proyecto:
crear un agente SPADE contra el broker local, registrar la cuenta
in-band en el primer arranque y autenticarse vía SASL sobre STARTTLS
con el certificado self-signed que genera el contenedor.

No depende de config.yaml ni de utils.py de ningún proyecto cliente:
los parámetros se leen del entorno (con valores por defecto pensados
para la pila local del repo de infraestructura).

Variables de entorno reconocidas:
    XMPP_HOST    (por defecto "localhost")
    XMPP_DOMAIN  (por defecto "localhost")
    XMPP_PORT    (por defecto 5222)

Uso:
    python verificaciones/D_xmpp_auth.py
"""
from __future__ import annotations

import asyncio
import os
import sys

from spade.agent import Agent

HOST = os.environ.get("XMPP_HOST", "localhost")
DOMAIN = os.environ.get("XMPP_DOMAIN", "localhost")
PORT = int(os.environ.get("XMPP_PORT", "5222"))

USUARIO = "verif_d_auth"
CONTRASENA = "verif_d_pass"
JID = f"{USUARIO}@{DOMAIN}"


def imprimir(etiqueta: str, ok: bool, detalle: str = "") -> None:
    marca = "OK  " if ok else "FAIL"
    sufijo = f" — {detalle}" if detalle else ""
    print(f"  [{marca}] {etiqueta}{sufijo}", flush=True)


async def main() -> int:
    print(f"=== Verificación D — auth XMPP ({JID} → {HOST}:{PORT}) ===")

    agente = Agent(JID, CONTRASENA, port=PORT, verify_security=False)
    todo_ok = True

    try:
        await agente.start(auto_register=True)
        await asyncio.sleep(1.5)
        ok_vivo = agente.is_alive()
        imprimir("agente arranca, registra cuenta y autentica", ok_vivo,
                 f"jid={agente.jid}")
        todo_ok = todo_ok and ok_vivo
    except Exception as exc:
        imprimir("agente arranca, registra cuenta y autentica", False, str(exc))
        todo_ok = False

    if agente.is_alive():
        await agente.stop()
        imprimir("baja limpia del agente", True)

    print("=== D: ", "OK" if todo_ok else "FAIL", "===")
    return 0 if todo_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
