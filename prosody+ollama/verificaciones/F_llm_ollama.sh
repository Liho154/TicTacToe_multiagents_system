#!/usr/bin/env bash
# =============================================================================
# Verificación F — sonda al servidor LLM (Ollama).
# =============================================================================
# Itera sobre los dos servidores Ollama conocidos por el proyecto y,
# para cada uno, descubre **los modelos realmente descargados** (no
# se presupone ningún modelo concreto) y aplica a cada modelo el mismo
# protocolo de verificación funcional.
#
#   - Docker: el contenedor `ollama` de la pila Docker, publicado en
#     `http://localhost:11434`.
#   - Nativo: el servidor opcional descrito en
#     `doc/instalacion_ollama_nativo_apple_silicon.md`, en
#     `http://localhost:11435`.
#
# Para cada modelo descubierto en un servidor accesible:
#   1. /api/generate produce texto no vacío.
#   2. /api/chat con definición de herramienta:
#         - OK     → el modelo emite `message.tool_calls` con el
#                    nombre esperado.
#         - WARN   → o bien Ollama rechaza con `does not support
#                    tools`, o bien el modelo declara compatibilidad pero
#                    responde con texto sin invocar la herramienta.
#                    Apto para proyectos sin FunctionTool; no apto
#                    para el Guión 9 del Nivel 3.
#
# Si un servidor no responde, se emite [SKIP] de servidor y la
# prueba continúa con el siguiente. Si responde pero no tiene
# modelos descargados, también se emite [SKIP] indicando el caso.
# La serie se considera superada cuando no hay FAIL entre los
# modelos verificados; los WARN no rompen la serie (informativo).
#
# Variables de entorno relevantes:
#   URL_DOCKER, URL_NATIVO      — URL de cada servidor (con
#                                 valores por defecto razonables).
#   MODELO_DOCKER, MODELO_NATIVO — Filtro opcional. Si se define,
#                                 SOLO se prueba ese modelo en ese
#                                 servidor (y se considera FAIL si
#                                 no está descargado). Acepta una
#                                 lista separada por espacios para
#                                 probar varios concretos.
#   URL, MODELO                 — Compatibilidad hacia atrás: se
#                                 tratan como alias de URL_DOCKER y
#                                 MODELO_DOCKER respectivamente.

set -uo pipefail

# -----------------------------------------------------------------------------
# Configuración por servidor.
# -----------------------------------------------------------------------------
URL_DOCKER="${URL_DOCKER:-${URL:-http://localhost:11434}}"
URL_NATIVO="${URL_NATIVO:-http://localhost:11435}"
# Filtro de modelos: vacío significa "todos los descargados".
MODELO_DOCKER="${MODELO_DOCKER:-${MODELO:-}}"
MODELO_NATIVO="${MODELO_NATIVO:-}"
PROMPT="${PROMPT:-Di hola en español en una sola frase corta.}"

MARCA_SIN_TOOLS="does not support tools"
NOMBRE_TOOL="obtener_hora_actual"
TIMEOUT_ALCANZABILIDAD_SEG=2

# No se acota `num_predict` por sonda. Razón: la Modelfile actual de
# qwen3:4b (Ollama 0.23.2) abre un bloque <think>...</think> **al
# inicio del turno del asistente de forma incondicional**, sin
# atender al parámetro `think`. Si se limita `num_predict`, el
# modelo agota el presupuesto dentro del razonamiento y la respuesta
# visible llega vacía — con un FAIL espurio en la verificación
# aunque el servidor esté sano. Se deja el valor por defecto
# (sin límite, hasta token de fin de turno) y se confía en el
# `OLLAMA_KEEP_ALIVE=24h` del contenedor para no pagar el coste
# de recarga del modelo entre sondas.

# Nombre del contenedor Docker que sirve Ollama. Se usa para
# distinguir, ante un puerto 11434 ocupado, si quien responde es
# el contenedor (etiqueta "Docker") o un proceso nativo que ha
# tomado el puerto Docker porque el contenedor está parado
# (etiqueta "Nativo en puerto Docker"). Sobrescribible para
# entornos con otro nombre.
NOMBRE_CONTENEDOR_OLLAMA="${NOMBRE_CONTENEDOR_OLLAMA:-ollama-ssmmaa}"

