from aiohttp import web
import aiohttp_jinja2


@aiohttp_jinja2.template('game.html')
async def handler_game(request):
    """Renderiza la plantilla HTML inicial."""
    agente = request.app["agente"]
    return {"agente_jid": str(agente.jid)}


async def handler_game_state(request):
    """Devuelve el estado completo del juego en formato JSON."""
    agente = request.app["agente"]
    fsm = getattr(agente, "fsm_partida", None)

    # 1. Estado por defecto (seguro) por si la partida aún no ha arrancado
    state = {
        "estado_partida": "waiting",
        "tablero": [" "] * 9,
        "jugadores": {},
        "turno_actual": "-",
        "historial": [],
        "ganador": "-"
    }

    if not fsm:
        return web.json_response(state)

    try:
        # 2. Extraemos el estado de forma segura usando getattr()
        # Así, si la FSM no ha ejecutado su on_start(), no da error
        estado_fsm = fsm.current_state

        if estado_fsm == "ESPERAR":
            state["estado_partida"] = "waiting"
        elif estado_fsm in ["FIN", "INFORME", "REINICIAR"]:
            state["estado_partida"] = "finished"
        elif estado_fsm in ["TURNO_X", "TURNO_O"]:
            state["estado_partida"] = "playing"

        if estado_fsm == "TURNO_X":
            state["turno_actual"] = "X"
        elif estado_fsm == "TURNO_O":
            state["turno_actual"] = "O"

        # Extraemos las variables internas de forma tolerante a fallos
        state["tablero"] = getattr(fsm, "cuadricula", [" "] * 9)
        state["historial"] = getattr(fsm, "historial", [])

        ganador_actual = getattr(fsm, "ganador", None)
        state["ganador"] = ganador_actual if ganador_actual else "-"

        # Extraemos los jugadores y los convertimos a string (para JSON)
        jugadores = getattr(fsm, "jugadores", {})
        state["jugadores"] = {k: str(v) for k, v in jugadores.items()}

    except Exception as e:
        # Si algo falla gravemente, lo imprimimos en consola pero seguimos mandando el JSON
        print(f"[{agente.nick}] ⚠️ Error web leyendo estado: {e}")

    return web.json_response(state)