"""Verificación H — modo examen sobre el componente examen.localhost.

Esta suite valida la integración del módulo Lua ``examen_friendly_error``
desde el comportamiento observable: arranca un agente "alumno" no admin,
intenta unirse a una sala MUC del componente ``examen.localhost`` (cuyo
``restrict_room_creation = "admin"`` es **permanente** en
``xmpp/prosody.cfg.lua``, igual que en el servidor real
``examen.sinbad2.ujaen.es``), y comprueba que el error de presencia que
devuelve Prosody contiene el ``<text>`` en español con la marca
``[Examen]``.

A diferencia de versiones anteriores, la verificación **no muta** el
``prosody.cfg.lua`` ni reinicia el contenedor. El componente
``examen.localhost`` está restringido por defecto, igual que el componente
homónimo en sinbad2: la suite reproduce el escenario real del examen
(alumno arranca antes que el supervisor → rechazo enriquecido) sin
preparación previa. Las salas del MUC general (``conference.localhost``)
quedan fuera del filtro del módulo y siguen abiertas para Villa Olivar
y para la verificación E.

Si SPADE no está instalado o la pila no está activa, la suite se omite
ordenadamente con exit 0 + mensaje de SKIP.

Variables de entorno reconocidas:
    XMPP_HOST       (por defecto "localhost")
    XMPP_DOMAIN     (por defecto "localhost")
    XMPP_PORT       (por defecto 5222)
    HOST_MUC_EXAMEN (por defecto "examen.{XMPP_DOMAIN}")
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import sys
import time
from xml.etree.ElementTree import SubElement

logging.getLogger("slixmpp").setLevel(logging.WARNING)

try:
    from spade.agent import Agent
except ImportError:
    print("=== Verificación H — examen_friendly_error ===")
    print("  [SKIP] SPADE no instalado; pip install 'spade>=4.0' para activar")
    print("=== H: SKIP ===")
    sys.exit(0)


HOST = os.environ.get("XMPP_HOST", "localhost")
DOMAIN = os.environ.get("XMPP_DOMAIN", "localhost")
PORT = int(os.environ.get("XMPP_PORT", "5222"))
HOST_MUC_EXAMEN = os.environ.get("HOST_MUC_EXAMEN", f"examen.{DOMAIN}")

NS_MUC = "http://jabber.org/protocol/muc"
USUARIO_ALUMNO = "verif_h_alumno"
CONTRASENA = "verif_h_pass"
SALA_LOCAL = f"verif_h_sala_{int(time.time() * 1000) % 10_000_000}"
SALA_JID = f"{SALA_LOCAL}@{HOST_MUC_EXAMEN}"

MARCA_ESPERADA = "[Examen]"
PALABRAS_CLAVE = ("supervisor", "examen")
SEGUNDOS_OBSERVACION = 6
CONDICIONES_VALIDAS = {"not-allowed", "forbidden", "item-not-found"}


def imprimir(etiqueta: str, ok: bool, detalle: str = "") -> None:
    marca = "OK  " if ok else "FAIL"
    sufijo = f" — {detalle}" if detalle else ""
    print(f"  [{marca}] {etiqueta}{sufijo}", flush=True)


def puerto_xmpp_responde() -> bool:
    """Comprobación previa: el puerto c2s acepta conexiones TCP.

    Sirve para distinguir un fallo de pila apagada (SKIP) de un fallo de
    comportamiento del módulo (FAIL).
    """
    try:
        with socket.create_connection((HOST, PORT), timeout=2.0):
            return True
    except OSError:
        return False


class AlumnoCapturador(Agent):
    """Intenta unirse a la sala examen y captura el primer error."""

    async def setup(self) -> None:
        self.error_capturado: dict | None = None
        self.presencia_ok = False

        self.client.register_plugin("xep_0045")
        self.client.add_event_handler(
            "presence_error", self._on_presencia_error,
        )
        self.client.add_event_handler(
            "presence", self._on_presencia_entrante,
        )

        stanza = self.client.make_presence(
            pto=f"{SALA_JID}/{USUARIO_ALUMNO}",
            pshow="chat",
        )
        SubElement(stanza.xml, f"{{{NS_MUC}}}x")
        stanza.send()

    def _on_presencia_error(self, presencia) -> None:
        de = str(presencia.get_from()) if presencia.get_from() else ""
        if not de.startswith(SALA_JID):
            return
        if self.error_capturado is not None:
            return

        elemento_error = presencia.xml.find("{jabber:client}error")
        if elemento_error is None:
            elemento_error = presencia.xml.find("error")
        condicion = "desconocida"
        texto = ""
        if elemento_error is not None:
            for hijo in elemento_error:
                etiqueta = hijo.tag.split("}", 1)[-1]
                if etiqueta == "text":
                    texto = (hijo.text or "").strip()
                elif condicion == "desconocida":
                    condicion = etiqueta

        self.error_capturado = {
            "condicion": condicion,
            "texto": texto,
        }

    def _on_presencia_entrante(self, presencia) -> None:
        de = str(presencia.get_from()) if presencia.get_from() else ""
        if not de.startswith(SALA_JID):
            return
        if presencia.get("type") == "error":
            return
        self.presencia_ok = True


async def ejecutar_escenario() -> tuple[bool, list[str]]:
    """Lanza el alumno y devuelve (ok, motivos)."""
    motivos: list[str] = []
    alumno = AlumnoCapturador(
        f"{USUARIO_ALUMNO}@{DOMAIN}", CONTRASENA,
        port=PORT, verify_security=False,
    )
    await alumno.start(auto_register=True)

    for _ in range(SEGUNDOS_OBSERVACION):
        if alumno.error_capturado is not None or alumno.presencia_ok:
            break
        await asyncio.sleep(1)

    error = alumno.error_capturado
    presencia_ok = alumno.presencia_ok
    await alumno.stop()

    if presencia_ok:
        motivos.append(
            "El alumno se unió sin error: el componente "
            f"'{HOST_MUC_EXAMEN}' NO está restringido. ¿Falta "
            "'restrict_room_creation = \"admin\"' en el componente "
            "examen.localhost de xmpp/prosody.cfg.lua?",
        )
        return (False, motivos)

    if error is None:
        motivos.append("No se recibió error de presencia (timeout).")
        return (False, motivos)

    if error["condicion"] not in CONDICIONES_VALIDAS:
        motivos.append(
            f"Condición inesperada: '{error['condicion']}' "
            f"(se esperaba {sorted(CONDICIONES_VALIDAS)}).",
        )

    texto = error.get("texto") or ""
    if MARCA_ESPERADA not in texto:
        motivos.append(
            f"El texto del error no contiene la marca '{MARCA_ESPERADA}'. "
            "El módulo examen_friendly_error no enriqueció el error.",
        )

    if not any(p in texto.lower() for p in PALABRAS_CLAVE):
        motivos.append(
            "El texto no menciona ninguna palabra clave esperada "
            f"({', '.join(PALABRAS_CLAVE)}).",
        )

    return (not motivos, motivos)


async def main() -> int:
    print(f"=== Verificación H — examen_friendly_error en {SALA_JID} ===")

    if not puerto_xmpp_responde():
        imprimir(f"puerto XMPP {HOST}:{PORT} responde", False,
                 "lanza 'make up' antes")
        print("=== H: SKIP ===")
        return 0

    todo_ok, motivos = await ejecutar_escenario()

    imprimir(
        "alumno bloqueado con texto enriquecido por el módulo Lua",
        todo_ok,
        motivos[0] if motivos else "",
    )
    for motivo in motivos[1:]:
        print(f"        · {motivo}")

    resultado = "OK" if todo_ok else "FAIL"
    print(f"=== H: {resultado} ===")
    return 0 if todo_ok else 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(130)
