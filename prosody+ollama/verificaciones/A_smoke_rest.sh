#!/usr/bin/env bash
# =============================================================================
# verificar_servicio.sh — Smoke test end-to-end del registro REST.
# =============================================================================
# Cubre los pasos §6.1-§6.4 del plan de implementación. Ejecuta TODAS las
# comprobaciones sin abortar al primer fallo: cada paso se anota como OK
# o FALLO y al final se reporta el agregado. Termina con código 0 si todas
# pasaron, código != 0 si al menos una falló.
#
# Uso:
#   bash verificar_servicio.sh [URL_BASE]
#
# Ejemplos:
#   bash verificar_servicio.sh                                # default localhost:8020
#   bash verificar_servicio.sh http://sinbad2.ujaen.es:8020   # contra el servidor
#   bash verificar_servicio.sh http://localhost:18020         # contenedor local en puerto alternativo
#
# Requisitos en la máquina cliente: curl, python3 (para generar el token y
# parsear JSON). Sin dependencias adicionales.
# =============================================================================

set -u

URL_BASE="${1:-http://localhost:8020}"
PROYECTO="villa-olivar"
GRUPO_TEST="g99"
ROL_TEST="bomberos"
ID_TEST="${GRUPO_TEST}.${ROL_TEST}"

PASOS_TOTAL=0
PASOS_OK=0
PASOS_FAIL=0
# Flag por paso: se reinicia a 1 en cada `paso` y baja a 0 cuando el
# paso falla. Permite que `ok` solo cuente como OK si ninguna
# comprobación del paso ha caído, sin tener que reestructurar el
# código en funciones.
PASO_OK=1


# ─── Utilidades ─────────────────────────────────────────────────────────────

paso() {
    PASOS_TOTAL=$((PASOS_TOTAL + 1))
    PASO_OK=1
    printf "  [paso %02d] %s ... " "$PASOS_TOTAL" "$1"
}

ok() {
    if [ "$PASO_OK" = "1" ]; then
        PASOS_OK=$((PASOS_OK + 1))
        printf "OK\n"
    fi
    # Si el paso ya había fallado, el ko anterior ya imprimió el FALLO;
    # no se contabiliza dos veces ni se imprime un OK contradictorio.
}

ko() {
    if [ "$PASO_OK" = "1" ]; then
        # Solo el primer ko del paso cuenta hacia PASOS_FAIL e imprime;
        # los siguientes (cuando un paso tiene varias verificaciones)
        # se silencian para no inundar la salida con cascadas.
        printf "FALLO: %s\n" "$1" >&2
        PASOS_FAIL=$((PASOS_FAIL + 1))
        PASO_OK=0
    fi
    return 1
}

esperar_codigo() {
    # esperar_codigo <descripción> <metodo> <ruta> [<código_esperado>] [<flags_extra>]
    local descripcion="$1"
    local metodo="$2"
    local ruta="$3"
    local esperado="${4:-200}"
    shift 4 || true

    paso "$descripcion"
    local codigo
    codigo=$(curl -s -o /dev/null -w "%{http_code}" -X "$metodo" "${URL_BASE}${ruta}" "$@")
    if [ "$codigo" = "$esperado" ]; then
        ok
    else
        ko "esperaba $esperado, obtuve $codigo en $metodo $ruta"
    fi
}


# ─── Sección 6.1: salud y catálogo vacío ────────────────────────────────────

echo "=== §6.1 — Salud y descubrimiento global ==="

paso "limpieza inicial del proyecto $PROYECTO"
curl -sX POST "${URL_BASE}/admin/proyectos/${PROYECTO}/reset" -o /dev/null
ok

esperar_codigo "GET /health" GET "/health" 200

paso "GET /health enumera $PROYECTO en proyectos_hospedados"
proyectos=$(curl -s "${URL_BASE}/health" \
    | python3 -c 'import sys, json; print(",".join(json.load(sys.stdin)["proyectos_hospedados"]))')
echo "$proyectos" | grep -q "$PROYECTO" \
    && ok || ko "no encontré $PROYECTO en $proyectos"

