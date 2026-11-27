# Mediciones y predicciones en AWS

Esta página conserva los ensayos de integración v7 y la evolución posterior v8 de alarmas. La versión actual es S3 v10, con CAM v12 y detector v6/R3 float32. Los recursos originales de mediciones permanecen en uso y las alarmas Discord ya utilizan tarjetas visuales. Véanse la [arquitectura final](arquitectura.md), los [resultados por versión](resultados.md) y [MCP/Discord](mcp-alarmas.md).

Se reutiliza la instalacion autorizada de la actividad 3, cuenta 023513628016, region us-east-1. IoT Core, su regla, DynamoDB, Lambda y API Gateway ya estaban activos. La regla `SELECT *` conserva los campos adicionales dentro de `payload`; Lambda ya devuelve el mensaje completo. No se modificaron roles, politicas, certificado ni recursos de infraestructura. Se publico la actividad 4 en un prefijo separado del sitio existente.

- Dashboard: [Ruta Salud, actividad 4](http://ruta-salud-a3-023513628016-us-east-1.s3-website-us-east-1.amazonaws.com/actividad4/index.html).
- API: `https://1sw790fioa.execute-api.us-east-1.amazonaws.com/prod/valuesensor`.
- Tabla: `ruta-salud-a3-readings`; particion `device_id`, ordenacion `timestamp` numerico en segundos UTC.
- Topic: `ruta-salud-a3/esp32_01/telemetry`; cliente autorizado `ruta-salud-a3-esp32`.

```mermaid
flowchart LR
  DHT[DHT11] --> S3[ESP32-S3: ambiente y movimiento]
  MPU[MPU-6050, 100 Hz] --> S3
  S3 -->|HTTP: solicitar analisis, cada 30 s| CAM[ESP32-CAM: FOMO R3 float32]
  CAM -->|ESP-NOW cifrado: resultado| S3
  S3 -->|MQTT TLS, QoS 1| IOT[AWS IoT Core]
  IOT --> RULE[Regla existente]
  RULE --> DB[(DynamoDB)]
  DB --> API[Lambda y API Gateway]
  API --> WEB[Dashboard S3: actividad4]
```

## Datos y procedencia

S3 v7 mantiene las tareas de adquisicion y los dos modelos ya evaluados. Una tarea independiente en core 1 usa MQTT 2.6.0, ArduinoJson 7 y NetworkClientSecure del core ESP32 3.3.12. Sincroniza hora con NTP y valida el servidor usando CA y certificado de cliente; no usa conexiones TLS inseguras. Solo el certificado IoT existente y su llave privada se incorporan a la cabecera excluida de Git; las credenciales temporales de administracion AWS permanecen en el PC.

Se publica nominalmente cada 10 s y despues de solicitar un analisis nuevo de camara. El analisis HTTP tarda unos 4 s y puede desplazar una publicacion, sin detener el MPU a 100 Hz. La camara entrega su prediccion por ESP-NOW; la tarea de red no sustituye esa observacion con una respuesta calculada en el PC. Los JPEG permanecen en la red local y no se suben al bucket.

Cada mensaje `schema_version: 4` incluye `event_id` unico por arranque/secuencia, firmware, timestamp UTC, hora de publicacion en ms y procedencia de las lecturas:

| Grupo | Contenido |
| --- | --- |
| temperature, humidity | DHT11 real, contador y hora de medicion |
| imu | Seis ejes con unidades, secuencia, timestamp local y validez |
| environment | Clase, score no probabilistico, version, hash y lectura DHT de origen |
| motion | Clase, tres scores, version del export, proyecto y ventana de origen |
| image | Clase o sin detecciones, confianza, frame, secuencia y arranque de radio, tiempo y antiguedad |

Una deteccion de camara expira a los dos minutos o si el arranque conocido del emisor cambia. Se agrego al receptor un timestamp local de recepcion de detecciones; el paquete ESP-NOW mantiene sus 48 bytes y la CAM no requiere otra carga. El dashboard suma el tiempo transcurrido desde la publicacion para decidir vigencia. La falta de un analisis valido se distingue de `sin_detecciones`. Las tarjetas se marcan sin recepcion reciente despues de 45 s sin publicaciones. Los datos historicos conservan los resultados que eran validos al publicarse.

El PUBACK de QoS 1 confirma recepcion en el broker; no acredita por si solo persistencia en DynamoDB. La verificacion compara el JSON fisico completo con `payload` mediante GetItem consistente y despues con la API. No publica muestras sinteticas ni abre un segundo cliente MQTT con la identidad del dispositivo.

## Dashboard y despliegue

Los siete assets permitidos se guardan bajo `actividad4/`: HTML, CSS, configuracion publica, dos JavaScript propios, Chart.js y licencia. El despliegue guarda copia de assets existentes del mismo prefijo y comprueba SHA-256 de cada objeto almacenado. No sincroniza directorios privados. El sitio y la API conservan la exposicion publica que ya tenia este prototipo.

Las tarjetas superiores muestran la ultima publicacion; las fechas filtran el historico. Se consultan hasta 500 publicaciones; tabla y graficas muestran hasta 200. CSV incluye todas las filas filtradas con sensores y las tres predicciones. Horarios visibles y filtros usan Colombia (UTC-5); CSV usa ISO UTC. Los scores se presentan como resultados del modelo, sin atribuirles exactitud de campo ni seguridad farmaceutica.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt
.\.venv\Scripts\python.exe scripts/setup_aws_telemetry.py
.\.venv\Scripts\python.exe scripts/publish_dashboard.py
.\.venv\Scripts\python.exe scripts/publish_dashboard.py --apply
.\.venv\Scripts\python.exe scripts/verify_aws_telemetry.py --port COM4 --samples 3 --min-seconds 180 --timeout 240
```

`deploy/output.json` contiene nombres y endpoints publicos. `.secrets/aws-credentials` contiene la sesion temporal autorizada. El certificado existente y su llave se guardan en `.secrets/aws-device/`. La preparacion verifica cuenta, certificado activo, politica ya asociada y correspondencia de la llave; no crea credenciales ni amplia permisos. `AWS STATUS` consulta el transporte y `AWS LAST` devuelve el ultimo mensaje con PUBACK por USB.

## Comprobaciones y correccion

Pasaron siete pruebas de logica de dashboard: datos antiguos, lecturas incompletas, caducidad de camara, falta de imagen, confianza invalida, distincion de ausencia de detecciones, fechas y exportacion. Los fixtures de esas pruebas solo se ejecutan en Node y no se enviaron a AWS.

V6 produjo publicaciones reales correctas, pero se observaron reinicios con reset_reason 4 (panic). Se conservo esa version y sus evidencias. Se encontro un problema de vida util de objetos: HTTPClient conserva una referencia al NetworkClient externo y su destructor llama `stop()`, incluso si `end()` no retiro la referencia porque el servidor ya habia cerrado. El socket estaba declarado despues de HTTPClient, por lo que se destruia antes. V7 invierte ese orden y desactiva reutilizacion de esa conexion. No se obtuvo una traza de panic por el USB nativo; se documenta la correccion y se comprueba su resultado con observacion sostenida, sin atribuir una causa a una traza inexistente.

V7 compilo con 1172960 bytes de programa y 66456 globales; quedan preservados los modelos. La carga tuvo cuatro hashes verificados. El dashboard mostro publicaciones fisicas con las tres predicciones y cero errores de consola; un CSV de 55 filas se contrasto contra la API. Evidencias de web: `.secrets/dashboard-deployment.json` y `.secrets/dashboard-evidence/verification.json`. La verificacion sostenida de v7 completo 180.002 s con el mismo arranque 2d5ca14d: 18 publicaciones nuevas completas coincidieron en el dispositivo, DynamoDB y API. Seis analisis distintos de camara durante esa ventana, cero errores MQTT, HTTP de camara o construccion de mensajes, sin reinicios. Heap integro, minimo libre 64612 bytes y 10800 bytes libres en la pila de la tarea AWS. Resultado: `.secrets/aws-verification/20261127T030120819504Z/verification.json`.

Una regresion adicional con AWS activo recibio 3001 muestras a 99.9999967 Hz, sin saltos de secuencia ni perdidas. Intervalos 9438-10561 us, 12 lecturas nuevas DHT y cero errores nuevos de sensores, con el mismo arranque. Evidencia: `.secrets/aws-sensor-regression/diagnostico-20261127T030621900973Z.json`. Las fuentes de los modelos y sus parametros son identicas a las anteriores a AWS.

En navegador se observaron los tres resultados actuales y el arranque v7 en el identificador de registro. El filtro con fecha futura mostro cero filas, y Limpiar restauro 78 publicaciones que habia en esa consulta. Se verificaron las 55 filas y 21 columnas del CSV descargado, incluidas fechas, seis ejes, clases, scores y versiones contra la API. No hubo errores de consola. Estado agregado y enlaces: `.secrets/aws-status.json`.

MCP y notificaciones externas corresponden a pasos posteriores de la actividad; no estan implementados en esta integracion.


## Detector de demostracion · 27/11/2026

La CAM ejecuta el detector R3 float32 (modelo de aplicacion v6, proyecto 1174166, impulso 5, export 2, umbral 0.2). S3 v10 mantiene los sensores, los otros dos modelos, AWS y MCP; identifica el nuevo detector en la telemetria y considera status 1 como inferencia valida sin objetos. Esto permite mostrar Sin detecciones al retirar la ampolleta.

Se comprobaron tres lecturas reales positivas y tres vacias en el encuadre de la demo. El evento fisico 13f601fb-13 coincidio con la API y el dashboard mostro Sin detecciones, modelo v6. El registro esta en .secrets/ampoule-retraining-r1/dashboard-end-to-end.json. La verificacion corresponde a ese montaje, con limitaciones en otros fondos documentadas en inferencia-ampolletas.md.
