# Política de Seguridad

## Modelo de confianza y controles integrados

**Ghosthand (`computer-use-for-agy`)** ejecuta acciones reales de ratón y teclado sobre la sesión de Windows del usuario, por lo que incluye las siguientes protecciones de serie:

- **Solo transporte local:** el modo MCP usa `stdio` y el modo CLI (`cu`) levanta un daemon HTTP ligado exclusivamente a `127.0.0.1` en un puerto aleatorio con un token `Bearer` generado con `secrets.token_urlsafe(24)` guardado en `%LOCALAPPDATA%\computer-use\daemon.json`.
- **Aislamiento de sesión:** las peticiones HTTP validan el token y rechazan cabeceras `Origin` de navegadores.
- **Presencia visible:** un marco pulsante y el cursor virtual indican qué agente está operando el equipo.
- **Intervención humana inmediata:**
  - Cualquier clic o tecla física del usuario sobre la ventana del agente activa el estado **`PAUSA`** y cancela la acción siguiente hasta que el agente vuelva a observar la pantalla.
  - Pulsar **`Esc`** sobre la ventana del agente activa **`DETENIDO`** durante `CU_STOP_HOLD` segundos (120 s por defecto).
- **Límites de privilegios:** el servidor no escala privilegios ni puede interactuar con ventanas administrativas/UAC si corre sin elevación.

## Reporte de vulnerabilidades

Si encuentras una vulnerabilidad de seguridad (por ejemplo, fuga de token, ejecución arbitraria o evasión de `PAUSA`/`DETENIDO`):

1. **No** publiques los detalles en un Issue público antes de coordinar una corrección.
2. Contacta al mantenedor (`@TheCarlosS5` en GitHub) describiendo la versión, pasos de reproducción y el impacto potencial.
3. Incluye una propuesta de mitigación si es posible.
