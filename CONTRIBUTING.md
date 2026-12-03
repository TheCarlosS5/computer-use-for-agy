# Cómo contribuir a Ghosthand (`computer-use-for-agy`)

¡Gracias por tu interés en mejorar **Ghosthand**! Este proyecto busca mantener un servidor MCP y CLI rápido, seguro y **libre de dependencias externas** para controlar el escritorio de Windows.

## Principios de diseño

1. **Cero dependencias externas (`pip`):** el servidor y la CLI deben funcionar solo con la librería estándar de Python 3.10+ y las APIs nativas de Windows (`ctypes`, Win32, DXGI, UIA y `Windows.Media.Ocr` vía PowerShell).
2. **Seguridad primero:** nunca omitas las comprobaciones de `_guard()`, la detección de intervención del usuario (`PAUSA`) ni el bloqueo por `Esc` (`DETENIDO`).
3. **Economía de llamadas y tokens:** prioriza herramientas sin visión (`ui_elements`, `ocr`) y operaciones compuestas (`batch`, `fill`, `wait_text`).

## Flujo de trabajo para Pull Requests

1. Haz un **Fork** del repositorio y clona tu copia:
   ```bash
   git clone https://github.com/TheCarlosS5/computer-use-for-agy.git
   cd computer-use-for-agy
   ```
2. Crea una rama descriptiva:
   ```bash
   git checkout -b feat/mi-mejora
   ```
3. Realiza tus cambios y verifica que la suite de pruebas y benchmarks funcionen en una sesión interactiva de Windows:
   ```powershell
   mkdir out_test
   python -I test_harness.py out_test
   ```
   También puedes revisar los scripts de medición en `bench/` y la documentación en [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md).
4. Asegúrate de no incluir archivos temporales, capturas sueltas ni copias de configuración (`.backups/`).
5. Haz commit con mensajes claros (ej. `fix: ...`, `feat: ...`, `docs: ...`) y abre tu **Pull Request** usando la plantilla del repositorio.
