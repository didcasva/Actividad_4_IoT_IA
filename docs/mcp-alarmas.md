# MCP en la ESP32-S3 y alarmas Discord

Estado actual al 27/11/2026: S3 v10 y CAM v12 con detector de imágenes v6/R3 float32. El servidor MCP y la política de alarmas continúan en la S3; las métricas de carga v8 de esta página se conservan como pruebas históricas. Véanse el [estado final](../README.md), la [arquitectura](arquitectura.md) y los [resultados consolidados](resultados.md).

## Servidor y cliente

El servidor corre en la S3, mediante `esp_http_server`, en `http://192.168.20.144:8080/mcp`. Implementa JSON-RPC 2.0 y Streamable HTTP sin sesiones persistentes ni SSE. Soporta inicializacion, ping, lista y ejecucion de herramientas; GET devuelve 405. Negocia las versiones 2025-11-25, 2025-06-18 y 2025-03-26.

| Herramienta | Consulta |
| --- | --- |
| `get_sensor_readings` | Temperatura, humedad y seis ejes con unidades, identificadores, edad y validez |
| `get_model_predictions` | Predicciones actuales de ambiente, movimiento e imagen |
| `get_device_status` | Firmware, arranque, Wi-Fi, memoria, errores y transporte AWS |
| `get_alarm_state` | Alarmas, confirmaciones, episodios y estado de validez |

Las herramientas son de lectura y no aceptan argumentos. Los valores vencidos se identifican como tales; no se sustituyen por cero ni se interpretan como condiciones normales. La S3 no envia peticiones a un LLM: un cliente de IA consume las herramientas y redacta las respuestas.

El archivo `.vscode/mcp.json` configura `scripts/mcp_stdio_bridge.py` al abrir **la carpeta Taller 4** en VS Code con un cliente compatible. El adaptador solo retransmite JSON-RPC al dispositivo: no calcula ni simula herramientas. El token vive en `.secrets/mcp-access.json` y `firmware/esp32s3_sensors/mcp_access.h`, ambos excluidos de Git. Si cambia la direccion DHCP, actualizarla con `setup_mcp.py --url ...`; conserva el token existente.

