from spade.agent import Agent
from spade.behaviour import OneShotBehaviour
from behaviours.comportamiento_jugador import BuscadorPartidas, JugarPartidasSimultaneas, GestorRespuestasJoin
import asyncio
from spade.template import Template


class AgenteJugador(Agent):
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

    def __init__(self, jid: str, password: str, limite_partidas: int = 3, *args, **kwargs):
        super().__init__(jid, password, *args, **kwargs)
        self.limite_partidas = limite_partidas
        self.partidas_activas = {}
        self.buscador_activo = False
        self.buscador = BuscadorPartidas(period=5)

    def filtrar_tableros(self, nicks_en_sala: list) -> list:
        """Filtra los nicks para que funcione en los tests y en el main real."""
        tableros_validos = []
        for n in nicks_en_sala:
            if n == self.nick:
                continue
            # Es tablero si empieza por "tablero_" (tests) o si NO tiene "-n" (main)
            if n.startswith("tablero_") or "-n" not in n.lower():
                tableros_validos.append(n)
        return tableros_validos

    def descubrir_tableros_reales(self) -> list:
        """Usa la API oficial de la práctica para descubrir JIDs reales."""
        muc = self.client.plugin['xep_0045']
        jids_reales = []

        try:
            ocupantes = muc.get_roster(self.target_jid)
            if not ocupantes:
                return []

            nicks_ocupantes = list(ocupantes.keys()) if isinstance(ocupantes, dict) else list(ocupantes)
            nicks_tableros = self.filtrar_tableros(nicks_ocupantes)

            for nick in nicks_tableros:
                jid_contacto = f"{self.target_jid}/{nick}"
                jids_reales.append(jid_contacto)
            return jids_reales
        except Exception as e:
            return []

    async def setup(self) -> None:
        conf_xmpp = getattr(self, "config_xmpp", {})

        self.sala_muc = conf_xmpp.get("sala_tictactoe", "tictactoe")
        self.servicio_muc = conf_xmpp.get("servicio_muc", "conference.localhost")
        self.target_jid = f"{self.sala_muc}@{self.servicio_muc}"

        self.client.register_plugin('xep_0045')
        self.client.plugin['xep_0045'].join_muc(room=self.target_jid, nick=self.nick)

        await asyncio.sleep(5)

        template_join = Template()
        template_join.metadata = {"ontology": "tictactoe"}
        template_join = (Template(metadata={"performative": "agree"}) |
                         Template(metadata={"performative": "refuse"}) |
                         Template(metadata={"performative": "failure"})) & template_join

        self.add_behaviour(GestorRespuestasJoin(), template=template_join)
        self.add_behaviour(JugarPartidasSimultaneas())