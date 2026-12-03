<div align="center">

<img src="docs/images/ghosthand-banner.png" alt="Ghosthand - Computer Use MCP Server for Windows" width="100%" />

<br />

[![License: MIT](https://img.shields.io/badge/License-MIT-A8DAB5?style=flat&labelColor=1E2536&logoColor=white)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-A8C7FA?style=flat&labelColor=1E2536&logo=python&logoColor=A8C7FA)](https://www.python.org/)
[![Platform: Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-C2E7FF?style=flat&labelColor=1E2536&logo=windows&logoColor=C2E7FF)](https://www.microsoft.com/windows)
[![Dependencies: Zero](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib)-EADDFF?style=flat&labelColor=1E2536)](#-arquitectura)
[![Protocol: MCP + CLI](https://img.shields.io/badge/Protocol-MCP%20%2B%20CLI-FFDCC2?style=flat&labelColor=1E2536)](#-setup-e-instalación)

**Control nativo del escritorio de Windows para cualquier agente de IA (Antigravity, Claude Code, Codex, VS Code, Cursor y CLI).**  
Python puro + Win32 (`ctypes`) + DXGI Desktop Duplication + UI Automation + `Windows.Media.Ocr`, **sin instalar un solo paquete externo**.

[Qué hace](#-qué-hace) · [Demostración visual](#-demostración-visual) · [Arquitectura](#-arquitectura) · [Setup e instalación](#-setup-e-instalación) · [Herramientas](#-referencia-de-herramientas-23-tools) · [Seguridad](#-seguridad-y-control-humano) · [Contributors](#-contributors)

</div>

---

> **Nota sobre el nombre:** «Computer Use» es el nombre comercial de productos de terceros, por lo que el proyecto se denomina **Ghosthand** (*mano fantasma*: un cursor virtual que trabaja por ti). El comando CLI (`cu`) y la carpeta (`computer-use`) se mantienen compatibles con las configuraciones MCP existentes.

---

## ✨ Qué hace

**Ghosthand** permite que un agente de IA vea la pantalla, inspeccione botones/textos y opere aplicaciones reales de Windows con la misma naturalidad que una persona:

- **Cursor virtual animado y visible:** una flecha con el nombre y color del agente (`Antigravity`, `Claude`, `Gemini`, etc.) vuela hasta cada objetivo y dibuja una onda al hacer clic.
- **Sin secuestrar tu ratón:** toma prestado el puntero físico solo el instante del clic y lo devuelve a su posición original (`CU_RESTORE_CURSOR=1`).
- **Tres formas de entender la pantalla:**
  1. **UI Automation (`ui_elements`, `click_element`):** lee árboles de controles en texto puro (muy rápido y sin gastar visión).
  2. **OCR nativo de Windows (`ocr`, `click_text`, `fill`, `wait_text`):** usa `Windows.Media.Ocr` (WinRT) para apps dibujadas a mano, canvas, Tk, Qt o navegadores.
  3. **Visión de alta precisión (`screenshot`, `grid=true`, `zoom`):** captura con **DXGI Desktop Duplication** (ve menú Inicio y paneles modernos, con respaldo GDI) y dibuja cuadrículas con coordenadas exactas.
- **Ejecución por lotes (`batch`) y espera adaptativa:** encadena múltiples pasos en una sola llamada MCP y detecta automáticamente cuándo la pantalla deja de cambiar.
- **CLI universal (`cu`):** cualquier agente o script de terminal puede controlar el escritorio hablando con un daemon HTTP local persistente (`127.0.0.1` + bearer token).

---

## 🖼️ Demostración visual

Con `screenshot(grid=true)`, Ghosthand superpone una cuadrícula magenta cada `100 px` (con etiquetas en los bordes) en el espacio exacto de coordenadas que usan `click`, `drag` y `zoom`:

<p align="center">
  <img src="docs/images/grid-demo.png" alt="Captura real con cuadrícula de coordenadas de Ghosthand (grid=true)" width="92%" />
</p>

> Captura real tomada con el propio servidor MCP usando `screenshot(grid=true)` en resolución `1280x720`.

---

## 🏗️ Arquitectura

Todo el proyecto corre **100 % con la biblioteca estándar de Python (`ctypes`)** y APIs integradas de Windows 10/11:

<p align="center">
  <img src="docs/images/architecture.png" alt="Diagrama de arquitectura de Ghosthand" width="95%" />
</p>

| Archivo / Carpeta | Responsabilidad |
|---|---|
| `server.py` | Servidor MCP por `stdio` y daemon HTTP local (`--http`) con las 23 herramientas y espera adaptativa. |
| `overlay.py` | Cursor virtual animado, marco pulsante de sesión, cartel de estado y hooks de bajo nivel (`PAUSA` / `Esc`). |
| `capture.py` | Captura rápida vía **DXGI Desktop Duplication** (COM sobre `ctypes`) con respaldo automático GDI y cuadrícula. |
| `uia.ps1` | Consulta de elementos de interfaz vía **Windows UI Automation** (`ui_elements`, `click_element`). |
| `ocr.ps1` | Reconocimiento de texto nativo con **`Windows.Media.Ocr`** (`ocr`, `click_text`, `fill`, `wait_text`). |
| `cu.py` / `bin/cu.cmd` | Cliente CLI para usar Ghosthand desde cualquier terminal o agente sin soporte MCP. |
| `test_harness.py` | Prueba de extremo a extremo sobre una ventana Tkinter real (`click`, `type`, `key`, `drag`, `scroll`). |
| `bench/` y `docs/BENCHMARKS.md` | Suite de benchmarks de latencia, precisión del cursor y métricas de ejecución con agentes. |

---

## 🚀 Setup e instalación

### Opción 1 · Configuración automática con Antigravity (recomendada)

Si ya usas **Antigravity CLI o IDE**, no necesitas editar archivos a mano: simplemente pídele a Antigravity que lo instale y configure por ti con un prompt como este:

```text
Clona https://github.com/TheCarlosS5/computer-use-for-agy.git, detecta mi Python 3.10+ en Windows, configura automáticamente el servidor MCP "computer-use" en mi archivo de configuración (~/.gemini/config/mcp_config.json) apuntando a server.py con "-I", y verifica que funcione.
```

Antigravity se encargará de clonar el repositorio, ubicar tu ejecutable de `python.exe` (sin necesidad de instalar paquetes con `pip`), registrar el servidor MCP con `CU_AGENT_NAME: "Antigravity"` y dejar listo el CLI `cu` si lo deseas.

---

### Opción 2 · Configuración manual

#### 1. Requisitos previos

- **Sistema operativo:** Windows 10 o Windows 11 (sesión de escritorio interactiva, sin bloqueo de pantalla).
- **Python:** Python **3.10 o superior** (no requiere `pip install` ni entorno virtual).
- **PowerShell:** incluido por defecto en Windows (usado para UIA y OCR nativo).

#### 2. Clonar el repositorio

```powershell
git clone https://github.com/TheCarlosS5/computer-use-for-agy.git
cd computer-use-for-agy
```

> Sustituye `C:\ruta\a\python.exe` y `C:\ruta\a\computer-use-for-agy` por tus rutas locales exactas en los ejemplos siguientes.

#### 3. Conectar como servidor MCP

<details open>
<summary><strong>Antigravity CLI / IDE</strong> (<code>~/.gemini/config/mcp_config.json</code>)</summary>

```json
{
  "mcpServers": {
    "computer-use": {
      "command": "C:\\ruta\\a\\python.exe",
      "args": [
        "-I",
        "C:\\ruta\\a\\computer-use-for-agy\\server.py"
      ],
      "env": {
        "CU_AGENT_NAME": "Antigravity",
        "CU_ACCENT": "4285F4"
      }
    }
  }
}
```

</details>

<details>
<summary><strong>Claude Code</strong> (nombre recomendado: <code>desktop-control</code>)</summary>

> En Claude Code el nombre `computer-use` está reservado internamente, por lo que se recomienda registrarlo como `desktop-control`:

```powershell
claude mcp add desktop-control -s user -- C:\ruta\a\python.exe -I C:\ruta\a\computer-use-for-agy\server.py
```

O en `~/.claude.json`:

```json
{
  "mcpServers": {
    "desktop-control": {
      "command": "C:\\ruta\\a\\python.exe",
      "args": ["-I", "C:\\ruta\\a\\computer-use-for-agy\\server.py"],
      "env": {
        "CU_AGENT_NAME": "Claude",
        "CU_ACCENT": "D97757"
      }
    }
  }
}
```

</details>

<details>
<summary><strong>Codex CLI</strong> (<code>~/.codex/config.toml</code>)</summary>

```toml
[mcp_servers.computer-use]
command = "C:\\ruta\\a\\python.exe"
args = ["-I", "C:\\ruta\\a\\computer-use-for-agy\\server.py"]

[mcp_servers.computer-use.env]
CU_AGENT_NAME = "Codex"
CU_ACCENT = "10A37F"
```

</details>

<details>
<summary><strong>VS Code / Cursor</strong> (<code>%APPDATA%\Code\User\mcp.json</code>)</summary>

```json
{
  "servers": {
    "computer-use": {
      "type": "stdio",
      "command": "C:\\ruta\\a\\python.exe",
      "args": ["-I", "C:\\ruta\\a\\computer-use-for-agy\\server.py"],
      "env": {
        "CU_AGENT_NAME": "Copilot",
        "CU_ACCENT": "6E40C9"
      }
    }
  }
}
```

</details>

#### 4. Usar desde la terminal con el CLI `cu` (opcional)

1. Ajusta la ruta de `python.exe` dentro de `bin/cu.cmd` (o usa `python -I cu.py`).
2. Agrega la carpeta `bin\` al `PATH` de usuario en Windows.
3. Prueba los comandos directamente:

```powershell
cu instructions
cu screenshot captura.png --grid
cu open_app "Bloc de notas"
cu type "Hola desde Ghosthand!"
cu key ctrl+s
cu stop
```

El primer comando arranca automáticamente un daemon en `127.0.0.1` (puerto aleatorio con token en `%LOCALAPPDATA%\computer-use\daemon.json`) que mantiene vivo el cursor virtual entre llamadas y se apaga tras 30 minutos sin uso.

---

## 🛠️ Referencia de herramientas (23 tools)

Todas las coordenadas están en el espacio de píxeles de `screenshot` (`CU_MAX_WIDTH`, por defecto `1280` px de ancho).

| Categoría | Herramienta | Descripción |
|---|---|---|
| **Visión** | `screenshot(grid?)` | Captura pantalla PNG + ventana activa. Con `grid=true` dibuja cuadrícula magenta cada 100 px. |
| | `zoom(x, y, w, h)` | Amplía una región con cuadrícula fina en coordenadas reales de captura. |
| **Inspección** | `ui_elements(window?)` | Lista en texto botones, inputs y menús con sus coordenadas centrales (soporta `"barra de tareas"`). |
| | `ocr(window?)` | Lee texto visible con coordenadas vía `Windows.Media.Ocr` (`window="pantalla"` lee todo). |
| | `list_windows()` | Lista ventanas abiertas, ejecutables, estado minimizado y rectángulos. |
| | `cursor_position()` | Devuelve la posición actual del cursor virtual del agente y del ratón real del usuario. |
| **Ratón** | `click(x, y, button?)` | Clic en `(x, y)` (`left`, `right`, `middle`). |
| | `double_click(x, y)` | Doble clic izquierdo en `(x, y)`. |
| | `right_click(x, y)` | Clic derecho en `(x, y)`. |
| | `move(x, y)` | Mueve el cursor virtual a `(x, y)` (*hover*). |
| | `drag(x1, y1, x2, y2)` | Arrastra con botón izquierdo desde `(x1, y1)` hasta `(x2, y2)`. |
| | `scroll(x, y, dx?, dy?)` | Rueda en `(x, y)` (`dy > 0` baja, `dy < 0` sube). |
| **Teclado** | `type(text, window?)` | Escribe texto Unicode completo en la ventana activa (opcionalmente verificando `window`). |
| | `key(keys, window?)` | Pulsa teclas o combinaciones (`"enter"`, `"ctrl+s"`, `"alt+f4"`, `"win+r"`). |
| **Semánticas** | `click_element(name, ...)` | Clic por nombre UIA (`"Guardar"`, `"Minimizar"`, etc.). |
| | `click_text(text, ...)` | Clic directo sobre texto visible encontrado por OCR (acepta `dx`, `dy`, `nth`, `double`). |
| | `fill(label, text, ...)` | Ubica la etiqueta por OCR, hace clic a su derecha o debajo (`where="below"`) y escribe. |
| | `wait_text(text, gone?, timeout?)` | Espera hasta que un texto aparezca o desaparezca (`gone=true`) en pantalla. |
| **Ventanas y flujo** | `open_app(name)` | Abre una app desde Inicio y la trae al frente (acepta nombres en español). |
| | `focus_window(title)` | Restaura y enfoca la primera ventana cuyo título o ejecutable coincida. |
| | `batch(steps)` | Ejecuta múltiples herramientas seguidas en una sola llamada (solo la última captura pantalla). |
| | `wait(seconds)` | Pausa N segundos (máx. 30 s) y devuelve nueva captura. |
| | `hide_cursor()` | Oculta el cursor virtual y el marco de sesión al terminar la tarea. |

### Ejemplo rápido con `batch`

```json
{
  "steps": [
    { "tool": "open_app", "name": "Bloc de notas" },
    { "tool": "type", "text": "Hola mundo desde Ghosthand", "window": "Bloc de notas" },
    { "tool": "key", "keys": "ctrl+s", "window": "Bloc de notas" }
  ]
}
```

---

## ⚙️ Variables de entorno

| Variable | Por defecto | Descripción |
|---|---|---|
| `CU_AGENT_NAME` | `Claude` | Nombre mostrado junto al cursor virtual y en el cartel superior. |
| `CU_ACCENT` | `D97757` | Color hex RGB del marco, cursor y onda de clic (ej. `4285F4`). |
| `CU_MAX_WIDTH` | `1280` | Ancho máximo (px) de las capturas devueltas al agente. |
| `CU_SCREEN` | `primary` | `primary` (monitor principal) o `all` (escritorio virtual completo). |
| `CU_AUTO_SCREENSHOT` | `1` | Si es `1`, cada acción devuelve automáticamente una nueva captura. |
| `CU_GRID` | `0` | Si es `1`, dibuja la cuadrícula por defecto en todas las capturas. |
| `CU_CAPTURE` | `dxgi` | Motor de captura preferido (`dxgi` o `gdi`). |
| `CU_RESTORE_CURSOR` | `1` | Devuelve el ratón real del usuario a su sitio tras cada clic. |
| `CU_OVERLAY` | `1` | Activa/desactiva el cursor virtual y marco visual (`0` para desactivar). |
| `CU_WATCH_USER` | `1` | Activa detección de intervención física (`PAUSA` / `Esc`). |
| `CU_IDLE_HIDE` | `45` | Segundos de inactividad antes de ocultar el overlay (`0` = nunca). |
| `CU_STOP_HOLD` | `120` | Segundos de bloqueo tras pulsar `Esc` (`DETENIDO`). |
| `CU_DAEMON_IDLE_EXIT` | `1800` | Segundos de inactividad antes de apagar el daemon HTTP de `cu`. |

---

## 🛡️ Seguridad y control humano

1. **Marco visual activo:** mientras el agente actúa, aparece un borde pulsante del color configurado y el aviso *«`<agente>` está usando tu PC · Esc para detener»*.
2. **Estado `PAUSA`:** si haces clic o presionas una tecla sobre la ventana donde trabaja el agente (o la barra de tareas), la siguiente acción se cancela automáticamente y devuelve `PAUSA` para obligar al agente a mirar de nuevo.
3. **Estado `DETENIDO`:** pulsar la tecla física **`Esc`** sobre la ventana del agente detiene todas las acciones durante `CU_STOP_HOLD` segundos (`120 s`).
4. **Límite de privilegios:** el servidor corre sin elevación; si una ventana administrativa (UAC) pasa a primer plano, `SendInput` se bloquea de forma segura.

Consulta [`SECURITY.md`](SECURITY.md) para más detalles sobre el modelo de seguridad y cómo reportar vulnerabilidades.

---

## 🧪 Pruebas y Benchmarks

Ejecuta la prueba de extremo a extremo (requiere sesión interactiva de escritorio, no sesión sin interfaz):

```powershell
mkdir out_test
python -I test_harness.py out_test
```

Puedes revisar las mediciones de latencia, precisión del cursor y comparativas de modelos en [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md) y en la carpeta [`bench/`](bench/).

---

## 🤝 Cómo contribuir

¡Las contribuciones son bienvenidas! Por favor revisa:

- [`CONTRIBUTING.md`](CONTRIBUTING.md) — Reglas de diseño (*zero dependencies*), pruebas y flujo de Pull Requests.
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — Código de conducta de la comunidad.
- [Abrir un Bug Report](.github/ISSUE_TEMPLATE/bug_report.md) o [Proponer una mejora](.github/ISSUE_TEMPLATE/feature_request.md).

---

## 👥 Contributors

Gracias a quienes hicieron posible **Ghosthand (`computer-use-for-agy`)**:

- **[@TheCarlosS5](https://github.com/TheCarlosS5)** (Carlos Stiven Gutierrez Ramirez) — Creador, mantenedor del proyecto, arquitectura e integración con Antigravity y entornos Windows.
- **Claude (Anthropic)** — Co-autoría inicial del servidor MCP, `overlay.py`, `capture.py` (DXGI), herramientas OCR/UIA y suite de benchmarks.
- **Antigravity (Google DeepMind)** — Pruebas reales en escritorio, documentación visual y empaquetado Open Source.

<a href="https://github.com/TheCarlosS5/computer-use-for-agy/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=TheCarlosS5/computer-use-for-agy" alt="Contributors" />
</a>

---

## 📄 Licencia

Este proyecto se distribuye bajo la **Licencia MIT**. Consulta el archivo [`LICENSE`](LICENSE) para más información.