Tambien se registro `ruta-salud-esp32` en la configuracion de Codex y se verifico el descubrimiento con su cliente MCP nativo. La activacion en este chat y los prompts de prueba se describen en [consultas en lenguaje natural](consultas-mcp.md).

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
.\.venv\Scripts\python.exe scripts/setup_mcp.py
.\.venv\Scripts\python.exe scripts/verify_mcp.py
```

Prueba de protocolo con `mcp==2.3.0`: inicializacion y cuatro herramientas por HTTP directo y por el adaptador stdio, contenido estructurado coincidente con texto y secuencias fisicas crecientes. Ademas, rechazo de autenticacion incorrecta, Origin ajeno, version invalida, cuerpo de mas de 2048 bytes, JSON invalido, metodo desconocido y argumentos inesperados; GET 405. Se realizaron consultas reales con herramientas MCP desde el cliente de IA y se contrastó la predicción recibida por la S3 con la CAM. La prueba de protocolo por sí sola no acredita una conversación; para la entrega falta seleccionar la captura que muestre pregunta, llamada y respuesta. Preguntas de demostración: «¿Cuáles son la temperatura y la humedad actuales?» o «¿Qué alarmas están activas?».

El endpoint usa Bearer privado y valida Origin. Es HTTP en la red local de confianza, sin cifrado del token en transito; no se publico un tunel ni se abrio acceso desde Internet. El cuerpo y los tiempos de lectura estan acotados. La primera compilacion v8 reinicio al consultar el estado completo (reset reason 4); se redujo la respuesta y el consumo de pila, y la compilacion corregida supero las pruebas. No se capturo una traza que demuestre la causa exacta del primer reinicio.

## Politica de alarmas

`AlarmState.cpp` evalua resultados de modelos, sin cambiar los pesos ni entrenar sobre los datos nuevos. Solo cuentan predicciones distintas por identificador. Repetir el mismo resumen o fotograma no suma confirmaciones.

| Alarma | Activacion | Recuperacion |
| --- | --- | --- |
| Ambiente atipico | 3 lecturas DHT distintas clasificadas `atipico` | 3 lecturas distintas `habitual` |
| Agitacion | 4 ventanas distintas `agitacion`, confianza >= 0.60 | 4 ventanas distintas `reposo` o `movimiento_suave`, confianza >= 0.60 |
| Prediccion de ampolleta rota | 2 fotogramas distintos `Ampolla_rota`, confianza >= 0.60 | 2 fotogramas distintos `Ampolla`, confianza >= 0.60 |

Los umbrales anteriores son decisiones de la demostracion, no limites de conservacion de medicamentos. Una prediccion incierta, sin detecciones o vencida no demuestra recuperacion. La alarma se retiene con validez separada. La imagen ya presento clasificaciones inestables; entregar una alerta no demuestra que la ampolleta este rota.

El campo `alarms` se agrega al schema 4 existente. Incluye un episodio por arranque y activacion, evidencia del resultado que confirmo la alerta y la procedencia. La S3 informa el estado; la confirmacion de entrega externa se consulta en AWS, no se inventa en el firmware.

## AWS y entrega externa

Se conserva la regla de mediciones de la actividad 3. Una regla adicional `RutaSaludActividad4Alarmas` recibe el mismo topic de telemetria, filtra schema 4 y politica 1 e invoca `ruta-salud-a4-discord`. La Lambda usa el LabRole existente y almacena estado y eventos en `ruta-salud-a4-alarms`. No se ampliaron sus politicas IAM ni las del certificado del dispositivo.

La Lambda usa el webhook de Discord por HTTPS con validacion de certificado y `wait=true`, y guarda el identificador de mensaje de la respuesta. El destino permanece en las variables privadas de Lambda; no aparece en el firmware, el repositorio ni los archivos publicos del dashboard. Se deshabilitan menciones de usuarios y roles. El archivo local de entrada es `.secrets/discord-webhook.txt`.

### Presentacion visual de los avisos

Desde el 27/11/2026 las nuevas alertas usan tarjetas nativas de Discord: rojo con icono de alerta, verde con icono de recuperacion, campos separados para cada medicion y enlace al dashboard. El valor que activo el episodio y la prediccion actual tienen etiquetas distintas. El indice ambiental se muestra como indice, sin porcentaje. Los identificadores tecnicos se conservan en AWS; el pie de la tarjeta mantiene la nota del prototipo academico.

Los contadores de confirmacion se muestran como cantidades enteras, incluso cuando la API representa el valor como `3.0`. Un dato ausente o una prediccion invalida no se convierte en cero ni en una condicion normal. La hora de la tarjeta corresponde a la publicacion del dispositivo.

La vista previa del nuevo formato se envio al canal autorizado, identificada como prueba de diseno y basada en telemetria fisica reciente. Se leyeron de vuelta desde Discord el color, titulo, campos y pie, y se verifico la correccion del contador. No se insertaron mediciones sinteticas ni se forzo una alarma para probar el aspecto.

La actualizacion se hizo con `scripts/update_discord_notifier.py --apply`: solo cambia el codigo de la Lambda, con control de revision y copia del ZIP anterior. Se comprobaron el hash publicado y la conservacion del rol, las variables privadas y la configuracion. La logica de activacion, recuperacion y deduplicacion permanece identica; 15 pruebas locales pasaron y `GET /alarms` siguio respondiendo.

Evidencia: `.secrets/discord-visual-status.json`, `.secrets/discord-visual-preview/20261127T171007Z/` y `.secrets/discord-visual-deployment/`. Para enviar expresamente otra vista previa al canal configurado se puede ejecutar `scripts/preview_discord_alert.py`; ese comando publica un mensaje y no altera las alarmas.

La misma fase de un episodio no se vuelve a enviar por cada publicacion MQTT. Hay cinco minutos de espera entre nuevas alertas del mismo tipo, incluidos reinicios; las recuperaciones de episodios notificados se entregan aparte. Datos invalidos, duplicados o antiguos no generan recuperacion. Se rechazan mensajes de mas de dos minutos. Los fallos HTTP transitorios permiten hasta tres intentos, separados por al menos un minuto; si la entrega queda incierta tras un fallo de transporte, no se reenvia ciegamente. Discord y DynamoDB no comparten transaccion: una caida entre el envio y su confirmacion puede dejar la entrega pendiente de revision. No se promete entrega exactamente una vez.

`GET /alarms` expone hasta 50 eventos recientes para el dashboard; los eventos tienen TTL de 14 dias. El estado de deduplicacion se conserva sin TTL. La prueba de conexion esta identificada como tal y no se inserta como alarma ni como lectura de sensor.

```powershell
.\.venv\Scripts\python.exe scripts/deploy_discord_alarms.py
.\.venv\Scripts\python.exe scripts/deploy_discord_alarms.py --apply
# Solo cuando se desee otra prueba de conexion al canal autorizado:
.\.venv\Scripts\python.exe scripts/deploy_discord_alarms.py --apply --send-test
.\.venv\Scripts\python.exe scripts/publish_dashboard.py --apply
```

## Evidencia histórica de integración v8 y límites

La compilacion corregida ocupa 1,229,052 bytes de programa y 67,672 bytes globales. Cuatro hashes de escritura verificados. Boot observado `68a181f0`; 147 llamadas MCP adicionales durante 25 s sin cambio de arranque. La regresion de seis ejes registro 3001 muestras a 99.999993 Hz, sin saltos, y 12 lecturas DHT nuevas. La prueba de tres minutos encontro 18 publicaciones completas coincidentes entre USB, DynamoDB y API, con nueve resultados de imagen distintos y sin errores nuevos de red o sensores. No se publicaron fixtures de prueba en AWS.

Discord confirmo la prueba de conexion y eventos reales de modelos, incluida una alerta ambiental y alerta/recuperacion de imagen. El usuario confirmo haber visto un mensaje antes de comenzar el minuto de captura. La activacion ambiental precede al inicio de esa grabacion; durante ella se obtuvieron 25 lecturas distintas con valores elevados. Por ello no se atribuye un tiempo de activacion al gesto de las manos. La recuperacion se observa aparte, sin modificar el patron aprendido para forzarla.

La observacion posterior al aire registro 85 lecturas y recuperacion a los 209.15 s desde su inicio: 30.2 grados C, 69 %RH, score 0.325 y tres resultados `habitual` consecutivos. Discord entrego el aviso de recuperacion ambiental. Cuatro avisos de modelos (alerta/recuperacion ambiental y de imagen) se leyeron de vuelta desde Discord y coincidieron con sus publicaciones fisicas en DynamoDB, sin repetir la misma fase de episodio. Esto acredita transporte y funcionamiento de la politica, no la exactitud de las clases de imagen.

Comprobacion simultanea adicional: `scripts/verify_mcp_load.py` ejecuto 207 consultas durante 32 s mientras `verify_sensors.py` grabo 30 s de adquisicion fisica. Se verifico el solapamiento con el reloj de la propia S3, el mismo boot y cero saltos de secuencia. Evidencia: `.secrets/mcp-concurrent-verification.json`.

Evidencia privada: `.secrets/mcp-builds.json`, `.secrets/mcp-verification/20261127T033610178126Z/verification.json`, `.secrets/mcp-load-verification.json`, `.secrets/aws-verification/20261127T033740835197Z/verification.json`, `.secrets/mcp-sensor-regression/diagnostico-20261127T033630721611Z.json`, `.secrets/discord-deployment.json`, `.secrets/discord-real-alerts.json`, `.secrets/discord-environment-test.json` y `.secrets/discord-environment-recovery.json`.

Referencias: [transportes MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports), [ciclo de vida MCP](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle), [SDK Python oficial](https://github.com/modelcontextprotocol/python-sdk), [webhooks Discord](https://docs.discord.com/developers/resources/webhook).
