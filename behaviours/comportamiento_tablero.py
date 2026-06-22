from spade.behaviour import FSMBehaviour, State
import json
from spade.message import Message
import asyncio
import uuid
from ontologia.ontologia import *

ESTADO_ESPERAR = "ESPERAR"
ESTADO_TURNO_X = "TURNO_X"
ESTADO_TURNO_O = "TURNO_O"
ESTADO_FIN = "FIN"
ESTADO_INFORME = "INFORME"
ESTADO_REINICIAR = "REINICIAR"

class EstadoEsperar(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        if not hasattr(self.fsm, "tiempo_inicio_espera"):
            self.fsm.tiempo_inicio_espera = None

        # 1. COMPROBAR TIMEOUT ESPERANDO AL SEGUNDO JUGADOR
        if len(self.fsm.jugadores) == 1 and self.fsm.tiempo_inicio_espera is not None:
            if asyncio.get_event_loop().time() - self.fsm.tiempo_inicio_espera > 5.0:
                jid_esperando = self.fsm.jugadores["X"]
                msg_fail = Message(to=str(jid_esperando))
                msg_fail.set_metadata("ontology", "tictactoe")
                msg_fail.thread = self.fsm.hilos_join["X"]

                # CORRECCIÓN: Usar el valor exacto del enum "no opponent"
                cont_fail = crear_cuerpo_join_timeout("no opponent")

                msg_fail.set_metadata("performative", cont_fail.performativa)
                msg_fail.body = cont_fail.cuerpo
                await self.send(msg_fail)
                self.fsm.jugadores.clear()
                self.fsm.tiempo_inicio_espera = None
                return

        if len(self.fsm.jugadores) == 2:
            self.fsm.tiempo_inicio_espera = None
            self.fsm.thread_partida = f"partida-{uuid.uuid4()}"

            msg_start_x = Message(to=str(self.fsm.jugadores["X"]))
            msg_start_x.set_metadata("ontology", "tictactoe")
            msg_start_x.thread = self.fsm.hilos_join["X"] # Hilo del join original
            contenido_start_x = crear_cuerpo_game_start(str(self.fsm.jugadores["O"]).split("/")[-1], self.fsm.thread_partida)
            msg_start_x.set_metadata("performative", contenido_start_x.performativa)
            msg_start_x.body = contenido_start_x.cuerpo
            await self.send(msg_start_x)

            msg_start_o = Message(to=str(self.fsm.jugadores["O"]))
            msg_start_o.set_metadata("ontology", "tictactoe")
            msg_start_o.thread = self.fsm.hilos_join["O"] # Hilo del join original
            contenido_start_o = crear_cuerpo_game_start(str(self.fsm.jugadores["X"]).split("/")[-1], self.fsm.thread_partida)
            msg_start_o.set_metadata("performative", contenido_start_o.performativa)
            msg_start_o.body = contenido_start_o.cuerpo
            await self.send(msg_start_o)

            if self.agent.presence:
                self.agent.presence.set_presence(status="playing")

            self.set_next_state(ESTADO_TURNO_X)
            return

        msg = await self.receive(timeout=0.5)
        if msg:
            cuerpo = json.loads(msg.body)
            performativa = msg.metadata.get("performative")
            accion = cuerpo.get("action")

            if performativa == "request" and accion == "join":
                jid_remitente = str(msg.sender)
                simbolo = self.fsm.registrar_jugador(jid_remitente)

                respuesta = Message(to=str(msg.sender))
                respuesta.set_metadata("ontology", "tictactoe")
                respuesta.thread = msg.thread

                if simbolo:
                    self.fsm.hilos_join[simbolo] = msg.thread
                    if simbolo == "X":
                        self.fsm.tiempo_inicio_espera = asyncio.get_event_loop().time()
                    contenido_join = crear_cuerpo_join_accepted(simbolo)
                    respuesta.set_metadata("performative", contenido_join.performativa)
                    respuesta.body = contenido_join.cuerpo
                else:
                    contenido_refuse = crear_cuerpo_join_refused("Mesa llena")
                    respuesta.set_metadata("performative", contenido_refuse.performativa)
                    respuesta.body = contenido_refuse.cuerpo
                await self.send(respuesta)

            # Rechazar informes si no estamos en fase de informe
            elif performativa == "request" and accion == "game-report":
                resp = Message(to=str(msg.sender))
                resp.set_metadata("ontology", "tictactoe")
                resp.thread = msg.thread
                cont = crear_cuerpo_game_report_refused()
                resp.set_metadata("performative", cont.performativa)
                resp.body = cont.cuerpo
                await self.send(resp)

        self.set_next_state(ESTADO_ESPERAR)

class EstadoTurnoX(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        for jid_jugador in self.fsm.jugadores.values():
            msg_turno = Message(to=str(jid_jugador))
            msg_turno.set_metadata("ontology", "tictactoe")
            msg_turno.thread = self.fsm.thread_partida
            contenido_turno = crear_cuerpo_turn("X")
            msg_turno.set_metadata("performative", contenido_turno.performativa)
            msg_turno.body = contenido_turno.cuerpo
            await self.send(msg_turno)

        while True:
            respuesta = await self.receive(timeout=10.0)
            if not respuesta:
                self.fsm.ganador = "O"
                self.fsm.razon_fin = "timeout"
                self.set_next_state(ESTADO_FIN)
                return

            cuerpo = json.loads(respuesta.body)
            performativa = respuesta.metadata.get("performative")
            accion = cuerpo.get("action")

            # 2. EL SUPERVISOR PIDE UN INFORME, LE DAMOS ESQUINAZO
            if performativa == "request" and accion == "game-report":
                resp = Message(to=str(respuesta.sender))
                resp.set_metadata("ontology", "tictactoe")
                resp.thread = respuesta.thread
                cont = crear_cuerpo_game_report_refused()
                resp.set_metadata("performative", cont.performativa)
                resp.body = cont.cuerpo
                await self.send(resp)
                continue

            if performativa == "propose" and accion == "ok":
                continue

            if performativa == "propose" and accion == "move":
                posicion = cuerpo.get("position")
                if self.fsm.es_movimiento_valido(posicion):
                    self.fsm.cuadricula[posicion] = "X"
                    self.fsm.historial.append({"X": posicion})

                    for jid_jugador in self.fsm.jugadores.values():
                        msg_ok = Message(to=str(jid_jugador))
                        msg_ok.set_metadata("ontology", "tictactoe")
                        msg_ok.thread = self.fsm.thread_partida
                        contenido_confirmacion = crear_cuerpo_move_confirmado(posicion, "X")
                        msg_ok.set_metadata("performative", contenido_confirmacion.performativa)
                        msg_ok.body = contenido_confirmacion.cuerpo
                        await self.send(msg_ok)

                    esperados = 2
                    intentos = 0
                    while esperados > 0 and intentos < 4:
                        msg_inf = await self.receive(timeout=1.0)
                        if msg_inf:
                            if msg_inf.metadata.get("performative") == "inform":
                                esperados -= 1
                            elif msg_inf.metadata.get("performative") == "request" and json.loads(msg_inf.body).get("action") == "game-report":
                                resp = Message(to=str(msg_inf.sender))
                                resp.set_metadata("ontology", "tictactoe")
                                resp.thread = msg_inf.thread
                                cont = crear_cuerpo_game_report_refused("Partida en curso")
                                resp.set_metadata("performative", cont.performativa)
                                resp.body = cont.cuerpo
                                await self.send(resp)
                        else:
                            intentos += 1

                    if self.fsm.comprobar_ganador() == "X":
                        self.fsm.ganador = "X"
                        self.fsm.razon_fin = "win"
                        self.set_next_state(ESTADO_FIN)
                    elif self.fsm.comprobar_empate():
                        self.fsm.ganador = None
                        self.fsm.razon_fin = "draw"
                        self.set_next_state(ESTADO_FIN)
                    else:
                        self.set_next_state(ESTADO_TURNO_O)
                else:
                    self.fsm.ganador = "O"
                    self.fsm.razon_fin = "invalid"
                    self.set_next_state(ESTADO_FIN)
                break

class EstadoTurnoO(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        for jid_jugador in self.fsm.jugadores.values():
            msg_turno = Message(to=str(jid_jugador))
            msg_turno.set_metadata("ontology", "tictactoe")
            msg_turno.thread = self.fsm.thread_partida
            contenido_turno = crear_cuerpo_turn("O")
            msg_turno.set_metadata("performative", contenido_turno.performativa)
            msg_turno.body = contenido_turno.cuerpo
            await self.send(msg_turno)

        while True:
            respuesta = await self.receive(timeout=10.0)
            if not respuesta:
                self.fsm.ganador = "X"
                self.fsm.razon_fin = "timeout"
                self.set_next_state(ESTADO_FIN)
                return

            cuerpo = json.loads(respuesta.body)
            performativa = respuesta.metadata.get("performative")
            accion = cuerpo.get("action")

            if performativa == "request" and accion == "game-report":
                resp = Message(to=str(respuesta.sender))
                resp.set_metadata("ontology", "tictactoe")
                resp.thread = respuesta.thread
                cont = crear_cuerpo_game_report_refused()
                resp.set_metadata("performative", cont.performativa)
                resp.body = cont.cuerpo
                await self.send(resp)
                continue

            if performativa == "propose" and accion == "ok":
                continue

            if performativa == "propose" and accion == "move":
                posicion = cuerpo.get("position")
                if self.fsm.es_movimiento_valido(posicion):
                    self.fsm.cuadricula[posicion] = "O"
                    self.fsm.historial.append({"O": posicion})

                    for jid_jugador in self.fsm.jugadores.values():
                        msg_ok = Message(to=str(jid_jugador))
                        msg_ok.set_metadata("ontology", "tictactoe")
                        msg_ok.thread = self.fsm.thread_partida
                        contenido_confirmacion = crear_cuerpo_move_confirmado(posicion, "O")
                        msg_ok.set_metadata("performative", contenido_confirmacion.performativa)
                        msg_ok.body = contenido_confirmacion.cuerpo
                        await self.send(msg_ok)

                    esperados = 2
                    intentos = 0
                    while esperados > 0 and intentos < 4:
                        msg_inf = await self.receive(timeout=1.0)
                        if msg_inf:
                            if msg_inf.metadata.get("performative") == "inform":
                                esperados -= 1
                            elif msg_inf.metadata.get("performative") == "request" and json.loads(msg_inf.body).get("action") == "game-report":
                                resp = Message(to=str(msg_inf.sender))
                                resp.set_metadata("ontology", "tictactoe")
                                resp.thread = msg_inf.thread
                                cont = crear_cuerpo_game_report_refused("Partida en curso")
                                resp.set_metadata("performative", cont.performativa)
                                resp.body = cont.cuerpo
                                await self.send(resp)
                        else:
                            intentos += 1

                    if self.fsm.comprobar_ganador() == "O":
                        self.fsm.ganador = "O"
                        self.fsm.razon_fin = "win"
                        self.set_next_state(ESTADO_FIN)
                    elif self.fsm.comprobar_empate():
                        self.fsm.ganador = None
                        self.fsm.razon_fin = "draw"
                        self.set_next_state(ESTADO_FIN)
                    else:
                        self.set_next_state(ESTADO_TURNO_X)
                else:
                    self.fsm.ganador = "X"
                    self.fsm.razon_fin = "invalid"
                    self.set_next_state(ESTADO_FIN)
                break

class EstadoFin(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        razones_aborto = ["invalid", "timeout", "both-timeout"]
        if self.fsm.razon_fin in razones_aborto:
            for simbolo, jid in self.fsm.jugadores.items():
                msg_fin = Message(to=str(jid))
                msg_fin.set_metadata("ontology", "tictactoe")
                msg_fin.thread = self.fsm.thread_partida
                contenido_game_over = crear_cuerpo_game_over(self.fsm.razon_fin, self.fsm.ganador)
                msg_fin.set_metadata("performative", contenido_game_over.performativa)
                msg_fin.body = contenido_game_over.cuerpo
                await self.send(msg_fin)
        self.set_next_state(ESTADO_INFORME)

class EstadoInforme(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        import time
        try:
            self.agent.client.plugin['xep_0045'].join_muc(
                room=self.agent.target_jid, nick=self.agent.nick, pstatus="finished"
            )
        except Exception:
            pass

        tiempo_limite = time.time() + 15.0
        while time.time() < tiempo_limite:
            print("# ESPERANDO REQUERIMIENTO DE INFORME #")
            msg_req = await self.receive(timeout=1.0)
            if msg_req:
                performativa = msg_req.metadata.get("performative")
                if performativa == "request":
                    cuerpo = json.loads(msg_req.body)
                    if cuerpo.get("action") == "game-report":
                        print("# REQUERIMIENTO DE INFORME RECIBIDO #")
                        jid_supervisor = str(msg_req.sender)
                        hilo_conversacion = msg_req.thread

                        msg_agree = Message(to=jid_supervisor)
                        msg_agree.set_metadata("performative", "agree")
                        msg_agree.set_metadata("ontology", "tictactoe")
                        msg_agree.thread = hilo_conversacion
                        await self.send(msg_agree)

                        # --- EVALUACIÓN A PRUEBA DE CRASHEOS ---
                        razon = None
                        if self.fsm.ganador in ["X", "O"]:
                            resultado = "win"
                        elif " " not in self.fsm.cuadricula:
                            # Usamos la cuadrícula directa para comprobar empates
                            resultado = "draw"
                            self.fsm.ganador = None
                        else:
                            resultado = "aborted"
                            self.fsm.ganador = None
                            razon = getattr(self.fsm, "razon_fin", "timeout")

                        # Calculamos los turnos contando cuántas casillas están ocupadas
                        turnos_jugados = 9 - self.fsm.cuadricula.count(" ")
                        turnos_jugados = max(1, turnos_jugados)
                        tablero_limpio = [c if c in ["X", "O"] else "" for c in self.fsm.cuadricula]

                        jid_x_raw = str(self.fsm.jugadores.get("X", ""))
                        jid_o_raw = str(self.fsm.jugadores.get("O", ""))
                        jugadores_str = {
                            "X": f"{jid_x_raw.split('/')[-1]}@localhost",
                            "O": f"{jid_o_raw.split('/')[-1]}@localhost"
                        }

                        contenido_informe = crear_cuerpo_game_report(
                            resultado_partida=resultado,
                            ganador=self.fsm.ganador,
                            jugadores=jugadores_str,
                            turnos=turnos_jugados,
                            tablero=tablero_limpio,
                            razon=razon
                        )

                        msg_inform = Message(to=jid_supervisor)
                        msg_inform.set_metadata("performative", contenido_informe.performativa)
                        msg_inform.set_metadata("ontology", "tictactoe")
                        msg_inform.thread = hilo_conversacion
                        msg_inform.body = contenido_informe.cuerpo
                        print("# INFORME ENVIADO #")
                        await self.send(msg_inform)
                        print("# ACUSE RECIBO DE INFORME #")
                        break

        self.set_next_state(ESTADO_REINICIAR)

class EstadoReiniciar(State):
    def __init__(self, fsm_padre):
        super().__init__()
        self.fsm = fsm_padre

    async def run(self):
        try:
            self.agent.client.plugin['xep_0045'].join_muc(
                room=self.agent.target_jid, nick=self.agent.nick, pstatus="waiting"
            )
        except Exception:
            pass

        self.fsm.cuadricula = [" "] * 9
        self.fsm.jugadores = {}
        self.fsm.hilos_join = {}
        self.fsm.historial = []
        self.fsm.ganador = None
        self.fsm.razon_fin = None
        self.fsm.tiempo_inicio_espera = None

        await asyncio.sleep(0.5)
        self.set_next_state(ESTADO_ESPERAR)

class FSMTablero(FSMBehaviour):
    def __init__(self):
        super().__init__()
        self.cuadricula = [" "] * 9
        self.jugadores = {}
        self.hilos_join = {}
        self.historial = []
        self.thread_partida = None
        self.ganador = None
        self.razon_fin = None
        self.tiempo_inicio_espera = None

    def registrar_jugador(self, jid_jugador):
        """Asigna X u O al jugador. Requerido por los tests de FSM."""
        jid_str = str(jid_jugador)
        if "X" not in self.jugadores:
            self.jugadores["X"] = jid_str
            return "X"
        elif "O" not in self.jugadores and jid_str != self.jugadores["X"]:
            self.jugadores["O"] = jid_str
            return "O"
        return None

    def es_movimiento_valido(self, posicion):
        if isinstance(posicion, int) and 0 <= posicion <= 8:
            return self.cuadricula[posicion] == " "
        return False

    def comprobar_ganador(self):
        lineas_ganadoras = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]]
        for linea in lineas_ganadoras:
            a, b, c = linea
            if self.cuadricula[a] == self.cuadricula[b] == self.cuadricula[c] != " ":
                return self.cuadricula[a]
        return None

    def comprobar_empate(self):
        if " " not in self.cuadricula and self.comprobar_ganador() is None:
            return True
        return False

    def setup(self):
        self.add_state(name=ESTADO_ESPERAR, state=EstadoEsperar(self), initial=True)
        self.add_state(name=ESTADO_TURNO_X, state=EstadoTurnoX(self))
        self.add_state(name=ESTADO_TURNO_O, state=EstadoTurnoO(self))
        self.add_state(name=ESTADO_FIN, state=EstadoFin(self))
        self.add_state(name=ESTADO_INFORME, state=EstadoInforme(self))
        self.add_state(name=ESTADO_REINICIAR, state=EstadoReiniciar(self))

        self.add_transition(source=ESTADO_ESPERAR, dest=ESTADO_ESPERAR)
        self.add_transition(source=ESTADO_ESPERAR, dest=ESTADO_TURNO_X)
        self.add_transition(source=ESTADO_TURNO_X, dest=ESTADO_TURNO_O)
        self.add_transition(source=ESTADO_TURNO_X, dest=ESTADO_TURNO_X)
        self.add_transition(source=ESTADO_TURNO_X, dest=ESTADO_FIN)
        self.add_transition(source=ESTADO_TURNO_O, dest=ESTADO_TURNO_X)
        self.add_transition(source=ESTADO_TURNO_O, dest=ESTADO_TURNO_O)
        self.add_transition(source=ESTADO_TURNO_O, dest=ESTADO_FIN)
        self.add_transition(source=ESTADO_FIN, dest=ESTADO_INFORME)
        self.add_transition(source=ESTADO_INFORME, dest=ESTADO_REINICIAR)
        self.add_transition(source=ESTADO_REINICIAR, dest=ESTADO_ESPERAR)