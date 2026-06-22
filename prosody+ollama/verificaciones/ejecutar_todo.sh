#!/usr/bin/env bash
# =============================================================================
# Orquestador de verificaciones de la pila SMA.
# =============================================================================
# Ejecuta las ocho series en orden y produce un resumen final.
#
#   A. Smoke test REST (23 pasos)         — verificaciones/A_smoke_rest.sh
#   B. Pytest del paquete del registro    — verificaciones/B_pytest_paquete/
#   C. Escenarios encadenados (httpx)     — verificaciones/C_escenarios.py
#   D. Auth XMPP con auto_register        — verificaciones/D_xmpp_auth.py
#   E. MUC join + descubrimiento          — verificaciones/E_xmpp_muc.py
#   F. Sonda LLM Ollama                   — verificaciones/F_llm_ollama.sh
#   G. Módulo examen_friendly_error       — verificaciones/G_xmpp_modulo_examen.sh
#                                           (estático: inspecciona el
#                                           contenedor; no requiere SPADE)
#   H. Modo examen en caliente  — verificaciones/H_xmpp_examen_friendly.py
#                                           (dinámico: muta config y
#                                           comprueba enriquecimiento del
#                                           error; restaura al terminar)
#
# Antes de iniciar la serie, el orquestador detecta qué contenedores
# Docker están activos y qué servidores Ollama responden. Cada serie
# tiene un requisito declarado y solo se ejecuta si su requisito está
# satisfecho; en caso contrario se marca como SKIP (no FAIL) y la
# ejecución continúa con la siguiente. Esto permite operar con uno
# solo de los contenedores activos sin que la serie "se quede colgada"
# probando cosas que no pueden funcionar.
#
# Mapa de dependencias:
#   - xmpp-registro (REST + XMPP + módulo Lua): A, C, D, E, G, H
#   - ollama (Docker o nativo): F
#   - sin dependencia de contenedor: B (pytest del paquete)
#
# Código de salida:
#   0 → ninguna serie que efectivamente se ejecutó terminó en FAIL.
#   1 → al menos una serie ejecutada falló, o ninguna pudo ejecutarse
#       porque ningún contenedor está activo.
# =============================================================================

set -uo pipefail

cd "$(dirname "$0")/.."   # raíz del repo

URL_REST="${URL_REST:-http://localhost:8020}"
URL_OLLAMA_DOCKER="${URL_OLLAMA_DOCKER:-http://localhost:11434}"
URL_OLLAMA_NATIVO="${URL_OLLAMA_NATIVO:-http://localhost:11435}"
PYTHON="${PYTHON:-python3}"

NOMBRE_CONTENEDOR_REGISTRO="${NOMBRE_CONTENEDOR_REGISTRO:-xmpp-registro-ssmmaa}"
NOMBRE_CONTENEDOR_OLLAMA="${NOMBRE_CONTENEDOR_OLLAMA:-ollama-ssmmaa}"
TIMEOUT_ALCANZABILIDAD_SEG=2

# -----------------------------------------------------------------------------
# Detección de prerrequisitos. Cada función devuelve 0 si está activo
# y 1 si no, y se invoca una sola vez al arrancar para no penalizar
# cada test con una sonda adicional.
# -----------------------------------------------------------------------------
contenedor_activo() {
    local nombre="$1"
    docker inspect -f '{{.State.Running}}' "$nombre" 2>/dev/null \
        | grep -q '^true$'
}

ollama_responde() {
    local url="$1"
    curl -fsS --max-time "$TIMEOUT_ALCANZABILIDAD_SEG" \
        "$url/api/tags" >/dev/null 2>&1
}

