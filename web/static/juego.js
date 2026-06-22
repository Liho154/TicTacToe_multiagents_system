async function actualizarTablero() {
            try {
                // 1. Pedir datos al servidor Python
                const respuesta = await fetch('/game/state');

                if (!respuesta.ok) {
                    console.error("El servidor Python dio un error:", respuesta.status);
                    return;
                }

                const estado = await respuesta.json();

                // 🔥 CHIVATO: Imprime en la consola oculta del navegador lo que le llega de Python
                console.log("Datos recibidos de Python:", estado);

                // 2. Pintar datos seguros
                document.getElementById('estado').innerText = estado.estado_partida ? estado.estado_partida.toUpperCase() : '-';
                document.getElementById('turno').innerText = estado.turno_actual || '-';

                document.getElementById('jugador-x').innerText = (estado.jugadores && estado.jugadores.X) ? estado.jugadores.X : 'Esperando...';
                document.getElementById('jugador-o').innerText = (estado.jugadores && estado.jugadores.O) ? estado.jugadores.O : 'Esperando...';

                document.getElementById('ganador').innerText = estado.ganador || '-';

                // 3. Pintar Rejilla
                if (estado.tablero) {
                    estado.tablero.forEach((valor, indice) => {
                        let celda = document.getElementById(`celda-${indice}`);
                        if (celda) {
                            celda.innerText = valor;
                            // Limpiamos clases previas
                            celda.classList.remove('ficha-X', 'ficha-O');
                            // Añadimos la clase de color según la ficha
                            if (valor === 'X') celda.classList.add('ficha-X');
                            if (valor === 'O') celda.classList.add('ficha-O');
                        }
                    });
                }

                // 4. Pintar Historial
                const listaHistorial = document.getElementById('historial');
                listaHistorial.innerHTML = '';
                if (estado.historial) {
                    estado.historial.forEach((movimiento, turno) => {
                        const li = document.createElement('li');
                        const jugador = Object.keys(movimiento)[0];
                        const casilla = movimiento[jugador];
                        li.innerText = `Turno ${turno + 1}: Jugador ${jugador} -> casilla ${casilla}`;
                        listaHistorial.appendChild(li);
                    });
                }

            } catch (error) {
                console.error("Error catastrófico en el JavaScript:", error);
            }
        }

        // Arrancamos el motor a 1 fotograma por segundo
        setInterval(actualizarTablero, 1000);
        actualizarTablero();