# -----------------------------------------------------------------------------
# Detección dinámica de la etiqueta del puerto 11434. Si el
# contenedor Ollama Docker está activo, el puerto 11434 es suyo.
# Si no, pero el puerto responde, quien atiende es un proceso
# nativo que ha tomado el puerto Docker (configuración descrita
# en la "Estrategia 2" del documento de instalación nativa).
# -----------------------------------------------------------------------------
etiqueta_para_puerto_docker() {
    local estado
    estado=$(docker inspect -f '{{.State.Running}}' \
        "$NOMBRE_CONTENEDOR_OLLAMA" 2>/dev/null || echo "ausente")
    if [ "$estado" = "true" ]; then
        echo "Docker"
    else
        echo "Nativo (en puerto Docker)"
    fi
}

# -----------------------------------------------------------------------------
# Contadores globales para el resumen final.
# -----------------------------------------------------------------------------
TOTAL_MODELOS_PROBADOS=0
TOTAL_MODELOS_OK=0
TOTAL_MODELOS_WARN=0
TOTAL_MODELOS_FAIL=0
SERVIDORES_ACCESIBLES=0
SERVIDORES_SALTADOS=0

# -----------------------------------------------------------------------------
# Función verificar_modelo: aplica el protocolo (generación +
# tool calling) sobre un modelo concreto de un servidor concreto.
# Devuelve 0 si la generación pasa (independientemente del WARN de
# tool calling) y 1 si la generación falla.
# -----------------------------------------------------------------------------
verificar_modelo() {
    local etiqueta="$1"
    local url="$2"
    local modelo="$3"

    printf "  ┌─ modelo: %s\n" "$modelo"
    TOTAL_MODELOS_PROBADOS=$((TOTAL_MODELOS_PROBADOS + 1))

    # Se incluye `think: false` dentro de `options` por compatibilidad
    # con versiones de Ollama o *Modelfile* que sí honren el toggle.
    # En la versión actual de Ollama 0.23.2 con la familia Qwen3, el
    # parámetro **no inhibe** el razonamiento (la plantilla del modelo
    # abre `<think>` incondicionalmente; el campo solo decide si los
    # tokens salen separados en `thinking` o inlineados en `response`).
    # Para modelos sin razonamiento, el campo es ignorado, así que es
    # seguro pasarlo siempre.

    # Generación: respuesta no vacía a /api/generate.
    local respuesta
    respuesta=$(MODELO_LOCAL="$modelo" PROMPT_LOCAL="$PROMPT" \
        python3 -c "
import json, os
payload = {
    'model': os.environ['MODELO_LOCAL'],
    'prompt': os.environ['PROMPT_LOCAL'],
    'stream': False,
    'options': {'think': False},
}
print(json.dumps(payload))
" | curl -sS -X POST "$url/api/generate" \
        -H 'Content-Type: application/json' \
        -d @- \
        | python3 -c "import sys, json; d=json.load(sys.stdin); print(d.get('response','').strip())")

    if [ -z "$respuesta" ]; then
        printf "  │  [FAIL] generación devolvió respuesta vacía\n"
        printf "  └──\n"
        TOTAL_MODELOS_FAIL=$((TOTAL_MODELOS_FAIL + 1))
        return 1
    fi
    printf "  │  [OK  ] generación: \"%s\"\n" "$respuesta"

    # Tool calling (informativo). Se replica `think: false` en
    # options por la misma razón de compatibilidad descrita arriba
    # (no inhibe el razonamiento en la versión actual de Qwen3).
    local tools_json payload_tools respuesta_tools veredicto
    tools_json="[{\"type\":\"function\",\"function\":{\"name\":\"$NOMBRE_TOOL\",\"description\":\"Devuelve la hora actual del servidor en formato ISO.\",\"parameters\":{\"type\":\"object\",\"properties\":{},\"required\":[]}}}]"

    payload_tools=$(MODELO_LOCAL="$modelo" TOOLS_JSON="$tools_json" \
        python3 -c "
import json, os
payload = {
    'model': os.environ['MODELO_LOCAL'],
    'messages': [{'role': 'user', 'content': '¿Qué hora es ahora mismo? Usa las herramientas disponibles si las necesitas.'}],
    'tools': json.loads(os.environ['TOOLS_JSON']),
    'stream': False,
    'options': {'temperature': 0, 'think': False},
}
print(json.dumps(payload))
")

    respuesta_tools=$(curl -sS -X POST "$url/api/chat" \
        -H 'Content-Type: application/json' \
        -d "$payload_tools" 2>&1) || respuesta_tools="$respuesta_tools"

    veredicto=$(MARCA_SIN_TOOLS="$MARCA_SIN_TOOLS" NOMBRE_TOOL="$NOMBRE_TOOL" \
        RESPUESTA_TOOLS="$respuesta_tools" python3 <<'PY'
import json, os

respuesta = os.environ['RESPUESTA_TOOLS']
marca_sin_tools = os.environ['MARCA_SIN_TOOLS']
nombre_tool = os.environ['NOMBRE_TOOL']

if marca_sin_tools in respuesta:
    veredicto = 'NO_DECLARA'
else:
    try:
        datos = json.loads(respuesta)
        tool_calls = datos.get('message', {}).get('tool_calls', []) or []
        nombres = [
            tc.get('function', {}).get('name', '')
            for tc in tool_calls
        ]
        veredicto = 'OK' if nombre_tool in nombres else 'NO_INVOCA'
    except (ValueError, AttributeError):
        veredicto = 'NO_INVOCA'

print(veredicto)
PY
)

    if [ "$veredicto" = "OK" ]; then
        printf "  │  [OK  ] tool calling verificado (invocó '%s')\n" "$NOMBRE_TOOL"
        TOTAL_MODELOS_OK=$((TOTAL_MODELOS_OK + 1))
    elif [ "$veredicto" = "NO_DECLARA" ]; then
        printf "  │  [WARN] tool calling: el Modelfile NO declara herramientas\n"
        printf "  │         No apto para el Guión 9 del Nivel 3 (ADK + FunctionTool).\n"
        TOTAL_MODELOS_WARN=$((TOTAL_MODELOS_WARN + 1))
    else
        printf "  │  [WARN] tool calling: declara herramientas pero NO invoca\n"
        printf "  │         El modelo responde con texto en lugar de emitir 'tool_calls'.\n"
        printf "  │         No fiable para el Guión 9 del Nivel 3 (ADK + FunctionTool).\n"
        TOTAL_MODELOS_WARN=$((TOTAL_MODELOS_WARN + 1))
    fi
    printf "  └──\n"
    return 0
}

# -----------------------------------------------------------------------------
# Función probar_servidor: descubre los modelos descargados en un
# servidor y aplica verificar_modelo a cada uno. Si el servidor no
# responde, devuelve 2 (SKIP). Si responde pero está vacío, también
# 2 (SKIP) — un servidor sin modelos es informativo, no un fallo.
# -----------------------------------------------------------------------------
probar_servidor() {
    local etiqueta="$1"
    local url="$2"
    local filtro="$3"   # cadena vacía = probar todos los descargados

    echo
    echo "--- $etiqueta ($url) ---"

    # Sonda de alcanzabilidad con timeout corto.
    if ! curl -fsS --max-time "$TIMEOUT_ALCANZABILIDAD_SEG" \
            "$url/api/tags" >/dev/null 2>&1; then
        echo "  [SKIP] $url no responde (servidor no arrancado)"
        SERVIDORES_SALTADOS=$((SERVIDORES_SALTADOS + 1))
        return 2
    fi
    echo "  [OK  ] /api/tags responde"
    SERVIDORES_ACCESIBLES=$((SERVIDORES_ACCESIBLES + 1))

    # Descubrir los modelos descargados en este servidor.
    local modelos_descargados
    modelos_descargados=$(curl -fsS "$url/api/tags" | python3 -c "
import json, sys
for m in json.load(sys.stdin).get('models', []):
    print(m['name'])
")

    if [ -z "$modelos_descargados" ]; then
        echo "  [SKIP] servidor activo pero SIN modelos descargados"
        if [ "$etiqueta" = "Docker" ]; then
            echo "         Para descargar el modelo por defecto: make pull-modelo"
        else
            echo "         Para descargar uno: OLLAMA_HOST=${url#http://} ollama pull <modelo>"
        fi
        return 2
    fi

    # Decidir qué modelos probar.
    local modelos_a_probar
    if [ -n "$filtro" ]; then
        # Filtro explícito: el usuario nombra los modelos que quiere
        # probar. Comprobamos uno por uno que estén descargados.
        modelos_a_probar=""
        local todos_presentes=1
        for solicitado in $filtro; do
            if echo "$modelos_descargados" | grep -qx "$solicitado"; then
                modelos_a_probar="$modelos_a_probar $solicitado"
            else
                echo "  [FAIL] modelo solicitado '$solicitado' NO está descargado"
                TOTAL_MODELOS_PROBADOS=$((TOTAL_MODELOS_PROBADOS + 1))
                TOTAL_MODELOS_FAIL=$((TOTAL_MODELOS_FAIL + 1))
                todos_presentes=0
            fi
        done
        if [ -z "$modelos_a_probar" ]; then
            return 1
        fi
    else
        # Sin filtro: probar todos los descargados.
        modelos_a_probar="$modelos_descargados"
        local cuantos
        cuantos=$(echo "$modelos_descargados" | wc -l | tr -d ' ')
        echo "  [INFO] $cuantos modelo(s) descargado(s) — probando todos"
    fi

    # Recorrer y verificar cada modelo seleccionado.
    local rc_servidor=0
    for modelo in $modelos_a_probar; do
        verificar_modelo "$etiqueta" "$url" "$modelo" || rc_servidor=1
    done

    return $rc_servidor
}

# -----------------------------------------------------------------------------
# Recorrido de los dos servidores.
# -----------------------------------------------------------------------------
echo "=== Verificación F — Ollama LLM (autodetección de servidores y modelos) ==="

ETIQUETA_PUERTO_DOCKER=$(etiqueta_para_puerto_docker)
probar_servidor "$ETIQUETA_PUERTO_DOCKER" "$URL_DOCKER" "$MODELO_DOCKER"
probar_servidor "Nativo (puerto alternativo)" "$URL_NATIVO" "$MODELO_NATIVO"

echo
echo "=== F — Resumen ==="
printf "  Servidores: %d accesibles, %d saltados\n" \
    "$SERVIDORES_ACCESIBLES" "$SERVIDORES_SALTADOS"
printf "  Modelos:    %d probados (OK=%d, WARN=%d, FAIL=%d)\n" \
    "$TOTAL_MODELOS_PROBADOS" "$TOTAL_MODELOS_OK" \
    "$TOTAL_MODELOS_WARN" "$TOTAL_MODELOS_FAIL"

# Criterio de salida:
#   - exit 1 si algún modelo terminó en FAIL (generación rota o
#     modelo solicitado por filtro que no está descargado).
#   - exit 1 si ningún servidor respondió en absoluto.
#   - exit 0 en el resto de casos (incluido "todos los servidores
#     accesibles pero sin modelos descargados": no es un fallo, es
#     un estado del entorno que el alumnado puede arreglar).
if [ "$TOTAL_MODELOS_FAIL" -gt 0 ]; then
    echo "=== F: FAIL ($TOTAL_MODELOS_FAIL modelo(s) con fallo) ==="
    exit 1
fi
if [ "$SERVIDORES_ACCESIBLES" -eq 0 ]; then
    echo "=== F: FAIL (ningún servidor Ollama responde — revisar 'make up' o el nativo) ==="
    exit 1
fi
echo "=== F: OK ==="
exit 0
