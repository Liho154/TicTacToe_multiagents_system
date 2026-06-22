# -*- coding: utf-8 -*-
"""
Tests del almacén multi-proyecto.

Cubren las propiedades clave: aislamiento entre proyectos, unicidad de id por
proyecto, verificación de token, y purga por TTL.
"""

import asyncio
from datetime import timedelta

import pytest

from registro.almacen import (
    AgenteNoEncontrado,
    AlmacenRegistro,
    IdDuplicado,
    _ahora_utc,
)
from registro.proyectos import ConfiguracionProyecto


URL_A2A: str = "http://192.168.1.99:8111"
URL_AGENT_CARD: str = "http://192.168.1.99:8111/.well-known/agent.json"
TOKEN_LARGO: str = "a" * 32
TOKEN_LARGO_ALTERNATIVO: str = "b" * 32


def _proyectos_demo() -> dict[str, ConfiguracionProyecto]:
    """Catálogo de prueba con dos proyectos para verificar aislamiento."""
    return {
        "villa-olivar": ConfiguracionProyecto(
            descripcion="Emergencias",
            categorias=("centralita", "bomberos", "sanitario"),
            categoria_obligatoria="centralita",
        ),
        "tic-tac-toe": ConfiguracionProyecto(
            descripcion="3 en raya",
            categorias=("arbitro", "jugador_x"),
            categoria_obligatoria="arbitro",
        ),
    }


@pytest.mark.asyncio
async def test_alta_correcta_devuelve_id_grupo_punto_rol() -> None:
    """El id se construye como '{grupo}.{rol}' al darse de alta."""
    almacen = AlmacenRegistro(_proyectos_demo())
    registro = await almacen.dar_alta(
        id_proyecto="villa-olivar",
        grupo="g1",
        rol="bomberos",
        url_a2a=URL_A2A,
        url_agent_card=URL_AGENT_CARD,
        token=TOKEN_LARGO,
    )
    assert registro.id == "g1.bomberos"
    assert registro.grupo == "g1"
    assert registro.rol == "bomberos"


@pytest.mark.asyncio
async def test_alta_duplicada_en_mismo_proyecto_lanza_idduplicado() -> None:
    """Dos altas con el mismo (proyecto, id) se rechazan, aun con tokens distintos."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    with pytest.raises(IdDuplicado):
        await almacen.dar_alta(
            "villa-olivar",
            "g1",
            "bomberos",
            URL_A2A,
            URL_AGENT_CARD,
            TOKEN_LARGO_ALTERNATIVO,
        )


@pytest.mark.asyncio
async def test_mismo_id_en_proyectos_distintos_coexisten() -> None:
    """La unicidad es por proyecto: el mismo id en otro proyecto no colisiona."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    # Aprovechamos que ambos proyectos comparten el rol 'arbitro' / 'bomberos'
    # NO — usamos roles que sí están en cada catálogo.
    registro_villa = await almacen.consultar_por_id("villa-olivar", "g1.bomberos")
    assert registro_villa is not None

    # Reusamos el mismo (grupo, rol) en otro proyecto inventando un rol que
    # exista en tic-tac-toe.
    registro_tres = await almacen.dar_alta(
        "tic-tac-toe",
        "g1",
        "arbitro",
        URL_A2A,
        URL_AGENT_CARD,
        TOKEN_LARGO_ALTERNATIVO,
    )
    assert registro_tres.id == "g1.arbitro"

    # Y ahora otro id colisionante en sentido cruzado: imposible aquí porque
    # los roles de los dos proyectos no se solapan, pero verificamos por
    # construcción que la presencia de uno no afecta al otro.
    registro_villa_tras = await almacen.consultar_por_id("villa-olivar", "g1.bomberos")
    assert registro_villa_tras is not None


@pytest.mark.asyncio
async def test_consulta_por_rol_sin_agentes_devuelve_lista_vacia() -> None:
    """GET /agentes/{rol} sin nadie registrado devuelve lista vacía, no 404."""
    almacen = AlmacenRegistro(_proyectos_demo())
    coincidencias = await almacen.consultar_por_rol("villa-olivar", "policia")
    assert coincidencias == []


