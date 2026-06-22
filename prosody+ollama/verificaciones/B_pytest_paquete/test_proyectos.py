# -*- coding: utf-8 -*-
"""Tests sobre la carga y validación de proyectos.yaml."""

from pathlib import Path

import pytest

from registro.proyectos import (
    ConfiguracionProyectosInvalida,
    cargar_proyectos,
)
from .conftest import fabricar_proyectos_yaml


def test_carga_proyectos_validos_devuelve_dos_entradas(ruta_proyectos_valida: Path) -> None:
    """Un YAML bien formado con dos proyectos se carga sin errores."""
    proyectos = cargar_proyectos(str(ruta_proyectos_valida))
    assert set(proyectos.keys()) == {"villa-olivar", "tic-tac-toe"}
    assert proyectos["villa-olivar"].categoria_obligatoria == "centralita"
    assert proyectos["villa-olivar"].categorias[0] == "centralita"
    assert "jugador_x" in proyectos["tic-tac-toe"].categorias


def test_fichero_inexistente_lanza_excepcion(tmp_path: Path) -> None:
    """Si la ruta no apunta a un fichero, fail-fast con mensaje claro."""
    ruta_inexistente = tmp_path / "no-existe.yaml"
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta_inexistente))
    assert "no existe" in str(info.value).lower()


def test_yaml_mal_formado_lanza_excepcion(tmp_path: Path) -> None:
    """Un YAML sintácticamente inválido se diagnostica como tal."""
    contenido = "proyectos: {villa-olivar: {categorias: [centralita,"
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida):
        cargar_proyectos(str(ruta))


def test_proyectos_clave_ausente_lanza(tmp_path: Path) -> None:
    """El YAML de raíz debe contener la clave 'proyectos'."""
    ruta = fabricar_proyectos_yaml(tmp_path, "otra_clave: {}\n")
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta))
    assert "proyectos" in str(info.value)


def test_proyectos_vacio_lanza(tmp_path: Path) -> None:
    """No se admite un catálogo vacío."""
    ruta = fabricar_proyectos_yaml(tmp_path, "proyectos: {}\n")
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta))
    assert "vacío" in str(info.value).lower() or "vacio" in str(info.value).lower()


def test_id_proyecto_invalido_lanza(tmp_path: Path) -> None:
    """Identificadores que no cumplen el patrón se rechazan."""
    contenido = """
proyectos:
  Proyecto-Mayuscula:
    descripcion: "id con mayúscula"
    categorias: [bomberos]
"""
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta))
    assert "patrón" in str(info.value).lower() or "patron" in str(info.value).lower()


def test_categoria_obligatoria_fuera_de_catalogo_lanza(tmp_path: Path) -> None:
    """categoria_obligatoria debe pertenecer a 'categorias'."""
    contenido = """
proyectos:
  villa-olivar:
    descripcion: "ok"
    categorias: [centralita, bomberos]
    categoria_obligatoria: policia
"""
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta))
    assert "categoria_obligatoria" in str(info.value)


def test_categoria_duplicada_lanza(tmp_path: Path) -> None:
    """No se admiten categorías repetidas en el mismo proyecto."""
    contenido = """
proyectos:
  villa-olivar:
    descripcion: "ok"
    categorias: [bomberos, bomberos]
"""
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida) as info:
        cargar_proyectos(str(ruta))
    assert "duplicada" in str(info.value).lower()


def test_categoria_con_caracteres_invalidos_lanza(tmp_path: Path) -> None:
    """Categorías con espacios o tildes se rechazan."""
    contenido = """
proyectos:
  villa-olivar:
    descripcion: "ok"
    categorias: ["categoria con espacio"]
"""
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida):
        cargar_proyectos(str(ruta))


def test_categorias_vacias_lanza(tmp_path: Path) -> None:
    """La lista de categorías no puede estar vacía."""
    contenido = """
proyectos:
  villa-olivar:
    descripcion: "ok"
    categorias: []
"""
    ruta = fabricar_proyectos_yaml(tmp_path, contenido)
    with pytest.raises(ConfiguracionProyectosInvalida):
        cargar_proyectos(str(ruta))
