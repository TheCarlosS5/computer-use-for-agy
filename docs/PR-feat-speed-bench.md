# feat: velocidad (espera adaptativa, batch), OCR para agentes sin vision y benchmarks

## Por que
El objetivo es que cualquier agente (Claude, Codex, Antigravity) haga tareas de escritorio lo mas rapido posible y sin
errores, con el cursor del agente moviendose donde debe. Medi el repo contra agy y encontre tres cuellos de botella.

## Que cambia
- **Espera adaptativa** (`_settle`): en vez de dormir 400 ms tras cada accion, espera a que DXGI deje de recibir
  fotogramas (70 ms de calma, max 400 ms). click 995 -> 550 ms.
- **`batch`**: encadena varias herramientas en una llamada MCP; solo el ultimo paso devuelve captura; se detiene en el
  primer error o PAUSA/DETENIDO e informa hasta donde llego.
- **OCR** (`ocr.ps1`, Windows.Media.Ocr, worker persistente): `ocr`, `click_text`, `fill`, `wait_text`; `ui_elements`
  y `click_element` caen a OCR cuando UI Automation no da nombres (Tk/Qt/canvas). Se hace OCR a pantalla completa y se
  filtra por ventana porque el motor devuelve cajas desplazadas en imagenes pequeñas.
- **Prewarm** de los PowerShell de UIA y OCR al `initialize` (primera consulta 5.3 s -> 2 s).
- **Referencia rapida** con todas las firmas en `instructions` para que los agentes no lean cada esquema.
- **Estabilidad**: `type` espera tras cada Enter (Trello re-renderiza y mueve el foco: el resto del texto caia en
  atajos de teclado); el vuelo hacia el caret ya no bloquea la escritura; `CU_SPEED`.
- Nombre: Ghosthand (Computer Use es un producto de otras empresas). Carpeta y comando `cu` intactos.
- `bench/` + `docs/BENCHMARKS.md`.

## Como se probo
- `python -I test_harness.py <dir>`: clics, Unicode, arrastre, scroll, raton del usuario restaurado.
- `python -I bench/scripted_task.py <log>`: tarea completa en 3.6 s (DONE verificado en el log de la app).
- agy end-to-end en CU Bench, Trello y Canva (ver `docs/BENCHMARKS.md`).

## Riesgos / pendiente
- El OCR depende de los idiomas del perfil de usuario de Windows.
- Canva sigue siendo lento por el criterio visual del modelo, no por la herramienta.
