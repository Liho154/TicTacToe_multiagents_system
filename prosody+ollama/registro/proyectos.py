# -*- coding: utf-8 -*-
"""
Carga y validación de la configuración multi-proyecto del servicio REST.

El servicio hospeda N proyectos simultáneamente. La lista de proyectos vive
en un fichero YAML (por defecto /etc/registro/proyectos.yaml) que se monta
como volumen del contenedor; este módulo lo lee al arrancar el servicio y
expone un diccionario inmutable {id_proyecto -> ConfiguracionProyecto}.

Si el fichero falta, está mal formado o no declara ningún proyecto, se lanza
ConfiguracionProyectosInvalida y el servicio termina (fail-fast). Esta
estrategia evita que el servicio quede vivo "sin proyectos hospedados",
estado que sería confuso para los clientes y para el operador.
"""

import re
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


# Ruta por defecto donde s6-overlay monta proyectos.yaml dentro del contenedor.
# Las pruebas y el desarrollo local pueden sobrescribirla con la variable de
# entorno REGISTRO_RUTA_PROYECTOS.
RUTA_PROYECTOS_DEFECTO: str = "/etc/registro/proyectos.yaml"

# El identificador de proyecto es un slug ASCII en kebab-case. Empieza por
# letra para evitar colisiones con números y mantiene una longitud razonable.
PATRON_ID_PROYECTO: str = r"^[a-z][a-z0-9-]{2,40}$"

# Las categorías (roles) usan snake_case y dígitos, sin guiones ni mayúsculas.
PATRON_CATEGORIA: str = r"^[a-z][a-z0-9_]{1,30}$"


class ConfiguracionProyectosInvalida(Exception):
    """
    Error de carga o validación de proyectos.yaml.

    Se lanza cuando el fichero no existe, no es YAML válido, o cuando su
    contenido no cumple el esquema documentado en doc/discusion_servicio_registro_rest.md §3.2.
    El mensaje incluye la causa concreta para facilitar el diagnóstico en
    los logs del contenedor.
    """


class ConfiguracionProyecto(BaseModel):
    """
    Configuración de un único proyecto hospedado.

    Atributos:
        descripcion: Texto humano-legible para el panel del profesor y el
            endpoint GET /proyectos.
        categorias: Catálogo cerrado de roles válidos para este proyecto.
            Una alta con un rol fuera de esta lista recibe 400 Bad Request.
        categoria_obligatoria: Categoría que el profesor recomienda tener
            siempre presente (uso informativo: el registro NO la fuerza).
    """

    descripcion: str = Field(min_length=1, max_length=200)
    categorias: tuple[str, ...] = Field(min_length=1)
    categoria_obligatoria: Optional[str] = None


def cargar_proyectos(ruta: str = RUTA_PROYECTOS_DEFECTO) -> dict[str, ConfiguracionProyecto]:
    """
    Lee y valida proyectos.yaml, devolviendo el catálogo de proyectos hospedados.

    Comportamiento de validación (todos los fallos lanzan
    ConfiguracionProyectosInvalida con un mensaje claro):
        - El fichero existe y es legible.
        - El YAML se parsea sin error.
        - La clave raíz "proyectos" está presente y tiene al menos una entrada.
        - Cada identificador de proyecto cumple PATRON_ID_PROYECTO.
        - Cada proyecto declara una "descripcion" no vacía.
        - Cada proyecto declara una lista "categorias" no vacía, con valores
          únicos que cumplen PATRON_CATEGORIA.
        - Si "categoria_obligatoria" está presente, pertenece a "categorias".

    El valor de retorno es un diccionario inmutable conceptualmente; el
    llamador (app.py) no debe mutarlo durante el ciclo de vida del servicio.
    """

    ruta_path = Path(ruta)
    if not ruta_path.is_file():
        raise ConfiguracionProyectosInvalida(
            f"El fichero de proyectos no existe o no es accesible: {ruta_path}. "
            "Monte un proyectos.yaml válido en /etc/registro/ desde el docker-compose."
        )

    try:
        contenido_raw = ruta_path.read_text(encoding="utf-8")
        contenido = yaml.safe_load(contenido_raw)
    except yaml.YAMLError as error:
        raise ConfiguracionProyectosInvalida(
            f"YAML mal formado en {ruta_path}: {error}"
        ) from error
    except OSError as error:
        raise ConfiguracionProyectosInvalida(
            f"No se pudo leer {ruta_path}: {error}"
        ) from error

    catalogo = _validar_estructura_raiz(contenido, ruta_path)

    proyectos_validados: dict[str, ConfiguracionProyecto] = {}
    for id_proyecto, config_raw in catalogo.items():
        proyectos_validados[id_proyecto] = _validar_proyecto(
            id_proyecto, config_raw, ruta_path
        )

    return proyectos_validados


