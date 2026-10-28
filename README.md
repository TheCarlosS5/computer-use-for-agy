# Ghosthand

> Antes «computer-use». «Computer Use» es el nombre del producto de otras empresas, así que el proyecto
> se llama **Ghosthand** (mano fantasma: un cursor virtual que trabaja por ti). El comando sigue siendo `cu` y
> la carpeta se mantiene para no romper las configuraciones MCP ya registradas.

Control del escritorio de Windows para cualquier agente de IA, al estilo del Computer Use de Codex:
un **cursor virtual del agente** (flecha con la etiqueta del agente) vuela con animación hasta cada
objetivo, muestra una onda al hacer clic, y el ratón real del usuario solo se toma un instante y
vuelve a su sitio. Python puro + Win32 (ctypes), sin dependencias.

| Archivo | Qué es |
|---|---|
| `server.py` | Servidor MCP por stdio (y daemon HTTP con `--http`) |
| `overlay.py` | Cursor virtual, marco de sesión y vigilancia de intervención del usuario |
| `capture.py` | Captura con DXGI Desktop Duplication (COM vía ctypes) |
| `uia.ps1` | Lista elementos de UI Automation (lo invoca `ui_elements`) |
| `ocr.ps1` | OCR nativo de Windows (`ocr`, `click_text`, `fill`, `wait_text`) |
| `cu.py`, `bin/cu.cmd` | CLI para agentes que solo tienen terminal |
| `test_harness.py` | Prueba de extremo a extremo con una ventana Tk |
| `bench/` | Benchmarks: ventana de tarea, latencia, guion y resumen de trazas de agy |

## Herramientas

`screenshot`, `click`, `double_click`, `right_click`, `move` (hover), `drag`, `scroll`,
`type` / `key` (con `window` opcional: solo actúan si esa ventana está activa), `open_app`
(abre desde "Todas las apps" de Inicio y trae la ventana al frente; acepta nombres en español),
`ui_elements` (botones/campos/menús de la ventana activa **en texto**, vía UI Automation),
`click_element` (clic por nombre; `window="barra de tareas"` también), `list_windows`, `focus_window`,
`zoom` (amplía una zona con cuadrícula fina etiquetada en coordenadas de captura), `cursor_position`,
`wait`, `hide_cursor`.

Herramientas de velocidad y de agentes sin visión (v0.4):

- `batch(steps=[{tool, ...}])`: varias acciones en una sola llamada MCP, una sola captura al final.
- `ocr`, `click_text`, `fill(label, text)`, `wait_text`: texto visible con coordenadas (Windows.Media.Ocr) para apps
  cuyos controles UI Automation no nombra (Tk, Qt, canvas, juegos). `ui_elements` hace OCR solo cuando UIA no da nombres.
- Espera adaptativa tras cada acción (`CU_SETTLE_MAX`, `CU_SETTLE_QUIET`): se corta en cuanto la pantalla deja de
  cambiar. `CU_SPEED` acelera el vuelo del cursor. `screenshot` acepta `grid=true` (cuadrícula cada 100 px con coordenadas). Las coordenadas van en el espacio de la imagen que devuelve `screenshot`.

Cada acción devuelve la ventana activa (título, programa, rectángulo) y una captura nueva.
Las instrucciones de uso viajan en el handshake MCP (`instructions`) y en `cu instructions`.

## Seguridad y presencia (estilo Codex)

- Marco pulsante del color del agente en los 4 bordes + aviso "<agente> está usando tu PC · Esc para detener".
- Si el usuario hace **clic o pulsa una tecla en la ventana del agente** (o en la barra de tareas), la
  siguiente acción del agente no se ejecuta y recibe `PAUSA` (debe volver a mirar). Si el usuario usa
  **otra** ventana (p. ej. chatea con el agente en la terminal) el agente sigue y solo recibe un aviso.
  **Esc** físico sobre la ventana del agente lo detiene (`DETENIDO`, 120 s).
  Las pulsaciones inyectadas por el propio agente se ignoran (hooks LL con flag `INJECTED`).
- Captura con DXGI Desktop Duplication (ve menú Inicio y paneles modernos); GDI como respaldo.
  El overlay se excluye de las capturas.

## Conexión

**MCP (Claude Code, Codex, Antigravity, Gemini CLI, VS Code, Cursor…):**
```json
{ "command": "C:\\Users\\Admin\\AppData\\Local\\Programs\\Python\\Python314\\python.exe",
  "args": ["-I", "C:\\Users\\Admin\\dev\\computer-use\\server.py"] }
```
Ya registrado en:
- Claude Code (usuario): `desktop-control` (el nombre `computer-use` está reservado allí)
- Codex: `~/.codex/config.toml` → `[mcp_servers.computer-use]`
- Antigravity IDE/CLI: `~/.gemini/config/mcp_config.json`
- VS Code: `%APPDATA%\Code\User\mcp.json`

**Terminal (cualquier agente):** `cu` está en el PATH de usuario.
```
cu screenshot            -> C:\...\cu_screenshot.png 1280x720   (abre la imagen para verla)
cu click 640 360
cu type "hola"
cu key ctrl+s
cu scroll 640 400 3
cu stop
```
El primer comando arranca un daemon en `127.0.0.1` (puerto aleatorio, token en
`%LOCALAPPDATA%\computer-use\daemon.json`) que se apaga solo tras 30 min sin uso.

## Configuración (variables de entorno)

`CU_AUTO_SCREENSHOT` (1; 0 = acciones solo en texto salvo `drag`) · `CU_GRID` (0) · `CU_CAPTURE` (`dxgi`|`gdi`) ·
`CU_MAX_WIDTH` (1280) · `CU_SCREEN` (`primary`|`all`) · `CU_RESTORE_CURSOR` (1) · `CU_OVERLAY` (1) ·
`CU_AGENT_NAME` (Claude) · `CU_ACCENT` (D97757) · `CU_IDLE_HIDE` (45 s) · `CU_DAEMON_IDLE_EXIT` (1800 s)

Para que cada agente tenga su propia etiqueta, añade p. ej. `"env": {"CU_AGENT_NAME": "Gemini"}`
en su configuración MCP.

## Límites

- No puede controlar ventanas elevadas (administrador/UAC) si el servidor no corre elevado.
- El teclado va a la ventana con foco; haz clic en el campo antes de `type`.
- `ui_elements` tarda ~6 s (arranca Windows PowerShell) y no ve apps con controles dibujados a mano
  (p. ej. la calculadora clásica `calc1.exe`): ahí solo sirve la captura.
- La búsqueda de Inicio de esta PC no devuelve resultados; por eso `open_app` usa la lista de apps.
- Antigravity CLI guarda las capturas como archivo: el modelo solo las ve si las abre.
