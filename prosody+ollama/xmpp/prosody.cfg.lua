-- =============================================================================
-- Prosody XMPP — Configuración unificada SMA (multi-proyecto, año académico variable)
-- =============================================================================
-- Este fichero configura un servidor Prosody XMPP para desarrollo local.
-- Se monta automáticamente en el contenedor Docker definido en
-- docker-compose.yml. NO es necesario modificarlo salvo que se quiera
-- ajustar algún comportamiento avanzado.
--
-- Características habilitadas:
--   - Registro automático de cuentas (in-band registration): los agentes
--     SPADE pueden crear sus propias cuentas al conectarse por primera vez.
--   - Salas MUC (Multi-User Chat) en conference.localhost: permite el
--     descubrimiento entre agentes mediante salas compartidas por rol.
--   - STARTTLS opcional con certificado self-signed: el cifrado obligatorio
--     queda desactivado, pero el servidor sí ofrece STARTTLS para que
--     slixmpp ≥ 1.12 acepte SASL PLAIN/SCRAM (ver bloque "Seguridad").
--   - Módulo personalizado 'examen_friendly_error' del modo examen:
--     enriquece los errores de presencia MUC 'not-allowed', 'forbidden' o
--     'item-not-found' con un <text> en español que explica al alumno por
--     qué no puede crear/unirse a la sala (modo examen). Inactivo mientras
--     'restrict_room_creation' valga false; se activa por sí solo cuando
--     algún proyecto pasa al modo restringido (ver §MUC más abajo).

-- ─── Modo de ejecución ───────────────────────────────────────────────────────
-- En el contenedor Docker el proceso debe permanecer en primer plano para
-- que Docker lo gestione correctamente; si Prosody se demoniza, el
-- contenedor cree que el proceso ha terminado y se reinicia en bucle.
daemonize = false

-- ─── Administradores ─────────────────────────────────────────────────────────
-- Lista unificada de administradores del servidor que usan los proyectos
-- de la asignatura. Tener un JID en 'admins' NO obliga a registrar la
-- cuenta: solo concede privilegios cuando esa cuenta se conecta. Por eso
-- es seguro declarar varios JIDs aunque cada proyecto solo arranque el
-- suyo.
--
--   - "supervisor@localhost"           — Supervisor del torneo del curso.
--                                        Único admin autorizado a crear
--                                        salas en modo examen.
--   - "profesor_emergencias@localhost" — Agente del profesor en Villa
--                                        Olivar (Nivel 2). Recibe
--                                        afiliación 'admin' en cualquier
--                                        sala MUC recién creada.
--
-- En el servidor de la asignatura los JIDs equivalentes serían
-- 'supervisor@sinbad2.ujaen.es' y 'profesor_emergencias@sinbad2.ujaen.es'.
admins = {
    "supervisor@localhost",
    "profesor_emergencias@localhost",
}

-- ─── Rutas de plugins externos ───────────────────────────────────────────────
-- Permite a Prosody cargar módulos personalizados que no vienen empaquetados
-- en la distribución (en este repo, mod_examen_friendly_error). El volumen
-- del docker-compose monta `xmpp/` como `/etc/prosody/modules-extra` (solo
-- lectura), de modo que añadir un módulo nuevo es soltar el .lua en la
-- carpeta `xmpp/` del repo y reiniciar el contenedor.
plugin_paths = { "/etc/prosody/modules-extra" }

