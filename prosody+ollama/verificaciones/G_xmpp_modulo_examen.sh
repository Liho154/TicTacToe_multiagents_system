#!/usr/bin/env bash
# =============================================================================
# Verificación G — módulo Lua 'examen_friendly_error' y multi-admin Prosody.
# =============================================================================
# Comprueba la integración del módulo personalizado del modo examen
# en la imagen unificada ssmmaa/xmpp-registro:0.1. Esta serie NO requiere
# SPADE: solo inspecciona el contenedor y los logs de Prosody, así que
# puede ejecutarse en cualquier máquina con Docker, incluso sin entorno
# Python preparado para los tests D y E.
#
# Pasos:
#   1. El contenedor 'xmpp-registro-ssmmaa' está corriendo.
#   2. El fichero 'mod_examen_friendly_error.lua' está montado en
#      /etc/prosody/modules-extra/ dentro del contenedor.
#   3. La directiva 'plugin_paths' del prosody.cfg.lua activo apunta a
#      /etc/prosody/modules-extra.
#   4. Prosody cargó el módulo al arrancar (mensaje informativo en los
#      logs). El módulo se registra con la marca:
#        "Modulo examen_friendly_error cargado"
#   5. Los dos JIDs admin del catálogo unificado
#      ('supervisor@localhost' y 'profesor_emergencias@localhost')
#      están declarados en la sección 'admins' de prosody.cfg.lua.
#
# Salida no cero si falla cualquiera de los cinco pasos. La salida es
# autoexplicativa para que el alumno sepa qué reparar (típicamente, un
# `make restart` tras editar prosody.cfg.lua o el fichero del módulo).
# =============================================================================

set -uo pipefail

CONTENEDOR="${CONTENEDOR_XMPP:-xmpp-registro-ssmmaa}"
RUTA_MODULO="/etc/prosody/modules-extra/mod_examen_friendly_error.lua"
RUTA_CFG="/etc/prosody/prosody.cfg.lua"
MARCA_LOG="Modulo examen_friendly_error cargado"

OK=0
FAIL=0

informar() {
    local etiqueta="$1"
    local resultado="$2"
    local detalle="${3:-}"
    if [ "$resultado" = "OK" ]; then
        printf "  [OK  ] %s%s\n" "$etiqueta" "${detalle:+ — $detalle}"
        OK=$((OK + 1))
    else
        printf "  [FAIL] %s%s\n" "$etiqueta" "${detalle:+ — $detalle}"
        FAIL=$((FAIL + 1))
    fi
}

echo "=== Verificación G — módulo examen_friendly_error ==="

# ── 1. Contenedor en ejecución ───────────────────────────────────────────────
if ! docker ps --format '{{.Names}}' | grep -qx "$CONTENEDOR"; then
    informar "contenedor '$CONTENEDOR' en ejecución" FAIL \
        "lanza la pila con 'make up' antes de ejecutar este test"
    echo "=== G: FAIL ==="
    exit 1
fi
informar "contenedor '$CONTENEDOR' en ejecución" OK

# ── 2. Módulo Lua presente en el contenedor ──────────────────────────────────
if docker exec "$CONTENEDOR" test -f "$RUTA_MODULO"; then
    informar "fichero $RUTA_MODULO montado" OK
else
    informar "fichero $RUTA_MODULO montado" FAIL \
        "comprueba que docker-compose.yml monta ./xmpp:/etc/prosody/modules-extra:ro"
fi

# ── 3. plugin_paths apunta a /etc/prosody/modules-extra ──────────────────────
if docker exec "$CONTENEDOR" grep -qE 'plugin_paths.*modules-extra' "$RUTA_CFG"; then
    informar "plugin_paths apunta a /etc/prosody/modules-extra" OK
else
    informar "plugin_paths apunta a /etc/prosody/modules-extra" FAIL \
        "añade 'plugin_paths = { \"/etc/prosody/modules-extra\" }' en prosody.cfg.lua"
fi

# ── 4. Prosody cargó el módulo ───────────────────────────────────────────────
# Buscamos en los logs del contenedor (stdout/stderr) la marca informativa
# que el módulo emite con module:log("info", ...) al cargarse.
# OJO: el patrón 'docker logs | grep -q' falla bajo 'set -o pipefail' porque
# 'grep -q' cierra el pipe en el primer match y 'docker logs' recibe
# SIGPIPE → exit 141, lo que hace que el if condicional dé falso negativo.
# Para evitarlo capturamos primero la salida en una variable.
LOGS_PROSODY=$(docker logs "$CONTENEDOR" 2>&1 || true)
if printf '%s\n' "$LOGS_PROSODY" | grep -q "$MARCA_LOG"; then
    informar "Prosody cargó 'examen_friendly_error' al arrancar" OK
else
    informar "Prosody cargó 'examen_friendly_error' al arrancar" FAIL \
        "comprueba que 'modules_enabled' incluya 'examen_friendly_error' y reinicia con 'make restart'"
fi

# ── 5. Admins declarados (supervisor + profesor_emergencias) ─────────────────
if docker exec "$CONTENEDOR" grep -q '"supervisor@localhost"' "$RUTA_CFG"; then
    informar "admin 'supervisor@localhost' declarado" OK
else
    informar "admin 'supervisor@localhost' declarado" FAIL \
        "añade 'supervisor@localhost' a la lista 'admins' del prosody.cfg.lua"
fi

if docker exec "$CONTENEDOR" grep -q '"profesor_emergencias@localhost"' "$RUTA_CFG"; then
    informar "admin 'profesor_emergencias@localhost' declarado" OK
else
    informar "admin 'profesor_emergencias@localhost' declarado" FAIL \
        "añade 'profesor_emergencias@localhost' a la lista 'admins' del prosody.cfg.lua"
fi

echo
echo "=== G: $([ $FAIL -eq 0 ] && echo OK || echo FAIL) — $OK pasos OK, $FAIL FAIL ==="
[ $FAIL -eq 0 ]
