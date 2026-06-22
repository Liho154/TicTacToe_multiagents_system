# -*- coding: utf-8 -*-
"""
Fixtures compartidas por la suite del registro.

Las fixtures construyen un proyectos.yaml temporal con dos proyectos
(`villa-olivar` y `tic-tac-toe`) para que las pruebas multi-proyecto
puedan validar aislamiento entre proyectos sin depender del fichero real.
"""

from pathlib import Path

import pytest


CONTENIDO_PROYECTOS_VALIDO: str = """
proyectos:
  villa-olivar:
    descripcion: "Sistema multiagente de respuesta a emergencias"
    categorias:
      - centralita
      - bomberos
      - sanitario
      - policia
      - municipal
    categoria_obligatoria: centralita

  tic-tac-toe:
    descripcion: "Sistema multiagente para jugar al 3 en raya"
    categorias:
      - arbitro
      - jugador_x
      - jugador_o
    categoria_obligatoria: arbitro
"""


@pytest.fixture
def ruta_proyectos_valida(tmp_path: Path) -> Path:
    """Crea un proyectos.yaml temporal válido y devuelve su ruta."""
    ruta = tmp_path / "proyectos.yaml"
    ruta.write_text(CONTENIDO_PROYECTOS_VALIDO, encoding="utf-8")
    return ruta


def fabricar_proyectos_yaml(directorio: Path, contenido: str) -> Path:
    """
    Crea un proyectos.yaml con el contenido indicado en `directorio` y
    devuelve la ruta. Utilidad para tests que prueban variantes inválidas.
    """
    ruta = directorio / "proyectos.yaml"
    ruta.write_text(contenido, encoding="utf-8")
    return ruta
