# -*- coding: utf-8 -*-
"""
Almacén multi-proyecto en memoria del registro de agentes.

Estructura interna:
    dict[id_proyecto -> dict[id_agente -> _EntradaInterna]]

donde _EntradaInterna añade al modelo público RegistroAgente el campo
"token_hash" (SHA-256 del token autogenerado por el agente, ver §6 del
documento de discusión). Ese hash NUNCA se devuelve en respuestas REST.

La unicidad de id_agente se exige por proyecto: dos agentes con el mismo id
("g1.bomberos") en proyectos distintos coexisten sin conflicto. Las
mutaciones se serializan con un asyncio.Lock global porque las operaciones
son cortas y un único candado simplifica el razonamiento.
"""

import asyncio
import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from .modelos import CatalogoProyecto, RegistroAgente
from .proyectos import ConfiguracionProyecto


# TTL por defecto: tres veces el periodo de heartbeat (30 s × 3 = 90 s) da
# margen para una pérdida ocasional de un heartbeat sin penalizar al agente.
TTL_SEGUNDOS_DEFECTO: int = 90

# Periodo de la tarea de purga. Coincide con el periodo de heartbeat para
# que la latencia entre caída del agente y desaparición del registro sea
# acotada por construcción.
INTERVALO_PURGA_SEGUNDOS: int = 30


logger = logging.getLogger("registro.almacen")


class IdDuplicado(Exception):
    """Se intenta dar de alta un agente cuyo id ya existe en el proyecto."""


class AgenteNoEncontrado(Exception):
    """No existe ningún agente con el (id_proyecto, id_agente) indicado."""


@dataclass
class _EntradaInterna:
    """
    Entrada del almacén con datos públicos + hash del token.

    Se mantiene como dataclass interno (en lugar de extender el modelo
    Pydantic público) para impedir por construcción que el token_hash se
    serialice por accidente en una respuesta REST.
    """

    id_agente: str
    grupo: str
    rol: str
    url_a2a: str
    url_agent_card: str
    alta: datetime
    ultimo_heartbeat: datetime
    token_hash: bytes = field(repr=False)

    def como_modelo_publico(self) -> RegistroAgente:
        """Proyecta los campos visibles del agente al modelo Pydantic público."""
        return RegistroAgente(
            id=self.id_agente,
            grupo=self.grupo,
            rol=self.rol,
            url_a2a=self.url_a2a,
            url_agent_card=self.url_agent_card,
            alta=self.alta,
            ultimo_heartbeat=self.ultimo_heartbeat,
        )