def _validar_estructura_raiz(contenido: object, ruta: Path) -> dict[str, object]:
    """
    Comprueba que el YAML de raíz tiene la forma {proyectos: {...}} no vacía.

    Devuelve el sub-diccionario "proyectos" para que el llamador valide cada
    entrada. Convierte cualquier estructura inesperada en un mensaje de error
    didáctico.
    """

    if not isinstance(contenido, dict):
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: el fichero debe contener un diccionario YAML en la raíz."
        )

    if "proyectos" not in contenido:
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: falta la clave de primer nivel 'proyectos'."
        )

    catalogo = contenido["proyectos"]
    if not isinstance(catalogo, dict):
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: la clave 'proyectos' debe ser un diccionario."
        )

    if len(catalogo) == 0:
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: 'proyectos' está vacío. Declare al menos un proyecto."
        )

    return catalogo


def _validar_proyecto(
    id_proyecto: str,
    config_raw: object,
    ruta: Path,
) -> ConfiguracionProyecto:
    """
    Valida una entrada individual del catálogo de proyectos.

    Aplica el patrón del identificador, comprueba que la configuración es un
    diccionario y delega los campos en Pydantic, normalizando además las
    categorías (orden estable, sin duplicados, patrón válido).
    """

    if not re.match(PATRON_ID_PROYECTO, id_proyecto):
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: identificador de proyecto inválido '{id_proyecto}'. "
            f"Debe cumplir el patrón {PATRON_ID_PROYECTO}."
        )

    if not isinstance(config_raw, dict):
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: la configuración de '{id_proyecto}' debe ser un diccionario."
        )

    categorias_normalizadas = _normalizar_categorias(
        id_proyecto, config_raw.get("categorias"), ruta
    )

    descripcion = config_raw.get("descripcion", "")
    categoria_obligatoria = config_raw.get("categoria_obligatoria")

    if categoria_obligatoria is not None and categoria_obligatoria not in categorias_normalizadas:
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: 'categoria_obligatoria' = '{categoria_obligatoria}' "
            f"no está en el catálogo de '{id_proyecto}'."
        )

    try:
        configuracion = ConfiguracionProyecto(
            descripcion=descripcion,
            categorias=categorias_normalizadas,
            categoria_obligatoria=categoria_obligatoria,
        )
    except Exception as error:
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: configuración inválida en '{id_proyecto}': {error}"
        ) from error

    return configuracion


def _normalizar_categorias(
    id_proyecto: str,
    categorias_raw: object,
    ruta: Path,
) -> tuple[str, ...]:
    """
    Comprueba que 'categorias' es una lista no vacía de strings con patrón
    válido y sin duplicados. Devuelve una tupla en el orden declarado.
    """

    if not isinstance(categorias_raw, list) or len(categorias_raw) == 0:
        raise ConfiguracionProyectosInvalida(
            f"{ruta}: '{id_proyecto}.categorias' debe ser una lista no vacía."
        )

    vistas: set[str] = set()
    categorias_validadas: list[str] = []
    for categoria in categorias_raw:
        if not isinstance(categoria, str):
            raise ConfiguracionProyectosInvalida(
                f"{ruta}: '{id_proyecto}.categorias' contiene un elemento que "
                f"no es cadena: {categoria!r}."
            )
        if not re.match(PATRON_CATEGORIA, categoria):
            raise ConfiguracionProyectosInvalida(
                f"{ruta}: categoría inválida '{categoria}' en '{id_proyecto}'. "
                f"Debe cumplir {PATRON_CATEGORIA}."
            )
        if categoria in vistas:
            raise ConfiguracionProyectosInvalida(
                f"{ruta}: categoría duplicada '{categoria}' en '{id_proyecto}'."
            )
        vistas.add(categoria)
        categorias_validadas.append(categoria)

    return tuple(categorias_validadas)