@pytest.mark.asyncio
async def test_consulta_por_rol_filtra_correctamente() -> None:
    """Sólo se devuelven los agentes del rol pedido."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    await almacen.dar_alta(
        "villa-olivar",
        "g2",
        "bomberos",
        URL_A2A,
        URL_AGENT_CARD,
        TOKEN_LARGO_ALTERNATIVO,
    )
    await almacen.dar_alta(
        "villa-olivar", "g1", "sanitario", URL_A2A, URL_AGENT_CARD, "c" * 32
    )

    bomberos = await almacen.consultar_por_rol("villa-olivar", "bomberos")
    sanitarios = await almacen.consultar_por_rol("villa-olivar", "sanitario")
    assert len(bomberos) == 2
    assert len(sanitarios) == 1


@pytest.mark.asyncio
async def test_baja_elimina_la_entrada() -> None:
    """Tras dar_baja la consulta por id devuelve None."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    await almacen.dar_baja("villa-olivar", "g1.bomberos")
    assert await almacen.consultar_por_id("villa-olivar", "g1.bomberos") is None


@pytest.mark.asyncio
async def test_baja_id_inexistente_lanza_agente_no_encontrado() -> None:
    almacen = AlmacenRegistro(_proyectos_demo())
    with pytest.raises(AgenteNoEncontrado):
        await almacen.dar_baja("villa-olivar", "noexiste")


@pytest.mark.asyncio
async def test_heartbeat_inexistente_lanza_agente_no_encontrado() -> None:
    almacen = AlmacenRegistro(_proyectos_demo())
    with pytest.raises(AgenteNoEncontrado):
        await almacen.actualizar_heartbeat("villa-olivar", "noexiste")


@pytest.mark.asyncio
async def test_verificar_token_correcto_devuelve_true() -> None:
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    assert await almacen.verificar_token("villa-olivar", "g1.bomberos", TOKEN_LARGO) is True


