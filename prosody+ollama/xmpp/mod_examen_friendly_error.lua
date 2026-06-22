-- =============================================================================
-- mod_examen_friendly_error.lua — Mensaje informativo para el modo "examen"
-- =============================================================================
-- Cuando un alumno arranca sus agentes (jugador/tablero) antes de que el
-- supervisor del profesor haya creado la sala MUC, el servidor (con la
-- directiva 'restrict_room_creation = "admin"' aplicada) responde con un
-- error de presencia genérico:
--     <error type="cancel"><not-allowed/></error>
-- Ese error, sin más contexto, es difícil de distinguir de otros errores
-- XMPP comunes (problemas de credenciales, problemas de TLS, etc.) y los
-- alumnos suelen perder tiempo buscando la causa equivocada.
--
-- Este módulo añade un elemento <text> en español al error de presencia
-- que se devuelve al cliente cuando el motivo es 'not-allowed' o
-- 'forbidden' y el remitente es la componente MUC (conference.<host>).
-- El texto explica con claridad la causa y la acción correctiva, de modo
-- que el alumno sepa que no se trata de un fallo de su código sino del
-- protocolo del modo examen.
--
-- INSTALACIÓN:
--   1. Colocar este fichero en la ruta de plugins de Prosody (en Docker:
--      /etc/prosody/modules-extra/mod_examen_friendly_error.lua) montada
--      desde el host como volumen de solo lectura.
--   2. Añadir la ruta a `plugin_paths` en prosody.cfg.lua:
--          plugin_paths = { "/etc/prosody/modules-extra" }
--   3. Añadir el módulo a `modules_enabled` GLOBAL (no a la componente
--      MUC, porque filtramos sobre sesiones c2s):
--          modules_enabled = { ..., "examen_friendly_error" }
--
-- VERIFICACIÓN:
--   python scripts/comprobar_acceso_examen.py
-- =============================================================================

local filters = require "util.filters";
local jid_split = require "util.jid".split;

-- ── Texto informativo (español) ──────────────────────────────────────────────
-- Empieza por una marca [Examen] para que el alumno reconozca al
-- vuelo que el mensaje viene del módulo de la asignatura, y no del cliente
-- XMPP ni de slixmpp.
local TEXTO_INFORMATIVO = (
    "[Examen] No puedes crear ni unirte a la sala '%s'. "
    .. "Solo el supervisor del profesor (administrador del servidor) "
    .. "esta autorizado a crear salas en este servidor mientras dura "
    .. "el modo examen. Espera a que el profesor arranque su supervisor "
    .. "(`python supervisor_main.py --modo examen`) y vuelve a lanzar "
    .. "tus agentes. Si ves este mensaje despues de la senal de inicio "
    .. "del examen, avisa al profesor: la sala todavia no existe."
);

local NS_STANZAS = "urn:ietf:params:xml:ns:xmpp-stanzas";
local PREFIJO_MUC = "examen.";


-- ── Filtro de stanzas salientes ──────────────────────────────────────────────
-- Se ejecuta justo antes de que la stanza se serialice al socket TCP del
-- cliente. Si detecta una presencia de error con condición 'not-allowed' o
-- 'forbidden' procedente de una componente MUC, le añade el <text>
-- informativo (sustituyendo cualquier <text> previo).
-- Condiciones de error que devuelve Prosody cuando un cliente no
-- autorizado intenta crear o unirse a una sala MUC inexistente con la
-- directiva 'restrict_room_creation = "admin"' activa. La condición
-- exacta varía con la versión de Prosody:
--   - 'item-not-found': el cliente no es admin, así que para él la
--                       sala "no existe" (Prosody no le revela que
--                       habría podido crearse).
--   - 'not-allowed':    versiones que sí indican explícitamente la
--                       restricción de creación.
--   - 'forbidden':      otras restricciones (ej. members_only).
local CONDICIONES_INTERESANTES = {
    ["item-not-found"] = true,
    ["not-allowed"] = true,
    ["forbidden"] = true,
};

local function detectar_condicion(elemento_error)
    for nombre, _ in pairs(CONDICIONES_INTERESANTES) do
        if elemento_error:get_child(nombre, NS_STANZAS)
            or elemento_error:get_child(nombre) then
            return nombre;
        end
    end
    return nil;
end

local function filtrar_presencia_saliente(stanza, session)
    if not stanza or stanza.name ~= "presence" then
        return stanza;
    end
    if stanza.attr.type ~= "error" then
        return stanza;
    end

    local origen = stanza.attr.from;
    if not origen then
        return stanza;
    end

    -- Solo enriquecer errores procedentes del componente MUC.
    local _, host = jid_split(origen);
    if not host or host:sub(1, #PREFIJO_MUC) ~= PREFIJO_MUC then
        return stanza;
    end

    local elemento_error = stanza:get_child("error");
    if not elemento_error then
        return stanza;
    end

    local condicion = detectar_condicion(elemento_error);
    if not condicion then
        return stanza;
    end

    module:log("debug",
        "Enriqueciendo error MUC '%s' destinado a %s con texto informativo",
        condicion, stanza.attr.to or "?");

    -- Sustituir cualquier <text> previo (los hay genéricos en algunas
    -- versiones de Prosody como "Room creation is restricted") por el
    -- nuestro. `:maptags()` recorre los hijos directos y el callback
    -- devuelve `nil` para los que se quieren descartar.
    elemento_error:maptags(function(hijo)
        if hijo.name == "text" and hijo.attr.xmlns == NS_STANZAS then
            return nil;
        end
        return hijo;
    end);

    local sala_local = origen:match("^([^@]+)@") or "?";
    elemento_error:tag(
        "text", { xmlns = NS_STANZAS }
    ):text(string.format(TEXTO_INFORMATIVO, sala_local)):up();

    return stanza;
end


-- ── Registro del filtro en cada sesión c2s ───────────────────────────────────
local function registrar_filtro_en_sesion(sesion)
    if not sesion then
        return;
    end
    filters.add_filter(sesion, "stanzas/out", filtrar_presencia_saliente);
end

-- El hook recibe una tabla `event` con la sesión en `event.session`.
-- También se prueban otros nombres de evento por compatibilidad con
-- distintas versiones de Prosody (algunas usan 'c2s-authenticated').
-- Se hookean varios eventos del ciclo de vida de la sesión c2s para
-- garantizar que el filtro queda instalado antes de la primera
-- presencia que envía el cliente. 'resource-bind' es el más temprano
-- de los tres, y es el que efectivamente se dispara en la versión de
-- Prosody usada por el contenedor del proyecto.
module:hook("c2s-session-online", function(event)
    registrar_filtro_en_sesion(event and event.session);
end);
module:hook("c2s-authenticated", function(event)
    registrar_filtro_en_sesion(event and event.session);
end);
module:hook("resource-bind", function(event)
    registrar_filtro_en_sesion(event and event.session);
end);

-- También para sesiones que ya estuvieran abiertas en el momento de cargar
-- el módulo (típicamente, ninguna en el primer arranque, pero útil si se
-- recarga el módulo en caliente).
if prosody and prosody.full_sessions then
    for _, sesion in pairs(prosody.full_sessions) do
        registrar_filtro_en_sesion(sesion);
    end
end

module:log("info",
    "Modulo examen_friendly_error cargado: errores MUC 'not-allowed' "
    .. "se enriqueceran con texto informativo en espanol.");
