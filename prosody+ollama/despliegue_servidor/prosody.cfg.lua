-- /opt/prosody-docker/prosody/prosody.cfg.lua
-- Prosody XMPP Server — sinbad2.ujaen.es (Prácticas SMA, UJA)
-- Puerto c2s interno: 5222 (mapeado a 8022 externamente)
-- ─── Modo de ejecución ───────────────────────────────────────────────────────
-- En el contenedor Docker el proceso debe permanecer en primer plano para
-- que Docker lo gestione correctamente; si Prosody se demoniza, el
-- contenedor cree que el proceso ha terminado y se reinicia en bucle.
daemonize = false

-- ─── Administradores ─────────────────────────────────────────────────────────
-- El JID del supervisor se declara administrador del servidor para que
-- pueda crear salas MUC cuando 'restrict_room_creation = "admin"' está
-- activo en el componente MUC. Esta es la pieza clave de S-02:
--   1. Solo los admins del servidor pueden crear salas → ningún alumno
--      puede convertirse en owner de una sala suplantando al supervisor.
--   2. El supervisor, al ser el único creador posible, recibe siempre
--      'owner' al unirse a una sala nueva.
-- En el servidor de la asignatura el JID equivalente sería
-- 'supervisor@sinbad2.ujaen.es'.
admins = { "supervisor@sinbad2.ujaen.es" }

-- ─── Rutas de plugins externos ───────────────────────────────────────────────
-- Permite a Prosody cargar módulos personalizados que no vienen empaquetados
-- en la distribución (en este proyecto, mod_examen_friendly_error). El
-- volumen del docker-compose monta `xmpp/` en `/etc/prosody/modules-extra`.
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
    "register";         -- Registro de cuentas desde el cliente (dentro de banda)
    "ping";             -- Respuesta a pings XMPP (XEP-0199)
    "pep";              -- Eventos personales (XEP-0163)
    "version";          -- Información de versión del servidor
    "uptime";           -- Tiempo de actividad del servidor
    "time";             -- Hora del servidor
    "presence";         -- Gestión de presencia

    -- ── Módulo personalizado del modo examen ──────────────────────
    -- Añade un <text> informativo a los errores MUC 'not-allowed' /
    -- 'forbidden' que se devuelven cuando un alumno intenta crear la sala
    -- antes que el supervisor en el modo examen (ver doc/MODO_EXAMEN.md y
    -- xmpp/mod_examen_friendly_error.lua).
    "examen_friendly_error";
}

-- =============================================
-- CERTIFICADOS TLS (autofirmados)
-- =============================================
ssl = {
    certificate = "/etc/prosody/certs/prosody.crt";
    key = "/etc/prosody/certs/prosody.key";
}

-- =============================================
-- INTERFACES DE RED
-- =============================================
c2s_interfaces = { "*" }
http_interfaces = { "*" }

-- =============================================
-- PUERTOS ADICIONALES DESHABILITADOS
-- Solo necesitamos 5222 (c2s con STARTTLS)
-- =============================================
https_ports = {}
c2s_direct_tls_ports = {}
legacy_ssl_ports = {}
s2s_direct_tls_ports = {}

-- =============================================
-- REGISTRO AUTOMÁTICO DE AGENTES
-- =============================================
allow_registration = true
min_seconds_between_registrations = 0

-- =============================================
-- SEGURIDAD
-- =============================================
c2s_require_encryption = false
s2s_require_encryption = false
s2s_secure_auth = false
authentication = "internal_hashed"

-- =============================================
-- DOMINIO VIRTUAL PARA AGENTES
-- =============================================
VirtualHost "sinbad2.ujaen.es"

-- ─── Componente MUC general: laboratorio + torneo ─────────────────────────────
-- Cualquier agente puede crear salas. La garantía S-02 (supervisor único por
-- sala) la sigue dando 'muc_room_default_admins': el JID del supervisor
-- recibe 'admin' al entrar en cualquier sala recién creada, y el propio
-- AgenteSupervisor se autodetiene si su afiliación no es admin/owner.
Component "conference.sinbad2.ujaen.es" "muc"
    modules_enabled = {}

    restrict_room_creation = false
    muc_room_default_admins = { "supervisor@sinbad2.ujaen.es" }
    muc_tombstones = false

    muc_room_locking = false
    muc_room_default_public = true
    muc_room_default_public_jids = true
    muc_room_default_persistent = true
    muc_room_default_members_only = false
    muc_room_default_moderated = false
    muc_room_default_changesubject = true
    muc_room_default_history_length = 10


-- ─── Componente MUC de PRUEBAS: salas semi-anónimas ──────────────────────────
-- Este componente existe para reproducir, en condiciones controladas, el
-- comportamiento por defecto de un servidor XMPP cualquiera donde las salas
-- MUC son semi-anónimas (solo admin/owner ven el JID real del resto de
-- ocupantes). Sirve para que los alumnos puedan validar el patrón defensivo
-- de la guía GUIA_DESCUBRIMIENTO_MUC.md sin depender de servidores externos.
--
-- Uso esperado:
--   - Los alumnos pueden crear salas libremente (restrict_room_creation = false).
--   - Las salas creadas son semi-anónimas (muc_room_default_public_jids = false):
--     los jugadores corrientes NO ven el JID real del resto, y por tanto el
--     patrón ingenuo 'get_jid_property(...,"jid").split("/")[0]' lanza
--     AttributeError contra este componente.
--   - Solo la versión defensiva del descubrimiento (con tolerancia a None y
--     fallback al JID MUC del ocupante) sigue funcionando aquí.
--
-- 'muc_room_default_admins' se mantiene para que la garantía S-02 (supervisor
-- único por sala) continúe siendo válida también en este componente.
Component "pruebas.sinbad2.ujaen.es" "muc"
    modules_enabled = {}

    restrict_room_creation = false
    muc_room_default_admins = { "supervisor@sinbad2.ujaen.es" }
    muc_tombstones = false

    muc_room_locking = false
    muc_room_default_public = true
    muc_room_default_public_jids = false   -- ← clave: sala SEMI-ANÓNIMA
    muc_room_default_persistent = true
    muc_room_default_members_only = false
    muc_room_default_moderated = false
    muc_room_default_changesubject = true
    muc_room_default_history_length = 10

-- ─── Componente MUC dedicado al examen ────────────────────────────────────────
-- Solo el JID 'supervisor@sinbad2.ujaen.es' (declarado en 'admins' al
-- principio del fichero) puede crear salas en este componente. Si un alumno
-- intenta unirse a la sala 'examen@examen.sinbad2.ujaen.es' antes de que el
-- supervisor la haya creado, recibe un error de presencia enriquecido por
-- 'mod_examen_friendly_error' con texto en español. Esta es la garantía dura
-- del modo examen (P-02 / S-02 — ver doc/MODO_EXAMEN.md).
Component "examen.sinbad2.ujaen.es" "muc"
    modules_enabled = { "examen_friendly_error" }

    restrict_room_creation = "admin"
    muc_room_default_admins = { "supervisor@sinbad2.ujaen.es" }
    muc_tombstones = false

    muc_room_locking = false
    muc_room_default_public = true
    muc_room_default_public_jids = true
    muc_room_default_persistent = true
    muc_room_default_members_only = false
    muc_room_default_moderated = false
    muc_room_default_changesubject = true
    muc_room_default_history_length = 10

-- Logs a consola (visibles con docker compose logs)
log = {
    { levels = { min = "info" }, to = "console" };
