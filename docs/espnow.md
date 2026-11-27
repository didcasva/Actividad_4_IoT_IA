# ESP-NOW entre la CAM y la S3

Estado del 26 de noviembre: CAM v11 UXGA con FOMO v5 y S3 sensores v3 estan activas, sin puente UART y con S3 en COM4. Tres inferencias reales completaron captura, preprocesamiento y red neuronal, y sus resultados sin detecciones llegaron a la S3 con secuencia, frame_id, dimensiones y tiempo coincidentes. La clasificacion todavia no es fiable. Ver [inferencia y evidencias](inferencia-ampolletas.md). Los resultados anteriores se conservan como historia; el fallo intermitente de deteccion de OV2640 observado con v8 no se declara resuelto por estos ensayos.

## Arquitectura aprobada

La regresion actual v11/v3 esta en `.secrets/espnow-tests/espnow-20261126T215733682116Z.json`: 30/30 PING/PONG sin reintentos, RTT medio 5.454 ms (maximo 10.996 ms), tres JPEG HTTP 1600 x 1200 y tres capturas confirmadas por radio, sin nuevos fallos. La comprobacion de resultados del modelo esta en `.secrets/inference-tests/20261126T215538893721Z/inference-test.json`: tres observaciones sin objetos, confirmadas en S3. Una prueba posterior del usuario comprobo Ampolla 90.2 % recibida en S3 (frame_id 15, secuencia ESP-NOW 41); ver `.secrets/inference-tests/user-positive-ampolla-verified.json`. El camino de error sigue sin prueba fisica.

La CAM toma imagenes y ejecuta FOMO v5 para producir `Ampolla`, `Ampolla_rota` o ausencia de detecciones. La S3 recibe esos resultados e integra MPU-6050 y DHT11. El acceso al servidor/dashboard y MCP seguira usando IP mediante MQTT/HTTP; esta ampliacion no implementa aun esos servicios.

El enlace local usa ESP-NOW unicast cifrado, con las MAC STA verificadas para este hardware:

| Equipo | MAC | Firmware preparado |
| --- | --- | --- |
| ESP32-CAM | 58:2a:bd:79:70:c8 | ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow |
| ESP32-S3 | 7c:0c:5f:5b:14:fc | ruta-salud-sensors-v3-espnow-fomo |

Ambos usan el canal actual de su interfaz STA (peer channel 0). En esta fase se verifica la convivencia conectandolos al mismo AP de 2.4 GHz; no necesitan Internet para intercambiar mensajes. Los barridos y reconexiones Wi-Fi pueden interrumpir temporalmente el enlace. No se declara probado el funcionamiento continuo con el AP apagado.

Las fotos completas conservan el visor y la API HTTP de la CAM. La comunicacion ESP-NOW transporta ordenes y resultados pequenos.

## Protocolo

La biblioteca local `firmware/libraries/RutaSaludLink` usa la biblioteca ESP_NOW incluida en Arduino-ESP32 3.3.12. Cada paquete tiene 48 bytes, magic, version, tipo, identificador aleatorio de arranque, secuencia y referencia a la solicitud. Ambos ESP32 usan little-endian. Modificar el esquema requiere cambiar su version.

| Tipo | Funcion |
| --- | --- |
| PING / PONG | Comprobar el intercambio completo y medir RTT en el reloj de la S3 |
| CAPTURE | Solicitar una captura real al programa de la CAM |
| CAPTURE_RESULT | Identificador de captura, bytes JPEG, dimensiones y estado; no transporta la foto |
| DETECTION | Clase 1=Ampolla, 2=Ampolla_rota, confianza 0 a 1000 y tiempo de inferencia; status=1 sin objetos y status=2 error usan etiqueta/confianza cero |
| ACK | Confirmar que la aplicacion receptora acepto un resultado o una orden |

La recepcion de radio solo valida y copia a una cola. Una tarea separada atiende PING/PONG, ACK y reintentos; no captura fotos ni imprime por USB desde el callback de Wi-Fi. Las ordenes de captura se procesan en el loop de la CAM, junto con su API HTTP. El ACK de CAPTURE confirma su entrada a la cola; CAPTURE_RESULT confirma su ejecucion.

Se mantiene una transmision de datos pendiente, con timeout de 300 ms y un maximo de tres intentos. Los PING esperan PONG; las ordenes y resultados esperan ACK. Una cache de 16 identificadores descarta duplicados y vuelve a confirmarlos sin repetir su ejecucion. Las colas son finitas y se publican sus perdidas, fallos de envio, reintentos y timeouts. Un callback de envio correcto de la radio no se interpreta como confirmacion de la aplicacion.

`model_ready=true` se habilita solo despues de inicializar y comprobar el modelo. El self-test sintetico no se publica. Cada POST /infer envia una observacion real; la S3 distingue ausencia de objetos y error para no conservar una deteccion anterior como si fuera nueva.

