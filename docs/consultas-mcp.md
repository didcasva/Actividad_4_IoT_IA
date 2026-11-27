# Consultas en lenguaje natural con el MCP

Estado al 27/11/2026: el servidor está implementado en la S3 y se realizaron consultas reales de sensores, modelos, alarmas y estado. Se verificaron HTTP y stdio con el SDK oficial y el descubrimiento mediante el cliente MCP nativo. También se contrastaron resultados de imagen consultados por MCP con el modelo y fotograma de la CAM. La documentación inicial que pedía activar el servidor como trabajo pendiente queda superada por estas consultas.

El cliente de IA interpreta la pregunta, elige las herramientas y redacta la respuesta a partir del resultado. El servidor no contiene un LLM ni un clasificador de preguntas por palabras clave. MCP consulta la observación que la S3 recibió de la CAM; no conserva otro detector de imagen antiguo.

## Conexión del cliente

El adaptador `scripts/mcp_stdio_bridge.py` retransmite JSON-RPC a la S3. `.vscode/mcp.json` utiliza las rutas del workspace y el Python local. En el equipo del proyecto también se registró `ruta-salud-esp32` en la configuración de Codex; esa configuración personal no forma parte del repositorio.

La dirección actual del montaje es `http://192.168.20.144:8080/mcp`. El token y la URL se guardan en `.secrets/mcp-access.json`; la cabecera del dispositivo también es privada. Para preparar otra copia, seguir [reproducción](reproduccion.md). No se requiere volver a generar el token si ya existe.

La disponibilidad de herramientas depende de cada sesión y cliente. El registro en disco, una prueba de descubrimiento y una llamada real desde un chat son comprobaciones distintas. Un cliente sin acceso directo a esas herramientas puede usar el adaptador mediante el SDK; debe mostrar esa vía de consulta con claridad.

## Preguntas para la demostración

| Pregunta | Herramientas pertinentes |
| --- | --- |
| ¿Cuáles son la temperatura y la humedad actuales? ¿Son lecturas recientes? | `get_sensor_readings` |
| ¿El MPU está en reposo o se mueve según el modelo? | `get_model_predictions` |
| ¿Qué alarmas están activas y su información sigue vigente? | `get_alarm_state` |
| ¿Qué detectó la última imagen y a qué modelo/frame corresponde? | `get_model_predictions`, `get_device_status` |
| ¿La S3 está conectada a AWS y tiene errores de envío? | `get_device_status` |

Estas asociaciones explican la demostración, sin añadir reglas de selección de herramientas al firmware. Para la evidencia pública se debe seleccionar una captura con **pregunta → llamada real → resultado → respuesta**, sin exponer el token.

## Validez e interpretación

Si `valid` o `data_valid` es falso, la respuesta debe indicarlo. Un resultado de imagen inválido no demuestra ausencia ni integridad de una ampolleta. `sin_detecciones` solo describe una inferencia válida sin objetos detectados. Una confianza alta es la salida de un modelo y no una exactitud de campo acreditada.

Como ejemplo histórico, el 26/11/2026 a las 22:53 de Colombia una consulta mediante el adaptador devolvió 29,8 °C, 71 %RH, ambiente habitual, movimiento reposo y ninguna alarma activa; la imagen no era válida. Es una observación puntual, no una respuesta para preguntas posteriores.

`scripts/mcp_query.py` consulta herramientas elegidas explícitamente por el cliente y puede guardar el resultado. Su argumento `--question` solo documenta la pregunta: no genera la respuesta ni simula decisiones de un LLM.

Las fuentes privadas de las consultas se conservan en `.secrets/mcp-natural-language/`, y la prueba concurrente en `.secrets/mcp-concurrent-verification.json`. El [resumen público](evidencias/resumen-verificado.json) incluye los resultados de integración seleccionados. Todavía falta seleccionar la captura final de la conversación para la entrega; esto es preparación de evidencia, no implementación pendiente del MCP.

Véanse [arquitectura](arquitectura.md), [MCP y alarmas](mcp-alarmas.md) y [resultados](resultados.md).
