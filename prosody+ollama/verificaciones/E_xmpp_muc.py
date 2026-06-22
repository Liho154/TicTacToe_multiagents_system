"""
Verificación E — descubrimiento por sala MUC.

Comprueba que dos agentes SPADE pueden coincidir en una misma sala MUC
sobre `conference.{XMPP_DOMAIN}`. Es el patrón que usan los niveles 1
y 2 de los proyectos: las cinco salas (`centralitas`, `bomberos`,
`sanitario`, `policia`, `municipal`) sirven como punto de encuentro
para el descubrimiento de los agentes del grupo.

La prueba no se limita a comprobar el join (eso depende del estado
interno de slixmpp en un instante concreto): tras unirse, alfa envía
un broadcast `groupchat` a la sala y beta confirma su recepción.
Ese ida-y-vuelta demuestra extremo a extremo que el descubrimiento
por MUC funciona.

Variables de entorno reconocidas:
    XMPP_HOST    (por defecto "localhost")
    XMPP_DOMAIN  (por defecto "localhost")
    XMPP_PORT    (por defecto 5222)
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys

from spade.agent import Agent
from spade.behaviour import OneShotBehaviour

logging.getLogger("slixmpp").setLevel(logging.WARNING)

HOST = os.environ.get("XMPP_HOST", "localhost")
DOMAIN = os.environ.get("XMPP_DOMAIN", "localhost")
PORT = int(os.environ.get("XMPP_PORT", "5222"))

USUARIO_ALFA = "verif_e_alfa"
USUARIO_BETA = "verif_e_beta"
CONTRASENA = "verif_e_pass"
SALA_JID = f"verif_e_sala@conference.{DOMAIN}"
TIMEOUT_JOIN = 4.0
TIMEOUT_BROADCAST = 6.0
CUERPO_BROADCAST = "ping-broadcast-prueba-mucE"


def imprimir(etiqueta: str, ok: bool, detalle: str = "") -> None:
    marca = "OK  " if ok else "FAIL"
    sufijo = f" — {detalle}" if detalle else ""
    print(f"  [{marca}] {etiqueta}{sufijo}", flush=True)


class _UnirseSala(OneShotBehaviour):
    """Carga el plugin XEP-0045 y se une a la sala MUC."""

    def __init__(self, sala_jid: str, nick: str) -> None:
        super().__init__()
        self._sala_jid = sala_jid
        self._nick = nick
        self.exitoso = False

    async def run(self) -> None:
        cliente = self.agent.client
        if "xep_0045" not in cliente.plugin:
            cliente.register_plugin("xep_0045")
        muc = cliente.plugin["xep_0045"]
        try:
            muc.join_muc(self._sala_jid, self._nick)
            await asyncio.sleep(TIMEOUT_JOIN)
            self.exitoso = self._sala_jid in muc.get_joined_rooms()
        except Exception as error:
            print(f"    fallo en join MUC: {error}")


class _EscucharBroadcast(OneShotBehaviour):
    """Registra un handler para `groupchat_message` y espera al broadcast."""

    def __init__(self, cuerpo_esperado: str, timeout: float) -> None:
        super().__init__()
        self._cuerpo_esperado = cuerpo_esperado
        self._timeout = timeout
        self.recibido = False
        self.cuerpo_visto = ""

    async def run(self) -> None:
        cliente = self.agent.client
        evento = asyncio.Event()

        def manejador(stanza) -> None:
            cuerpo = stanza["body"]
            if cuerpo == self._cuerpo_esperado:
                self.cuerpo_visto = cuerpo
                evento.set()

        cliente.add_event_handler("groupchat_message", manejador)
        try:
            await asyncio.wait_for(evento.wait(), timeout=self._timeout)
            self.recibido = True
        except asyncio.TimeoutError:
            self.recibido = False
        finally:
            cliente.del_event_handler("groupchat_message", manejador)


class _EnviarBroadcast(OneShotBehaviour):
    """Envía un mensaje `groupchat` a la sala MUC."""

    def __init__(self, sala_jid: str, cuerpo: str) -> None:
        super().__init__()
        self._sala_jid = sala_jid
        self._cuerpo = cuerpo

    async def run(self) -> None:
        cliente = self.agent.client
        msg = cliente.make_message(
            mto=self._sala_jid, mtype="groupchat", mbody=self._cuerpo
        )
        msg.send()


async def main() -> int:
    print(f"=== Verificación E — MUC en {SALA_JID} ===")
    todo_ok = True

    alfa = Agent(f"{USUARIO_ALFA}@{DOMAIN}", CONTRASENA,
                 port=PORT, verify_security=False)
    beta = Agent(f"{USUARIO_BETA}@{DOMAIN}", CONTRASENA,
                 port=PORT, verify_security=False)
    await alfa.start(auto_register=True)
    await beta.start(auto_register=True)
    imprimir("alfa y beta autenticados contra el broker", True,
             f"{alfa.jid}, {beta.jid}")

    # Alfa entra primero (crea la sala)
    comp_alfa = _UnirseSala(SALA_JID, "alfa")
    alfa.add_behaviour(comp_alfa)
    await comp_alfa.join()
    ok_alfa = comp_alfa.exitoso
    imprimir("alfa crea la sala MUC y se une", ok_alfa,
             f"sala={SALA_JID}")
    todo_ok = todo_ok and ok_alfa

    # Beta entra y registra el listener antes de que alfa envíe
    comp_beta = _UnirseSala(SALA_JID, "beta")
    beta.add_behaviour(comp_beta)
    await comp_beta.join()
    ok_beta_join = comp_beta.exitoso
    imprimir("beta se une a la misma sala", ok_beta_join)
    todo_ok = todo_ok and ok_beta_join

    # Beta arma su listener; alfa envía el broadcast
    listener = _EscucharBroadcast(CUERPO_BROADCAST, TIMEOUT_BROADCAST)
    emisor = _EnviarBroadcast(SALA_JID, CUERPO_BROADCAST)
    beta.add_behaviour(listener)
    await asyncio.sleep(0.5)              # dar tiempo a registrar el handler
    alfa.add_behaviour(emisor)
    await emisor.join()
    await listener.join()
    ok_broadcast = listener.recibido
    imprimir("beta recibe el broadcast de alfa por la sala", ok_broadcast,
             f"cuerpo={listener.cuerpo_visto!r}")
    todo_ok = todo_ok and ok_broadcast

    await alfa.stop()
    await beta.stop()

    print("=== E: ", "OK" if todo_ok else "FAIL", "===")
    return 0 if todo_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
