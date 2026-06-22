#!/command/with-contenv sh
# =============================================================================
# Oneshot — genera el certificado self-signed para STARTTLS de Prosody.
# =============================================================================
# El certificado se emite con validez de 10 años para que el contenedor pueda
# arrancar sin reconfiguración durante toda la asignatura. El volumen
# prosody_certs persiste el certificado entre arranques.
#
# Reglas de regeneración (en este orden):
#
#   1. Si NO existe localhost.crt → generarlo desde cero.
#   2. Si SÍ existe pero su validez restante es inferior a 5 años → regenerarlo.
#      Este caso cubre dos situaciones:
#         (a) Cert pre-instalado por la imagen base prosodyim/prosody:0.12,
#             que incluye su propio makefile de generación con validez de
#             un año únicamente. Al montar un volumen vacío sobre
#             /etc/prosody/certs Docker copia ese cert al volumen, por lo
#             que la simple comprobación "el fichero existe" devuelve
#             verdadero aunque el cert NO lo hayamos creado nosotros.
#         (b) Cert nuestro de hace varios años a punto de caducar.
#
# Esta lógica vivía en el antiguo entrypoint.sh. Al pasar a s6-overlay, se
# convierte en una oneshot independiente que se ejecuta antes del longrun
# de Prosody (declarado como dependencia de prosody/).

CERT_RUTA=/etc/prosody/certs/localhost.crt
CLAVE_RUTA=/etc/prosody/certs/localhost.key
SEGUNDOS_VALIDEZ_MINIMA=$((5 * 365 * 24 * 60 * 60))    # 5 años en segundos
DIAS_VALIDEZ_NUEVO_CERT=3650                           # 10 años

mkdir -p /etc/prosody/certs

regenerar_certificado() {
    razon="$1"
    echo "[generar-cert-prosody] $razon. Generando certificado self-signed (10 años)..."
    rm -f "$CERT_RUTA" "$CLAVE_RUTA"
    openssl req -x509 -newkey rsa:2048 -nodes -days "$DIAS_VALIDEZ_NUEVO_CERT" \
        -subj "/CN=localhost" \
        -keyout "$CLAVE_RUTA" \
        -out "$CERT_RUTA"
}

if [ ! -f "$CERT_RUTA" ]; then
    regenerar_certificado "No existe el certificado"
elif ! openssl x509 -in "$CERT_RUTA" -noout -checkend "$SEGUNDOS_VALIDEZ_MINIMA" >/dev/null 2>&1; then
    regenerar_certificado "El certificado existente caduca en menos de 5 años"
else
    echo "[generar-cert-prosody] Certificado existente con validez suficiente; se conserva."
fi

# Asegura propietario y permisos en cada arranque (defensivo: por si el
# volumen viene de otra versión con permisos distintos).
chown -R prosody:prosody /etc/prosody/certs
chmod 644 "$CERT_RUTA"
chmod 640 "$CLAVE_RUTA"
exit 0