esperar_codigo "GET /proyectos" GET "/proyectos" 200

paso "GET /proyectos incluye categoria centralita en $PROYECTO"
categorias=$(curl -s "${URL_BASE}/proyectos" \
    | python3 -c "
import sys, json
d = json.load(sys.stdin)
proy = next(p for p in d['proyectos'] if p['id']=='$PROYECTO')
print(','.join(proy['categorias']))
")
echo "$categorias" | grep -q "centralita" && ok || ko "categorias=$categorias"

esperar_codigo "GET /proyectos/$PROYECTO/agentes (catálogo vacío)" GET "/proyectos/${PROYECTO}/agentes" 200

esperar_codigo "GET sobre proyecto desconocido devuelve 404" GET "/proyectos/desconocido/agentes" 404


# ─── Sección 6.2: flujo alta → heartbeat → descubrimiento → baja ───────────

echo ""
echo "=== §6.2 — Flujo alta → heartbeat → descubrimiento → baja ==="

TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')

paso "POST /agentes — alta del agente $ID_TEST"
cuerpo_alta=$(mktemp)
codigo=$(curl -s -o "$cuerpo_alta" -w "%{http_code}" -X POST \
    "${URL_BASE}/proyectos/${PROYECTO}/agentes" \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"${GRUPO_TEST}\",\"rol\":\"${ROL_TEST}\",\"url_a2a\":\"http://192.168.1.99:8111\",\"url_agent_card\":\"http://192.168.1.99:8111/.well-known/agent.json\",\"token\":\"${TOKEN}\"}")
[ "$codigo" = "201" ] || ko "esperaba 201, obtuve $codigo. Respuesta: $(cat "$cuerpo_alta")"
ID_ESPERADO="$ID_TEST" python3 - "$cuerpo_alta" <<'PY' || ko "el cuerpo de la respuesta no es el esperado"
import json, os, sys
ruta = sys.argv[1]
with open(ruta, "r", encoding="utf-8") as fichero:
    d = json.load(fichero)
esperado = os.environ["ID_ESPERADO"]
assert d.get("id") == esperado, "id devuelto: " + repr(d.get("id"))
assert "token" not in d, "el registro NO debe exponer el token"
assert "token_hash" not in d, "el registro NO debe exponer el hash"
PY
rm -f "$cuerpo_alta"
ok

paso "GET /agentes/${ROL_TEST} — descubrimiento devuelve el agente"
descubierto=$(curl -s "${URL_BASE}/proyectos/${PROYECTO}/agentes/${ROL_TEST}")
ID_ESPERADO="$ID_TEST" python3 - <<PY || ko "no encuentro $ID_TEST en $descubierto"
import json, os, sys
lista = json.loads('''$descubierto''')
esperado = os.environ["ID_ESPERADO"]
ids = [a["id"] for a in lista]
assert esperado in ids, "no aparece " + esperado + " en " + repr(ids)
PY
ok

esperar_codigo "POST .../heartbeat sin Authorization devuelve 403" \
    POST "/proyectos/${PROYECTO}/agentes/id/${ID_TEST}/heartbeat" 403

esperar_codigo "POST .../heartbeat con token incorrecto devuelve 403" \
    POST "/proyectos/${PROYECTO}/agentes/id/${ID_TEST}/heartbeat" 403 \
    -H "Authorization: Bearer un-token-distinto-pero-largo-suficiente-para-pasar"

esperar_codigo "POST .../heartbeat con token correcto devuelve 204" \
    POST "/proyectos/${PROYECTO}/agentes/id/${ID_TEST}/heartbeat" 204 \
    -H "Authorization: Bearer ${TOKEN}"

esperar_codigo "POST .../heartbeat sobre id inexistente devuelve 404" \
    POST "/proyectos/${PROYECTO}/agentes/id/g00.bomberos/heartbeat" 404 \
    -H "Authorization: Bearer ${TOKEN}"

esperar_codigo "DELETE .../id/${ID_TEST} sin Authorization devuelve 403" \
    DELETE "/proyectos/${PROYECTO}/agentes/id/${ID_TEST}" 403

esperar_codigo "DELETE .../id/${ID_TEST} con token correcto devuelve 204" \
    DELETE "/proyectos/${PROYECTO}/agentes/id/${ID_TEST}" 204 \
    -H "Authorization: Bearer ${TOKEN}"

paso "GET /agentes/${ROL_TEST} tras la baja — lista vacía"
lista_post_baja=$(curl -s "${URL_BASE}/proyectos/${PROYECTO}/agentes/${ROL_TEST}")
[ "$lista_post_baja" = "[]" ] && ok || ko "esperaba [], obtuve $lista_post_baja"


# ─── Sección 6.2 bis: verificaciones negativas del catálogo ────────────────

echo ""
echo "=== §6.2 bis — Verificaciones negativas ==="

esperar_codigo "POST con rol fuera de catálogo devuelve 400" \
    POST "/proyectos/${PROYECTO}/agentes" 400 \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"g0\",\"rol\":\"categoria_inventada\",\"url_a2a\":\"http://x\",\"url_agent_card\":\"http://x/agent.json\",\"token\":\"${TOKEN}\"}"

esperar_codigo "POST sin token devuelve 422 (validación Pydantic)" \
    POST "/proyectos/${PROYECTO}/agentes" 422 \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"g0\",\"rol\":\"bomberos\",\"url_a2a\":\"http://x\",\"url_agent_card\":\"http://x/agent.json\"}"

esperar_codigo "POST con token muy corto devuelve 422" \
    POST "/proyectos/${PROYECTO}/agentes" 422 \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"g0\",\"rol\":\"bomberos\",\"url_a2a\":\"http://x\",\"url_agent_card\":\"http://x/agent.json\",\"token\":\"corto\"}"


# ─── Sección 6.4: reset administrativo ─────────────────────────────────────

echo ""
echo "=== §6.4 — Reset administrativo ==="

# Damos de alta dos agentes para tener algo que resetear.
TOKEN_A=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
TOKEN_B=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')

curl -sX POST "${URL_BASE}/proyectos/${PROYECTO}/agentes" \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"g99\",\"rol\":\"sanitario\",\"url_a2a\":\"http://x\",\"url_agent_card\":\"http://x/agent.json\",\"token\":\"${TOKEN_A}\"}" \
    -o /dev/null
curl -sX POST "${URL_BASE}/proyectos/${PROYECTO}/agentes" \
    -H "Content-Type: application/json" \
    -d "{\"grupo\":\"g99\",\"rol\":\"municipal\",\"url_a2a\":\"http://x\",\"url_agent_card\":\"http://x/agent.json\",\"token\":\"${TOKEN_B}\"}" \
    -o /dev/null

paso "antes del reset hay 2 agentes en $PROYECTO"
total_antes=$(curl -s "${URL_BASE}/proyectos/${PROYECTO}/agentes" \
    | python3 -c "import sys, json; d = json.load(sys.stdin); print(sum(len(v) for v in d.values()))")
[ "$total_antes" = "2" ] && ok || ko "antes del reset había $total_antes agentes (esperaba 2)"

esperar_codigo "POST /admin/proyectos/${PROYECTO}/reset" \
    POST "/admin/proyectos/${PROYECTO}/reset" 204

paso "tras el reset hay 0 agentes en $PROYECTO"
total_despues=$(curl -s "${URL_BASE}/proyectos/${PROYECTO}/agentes" \
    | python3 -c "import sys, json; d = json.load(sys.stdin); print(sum(len(v) for v in d.values()))")
[ "$total_despues" = "0" ] && ok || ko "tras el reset había $total_despues agentes (esperaba 0)"

esperar_codigo "POST /admin sobre proyecto desconocido devuelve 404" \
    POST "/admin/proyectos/desconocido/reset" 404


# ─── Resumen ────────────────────────────────────────────────────────────────

echo ""
echo "============================================================"
echo "  Verificación completada: ${PASOS_OK}/${PASOS_TOTAL} pasos OK (${PASOS_FAIL} FALLO)"
echo "  URL base: ${URL_BASE}"
echo "============================================================"
if [ "$PASOS_FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
