# =============================================================================
# Makefile — Atajos para la pila SMA
# =============================================================================
# El alumno sólo necesita recordar tres órdenes:
#
#   make build      Construye la imagen ssmmaa/xmpp-registro:0.1 (una vez)
#   make up         Levanta los dos contenedores
#   make test       Ejecuta las seis series de verificación
#
# Para más detalle, ver README.md.
# =============================================================================

# Modelo LLM por defecto para 'make pull-modelo'. Sobrescríbelo con .env
# o con MODELO=otro: make pull-modelo MODELO=llama3.2:3b
MODELO ?= qwen3:4b

# URL del Ollama empaquetado en la pila Docker (siempre disponible si
# 'make up' está levantado) y del Ollama nativo opcional descrito en
# doc/instalacion_ollama_nativo_apple_silicon.md. Sobrescribibles vía .env.
URL_OLLAMA_DOCKER ?= http://localhost:11434
URL_OLLAMA_NATIVO ?= http://localhost:11435

# Python que se usa para D, E y C (scripts SPADE/httpx). Se hereda del entorno;
# el README explica cómo crear un venv mínimo si es necesario.
PYTHON ?= python3

.PHONY: help build up up-registro up-ollama down down-registro down-ollama \
        clean restart logs ps pull-modelo rm-modelo list-modelos \
        test verificar status

help:
	@echo "Atajos disponibles:"
	@echo "  make build           construye la imagen Docker (una sola vez)"
	@echo "  make up              levanta los dos contenedores (xmpp-registro + ollama)"
	@echo "  make up-registro     levanta solo xmpp-registro (XMPP + REST + módulo Lua)"
	@echo "  make up-ollama       levanta solo ollama (servidor LLM Docker)"
	@echo "  make pull-modelo     descarga el modelo LLM ($(MODELO)) en Ollama Docker"
	@echo "  make rm-modelo       elimina el modelo LLM ($(MODELO)) de Ollama Docker"
	@echo "  make list-modelos    lista modelos en Ollama Docker y nativo (si responden)"
	@echo "  make status          muestra estado de los contenedores"
	@echo "  make logs            sigue los logs de ambos servicios"
	@echo "  make test            ejecuta las series de verificación (salta las que no aplican)"
	@echo "  make down            para los dos contenedores (conserva datos)"
	@echo "  make down-registro   para solo xmpp-registro (conserva datos)"
	@echo "  make down-ollama     para solo ollama (conserva datos)"
	@echo "  make clean           para y borra volúmenes (Prosody) — Ollama queda"
	@echo "  make restart         down + up rápido"

build:
	docker build -t ssmmaa/xmpp-registro:0.1 -f registro/Dockerfile registro/

up:
	docker compose up -d

# Arranque selectivo. Útil cuando solo se necesita uno de los dos
# servicios (p. ej. trabajar contra el LLM del aula y dejar Ollama
# Docker apagado, o probar el registro REST sin gastar RAM en el
# modelo LLM). El orquestador `make test` detecta automáticamente
# qué está activo y salta las series cuyo contenedor no esté
# arrancado, así que esto permite ahorrar memoria sin perder la
# capacidad de probar lo que sí esté en marcha.
up-registro:
	docker compose up -d xmpp-registro

up-ollama:
	docker compose up -d ollama

down:
	docker compose down

# Parada selectiva. Se usa `docker compose stop` (no `down`) para
# preservar la red y los volúmenes del proyecto Compose; el
# contenedor parado se puede volver a arrancar con `make up-*` sin
# recrearlo. `make down` general sigue haciendo `docker compose down`
# completo como antes.
down-registro:
	docker compose stop xmpp-registro

down-ollama:
	docker compose stop ollama

clean:
	docker compose down -v

restart: down up

logs:
	docker compose logs -f

ps status:
	docker compose ps

pull-modelo:
	docker compose exec ollama ollama pull $(MODELO)