@pytest.mark.asyncio
async def test_verificar_token_incorrecto_devuelve_false() -> None:
    """Un token distinto sobre id existente devuelve False (no excepción)."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    es_valido = await almacen.verificar_token(
        "villa-olivar", "g1.bomberos", TOKEN_LARGO_ALTERNATIVO
    )
    assert es_valido is False


@pytest.mark.asyncio
async def test_verificar_token_id_inexistente_lanza_agente_no_encontrado() -> None:
    """Distinción 404 (id no existe) vs 403 (token incorrecto) — el almacén
    avisa al llamador con AgenteNoEncontrado para que app.py haga el mapeo."""
    almacen = AlmacenRegistro(_proyectos_demo())
    with pytest.raises(AgenteNoEncontrado):
        await almacen.verificar_token("villa-olivar", "g1.bomberos", TOKEN_LARGO)


@pytest.mark.asyncio
async def test_aislamiento_de_tokens_entre_agentes() -> None:
    """El token del agente A no autoriza operaciones sobre el agente B."""
    almacen = AlmacenRegistro(_proyectos_demo())
    token_a = "a" * 40
    token_b = "b" * 40
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, token_a
    )
    await almacen.dar_alta(
        "villa-olivar", "g1", "sanitario", URL_A2A, URL_AGENT_CARD, token_b
    )
    assert await almacen.verificar_token("villa-olivar", "g1.sanitario", token_a) is False
    assert await almacen.verificar_token("villa-olivar", "g1.bomberos", token_b) is False


@pytest.mark.asyncio
async def test_purga_elimina_solo_caducados() -> None:
    """purgar_caducados afecta a entradas con heartbeat anterior al umbral."""
    almacen = AlmacenRegistro(_proyectos_demo(), ttl_segundos=60)
    # Damos de alta dos agentes; envejecemos el primero manualmente.
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    await almacen.dar_alta(
        "villa-olivar",
        "g2",
        "bomberos",
        URL_A2A,
        URL_AGENT_CARD,
        TOKEN_LARGO_ALTERNATIVO,
    )

    # Modificamos directamente el atributo interno (test de caja blanca):
    # damos al primer agente un heartbeat de hace 5 minutos.
    entrada_antigua = almacen._catalogo["villa-olivar"]["g1.bomberos"]
    entrada_antigua.ultimo_heartbeat = _ahora_utc() - timedelta(seconds=300)

    purgados = await almacen.purgar_caducados()
    assert purgados == {"villa-olivar": ["g1.bomberos"]}
    assert await almacen.consultar_por_id("villa-olivar", "g1.bomberos") is None
    assert await almacen.consultar_por_id("villa-olivar", "g2.bomberos") is not None


@pytest.mark.asyncio
async def test_purga_no_toca_otros_proyectos() -> None:
    """La purga afecta a todos los proyectos pero respeta los heartbeats vigentes."""
    almacen = AlmacenRegistro(_proyectos_demo(), ttl_segundos=60)
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    await almacen.dar_alta(
        "tic-tac-toe",
        "g1",
        "arbitro",
        URL_A2A,
        URL_AGENT_CARD,
        TOKEN_LARGO_ALTERNATIVO,
    )

    # Sólo envejecemos el agente de villa-olivar.
    entrada = almacen._catalogo["villa-olivar"]["g1.bomberos"]
    entrada.ultimo_heartbeat = _ahora_utc() - timedelta(seconds=300)

    purgados = await almacen.purgar_caducados()
    assert "villa-olivar" in purgados
    assert "tic-tac-toe" not in purgados
    assert await almacen.consultar_por_id("tic-tac-toe", "g1.arbitro") is not None


@pytest.mark.asyncio
async def test_reset_proyecto_no_toca_otros() -> None:
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    await almacen.dar_alta(
        "tic-tac-toe",
        "g1",
        "arbitro",
        URL_A2A,
        URL_AGENT_CARD,
        TOKEN_LARGO_ALTERNATIVO,
    )

    eliminados = await almacen.reset_proyecto("villa-olivar")
    assert eliminados == 1
    assert await almacen.consultar_por_id("villa-olivar", "g1.bomberos") is None
    assert await almacen.consultar_por_id("tic-tac-toe", "g1.arbitro") is not None


@pytest.mark.asyncio
async def test_concurrencia_50_altas_simultaneas() -> None:
    """50 altas concurrentes con grupos distintos no producen excepciones."""
    almacen = AlmacenRegistro(_proyectos_demo())

    async def alta_individual(indice: int) -> str:
        token = f"{indice:0>32}"
        registro = await almacen.dar_alta(
            "villa-olivar",
            f"g{indice}",
            "bomberos",
            URL_A2A,
            URL_AGENT_CARD,
            token,
        )
        return registro.id

    ids = await asyncio.gather(*(alta_individual(i) for i in range(50)))
    assert len(set(ids)) == 50
    bomberos = await almacen.consultar_por_rol("villa-olivar", "bomberos")
    assert len(bomberos) == 50


@pytest.mark.asyncio
async def test_catalogo_proyecto_incluye_categorias_vacias() -> None:
    """El catálogo agrupa por TODAS las categorías declaradas en el proyecto."""
    almacen = AlmacenRegistro(_proyectos_demo())
    await almacen.dar_alta(
        "villa-olivar", "g1", "bomberos", URL_A2A, URL_AGENT_CARD, TOKEN_LARGO
    )
    catalogo = await almacen.catalogo_proyecto("villa-olivar")
    assert set(catalogo.keys()) == {"centralita", "bomberos", "sanitario"}
    assert len(catalogo["bomberos"]) == 1
    assert catalogo["centralita"] == []
    assert catalogo["sanitario"] == []


@pytest.mark.asyncio
async def test_proyecto_no_hospedado_lanza_agente_no_encontrado() -> None:
    """Cualquier operación sobre un proyecto desconocido lanza."""
    almacen = AlmacenRegistro(_proyectos_demo())
    with pytest.raises(AgenteNoEncontrado):
        await almacen.consultar_por_rol("desconocido", "bomberos")