-- ─── Módulos globales ────────────────────────────────────────────────────────
-- Estos módulos se cargan para todos los hosts virtuales.
modules_enabled = {
    -- Módulos base de Prosody
    "roster";           -- Gestión de listas de contactos
    "saslauth";         -- Autenticación SASL
    "tls";              -- STARTTLS (necesario para slixmpp ≥ 1.12)
    "disco";            -- Descubrimiento de servicios (XEP-0030)
    "posix";            -- Integración con sistemas POSIX (señales, PID)
    "register";         -- Registro de cuentas desde el cliente (in-band)
    "ping";             -- Respuesta a pings XMPP (XEP-0199)
    "pep";              -- Eventos personales (XEP-0163)
    "version";          -- Información de versión del servidor
    "uptime";           -- Tiempo de actividad del servidor
    "time";             -- Hora del servidor
    "presence";         -- Gestión de presencia

    -- ── Módulo personalizado del modo examen ──────────────────────
    -- Añade un <text> informativo a los errores de presencia MUC
    -- ('not-allowed', 'forbidden', 'item-not-found') que se devuelven
    -- cuando un alumno intenta crear la sala antes que el supervisor en
    -- el modo examen. El módulo se carga siempre; permanece inactivo si
    -- no hay errores que enriquecer (es decir, cuando
    -- 'restrict_room_creation = false', como por defecto en este repo).
    "examen_friendly_error";
}

-- ─── Registro automático de cuentas ──────────────────────────────────────────
-- Permite que los agentes SPADE creen sus cuentas al conectarse.
-- En un servidor de producción esto debería estar deshabilitado.
allow_registration = true

-- ─── Seguridad ───────────────────────────────────────────────────────────────
-- Para desarrollo local se desactiva el cifrado OBLIGATORIO, pero sí se
-- ofrece STARTTLS opcional. slixmpp ≥ 1.12 (cliente XMPP de SPADE) rechaza
-- los mecanismos SASL PLAIN y SCRAM-SHA-1 sobre TCP plano; con STARTTLS
-- disponible, el cliente negocia un canal cifrado y los acepta sin
-- necesidad de parches en el lado Python.
c2s_require_encryption = false
s2s_require_encryption = false
allow_unencrypted_plain_auth = true

-- ─── Certificado TLS para STARTTLS ───────────────────────────────────────────
-- El certificado self-signed se genera en el entrypoint del contenedor
-- (ver docker-compose.yml). Prosody 0.11 también lo detectaría
-- automáticamente desde /etc/prosody/certs, pero lo declaramos explícito
-- para que la configuración sea reproducible y autodocumentada.
ssl = {
    certificate = "/etc/prosody/certs/localhost.crt";
    key = "/etc/prosody/certs/localhost.key";
}

-- ─── Autenticación ───────────────────────────────────────────────────────────
-- Se usa autenticación interna en texto plano (adecuada para desarrollo local).
authentication = "internal_plain"

-- ─── Almacenamiento ──────────────────────────────────────────────────────────
-- Almacenamiento interno por defecto (ficheros en /var/lib/prosody).
storage = "internal"

-- ─── Interfaz de escucha ─────────────────────────────────────────────────────
-- Escuchar en todas las interfaces para que sea accesible desde el host Docker.
interfaces = { "*" }

-- ─── Host virtual: localhost ─────────────────────────────────────────────────
-- Este es el dominio XMPP que usan los agentes en el perfil local.
-- Los JIDs tendrán la forma: centralita_migrupo@localhost
VirtualHost "localhost"

