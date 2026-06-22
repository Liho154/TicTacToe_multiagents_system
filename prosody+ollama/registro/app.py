# -*- coding: utf-8 -*-
"""
Aplicación FastAPI del registro multi-proyecto de agentes.

Endpoints implementados (ver doc/discusion_servicio_registro_rest.md §5):

    GET    /health
    GET    /proyectos
    POST   /proyectos/{proyecto}/agentes
    GET    /proyectos/{proyecto}/agentes
    GET    /proyectos/{proyecto}/agentes/{rol}
    GET    /proyectos/{proyecto}/agentes/id/{id_agente}
    POST   /proyectos/{proyecto}/agentes/id/{id_agente}/heartbeat   (autenticado)
    DELETE /proyectos/{proyecto}/agentes/id/{id_agente}             (autenticado)
    POST   /admin/proyectos/{proyecto}/reset

Las operaciones de lectura son públicas. Heartbeat y baja exigen
"Authorization: Bearer <token>" con el token que el agente envió en su alta;
el registro guarda sólo el hash SHA-256 (almacen.py). Ver §6 para el modelo
completo de autotoken por agente.

El arranque carga proyectos.yaml (ruta en REGISTRO_RUTA_PROYECTOS); si la
carga falla, FastAPI propaga la excepción y el contenedor termina (fail-fast).
"""

import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request, status
from fastapi.responses import JSONResponse, Response

from .almacen import AgenteNoEncontrado, AlmacenRegistro, IdDuplicado
from .modelos import (
    AltaAgenteRequest,
    CatalogoProyecto,
    EstadoSalud,
    ListaProyectos,
    RegistroAgente,
    ResumenProyecto,
)
from .proyectos import RUTA_PROYECTOS_DEFECTO, cargar_proyectos


# Variable de entorno con la ruta del fichero de proyectos. El Dockerfile la
# fija a /etc/registro/proyectos.yaml; en tests y desarrollo local apunta a
# rutas temporales.
ENV_RUTA_PROYECTOS: str = "REGISTRO_RUTA_PROYECTOS"

# Prefijo Bearer en la cabecera Authorization.
PREFIJO_BEARER: str = "Bearer "


logger = logging.getLogger("registro.app")


# ─── Configuración del logging JSON estructurado ───────────────────────────

class _FormateadorJSON(logging.Formatter):
    """
    Serializa cada registro de log como una línea JSON compacta.

    Combina los campos estándar de logging (timestamp, level, mensaje,
    nombre del logger) con los campos extra que el llamador pase mediante
    `logger.info(..., extra={...})`. NUNCA incluye tokens en claro ni
    hashes; el contrato de los emisores (almacen.py, app.py) es no pasarlos
    en `extra`.
    """

    _CAMPOS_RESERVADOS = frozenset({
        "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
        "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
        "created", "msecs", "relativeCreated", "thread", "threadName",
        "processName", "process", "message", "taskName",
    })

    def format(self, record: logging.LogRecord) -> str:
        registro_serializable: dict[str, object] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
        }
        for clave, valor in record.__dict__.items():
            if clave not in self._CAMPOS_RESERVADOS and not clave.startswith("_"):
                registro_serializable[clave] = valor
        if record.exc_info is not None:
            registro_serializable["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(registro_serializable, ensure_ascii=False, default=str)


def _configurar_logging() -> None:
    """Configura el logger raíz con el formateador JSON. Idempotente."""
    raiz = logging.getLogger()
    if any(getattr(h, "_registro_json", False) for h in raiz.handlers):
        return None
    manejador = logging.StreamHandler(stream=sys.stdout)
    manejador.setFormatter(_FormateadorJSON())
    setattr(manejador, "_registro_json", True)
    raiz.addHandler(manejador)
    raiz.setLevel(logging.INFO)
    return None


# ─── Ciclo de vida de la aplicación ────────────────────────────────────────

@asynccontextmanager
async def _ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    """
    Lifespan de FastAPI: carga proyectos.yaml, instancia el almacén y arranca
    el purgador en startup; cancela el purgador en shutdown.

    Si cargar_proyectos lanza, dejamos propagar: uvicorn termina con código
    ≠ 0 y s6-overlay aborta el contenedor (fail-fast), comportamiento
    coherente con la oneshot de verificación de §4.2 del plan.
    """

    _configurar_logging()
    ruta = os.environ.get(ENV_RUTA_PROYECTOS, RUTA_PROYECTOS_DEFECTO)
    proyectos = cargar_proyectos(ruta)
    almacen = AlmacenRegistro(proyectos=proyectos)

    app.state.almacen = almacen
    app.state.proyectos = proyectos

    logger.info(
        "Servicio del registro arrancado",
        extra={
            "evento": "arranque_servicio",
            "ruta_proyectos": ruta,
        },
    )
    logger.info(
        "Proyectos cargados desde proyectos.yaml",
        extra={
            "evento": "proyectos_cargados",
            "proyectos": list(proyectos.keys()),
        },
    )

    await almacen.arrancar_purgador()
    try:
        yield
    finally:
        await almacen.parar_purgador()
        logger.info("Servicio del registro detenido", extra={"evento": "shutdown_servicio"})


app = FastAPI(
    title="Registro REST de agentes públicos",
    description=(
        "Directorio multi-proyecto de agentes públicos para la asignatura SMA. "
        "Cada proyecto declara su catálogo de categorías en proyectos.yaml; "
        "los agentes se identifican por (proyecto, id) y autorizan sus "
        "operaciones con un token autogenerado en su primera alta."
    ),
    version="0.1.0",
    lifespan=_ciclo_de_vida,
)


# ─── Manejo unificado de errores del dominio ───────────────────────────────

@app.exception_handler(AgenteNoEncontrado)
async def _manejador_agente_no_encontrado(_: Request, exc: AgenteNoEncontrado) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(IdDuplicado)
async def _manejador_id_duplicado(_: Request, exc: IdDuplicado) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


# ─── Dependencias compartidas ──────────────────────────────────────────────

def _obtener_almacen(request: Request) -> AlmacenRegistro:
    """
    Devuelve el almacén instanciado en startup. Inyectable como dependencia
    para que los endpoints no toquen request.app.state directamente.
    """
    return request.app.state.almacen


def _resolver_proyecto(
    proyecto: str = Path(..., min_length=1),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> str:
    """
    Verifica que {proyecto} es uno de los hospedados; si no, devuelve 404
    con la lista de proyectos disponibles para ayudar al cliente.
    """
    if almacen.configuracion_proyecto(proyecto) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "mensaje": "proyecto no hospedado",
                "proyectos_disponibles": almacen.proyectos_hospedados(),
            },
        )
    return proyecto


