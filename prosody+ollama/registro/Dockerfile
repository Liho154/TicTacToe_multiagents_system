# =============================================================================
# Imagen combinada XMPP + Registro REST para Villa Olivar (Nivel 3).
# =============================================================================
# Construida sobre prosodyim/prosody:0.12, que es la imagen Prosody que ya
# está en uso en sinbad2.ujaen.es. Coincide con lo que el profesor mantiene
# allí, está sobre Debian Trixie (Python 3.12 disponible vía apt) y trae el
# usuario "prosody" y la estructura /etc/prosody, /var/lib/prosody ya
# preparada. Decisión §9 documento de discusión: Python 3.12+.
#
# Se reemplaza el ENTRYPOINT original (`/usr/bin/tini -- /entrypoint.sh`) por
# `/init` de s6-overlay para supervisar dos longruns (Prosody + uvicorn) y
# dos oneshots (verificar-proyectos-yaml + generar-cert-prosody) en lugar
# de depender del entrypoint mínimo de la imagen base. Decisión §15·3.
#
# El fichero proyectos.yaml NO se hornea: se monta como volumen en
# /etc/registro/proyectos.yaml desde el docker-compose. Añadir un proyecto
# nuevo es editar el YAML del host y reiniciar el contenedor — nunca rebuild.
#
# Build:   docker build -t ssmmaa/xmpp-registro:0.1 -f registro/Dockerfile registro/
# Run:     ver doc/plan_implementacion_registro_rest.md §4.3
# =============================================================================

FROM prosodyim/prosody:0.12

# ── 1. Python 3.12+ y herramientas necesarias ───────────────────────────────
# Trixie trae Python 3.12 nativo. Verificación obligatoria al construir la
# imagen: si el paquete python3 no es ≥ 3.12, el build falla.
#
# Antes del apt-get update se purga cualquier referencia al repositorio
# oficial de Prosody que la imagen base hereda con una clave GPG sujeta a
# rotación. Cuando packages.prosody.im rota su clave de firma, `apt-get
# update` aborta con "NO_PUBKEY ..." aunque sólo necesitemos paquetes del
# repositorio estándar de Debian. Como Prosody ya está instalado en la
# imagen base y aquí únicamente se añaden paquetes del repositorio Debian
# (python3, ca-certificates, xz-utils, openssl), se prescinde por completo
# del repositorio de Prosody y el build deja de depender de su rotación de
# claves.
#
# La purga cubre los tres lugares donde la imagen base puede declarar el
# repositorio (los dos primeros formatos coexisten según la versión cacheada
# del tag prosodyim/prosody:0.12, lo que ya provocó fallos a alumnos con
# imágenes locales antiguas):
#
#   - /etc/apt/sources.list.d/prosody.sources  (formato DEB822, actual)
#   - /etc/apt/sources.list.d/prosody.list     (formato clásico, antiguo)
#   - /etc/apt/sources.list                    (línea suelta, por si acaso)
ENV DEBIAN_FRONTEND=noninteractive
RUN rm -f /etc/apt/sources.list.d/prosody.* \
    && if [ -f /etc/apt/sources.list ]; then \
         sed -i '/packages\.prosody\.im/d' /etc/apt/sources.list; \
       fi \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 python3-pip python3-venv \
        ca-certificates xz-utils openssl \
    && rm -rf /var/lib/apt/lists/*

RUN python3 --version | grep -E '3\.(1[2-9]|[2-9][0-9])' \
    || (echo "ERROR: se requiere Python 3.12+" && exit 1)

# ── 2. s6-overlay v3 como supervisor del contenedor ────────────────────────
# Decisión §15·3 cerrada: supervisión robusta de Prosody + uvicorn con
# reinicio individual y fail-fast del oneshot que verifica proyectos.yaml.
ARG S6_OVERLAY_VERSION=3.2.0.2
ARG TARGETARCH=x86_64

ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-noarch.tar.xz /tmp/
ADD https://github.com/just-containers/s6-overlay/releases/download/v${S6_OVERLAY_VERSION}/s6-overlay-${TARGETARCH}.tar.xz /tmp/

RUN tar -C / -Jxpf /tmp/s6-overlay-noarch.tar.xz \
    && tar -C / -Jxpf /tmp/s6-overlay-${TARGETARCH}.tar.xz \
    && rm /tmp/s6-overlay-*.tar.xz

# Si una oneshot falla durante la fase 2 del init, s6-overlay aborta el
# contenedor en lugar de seguir adelante con los longruns. Esto cubre el
# fail-fast cuando proyectos.yaml no está montado.
ENV S6_BEHAVIOUR_IF_STAGE2_FAILS=2

# ── 3. Venv del registro y dependencias Python ─────────────────────────────
# Aislamos el venv del registro en /opt/registro/.venv para no contaminar
# el Python del sistema base.
RUN python3 -m venv /opt/registro/.venv

COPY requirements.txt /opt/registro/requirements.txt
RUN /opt/registro/.venv/bin/pip install --no-cache-dir -r /opt/registro/requirements.txt

# ── 4. Código del registro (paquete Python) ────────────────────────────────
# El paquete registro/ vive en /opt/registro/registro/ porque app.py usa
# imports relativos (from .almacen, etc.). uvicorn arranca con
# --app-dir /opt/registro y módulo registro.app:app. proyectos.yaml queda
# excluido por .dockerignore y se monta como volumen en /etc/registro/.
RUN mkdir -p /opt/registro/registro
COPY __init__.py modelos.py proyectos.py almacen.py app.py /opt/registro/registro/

# ── 5. Punto de montaje del fichero de proyectos ────────────────────────────
RUN mkdir -p /etc/registro

ENV REGISTRO_RUTA_PROYECTOS=/etc/registro/proyectos.yaml

# ── 6. Definiciones de servicio para s6-overlay ─────────────────────────────
# La estructura completa vive en registro/s6/ del repositorio. Ver
# doc/plan_implementacion_registro_rest.md §4.2 para el detalle.
COPY s6/ /etc/s6-overlay/s6-rc.d/

RUN chmod +x /etc/s6-overlay/s6-rc.d/verificar-proyectos-yaml/script.sh \
    && chmod +x /etc/s6-overlay/s6-rc.d/generar-cert-prosody/script.sh \
    && chmod +x /etc/s6-overlay/s6-rc.d/prosody/run \
    && chmod +x /etc/s6-overlay/s6-rc.d/registro/run

# ── 7. Puertos expuestos ────────────────────────────────────────────────────
EXPOSE 5222 5269 8020

# /init reemplaza al ENTRYPOINT original de prosodyim/prosody (tini → entrypoint.sh).
# Si en algún momento se necesita reproducir el ajuste de UID que hacía el
# entrypoint original ante volúmenes con UID distinto, conviértase en una
# nueva oneshot dentro de /etc/s6-overlay/s6-rc.d/.
ENTRYPOINT ["/init"]
