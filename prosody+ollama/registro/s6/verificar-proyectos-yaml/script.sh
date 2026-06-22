#!/command/with-contenv sh
# =============================================================================
# Oneshot — verifica que /etc/registro/proyectos.yaml está montado.
# =============================================================================
# Si el fichero falta, salimos con código != 0 y s6-overlay aborta el contenedor
# (gracias a S6_BEHAVIOUR_IF_STAGE2_FAILS=2 declarado en el Dockerfile). Esto
# evita que el servicio quede vivo "sin proyectos hospedados", estado confuso
# para los clientes y para el operador.
#
# Decisión §3.2 documento de discusión: fail-fast al arrancar.

RUTA_PROYECTOS="${REGISTRO_RUTA_PROYECTOS:-/etc/registro/proyectos.yaml}"

if [ ! -f "$RUTA_PROYECTOS" ]; then
    echo "[verificar-proyectos-yaml] ERROR: $RUTA_PROYECTOS no existe."
    echo "[verificar-proyectos-yaml] Monte un proyectos.yaml válido en /etc/registro/ desde el docker-compose."
    exit 1
fi

if [ ! -s "$RUTA_PROYECTOS" ]; then
    echo "[verificar-proyectos-yaml] ERROR: $RUTA_PROYECTOS está vacío."
    exit 1
fi

echo "[verificar-proyectos-yaml] OK: $RUTA_PROYECTOS presente."
exit 0