def _validar_rol_en_catalogo(
    rol: str,
    proyecto: str,
    almacen: AlmacenRegistro,
) -> None:
    """
    Comprueba que 'rol' pertenece al catálogo del proyecto y, si no, lanza
    400 Bad Request con la lista de categorías válidas. Reutilizable por los
    endpoints de descubrimiento por rol y de alta.
    """
    configuracion = almacen.configuracion_proyecto(proyecto)
    if configuracion is None:
        # No debería ocurrir si _resolver_proyecto se llamó antes, pero la
        # comprobación es defensiva.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="proyecto no hospedado",
        )
    if rol not in configuracion.categorias:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "mensaje": f"rol '{rol}' no pertenece al catálogo del proyecto '{proyecto}'",
                "categorias_validas": list(configuracion.categorias),
            },
        )
    return None


def _extraer_token_bearer(authorization: Optional[str]) -> str:
    """
    Extrae el token de la cabecera 'Authorization: Bearer <token>'.

    Devuelve el token o lanza 403 si la cabecera falta o no tiene el
    formato esperado. Usar 403 (no 401) es coherente con el modelo de §6:
    no usamos retos de autenticación; el cliente debe llegar ya con el
    token en la mano.
    """
    if authorization is None or not authorization.startswith(PREFIJO_BEARER):
        logger.info(
            "Solicitud sin Authorization Bearer",
            extra={"evento": "error_autorizacion", "causa": "cabecera_ausente"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorization Bearer requerido",
        )
    token = authorization[len(PREFIJO_BEARER):].strip()
    if len(token) == 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authorization Bearer requerido",
        )
    return token


