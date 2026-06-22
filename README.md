# Sistema Multiagente Tic-Tac-Toe (SPADE)

## 1. Identificación y Descripción

- **Alumno:** Julio Gallegos Rojas

- **Descripción breve:** Este proyecto implementa un sistema distribuido de agentes inteligentes para la ejecución y supervisión de partidas de Tic-Tac-Toe (Tres en Raya). Utiliza la librería SPADE y se apoya en el protocolo XMPP para la comunicación en tiempo real a través de salas MUC (Multi-User Chat).

### Arquitectura del Sistema

- **Agente Tablero (`AgenteTablero`):** Actúa como servidor de juego y árbitro, gestionando la lógica de la partida y notificando estados a través de una interfaz web integrada (puertos configurables como 10000 o 1008x).

- **Agente Jugador (`AgenteJugador`):** Descubre dinámicamente tableros en la sala MUC, gestiona múltiples partidas simultáneas y utiliza estrategias de juego para realizar movimientos válidos.

- **Agente Supervisor (`AgenteSupervisor`):** Monitoriza las salas para detectar partidas finalizadas (vía presencia `finished`) y solicita informes mediante el protocolo FIPA-Request.


---

## 2. Instalación

Para instalar las dependencias necesarias en un entorno limpio, ejecute:

```bash
pip install -r requirements.txt
```

---

## 3. Configuración (`config/config.yaml`)

El sistema se adapta al entorno mediante perfiles definidos en el archivo de configuración.

### Perfil Local (Prosody Local)

```yaml
perfil_activo: "local"
perfiles:
  local:
    dominio: "localhost"
    servicio_muc: "conference.localhost"
    usuario: "tu_usuario"
    password: "tu_password"
```

---

## 4. Ejecución del Sistema

El sistema se lanza mediante el script principal, el cual lee la configuración de agentes desde `agents.yaml`.

```bash
python main.py
```

### Comandos de Tests

Para validar el sistema y asegurar que el profesor pueda evaluar la implementación, ejecute las siguientes baterías de pruebas:

**1. Test de Protocolo FIPA-Request**
Valida el flujo completo de solicitud y entrega de informes entre el Supervisor y el Tablero.

```bash
pytest tests/test_protocolo_informe.py
```

**2. Test de Lógica de Partida**
Verifica que el Tablero gestione correctamente los turnos, victorias y empates.

```bash
pytest tests/test_logica_tablero.py
```

**3. Test de Descubrimiento MUC**
Asegura que los agentes pueden unirse a las salas y localizar a sus pares.

```bash
pytest tests/test_conectividad.py
```

## 5. Puesta en marcha

**1. Instalación** completa del fichero requirements.txt según se explica arriba, importante usar python 3.12 ya que es la versión mas estable para esta aplicación.

**2. Correcta configuración** del fichero config.yaml, el fichero agents.yaml funciona correctamente sin modificaciones.

**3. Servidor prosody** funcionando en un contenedor docker, para ello crear docker-compose con la configuración de la carpeta "prosody+ollama".

**4. Ejecutar el fichero main.py** y acceder al enlace localhost que proporciona la consola al ejecutar para ver como juegan. Las partidas son siempre las mismas debido a que todos usan el algoritmo minimax, por lo que siempre juegan igual.