-- ─── Componente MUC: conference.localhost ────────────────────────────────────
-- Salas de chat multiusuario (Multi-User Chat) para el descubrimiento
-- entre agentes. Cada rol tiene su sala: centralitas@conference.localhost,
-- bomberos@conference.localhost, etc. Este componente está SIEMPRE abierto
-- (cualquier agente puede crear salas) y queda fuera del modo examen del
-- proyecto del curso; el modo examen vive en su propio componente
-- 'examen.localhost' declarado más abajo, en paralelo a la separación
-- equivalente en sinbad2.ujaen.es ('conference.*' frente a 'examen.*').
Component "conference.localhost" "muc"
    modules_enabled = {}

    -- Cualquier usuario puede crear salas (los agentes las crean al
    -- unirse). Esto es lo que esperan Villa Olivar y la verificación E
    -- del repo (alfa entra primero y crea la sala).
    restrict_room_creation = false

    -- ─── Afiliación admin por defecto ─────────────────────────────────────
    -- Los JIDs listados aquí reciben afiliación 'admin' al entrar en
    -- cualquier sala MUC recién creada. Esa afiliación es persistente y
    -- la asigna Prosody (no el cliente), por lo que un alumno no puede
    -- obtenerla modificando código Python: garantiza que los "agentes
    -- del profesor" sean únicos en la sala y no puedan ser suplantados
    -- por otro agente con el mismo nick.
    --
    --   - "supervisor@localhost"           → admin del torneo del curso
    --   - "profesor_emergencias@localhost" → admin de Villa Olivar (Nivel 2)
    --
    -- En el servidor de la asignatura los JIDs equivalentes serían
    -- 'supervisor@sinbad2.ujaen.es' y 'profesor_emergencias@sinbad2.ujaen.es'.
    muc_room_default_admins = {
        "supervisor@localhost",
        "profesor_emergencias@localhost",
    }

    -- Desactivar el bloqueo de salas recién creadas. Sin esto, Prosody
    -- deja la sala en estado "locked" hasta que el dueño envíe el
    -- formulario de configuración (cosa que SPADE no hace), impidiendo
    -- que otros agentes se unan y que la sala aparezca en disco#items.
    muc_room_locking = false

    -- Las salas son públicas (descubribles mediante disco#items)
    muc_room_default_public = true
    muc_room_default_public_jids = true

    -- Las salas persisten entre reinicios del servidor
    muc_room_default_persistent = true

    -- Las salas están abiertas a cualquier usuario (no requieren invitación)
    muc_room_default_members_only = false

    -- Sin moderación: todos los participantes pueden enviar mensajes
    muc_room_default_moderated = false

    -- Los usuarios pueden cambiar el asunto de la sala
    muc_room_default_changesubject = true

    -- Historial breve al unirse (últimos 10 mensajes)
    muc_room_default_history_length = 10

-- ─── Componente MUC: examen.localhost ────────────────────────────────────────
-- Componente dedicado al modo examen. La separación
-- entre 'conference.*' (MUC abierto general) y 'examen.*' (MUC del modo
-- examen) replica la arquitectura del servidor real (sinbad2.ujaen.es) y
-- alinea la pila local con el filtro PREFIJO_MUC = "examen." del módulo
-- Lua mod_examen_friendly_error: solo los errores procedentes de este
-- componente se enriquecen con la marca [Examen].
--
-- 'restrict_room_creation = "admin"' es PERMANENTE en este componente,
-- igual que en sinbad2.ujaen.es. Solo los JIDs declarados en 'admins'
-- (supervisor del torneo del curso, profesor de Villa Olivar) pueden
-- crear salas; cualquier otro agente que intente unirse a una sala
-- inexistente recibe un error de presencia 'forbidden' que el módulo
-- Lua enriquece con la marca [Examen].
--
-- Esta restricción permanente permite al alumno simular el escenario
-- real de examen contra esta pila local: levantar la pila, arrancar sus
-- agentes en modalidad 'examen' sin que el supervisor esté activo, y
-- comprobar que sus agentes son rechazados con el error enriquecido —
-- lo que valida que su rama de examen está correctamente configurada.
-- Procedimiento detallado: doc/simulacion_modo_examen.md.
Component "examen.localhost" "muc"
    modules_enabled = {}

    restrict_room_creation = "admin"

    muc_room_default_admins = {
        "supervisor@localhost",
        "profesor_emergencias@localhost",
    }
    muc_room_locking = false
    muc_room_default_public = true
    muc_room_default_public_jids = true
    muc_room_default_persistent = true
    muc_room_default_members_only = false
    muc_room_default_moderated = false
    muc_room_default_changesubject = true
    muc_room_default_history_length = 10
