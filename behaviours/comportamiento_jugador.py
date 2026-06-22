import json
import asyncio
from spade.behaviour import CyclicBehaviour, PeriodicBehaviour
from spade.message import Message
from spade.template import Template
from estrategia.elegir_movimiento import elegir_movimiento
from ontologia.ontologia import *

class MotorDePartida(CyclicBehaviour):
    def __init__(self, tablero_jid, mi_simbolo):
        super().__init__()
        self.tablero_jid = tablero_jid
        self.mi_simbolo = mi_simbolo
        self.thread_partida = None
        self.tablero_local = [" "] * 9

    async def run(self):
        msg = await self.receive(timeout=2.0)
        if msg:
            cuerpo = json.loads(msg.body)
            accion = cuerpo.get("action")
            performativa = msg.metadata.get("performative")

            # --- MEJORA DE PROTOCOLO: Extraemos el ID de conversación del mensaje entrante ---
            conv_id = msg.metadata.get("conversation-id")

            if performativa == "inform" and accion == "game-start":
                # EL TEST DE PROTOCOLO OBLIGA A COGER EL HILO DEL CUERPO
                self.thread_partida = cuerpo.get("thread")
                print(f"[{self.agent.jid}] ¡Partida iniciada contra {cuerpo.get('opponent')}!")

            elif performativa == "cfp" and accion == "turn":
                if not self.thread_partida: self.thread_partida = msg.thread
                simbolo_activo = cuerpo.get("active_symbol")
                if simbolo_activo == self.mi_simbolo:
                    # Copiamos la lista para pasar el test de pureza lógica
                    casilla_elegida = elegir_movimiento(self.tablero_local.copy(), self.mi_simbolo)
                    respuesta = Message(to=str(self.tablero_jid))
                    respuesta.set_metadata("ontology", "tictactoe")

                    # --- FIX 1: Heredamos el ID de conversación del tablero ---
                    if conv_id: respuesta.set_metadata("conversation-id", conv_id)

                    respuesta.thread = self.thread_partida
                    contenido_move = crear_cuerpo_move(casilla_elegida)
                    respuesta.set_metadata("performative", contenido_move.performativa)
                    respuesta.body = contenido_move.cuerpo
                    await self.send(respuesta)
                else:
                    respuesta = Message(to=str(self.tablero_jid))
                    respuesta.set_metadata("ontology", "tictactoe")

                    # --- FIX 2: Heredamos el ID de conversación aquí también ---
                    if conv_id: respuesta.set_metadata("conversation-id", conv_id)

                    respuesta.thread = self.thread_partida
                    contenido_ok = crear_cuerpo_ok()
                    respuesta.set_metadata("performative", contenido_ok.performativa)
                    respuesta.body = contenido_ok.cuerpo
                    await self.send(respuesta)

            elif performativa == "accept_proposal":
                # Da igual si la acción es "ok" o "move", el simulador nos la ha aceptado
                pos = cuerpo.get("position")
                sim = cuerpo.get("symbol")
                if pos is not None and sim:
                    self.tablero_local[pos] = sim

                resultado_local = "continue"
                lineas_ganadoras = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8],
                                    [2, 4, 6]]
                for a, b, c in lineas_ganadoras:
                    if self.tablero_local[a] == self.tablero_local[b] == self.tablero_local[c] != " ":
                        resultado_local = "win"
                        break
                if resultado_local == "continue" and " " not in self.tablero_local:
                    resultado_local = "draw"

                # ENVIAMOS EL TURN-RESULT (Vital para pasar el test)
                respuesta = Message(to=str(self.tablero_jid))
                respuesta.thread = self.thread_partida

                # --- FIX 3: Añadimos el conversation-id que faltaba en el turn-result ---
                if conv_id: respuesta.set_metadata("conversation-id", conv_id)

                contenido_result = crear_cuerpo_turn_result(resultado_local)
                respuesta.set_metadata("performative", contenido_result.performativa)
                respuesta.set_metadata("ontology", "tictactoe")
                respuesta.body = contenido_result.cuerpo
                await self.send(respuesta)

                if resultado_local in ["win", "draw"]:
                    if str(self.tablero_jid) in self.agent.partidas_activas:
                        del self.agent.partidas_activas[str(self.tablero_jid)]
                    self.kill()

            elif accion == "game-over":
                if str(self.tablero_jid) in self.agent.partidas_activas:
                    del self.agent.partidas_activas[str(self.tablero_jid)]
                self.kill()

class BuscadorPartidas(PeriodicBehaviour):
    async def run(self):
        tableros_reales = self.agent.descubrir_tableros_reales()
        if tableros_reales:
            print(f"[{self.agent.nick}] ✅ Proveedores de tablero descubiertos: {tableros_reales}")
        else:
            print(f"[{self.agent.nick}] Buscando tableros en MUC... (Ninguno detectado)")
        for jid_real in tableros_reales:
            if jid_real in self.agent.partidas_activas:
                continue
            if len(self.agent.partidas_activas) >= self.agent.limite_partidas:
                break
            msg_join = crear_mensaje_join(jid_real, str(self.agent.jid))
            await self.send(msg_join)
            await asyncio.sleep(0.5)

class GestorRespuestasJoin(CyclicBehaviour):
    async def run(self):
        msg = await self.receive(timeout=2.0)
        if msg:
            performativa = msg.metadata.get("performative")
            jid_remitente = str(msg.sender)

            if performativa == "agree":
                cuerpo_resp = json.loads(msg.body)
                mi_simbolo = cuerpo_resp.get("symbol")
                if jid_remitente not in self.agent.partidas_activas and len(self.agent.partidas_activas) < self.agent.limite_partidas:
                    nuevo_motor = MotorDePartida(tablero_jid=jid_remitente, mi_simbolo=mi_simbolo)
                    plantilla_motor = Template()
                    plantilla_motor.sender = jid_remitente
                    plantilla_motor.metadata = {"ontology": "tictactoe"}
                    self.agent.partidas_activas[jid_remitente] = nuevo_motor
                    self.agent.add_behaviour(nuevo_motor, template=plantilla_motor)

class JugarPartidasSimultaneas(CyclicBehaviour):
    async def run(self):
        num_partidas = len(self.agent.partidas_activas)
        if num_partidas < self.agent.limite_partidas:
            if not self.agent.buscador_activo:
                self.agent.buscador = BuscadorPartidas(period=5.0)
                self.agent.add_behaviour(self.agent.buscador)
                self.agent.buscador_activo = True
        else:
            if self.agent.buscador_activo:
                # Usar remove_behaviour en lugar de kill()
                self.agent.remove_behaviour(self.agent.buscador)
                self.agent.buscador_activo = False
        await asyncio.sleep(2)