async def _autorizar_mutacion(
    id_agente: str = Path(..., alias="id_agente"),
    proyecto: str = Depends(_resolver_proyecto),
    authorization: Optional[str] = Header(default=None),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> RegistroAgente:
    """
    Dependencia FastAPI para heartbeat y baja.

    Reglas (ver §6 documento de discusión):
      - Cabecera ausente o token vacío → 403.
      - Id no existe → 404 (no filtrar existencia con 403).
      - Token correcto → inyecta el RegistroAgente al endpoint.
      - Token incorrecto sobre id existente → 403.
    """
    token = _extraer_token_bearer(authorization)
    try:
        es_valido = await almacen.verificar_token(proyecto, id_agente, token)
    except AgenteNoEncontrado as error:
        # 404 explícito: el id no existe. No filtramos si existe ni qué
        # token se esperaba.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error

    if not es_valido:
        logger.info(
            "Token inválido",
            extra={
                "evento": "error_autorizacion",
                "causa": "token_invalido",
                "id_proyecto": proyecto,
                "id_agente": id_agente,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="token inválido",
        )

    registro = await almacen.consultar_por_id(proyecto, id_agente)
    if registro is None:
        # Carrera improbable: el agente caducó entre verificar_token y
        # consultar_por_id. Tratamos como 404.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"El agente '{id_agente}' ya no existe en el proyecto '{proyecto}'.",
        )
    return registro


# ─── Endpoints públicos del descubrimiento ─────────────────────────────────

@app.get("/health", response_model=EstadoSalud)
async def obtener_salud(
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> EstadoSalud:
    """Endpoint de salud. Útil para que el coordinador del profesor verifique."""
    conteo = await almacen.conteo_por_proyecto()
    return EstadoSalud(
        status="ok",
        proyectos_hospedados=almacen.proyectos_hospedados(),
        agentes_por_proyecto=conteo,
    )


@app.get("/proyectos", response_model=ListaProyectos)
async def listar_proyectos(
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> ListaProyectos:
    """Listado de los proyectos hospedados con su descripción y catálogo."""
    resumenes = [
        ResumenProyecto(
            id=id_proyecto,
            descripcion=configuracion.descripcion,
            categorias=configuracion.categorias,
            categoria_obligatoria=configuracion.categoria_obligatoria,
        )
        for id_proyecto, configuracion in (
            (id_proyecto, almacen.configuracion_proyecto(id_proyecto))
            for id_proyecto in almacen.proyectos_hospedados()
        )
        if configuracion is not None
    ]
    return ListaProyectos(proyectos=resumenes)


@app.get(
    "/proyectos/{proyecto}/agentes/{rol}",
    response_model=list[RegistroAgente],
)
async def descubrir_por_categoria(
    rol: str,
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> list[RegistroAgente]:
    """Descubrimiento por categoría dentro de un proyecto."""
    _validar_rol_en_catalogo(rol, proyecto, almacen)
    return await almacen.consultar_por_rol(proyecto, rol)


@app.get(
    "/proyectos/{proyecto}/agentes/id/{id_agente}",
    response_model=RegistroAgente,
)
async def consultar_por_id(
    id_agente: str,
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> RegistroAgente:
    """Consulta secundaria por id (tras un descubrimiento previo)."""
    registro = await almacen.consultar_por_id(proyecto, id_agente)
    if registro is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"El agente '{id_agente}' no existe en el proyecto '{proyecto}'.",
        )
    return registro


@app.get(
    "/proyectos/{proyecto}/agentes",
    response_model=CatalogoProyecto,
)
async def catalogo_completo(
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> CatalogoProyecto:
    """Listado administrativo agrupado por categoría."""
    return await almacen.catalogo_proyecto(proyecto)


# ─── Alta ──────────────────────────────────────────────────────────────────

@app.post(
    "/proyectos/{proyecto}/agentes",
    response_model=RegistroAgente,
    status_code=status.HTTP_201_CREATED,
)
async def alta_agente(
    cuerpo: AltaAgenteRequest,
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> RegistroAgente:
    """Alta de un agente público dentro del proyecto indicado."""
    _validar_rol_en_catalogo(cuerpo.rol, proyecto, almacen)
    registro = await almacen.dar_alta(
        id_proyecto=proyecto,
        grupo=cuerpo.grupo,
        rol=cuerpo.rol,
        url_a2a=str(cuerpo.url_a2a),
        url_agent_card=str(cuerpo.url_agent_card),
        token=cuerpo.token,
    )
    logger.info(
        "Agente registrado",
        extra={
            "evento": "alta",
            "id_proyecto": proyecto,
            "id_agente": registro.id,
            "grupo": registro.grupo,
            "rol": registro.rol,
        },
    )
    return registro


# ─── Operaciones autenticadas: heartbeat y baja ────────────────────────────

@app.post(
    "/proyectos/{proyecto}/agentes/id/{id_agente}/heartbeat",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def heartbeat_agente(
    registro: RegistroAgente = Depends(_autorizar_mutacion),
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> Response:
    """Refresca ultimo_heartbeat. Requiere Authorization Bearer."""
    await almacen.actualizar_heartbeat(proyecto, registro.id)
    logger.info(
        "Heartbeat",
        extra={
            "evento": "heartbeat",
            "id_proyecto": proyecto,
            "id_agente": registro.id,
            "rol": registro.rol,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.delete(
    "/proyectos/{proyecto}/agentes/id/{id_agente}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def baja_agente(
    registro: RegistroAgente = Depends(_autorizar_mutacion),
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> Response:
    """Baja explícita. Requiere Authorization Bearer."""
    await almacen.dar_baja(proyecto, registro.id)
    logger.info(
        "Agente dado de baja",
        extra={
            "evento": "baja",
            "id_proyecto": proyecto,
            "id_agente": registro.id,
            "rol": registro.rol,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Administración ────────────────────────────────────────────────────────

@app.post(
    "/admin/proyectos/{proyecto}/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def reset_proyecto(
    proyecto: str = Depends(_resolver_proyecto),
    almacen: AlmacenRegistro = Depends(_obtener_almacen),
) -> Response:
    """
    Vacía el catálogo del proyecto indicado. Operación administrativa.

    En esta fase de verificación no exige autenticación; cuando se diseñe el
    agente supervisor del profesor (decisión §15·1 cerrada) se reabrirá la
    autorización de este endpoint.
    """
    eliminados = await almacen.reset_proyecto(proyecto)
    logger.info(
        "Reset administrativo",
        extra={
            "evento": "reset_admin",
            "id_proyecto": proyecto,
            "eliminados": eliminados,
        },
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