## Configuracion privada y compilacion

Ejecutar `.venv/Scripts/python.exe scripts/setup_espnow.py` desde Taller 4. Genera una pareja de claves aleatorias de 16 bytes (PMK/LMK), la conserva en `.secrets/espnow-keys.json` y prepara `link_keys.h` para ambos sketches. Copia las credenciales Wi-Fi existentes a la S3 si no tiene archivo propio. No muestra claves ni SSID.

Los archivos `credentials.h`, `link_keys.h` y los binarios con claves estan excluidos de Git. Reejecutar el script conserva las claves existentes.

Compilar ambos sketches con `--libraries firmware/libraries --warnings all` y sus perfiles habituales:

- CAM: `esp32:esp32:esp32cam:DebugLevel=none`; salida `.secrets/build-camera-fomo-v11`. Preparar primero el modelo con `scripts/setup_ampoule_model.py`.
- S3: `esp32:esp32:esp32s3:FlashSize=16M,PSRAM=disabled,USBMode=hwcdc,CDCOnBoot=cdc,DebugLevel=none`; salida `.secrets/build-sensors-v3`.

Se conservan los binarios anteriores comprobados: CAM Wi-Fi v2 y S3 sensores v1. Sus fuentes anteriores a esta ampliacion estan en `.secrets/source-before-espnow/`.

## Carga sin adaptador USB-serie adicional

Primero preparar y compilar ambos firmwares. La CAM sigue necesitando temporalmente a la S3 como puente UART para recibir una actualizacion:

1. Con USB desconectado, reconectar S3 GPIO17 a CAM U0R y S3 GPIO18 a CAM U0T. Conservar alimentacion, GND y sensores.
2. Cargar el firmware puente en la S3. Poner la CAM en modo de carga con su IO0 a GND y su RST, segun la guia de programacion.
3. Cargar y verificar CAM v11 por el puente. Quitar solamente IO0-GND y reiniciar la CAM para conservar acceso HTTP. Comprobar una inferencia antes de retirar UART.
4. Retirar de nuevo los dos cables UART, cargar S3 sensores v3 y comprobar su arranque.

La alimentacion compartida se conserva tal como fue comprobada. La prueba simultanea con ambos radios activos debe confirmar que no aparecen reinicios; no sustituye una medicion electrica del suministro.

## Uso y verificacion

La S3 conserva `STATUS`, `STREAM ON` y `STREAM OFF`. Incorpora:

- `LINK STATUS`: estado de radio, canal, MAC, cifrado, ultimo resultado y contadores.
- `LINK PING`: encola un PING y devuelve su secuencia e identificador de arranque.
- `LINK CAPTURE`: encola una orden de captura real y devuelve su secuencia.

La CAM incorpora `GET /link/status`; su `/status` y `/health` incluyen tambien `espnow` y `model_ready`. La API JPEG y el visor conservan su funcionamiento.

