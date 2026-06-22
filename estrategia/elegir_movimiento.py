import math


def _es_ganador(tablero, simbolo):
    """Verifica si el símbolo dado tiene una línea ganadora."""
    lineas_ganadoras = [
        [0, 1, 2], [3, 4, 5], [6, 7, 8],  # Filas
        [0, 3, 6], [1, 4, 7], [2, 5, 8],  # Columnas
        [0, 4, 8], [2, 4, 6]  # Diagonales
    ]
    for linea in lineas_ganadoras:
        if tablero[linea[0]] == tablero[linea[1]] == tablero[linea[2]] == simbolo:
            return True
    return False


def _tablero_lleno(tablero):
    """Verifica si ya no quedan casillas vacías (' ')."""
    return " " not in tablero


def _minimax(tablero, profundidad, es_maximizador, alpha, beta, mi_simbolo, rival_simbolo):
    """Algoritmo Minimax recursivo con Poda Alfa-Beta."""
    # Casos base: evaluar estados terminales
    if _es_ganador(tablero, mi_simbolo):
        # Restamos la profundidad para preferir victorias rápidas
        return 10 - profundidad
    if _es_ganador(tablero, rival_simbolo):
        # Sumamos la profundidad para preferir derrotas lentas
        return -10 + profundidad
    if _tablero_lleno(tablero):
        return 0  # Empate

    if es_maximizador:
        max_eval = -math.inf
        for i in range(9):
            if tablero[i] == " ":
                tablero[i] = mi_simbolo
                evaluacion = _minimax(tablero, profundidad + 1, False, alpha, beta, mi_simbolo, rival_simbolo)
                tablero[i] = " "  # Deshacer el movimiento

                max_eval = max(max_eval, evaluacion)
                alpha = max(alpha, evaluacion)
                if beta <= alpha:
                    break  # Poda Alfa-Beta: corta ramas inútiles
        return max_eval

    else:
        min_eval = math.inf
        for i in range(9):
            if tablero[i] == " ":
                tablero[i] = rival_simbolo
                evaluacion = _minimax(tablero, profundidad + 1, True, alpha, beta, mi_simbolo, rival_simbolo)
                tablero[i] = " "  # Deshacer el movimiento

                min_eval = min(min_eval, evaluacion)
                beta = min(beta, evaluacion)
                if beta <= alpha:
                    break  # Poda Alfa-Beta
        return min_eval


def elegir_movimiento(tablero, mi_simbolo):
    """
    Función pura que calcula el movimiento óptimo.

    :param tablero: Lista de 9 elementos, ej: ['X', ' ', 'O', ' ', 'X', ' ', ' ', ' ', ' ']
    :param mi_simbolo: String 'X' o 'O'
    :return: int (0-8) con la posición elegida.
    """
    rival_simbolo = 'O' if mi_simbolo == 'X' else 'X'
    mejor_valor = -math.inf
    mejor_movimiento = -1

    tablero_temp = tablero.copy()

    for i in range(9):
        if tablero_temp[i] == " ":
            # Simulamos el movimiento
            tablero_temp[i] = mi_simbolo

            # Llamamos a Minimax asumiendo que el siguiente turno es del rival (minimizador)
            valor_movimiento = _minimax(tablero_temp, 0, False, -math.inf, math.inf, mi_simbolo, rival_simbolo)

            # Deshacemos el movimiento
            tablero_temp[i] = " "

            if valor_movimiento > mejor_valor:
                mejor_valor = valor_movimiento
                mejor_movimiento = i

    return mejor_movimiento