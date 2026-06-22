from spade.agent import Agent
from behaviours.comportamiento_tablero import FSMTablero
from spade.behaviour import CyclicBehaviour, OneShotBehaviour
import asyncio
import aiohttp_jinja2
import jinja2
from web import handler_game, handler_game_state
from spade.template import Template

class AgenteTablero(Agent):
    @property
    def nick(self):
        # 1. Si el test o el setter ha inyectado un nick, lo usamos
        if hasattr(self, "_nick") and self._nick is not None:
            return self._nick
        # 2. Si no, lo intentamos sacar de config_parametros
        params = getattr(self, "config_parametros", {})
        return params.get("nick_muc", self.jid.local)

    @nick.setter
    def nick(self, value):
        self._nick = value

    def __init__(self, jid, password, *args, **kwargs):
        super().__init__(jid, password, *args, **kwargs)
        self.fsm_partida = None

    async def setup(self) -> None:
        # 2. Acceso blindado a las configuraciones (evita el AttributeError)
        conf_xmpp = getattr(self, "config_xmpp", {})

        self.sala_muc = conf_xmpp.get("sala_tictactoe", "tictactoe")
        self.servicio_muc = conf_xmpp.get("servicio_muc", "conference.localhost")
        self.target_jid = f"{self.sala_muc}@{self.servicio_muc}"

        self.fsm_partida = FSMTablero()
        template_juego = Template()
        template_juego.set_metadata("ontology", "tictactoe")
        self.add_behaviour(self.fsm_partida, template_juego)

        # 3. Registro y Unión
        self.client.register_plugin('xep_0045')
        self.client.plugin['xep_0045'].join_muc(room=self.target_jid, nick=self.nick)
        print(f"[{self.nick}] Unido a sala MUC {self.target_jid} como '{self.nick}'")

        # CONFIGURACIÓN WEB
        self.web.app["agente"] = self
        aiohttp_jinja2.setup(self.web.app, loader=jinja2.FileSystemLoader('web/templates'))
        self.web.app.router.add_get("/game", handler_game)
        self.web.app.router.add_get("/game/state", handler_game_state)
        self.web.app.router.add_static("/static", "web/static")

        puerto_web = self.config_parametros.get("puerto_web", 10000)
        self.web.start(hostname="0.0.0.0", port=puerto_web)
        print(f"[{self.nick}] 🌐 Servidor web iniciado en http://localhost:{puerto_web}/game")

        #await asyncio.sleep(5)