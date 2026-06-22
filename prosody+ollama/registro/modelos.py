# -*- coding: utf-8 -*-
"""
Contrato de entrada/salida del servicio REST de registro de agentes.

Modelos Pydantic compartidos por los endpoints de FastAPI y por los tests.
Reflejan el contrato documentado en doc/discusion_servicio_registro_rest.md §4-§5.

Principio de minimalismo (decisión §4 del documento de discusión): el registro
guarda únicamente identidad y localización del agente; nunca habilidades,
estado u otros datos del dominio. Los clientes que necesiten información
adicional consultan al agente directamente vía /.well-known/agent.json.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl


# Longitud del token autogenerado por el agente. 32 caracteres URL-safe son
# unos 192 bits de entropía, suficientes para impedir adivinación dirigida.
# El máximo evita payloads anómalos que podrían venir de errores del cliente.
LONGITUD_MINIMA_TOKEN: int = 32
LONGITUD_MAXIMA_TOKEN: int = 128

# Patrón para los grupos: cadena corta en minúsculas/dígitos. Empieza por
# letra para que el id resultante (grupo.rol) sea siempre un identificador
# legible. Acotado a 16 caracteres para evitar ids excesivamente largos.
PATRON_GRUPO: str = r"^[a-z][a-z0-9]{0,15}$"

# Patrón del rol: idéntico al de proyectos.py para garantizar coherencia
# entre lo declarado en proyectos.yaml y lo aceptado en las altas.
PATRON_ROL: str = r"^[a-z][a-z0-9_]{1,30}$"


class AltaAgenteRequest(BaseModel):
    """
    Cuerpo de POST /proyectos/{proyecto}/agentes.

    El campo "token" es lo que el agente acaba de generar localmente y
    persiste en .runtime/tokens/. El registro guarda únicamente su hash
    SHA-256 (ver almacen.py); el token en claro nunca se almacena ni se
    devuelve en respuestas.
    """

    grupo: str = Field(pattern=PATRON_GRUPO)
    rol: str = Field(pattern=PATRON_ROL)
    url_a2a: HttpUrl
    url_agent_card: HttpUrl
    token: str = Field(
        min_length=LONGITUD_MINIMA_TOKEN,
        max_length=LONGITUD_MAXIMA_TOKEN,
    )


class RegistroAgente(BaseModel):
    """
    Lo que el registro devuelve al describir un agente.

    NO contiene "token" ni "token_hash": el token es secreto del propio agente
    y el hash es estado interno del almacén. Este modelo se usa tanto para la
    respuesta de POST (alta) como para los GET de descubrimiento.
    """

    id: str
    grupo: str
    rol: str
    url_a2a: HttpUrl
    url_agent_card: HttpUrl
    alta: datetime
    ultimo_heartbeat: datetime


# Tipo alias para legibilidad. Las claves del diccionario son las categorías
# del catálogo del proyecto, los valores son las listas de agentes activos
# en cada categoría (eventualmente vacías).
CatalogoProyecto = dict[str, list[RegistroAgente]]


class ResumenProyecto(BaseModel):
    """
    Entrada del listado GET /proyectos.

    Sirve para que un cliente que no conoce los identificadores de antemano
    descubra qué proyectos hospeda el servidor.
    """

    id: str
    descripcion: str
    categorias: tuple[str, ...]
    categoria_obligatoria: Optional[str] = None


class ListaProyectos(BaseModel):
    """Respuesta de GET /proyectos."""

    proyectos: list[ResumenProyecto]


class EstadoSalud(BaseModel):
    """
    Respuesta de GET /health.

    Incluye un mapa anidado con el conteo de agentes por proyecto y categoría
    para que el operador (o el panel del profesor) inspeccione el estado del
    servicio de un vistazo.
    """

    status: str
    proyectos_hospedados: list[str]
    agentes_por_proyecto: dict[str, dict[str, int]]