# listar_modelos_url <url> — Lista los modelos descargados en el
# servidor Ollama que escucha en esa URL. Devuelve una cadena con
# los nombres separados por coma y espacio, o "(ninguno)" si el
# servidor responde pero no tiene modelos.
listar_modelos_url() {
    local url="$1"
    local nombres
    nombres=$(curl -fsS --max-time "$TIMEOUT_ALCANZABILIDAD_SEG" \
        "$url/api/tags" 2>/dev/null \
        | python3 -c "
import json, sys
try:
    d = json.load(sys.stdin)
    ms = d.get('models', [])
    print(', '.join(m['name'] for m in ms))
except Exception:
    pass
" 2>/dev/null)
    if [ -z "$nombres" ]; then
        echo "(ninguno)"
    else
        echo "$nombres"
    fi
}

# Valores 1/0 para los prerrequisitos. La distinción importante
# para la serie F NO es si el contenedor Docker está activo, sino
# si **algún servidor Ollama responde** en alguno de los dos
# puertos conocidos (11434 o 11435). Esto cubre los tres escenarios
# habituales:
#   - Docker arrancado en 11434 (caso por defecto).
#   - Nativo arrancado en 11434, Docker parado (Estrategia 2 de la
#     guía Apple Silicon: el nativo ocupa el puerto Docker).
#   - Nativo arrancado en 11435, Docker en 11434 o parado
#     (Estrategia 1, la recomendada).
REGISTRO_ACTIVO=0
CONTENEDOR_OLLAMA_ACTIVO=0
OLLAMA_EN_11434=0
OLLAMA_EN_11435=0

contenedor_activo "$NOMBRE_CONTENEDOR_REGISTRO" && REGISTRO_ACTIVO=1
contenedor_activo "$NOMBRE_CONTENEDOR_OLLAMA"   && CONTENEDOR_OLLAMA_ACTIVO=1
ollama_responde   "$URL_OLLAMA_DOCKER"          && OLLAMA_EN_11434=1
ollama_responde   "$URL_OLLAMA_NATIVO"          && OLLAMA_EN_11435=1

# F basta con que al menos un puerto Ollama responda.
F_DISPONIBLE=0
if [ "$OLLAMA_EN_11434" -eq 1 ] || [ "$OLLAMA_EN_11435" -eq 1 ]; then
    F_DISPONIBLE=1
fi

mostrar_estado_prerrequisitos() {
    echo "================================================================"
    echo "  Prerrequisitos detectados"
    echo "================================================================"

    # ── Contenedor del registro XMPP/REST ──────────────────────────
    if [ "$REGISTRO_ACTIVO" -eq 1 ]; then
        printf "  [registro] [OK  ] contenedor %s activo (XMPP + REST + módulo Lua)\n" \
            "$NOMBRE_CONTENEDOR_REGISTRO"
    else
        printf "  [registro] [----] contenedor %s NO activo\n" "$NOMBRE_CONTENEDOR_REGISTRO"
        printf "             (series A, C, D, E, G, H se omitirán)\n"
    fi

    # ── Puerto 11434: Ollama (Docker o nativo en puerto Docker) ────
    if [ "$OLLAMA_EN_11434" -eq 1 ]; then
        local modelos_11434
        modelos_11434=$(listar_modelos_url "$URL_OLLAMA_DOCKER")
        if [ "$CONTENEDOR_OLLAMA_ACTIVO" -eq 1 ]; then
            printf "  [11434   ] [OK  ] Ollama Docker (contenedor %s) responde\n" \
                "$NOMBRE_CONTENEDOR_OLLAMA"
        else
            printf "  [11434   ] [OK  ] Ollama NATIVO responde (puerto Docker, contenedor parado)\n"
        fi
        printf "             modelos descargados: %s\n" "$modelos_11434"
    else
        printf "  [11434   ] [----] nadie responde en %s\n" "$URL_OLLAMA_DOCKER"
    fi

    # ── Puerto 11435: Ollama nativo en puerto alternativo ──────────
    if [ "$OLLAMA_EN_11435" -eq 1 ]; then
        local modelos_11435
        modelos_11435=$(listar_modelos_url "$URL_OLLAMA_NATIVO")
        printf "  [11435   ] [OK  ] Ollama nativo responde (puerto alternativo)\n"
        printf "             modelos descargados: %s\n" "$modelos_11435"
    else
        printf "  [11435   ] [----] Ollama nativo NO responde en %s (opcional)\n" "$URL_OLLAMA_NATIVO"
    fi

    # ── Línea-resumen: qué hará la serie F ────────────────────────
    printf "  ----------------------------------------------------------------\n"
    if [ "$F_DISPONIBLE" -eq 1 ]; then
        local puertos_activos=""
        [ "$OLLAMA_EN_11434" -eq 1 ] && puertos_activos="11434"
        [ "$OLLAMA_EN_11435" -eq 1 ] && {
            if [ -n "$puertos_activos" ]; then
                puertos_activos="$puertos_activos + 11435"
            else
                puertos_activos="11435"
            fi
        }
        printf "  → Serie F se ejecutará contra puerto(s): %s\n" "$puertos_activos"
    else
        printf "  → Serie F se OMITIRÁ (ningún Ollama responde)\n"
    fi
    echo "================================================================"
}

mostrar_estado_prerrequisitos

# Aunque no haya ningún servicio activo, la serie B (pytest del
# paquete del registro) no depende de contenedores y siempre puede
# ejecutarse: comprueba la lógica interna del paquete Python. Por
# eso no se aborta aquí; el orquestador continúa y deja que cada
# serie decida si correr o saltarse según su requisito.
if [ "$REGISTRO_ACTIVO" -eq 0 ] && [ "$F_DISPONIBLE" -eq 0 ]; then
    echo
    echo "AVISO: ningún servicio externo está activo. Solo se ejecutará"
    echo "       la serie B (pytest del paquete). Para una ejecución"
    echo "       completa: make up (o arranca solo lo que necesites con"
    echo "       make up-registro / make up-ollama)."
fi

# -----------------------------------------------------------------------------
# Tabla de series con su requisito declarado. Formato:
#   "CLAVE|NOMBRE|REQUISITO"
# donde REQUISITO es uno de: REGISTRO, F, NINGUNO.
# -----------------------------------------------------------------------------
declare -a SERIES=(
    "A|Smoke REST|REGISTRO"
    "B|Pytest paquete|NINGUNO"
    "C|Escenarios httpx|REGISTRO"
    "D|Auth XMPP|REGISTRO"
    "E|MUC|REGISTRO"
    "F|LLM Ollama|F"
    "G|Módulo examen (estático)|REGISTRO"
    "H|Modo examen (dinámico)|REGISTRO"
)
declare -A RESULTADOS

requisito_cumplido() {
    local req="$1"
    case "$req" in
        REGISTRO) [ "$REGISTRO_ACTIVO" -eq 1 ] ;;
        F)        [ "$F_DISPONIBLE"    -eq 1 ] ;;
        NINGUNO)  return 0 ;;
        *)        return 1 ;;
    esac
}