Las direcciones IP son dinamicas. El 26 de noviembre la CAM fue localizada en `http://192.168.20.157/` y la S3 en `192.168.20.154`. `scripts/discover_camera.py --interface IP_LOCAL_DEL_PC` consulta el hostname `ruta-salud-cam.local` por mDNS en esa interfaz, valida la MAC de la CAM por HTTP y guarda su URL en `.secrets/camera-address.json`. Funciona aunque el resolvedor DNS de Windows no resuelva el nombre `.local`; no requiere bibliotecas adicionales. Referencia: [RFC 6762, respuestas a consultas desde puertos efimeros](https://www.rfc-editor.org/rfc/rfc6762#section-6.7).

`scripts/verify_espnow.py --port PUERTO --url http://IP_CAM` prueba 30 intercambios PING/PONG mientras descarga JPEG por HTTP, y tres ordenes de captura con resultados correlacionados y confirmados. Guarda JPEG, hashes, estados y metricas en `.secrets/espnow-tests/`.

Se mide el RTT completo S3->CAM->S3, incluyendo planificacion y cualquier reintento. No es latencia unidireccional, tiempo de inferencia ni una comparacion medida contra MQTT/HTTP.

Para estas versiones, indicar `--camera-firmware ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow --sensor-firmware ruta-salud-sensors-v3-espnow-fomo` al verificador de ESP-NOW. Ejecutar tambien `verify_ampoule_inference.py --url URL --port COM4 --expected diagnostico --samples 3`, y las regresiones `verify_camera_wifi.py --expected-firmware ruta-salud-camera-wifi-v11-uxga-fomo-v5-espnow --width 1600 --height 1200` y `verify_sensors.py --expected-firmware ruta-salud-sensors-v3-espnow-fomo`, con URL/puerto reales.

Las herramientas USB de la S3 usan `sensor_serial.py`, que establece DTR/RTS desactivados antes de abrir Hardware CDC/JTAG. La apertura predeterminada de pyserial provoco reinicios USB entre ensayos; con esta configuracion se verificaron aperturas consecutivas sin cambiar boot_id. El puente TinyUSB requiere la secuencia diferente de `camera_tool.py`; no intercambiar estas configuraciones.

Referencias: [ESP-NOW Arduino de Espressif](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/espnow.html), [confirmaciones y callbacks ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/release-v5.5/esp32/api-reference/network/esp_now.html), [convivencia y canal del AP](https://docs.espressif.com/projects/esp-faq/en/latest/application-solution/esp-now.html#can-wi-fi-be-used-with-esp-now-at-the-same-time).

## Resultados historicos de CAM v4

El ensayo de CAM v4 con S3 v2 completo 30 PING/PONG, tres ordenes de captura con sus resultados confirmados y tres descargas HTTP. Todos los PING se solaparon con las descargas. Los JPEG tenian 3010 bytes y 320 x 240 pixeles: eran escenas oscuras, por lo que este ensayo no cubre el caso de JPEG mayores que fallo con v3.

| Medida | Resultado |
| --- | --- |
| PING/PONG | 30 / 30, sin faltantes ni reintentos |
| RTT minimo / medio | 3.910 / 12.8331 ms |
| RTT percentil 95 / maximo | 28.174 / 30.999 ms |
| Ordenes de captura / HTTP | 3 / 3, todas completadas |
| Cola, API, timeout y reinicios durante el ensayo | Sin nuevos fallos |

Evidencia: `.secrets/espnow-tests/espnow-20261126T033216131530Z.json` (noche del 25 de noviembre en Colombia). No se ha medido una comparacion contra MQTT/HTTP ni se ha inyectado perdida de paquetes para validar todos los caminos de reintento.

El 26 de noviembre se verificaron de nuevo los sensores con Wi-Fi y ESP-NOW activos: 3001 muestras en 30 segundos, frecuencia medida 99.999993 Hz, intervalos de 8630 a 11370 microsegundos, sin perdidas ni nuevos errores. El DHT completo 12 lecturas nuevas validas y termino en 28.9 grados C / 74 % RH. Evidencia: `.secrets/sensor-tests/diagnostico-20261126T145746666465Z.json`. La S3 mantuvo boot_id `aa46f6fc` al abrir y cerrar de nuevo el puerto con `sensor_serial.py`.

El estado actual de las placas esta en `.secrets/espnow-status.json`. Estos resultados de CAM v4 preceden a la mejora UXGA y a FOMO; los ensayos de las etapas posteriores se describen a continuacion.

## Prueba conjunta UXGA del 26 de noviembre

Con CAM v8 y S3 v2, JPEG 6/10 fallo en la tercera descarga HTTP aunque los 30 PING respondieron. Se conserva `.secrets/espnow-tests/espnow-20261126T173429549729Z.json` como ensayo fallido. El perfil JPEG 8/10 completo el ensayo siguiente y se guardo en NVS.

| Medida con JPEG 8/10 | Resultado |
| --- | --- |
| PING/PONG | 30/30, cero faltantes y reintentos |
| RTT minimo / medio | 3.998 / 10.2205 ms |
| RTT p95 / maximo | 21.124 / 29.248 ms |
| PING solapados con HTTP | 30 |
| JPEG HTTP | 3, 1600 x 1200, 178584 / 182475 / 179536 bytes |
| Ordenes de captura confirmadas | 3, 200723 / 199946 / 197127 bytes |
| Fallos nuevos, reinicios y errores de sensores durante el ensayo | Ninguno |

Los tres JPEG pasaron decodificacion completa con Pillow y SHA-256. Evidencia: `.secrets/espnow-tests/espnow-20261126T173544312904Z.json`. La latencia medida corresponde a mensajes pequenos; las fotos grandes siguen por HTTP y sus tiempos de descarga son independientes. No se compara este RTT contra Wi-Fi convencional ni contra inferencia.

La regresion de sensores restaurados paso 3001 muestras en 30 s, 99.999993 Hz, intervalos de 9562 a 10438 microsegundos, cero perdidas y doce nuevas lecturas DHT validas (29.8 grados C / 72 % RH al terminar). Evidencia: `.secrets/sensor-tests/diagnostico-20261126T173322994424Z.json`.

Comprobacion del perfil 8/10 tras RST: completada despues de repetir el reset por un fallo de deteccion. Cinco PING/PONG, tres descargas JPEG completamente decodificadas y tres ordenes confirmadas, sin nuevos fallos durante el ensayo. Perfil persistido y boot_id nuevo. Evidencia: `.secrets/espnow-tests/espnow-20261126T174214194876Z.json`. Un arranque anterior tras alimentar no detecto el sensor de imagen (error 262); RST en CAM resolvio la deteccion. Se conserva ese limite en la guia de calidad.
