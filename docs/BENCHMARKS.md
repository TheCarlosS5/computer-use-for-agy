# Benchmarks (2026-10-28)

PC: Windows 11, pantalla 1920x1080 (captura 1280x720). Agentes: Claude (esta sesion) y Antigravity CLI (`agy`,
gemini-3.8-flash-medium). Todas las tareas se verifican por un criterio objetivo (log de la app o captura), no por
lo que el agente dice: agy ya reporto un exito falso (escribio en una pestaña del usuario y afirmo haberlo hecho).

## Latencia de herramientas (servidor, sin modelo)

| Herramienta | Antes | Despues |
|---|---|---|
| screenshot | 58 ms | 46 ms |
| click | ~995 ms | ~550 ms |
| key / type (1 tecla) | ~480 ms | ~110 ms de espera + vuelo no bloqueante |
| espera tras accion | 400 ms fijos | 110 ms con pantalla quieta (max 400) |

## CU Bench (ventana Tk: escribir "Ana", marcar casilla, pulsar Enviar)

| Ejecucion | Resultado | Tiempo |
|---|---|---|
| Guion con `batch`+`fill`+`click_text` (techo, sin modelo) | OK | 3.6 s |
| agy flash-low, servidor antiguo | FALLO (2 envios vacios) | >200 s |
| agy flash-medium, servidor antiguo | no termino (UIA no ve controles Tk) | >200 s |
| agy flash-medium + OCR/batch | OK | 67 s |
| agy flash-medium + OCR/batch (otra corrida) | OK | 140 s |
| agy flash-medium + `fill` + referencia rapida | OK | 54 s |
| Claude, 4 llamadas sueltas (servidor antiguo) | OK | ~2 s de herramienta, ~20 s de pared |

La variacion de agy es casi toda latencia del modelo (turnos de ~2 s cada uno, 8 de ellos solo leyendo los `.json`
de las herramientas). Las herramientas pasan de ~9 s a ~4 s por tarea.

## Trello (tablero + 3 listas + 3 tarjetas, Brave, cuenta del usuario)

| Agente | Tiempo | Notas |
|---|---|---|
| Claude | ~63 s (~35 s sin el desvio) | `type` multilinea perdio el foco tras el primer Enter: corregido con espera tras Enter |
| agy | 84 s | resultado identico, 15 llamadas MCP con `batch` + `ocr` |

## Canva (post de Instagram "Ghosthand")

| Agente | Resultado | Tiempo |
|---|---|---|
| agy | NO termino: eligio plantilla, tecleo el nombre del diseno dentro de un circulo en el lienzo | 295 s (limite) |
| Claude (retomando el diseno de agy) | OK: titulo Poppins bold 92, subtitulo violeta, pie; nombre del diseno | ~2 min 15 s, ~22 llamadas |

Conclusion: en UI con estado y feedback visual (Canva) el cuello de botella es el criterio visual del modelo, no la
velocidad de la herramienta; en formularios y tableros agy con `batch`/OCR queda a ~1.3x de Claude.

## Precision del cursor (`bench/cursor_accuracy.py`)

7 destinos (esquinas, centro, saltos largos): error del cursor del agente 0 px en todos; el raton real del usuario
vuelve a su sitio tras cada clic; ~250 ms por clic en modo texto.

## CLI `cu` (agentes solo con terminal)

`cu ocr`, `cu click_text`, `cu fill`, `cu wait_text` y `cu batch -` verificados contra CU Bench (DONE en el log).

## agy: que modelo usar con Ghosthand (CU Bench, herramientas v0.4, 2026-10-28 ~00:30)

| Modelo | Tiempos | Exito |
|---|---|---|
| gemini-3.8-flash-low | 24 s, 22 s, 27 s | 3/3 |
| gemini-3.8-flash-medium | 54 s, 67 s, 140 s | 3/3 |
| gemini-3.8-flash-high | 67 s | 1/1 |

Con herramientas que ya devuelven texto accionable (OCR, `fill`, `batch`) razonar mas no ayuda: `flash-low` es el
mas rapido y igual de fiable. Recomendado para tareas de formularios/tableros: `agy --model gemini-3.8-flash-low`.
Para diseno visual (Canva) ningun modelo flash fue suficiente.

## Trello, tarea corta con flash-low (anadir una tarjeta a un tablero existente)

agy `gemini-3.8-flash-low`: **37 s**, 8 llamadas MCP (ocr + clics + un batch), verificado con captura (tarjeta visible en
«En curso»). Antes (flash-medium, crear tablero completo): 84 s.