razon_skip() {
    local req="$1"
    case "$req" in
        REGISTRO) echo "contenedor $NOMBRE_CONTENEDOR_REGISTRO no activo" ;;
        F)        echo "ningún servidor Ollama responde (Docker $URL_OLLAMA_DOCKER ni nativo $URL_OLLAMA_NATIVO)" ;;
        *)        echo "requisito '$req' no cumplido" ;;
    esac
}

ejecutar_o_saltar() {
    local clave="$1"
    local nombre="$2"
    local req="$3"
    shift 3
    echo
    echo "================================================================"
    echo "  $clave — $nombre"
    echo "================================================================"
    if ! requisito_cumplido "$req"; then
        echo "  [SKIP] $(razon_skip "$req")"
        RESULTADOS[$clave]="SKIP"
        return
    fi
    if "$@"; then
        RESULTADOS[$clave]="OK"
    else
        RESULTADOS[$clave]="FAIL"
    fi
}

ejecutar_o_saltar "A" "Smoke REST"      "REGISTRO" bash verificaciones/A_smoke_rest.sh "$URL_REST"
ejecutar_o_saltar "B" "Pytest paquete"  "NINGUNO"  $PYTHON -m pytest -q
ejecutar_o_saltar "C" "Escenarios"      "REGISTRO" $PYTHON verificaciones/C_escenarios.py "$URL_REST"
ejecutar_o_saltar "D" "Auth XMPP"       "REGISTRO" $PYTHON verificaciones/D_xmpp_auth.py
ejecutar_o_saltar "E" "MUC"             "REGISTRO" $PYTHON verificaciones/E_xmpp_muc.py
ejecutar_o_saltar "F" "LLM Ollama"      "F"        bash verificaciones/F_llm_ollama.sh
ejecutar_o_saltar "G" "Módulo examen"   "REGISTRO" bash verificaciones/G_xmpp_modulo_examen.sh
ejecutar_o_saltar "H" "Modo examen"     "REGISTRO" $PYTHON verificaciones/H_xmpp_examen_friendly.py

# -----------------------------------------------------------------------------
# Resumen y código de salida.
# -----------------------------------------------------------------------------
echo
echo "================================================================"
echo "  RESUMEN"
echo "================================================================"
SUMA_OK=0
SUMA_FAIL=0
SUMA_SKIP=0
for entrada in "${SERIES[@]}"; do
    IFS='|' read -r clave nombre _req <<< "$entrada"
    estado="${RESULTADOS[$clave]:-?}"
    printf "  %s  %-26s  %s\n" "$clave" "$nombre" "$estado"
    case "$estado" in
        OK)   SUMA_OK=$((SUMA_OK   + 1)) ;;
        FAIL) SUMA_FAIL=$((SUMA_FAIL + 1)) ;;
        SKIP) SUMA_SKIP=$((SUMA_SKIP + 1)) ;;
    esac
done
echo "----------------------------------------------------------------"
printf "  Totales:  OK=%d  FAIL=%d  SKIP=%d\n" "$SUMA_OK" "$SUMA_FAIL" "$SUMA_SKIP"
echo "================================================================"

# El test siempre devuelve un resultado claro. El código de salida
# solo refleja si alguna serie **ejecutada** terminó en FAIL: los
# SKIP no son fallos, son tests que no aplican en este momento.
#   exit 0 → todas las series ejecutadas pasaron (puede haber SKIP).
#   exit 1 → al menos una serie ejecutada terminó en FAIL.
if [ "$SUMA_FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