class AlmacenRegistro:
    """
    Almacén en memoria de agentes registrados, organizado por proyecto.

    Las operaciones públicas son async para encajar con FastAPI; el lock
    interno garantiza que las modificaciones (alta, baja, heartbeat, purga)
    no se intercalen. Las consultas también toman el lock para devolver
    snapshots coherentes.

    El llamador (app.py) es responsable de:
      - Validar que id_proyecto está en la lista de proyectos hospedados.
      - Validar que el rol pertenece al catálogo del proyecto.
      - Verificar el token con verificar_token() antes de invocar
        actualizar_heartbeat() o dar_baja().
    """

    def __init__(
        self,
        proyectos: dict[str, ConfiguracionProyecto],
        ttl_segundos: int = TTL_SEGUNDOS_DEFECTO,
    ) -> None:
        # Inicializamos un sub-diccionario vacío por cada proyecto hospedado.
        # No usamos defaultdict porque queremos rechazar explícitamente las
        # operaciones sobre proyectos no declarados (la app traducirá a 404).
        self._proyectos: dict[str, ConfiguracionProyecto] = dict(proyectos)
        self._catalogo: dict[str, dict[str, _EntradaInterna]] = {
            id_proyecto: {} for id_proyecto in proyectos
        }
        self._lock = asyncio.Lock()
        self._ttl = timedelta(seconds=ttl_segundos)
        self._tarea_purga: Optional[asyncio.Task[None]] = None

    # ─── Operaciones de mutación ────────────────────────────────────────────

    async def dar_alta(
        self,
        id_proyecto: str,
        grupo: str,
        rol: str,
        url_a2a: str,
        url_agent_card: str,
        token: str,
    ) -> RegistroAgente:
        """
        Registra un nuevo agente en el proyecto indicado.

        Genera id_agente = f"{grupo}.{rol}" y rechaza con IdDuplicado si la
        pareja (id_proyecto, id_agente) ya existe — incluso aunque el cliente
        envíe un token distinto, para no permitir "robos" del id ajeno tras
        una caída del legítimo. La forma legítima de cambiar de token es
        dar_baja() (autenticada con el token vigente) seguida de dar_alta().
        """

        id_agente = f"{grupo}.{rol}"
        ahora = _ahora_utc()

        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            if id_agente in agentes_del_proyecto:
                raise IdDuplicado(
                    f"El agente '{id_agente}' ya está registrado en el proyecto '{id_proyecto}'."
                )

            entrada = _EntradaInterna(
                id_agente=id_agente,
                grupo=grupo,
                rol=rol,
                url_a2a=url_a2a,
                url_agent_card=url_agent_card,
                alta=ahora,
                ultimo_heartbeat=ahora,
                token_hash=_hash_token(token),
            )
            agentes_del_proyecto[id_agente] = entrada

        return entrada.como_modelo_publico()

    async def actualizar_heartbeat(self, id_proyecto: str, id_agente: str) -> None:
        """
        Refresca ultimo_heartbeat de la entrada indicada.

        NO verifica el token: la verificación es responsabilidad del llamador
        (la dependencia FastAPI autorizar_mutacion). Lanza AgenteNoEncontrado
        si la pareja no existe.
        """

        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            entrada = agentes_del_proyecto.get(id_agente)
            if entrada is None:
                raise AgenteNoEncontrado(
                    f"No existe el agente '{id_agente}' en el proyecto '{id_proyecto}'."
                )
            entrada.ultimo_heartbeat = _ahora_utc()

    async def dar_baja(self, id_proyecto: str, id_agente: str) -> None:
        """
        Elimina la entrada indicada.

        Como en actualizar_heartbeat, la verificación del token la hace el
        llamador. Lanza AgenteNoEncontrado si la pareja no existe.
        """

        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            if id_agente not in agentes_del_proyecto:
                raise AgenteNoEncontrado(
                    f"No existe el agente '{id_agente}' en el proyecto '{id_proyecto}'."
                )
            del agentes_del_proyecto[id_agente]

    async def reset_proyecto(self, id_proyecto: str) -> int:
        """
        Vacía el sub-catálogo del proyecto indicado.

        Devuelve el número de entradas eliminadas (útil para los logs del
        endpoint POST /admin/proyectos/{proyecto}/reset). No toca el resto de
        proyectos.
        """

        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            eliminados = len(agentes_del_proyecto)
            agentes_del_proyecto.clear()

        return eliminados

    # ─── Consultas ──────────────────────────────────────────────────────────

    async def consultar_por_rol(
        self, id_proyecto: str, rol: str
    ) -> list[RegistroAgente]:
        """Devuelve todos los agentes vivos del proyecto cuya categoría es 'rol'."""
        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            coincidencias = [
                entrada.como_modelo_publico()
                for entrada in agentes_del_proyecto.values()
                if entrada.rol == rol
            ]
        return coincidencias

    async def consultar_por_id(
        self, id_proyecto: str, id_agente: str
    ) -> Optional[RegistroAgente]:
        """Devuelve la entrada con el id indicado o None si no existe."""
        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            entrada = agentes_del_proyecto.get(id_agente)
            modelo = entrada.como_modelo_publico() if entrada is not None else None
        return modelo

    async def catalogo_proyecto(self, id_proyecto: str) -> CatalogoProyecto:
        """
        Devuelve el catálogo del proyecto agrupado por categoría.

        Las claves son TODAS las categorías declaradas en proyectos.yaml para
        ese proyecto, incluso aquellas sin agentes registrados (devuelven
        lista vacía). Esto facilita al cliente saber qué categorías existen
        sin tener que cruzar la respuesta con GET /proyectos.
        """

        async with self._lock:
            configuracion = self._proyectos.get(id_proyecto)
            if configuracion is None:
                raise AgenteNoEncontrado(
                    f"Proyecto '{id_proyecto}' no hospedado."
                )
            agentes_del_proyecto = self._catalogo[id_proyecto]
            agrupado: CatalogoProyecto = {
                categoria: [] for categoria in configuracion.categorias
            }
            for entrada in agentes_del_proyecto.values():
                # Si en algún momento hay agentes con un rol antiguo (porque
                # el operador cambió el catálogo y olvidó hacer reset),
                # los descartamos aquí y dejamos un log para diagnóstico.
                if entrada.rol in agrupado:
                    agrupado[entrada.rol].append(entrada.como_modelo_publico())
                else:
                    logger.warning(
                        "Agente con rol fuera del catálogo del proyecto",
                        extra={
                            "id_proyecto": id_proyecto,
                            "id_agente": entrada.id_agente,
                            "rol": entrada.rol,
                        },
                    )

        return agrupado

    async def conteo_por_proyecto(self) -> dict[str, dict[str, int]]:
        """
        Resumen agregado: número de agentes por proyecto y categoría.

        Útil para GET /health. Devuelve siempre todas las categorías
        declaradas (con 0 si no hay agentes), igual que catalogo_proyecto.
        """

        async with self._lock:
            resumen: dict[str, dict[str, int]] = {}
            for id_proyecto, configuracion in self._proyectos.items():
                conteo_categorias = {categoria: 0 for categoria in configuracion.categorias}
                for entrada in self._catalogo[id_proyecto].values():
                    if entrada.rol in conteo_categorias:
                        conteo_categorias[entrada.rol] += 1
                resumen[id_proyecto] = conteo_categorias

        return resumen

    def proyectos_hospedados(self) -> list[str]:
        """Lista de identificadores de proyecto hospedados (orden estable)."""
        return list(self._proyectos.keys())

    def configuracion_proyecto(self, id_proyecto: str) -> Optional[ConfiguracionProyecto]:
        """Acceso lectura a la configuración de un proyecto. None si no existe."""
        return self._proyectos.get(id_proyecto)

    # ─── Autorización ───────────────────────────────────────────────────────

    async def verificar_token(
        self, id_proyecto: str, id_agente: str, token: str
    ) -> bool:
        """
        Comprueba que sha256(token) coincide con el hash almacenado.

        Lanza AgenteNoEncontrado si la pareja no existe — el llamador
        traduce ese caso a 404 (no a 403) para no filtrar la existencia
        del id a un atacante. La comparación final usa hmac.compare_digest
        para evitar timing attacks: el tiempo no depende del prefijo común
        entre el hash recibido y el almacenado.
        """

        async with self._lock:
            agentes_del_proyecto = self._obtener_subcatalogo(id_proyecto)
            entrada = agentes_del_proyecto.get(id_agente)
            if entrada is None:
                raise AgenteNoEncontrado(
                    f"No existe el agente '{id_agente}' en el proyecto '{id_proyecto}'."
                )
            hash_recibido = _hash_token(token)
            es_valido = hmac.compare_digest(hash_recibido, entrada.token_hash)

        return es_valido

    # ─── Tarea de purga por TTL ─────────────────────────────────────────────

    async def purgar_caducados(self) -> dict[str, list[str]]:
        """
        Elimina las entradas con ultimo_heartbeat < now - TTL en TODOS los
        proyectos. Devuelve un diccionario {id_proyecto: [ids_purgados]} para
        que app.py lo registre en los logs JSON.
        """

        umbral = _ahora_utc() - self._ttl
        purgados: dict[str, list[str]] = {}

        async with self._lock:
            for id_proyecto, agentes in self._catalogo.items():
                ids_caducados = [
                    id_agente
                    for id_agente, entrada in agentes.items()
                    if entrada.ultimo_heartbeat < umbral
                ]
                for id_agente in ids_caducados:
                    del agentes[id_agente]
                if len(ids_caducados) > 0:
                    purgados[id_proyecto] = ids_caducados

        return purgados

    async def arrancar_purgador(
        self, intervalo_segundos: int = INTERVALO_PURGA_SEGUNDOS
    ) -> None:
        """Crea la tarea de fondo que purga periódicamente."""
        if self._tarea_purga is None:
            self._tarea_purga = asyncio.create_task(
                self._bucle_purga(intervalo_segundos)
            )

    async def parar_purgador(self) -> None:
        """Cancela la tarea de fondo (idempotente)."""
        tarea = self._tarea_purga
        if tarea is None:
            return None
        self._tarea_purga = None
        tarea.cancel()
        try:
            await tarea
        except asyncio.CancelledError:
            # Esperado: la tarea responde a cancel() lanzando CancelledError.
            pass
        return None

    async def _bucle_purga(self, intervalo_segundos: int) -> None:
        """Bucle interno; corre hasta que parar_purgador() lo cancele."""
        while True:
            await asyncio.sleep(intervalo_segundos)
            try:
                purgados = await self.purgar_caducados()
            except Exception:
                # No queremos que un fallo en la purga termine la tarea de
                # fondo; lo logueamos y seguimos.
                logger.exception("Error en la tarea de purga periódica")
                purgados = {}
            for id_proyecto, ids in purgados.items():
                for id_agente in ids:
                    logger.info(
                        "Agente purgado por TTL",
                        extra={
                            "evento": "purga_ttl",
                            "id_proyecto": id_proyecto,
                            "id_agente": id_agente,
                        },
                    )

    # ─── Utilidades internas ────────────────────────────────────────────────

    def _obtener_subcatalogo(self, id_proyecto: str) -> dict[str, _EntradaInterna]:
        """Devuelve el sub-diccionario del proyecto o lanza si no existe."""
        agentes = self._catalogo.get(id_proyecto)
        if agentes is None:
            raise AgenteNoEncontrado(
                f"Proyecto '{id_proyecto}' no hospedado."
            )
        return agentes


def _ahora_utc() -> datetime:
    """Marca temporal en UTC con resolución de microsegundos."""
    return datetime.now(timezone.utc)


def _hash_token(token: str) -> bytes:
    """Hash SHA-256 del token. Devuelve bytes para hmac.compare_digest."""
    return hashlib.sha256(token.encode("utf-8")).digest()