# Elimina un modelo del Ollama Docker para liberar espacio en el
# volumen `ssmmaa-ollama-data`. Se invoca igual que pull-modelo:
#   make rm-modelo                    # borra el modelo por defecto ($(MODELO))
#   make rm-modelo MODELO=llama3.1:8b # borra uno concreto
# Para borrar modelos del Ollama nativo (puerto 11435), seguir las
# instrucciones del apartado 9.2 de
# doc/instalacion_ollama_nativo_apple_silicon.md.
rm-modelo:
	docker compose exec ollama ollama rm $(MODELO)

# Inventario de modelos alcanzables en local. Consulta /api/tags en las
# dos URL conocidas (Docker en 11434, nativo opcional en 11435), formatea
# nombre y tamaño legibles y avisa cuando un servidor no responde. La
# lógica vive en un script Python embebido para no depender de jq y
# para que el formato sea idéntico al que el alumnado puede inspeccionar.
list-modelos:
	@$(PYTHON) -c "$$LIST_MODELOS_SCRIPT" \
	    "$(URL_OLLAMA_DOCKER)" "$(URL_OLLAMA_NATIVO)"

define LIST_MODELOS_SCRIPT
import json, sys, urllib.error, urllib.request

TIMEOUT_SEGUNDOS = 2
ANCHO_NOMBRE = 28

servidores = [
    ("Docker (pila ssmmaa-infraestructura)", sys.argv[1]),
    ("Nativo (opcional, ver doc/instalacion_ollama_nativo_apple_silicon.md)", sys.argv[2]),
]

for etiqueta, url in servidores:
    print()
    print(f"=== {etiqueta} — {url} ===")
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=TIMEOUT_SEGUNDOS) as r:
            datos = json.loads(r.read())
    except (urllib.error.URLError, OSError) as e:
        print(f"  (no responde: {e})")
        continue
    modelos = datos.get("models", [])
    if not modelos:
        print("  (servidor activo pero sin modelos descargados)")
        continue
    for m in modelos:
        nombre = m["name"]
        gb = m["size"] / 2**30
        print(f"  {nombre:<{ANCHO_NOMBRE}} {gb:>6.1f} GB")
print()
endef
export LIST_MODELOS_SCRIPT

# El orquestador verificaciones/ejecutar_todo.sh utiliza arrays asociativos
# (declare -A), disponibles en Bash >= 4 y en zsh, pero NO en Bash 3.2 (el
# que macOS distribuye en /bin/bash por razones de licencia). En lugar de
# fijar un shell concreto, esta regla detecta dinámicamente el primer
# intérprete del sistema que admita la característica y, si no encuentra
# ninguno, indica al alumno qué instalar.
test verificar:
	@candidato=""; \
	for sh in bash zsh; do \
	    ruta=$$(command -v $$sh 2>/dev/null) || continue; \
	    if $$ruta -c 'declare -A m && m[k]=v && [ "$${m[k]}" = "v" ]' \
	            >/dev/null 2>&1; then \
	        candidato=$$ruta; \
	        break; \
	    fi; \
	done; \
	if [ -z "$$candidato" ]; then \
	    printf '\nERROR: no encuentro un shell compatible con el orquestador.\n\n'; \
	    printf '  El script verificaciones/ejecutar_todo.sh utiliza arrays\n'; \
	    printf '  asociativos (declare -A), disponibles en Bash >= 4 y en\n'; \
	    printf '  zsh, pero NO en Bash 3.2 (el que macOS distribuye en\n'; \
	    printf '  /bin/bash por razones de licencia).\n\n'; \
	    printf '  Soluciones (cualquiera de las dos sirve):\n'; \
	    printf '    1) Instalar Bash moderno con Homebrew:\n'; \
	    printf '         brew install bash\n'; \
	    printf '    2) Instalar zsh moderno con Homebrew:\n'; \
	    printf '         brew install zsh\n\n'; \
	    printf '  Tras instalar, vuelve a ejecutar:  make test\n\n'; \
	    exit 1; \
	fi; \
	echo "[orquestador] usando $$candidato"; \
	$$candidato verificaciones/ejecutar_todo.sh
