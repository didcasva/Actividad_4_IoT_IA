# Paso 1 - ESP32-CAM por Wi-Fi

**Actualizacion del 26 de noviembre:** CAM v11 con FOMO v5 y S3 sensores v3 estan activas, con UART retirada y S3 en COM4. Visor actual: [camara local](http://192.168.20.157/). Se verificaron el boton Analizar ampolletas, el JPEG asociado 1600 x 1200, la entrada gris 96 x 96 y tres resultados recibidos en S3 por ESP-NOW. La ejecucion y memoria pasaron; la clasificacion todavia presenta falsos positivos y ausencias de deteccion. El ensayo conjunto completo 30 PING/PONG, tres JPEG HTTP y tres ordenes de captura sin nuevos errores. Ver [inferencia](inferencia-ampolletas.md) y [ESP-NOW](espnow.md). Los resultados de v2 que siguen son historicos.

El firmware `firmware/esp32cam_wifi/` conecta la CAM a la red de 2.4 GHz configurada y sirve una pagina local para tomar, ver y descargar JPEG. Version comprobada: `ruta-salud-camera-wifi-v2`. Visor local: [http://192.168.20.133/](http://192.168.20.133/). Las imagenes HTTP salen directamente de la CAM. La S3 se utiliza para cargar firmware y consultar diagnosticos por UART; no reenvia las imagenes HTTP.

Se conservan los ajustes comprobados del diagnostico v2: OV2640, JPEG 320 x 240, dos buffers de 64 KiB en PSRAM, ajuste inicial de exposicion y LED flash apagado. Esta version todavia no ejecuta un modelo de IA.

## Uso desde el navegador

La direccion IP se obtiene del mensaje INFO por UART despues del arranque. Con el PC en una red que pueda alcanzar esa IP, abrir `http://IP_DE_LA_CAMARA/`. Tambien se anuncia `http://ruta-salud-cam.local/` cuando la red permite mDNS; la IP es la referencia principal.

La pagina muestra sensor, seÃƒÂ±al Wi-Fi, contador de fotos y direccion local. Tomar foto solicita una imagen nueva; Descargar foto guarda la imagen que ya aparece en pantalla. La actualizacion automatica es opcional y se desactiva al ocultar la pagina. Solo solicita otra foto cuando termino la anterior; las fotos grandes pueden tardar varios segundos en llegar. No usa servicios externos ni bibliotecas descargadas desde Internet.

## Rutas HTTP

| Ruta | Respuesta |
| --- | --- |
| GET / | Visor local con botones de captura y descarga |
| GET /status | JSON con sensor, memoria, Wi-Fi, IP, contadores, boot_id y tiempo encendido |
| GET /health | 200 si camara y Wi-Fi estan disponibles; 503 en caso contrario |
| GET /capture | JPEG nuevo, sin cache, con numero de captura |
| GET /capture?download=1 | JPEG nuevo con cabecera para descargarlo |
| GET /link/status | Contadores y ultimo resultado ESP-NOW |
| POST /quality | Ajuste JPEG 0-63 y reloj 10/20 MHz mediante value y clock_mhz |
| POST /quality/save | Guarda el perfil actual tras tres capturas validas sin fallos |

La pagina y la API usan HTTP en la red local. No se configuran puertos del router ni publicacion en Internet. Las respuestas de estado no incluyen la contraseÃƒÂ±a ni el SSID. Un cambio de IP despues de reconectar puede requerir consultar INFO de nuevo.

## Credenciales y compilacion

`scripts/setup_camera_wifi.py` copia solo el SSID y la clave del archivo privado de Actividad 3 a `firmware/esp32cam_wifi/credentials.h`, sin mostrarlos. Conserva ese archivo si ya existe. Para cambiar de red, editar el archivo privado y volver a compilar. La plantilla publicable es `credentials.example.h`.

Desde Taller 4:

```powershell
.\.venv\Scripts\python.exe scripts/setup_camera_wifi.py
$cliPath = 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
& $cliPath compile --fqbn 'esp32:esp32:esp32cam:DebugLevel=none' --libraries 'firmware/libraries' --output-dir '.secrets/build-camera-wifi-v8' 'firmware/esp32cam_wifi'
```

Compilacion v2 comprobada con core 3.3.12: 1.074.537 bytes de programa y 61.456 bytes globales. El JavaScript del visor tambien paso una comprobacion de sintaxis con Node. Los binarios contienen la configuracion privada y se guardan bajo `.secrets/`; tambien se excluyen de Git los directorios build dentro de firmware.

La carga usa `scripts/camera_tool.py`, UART fija 115200, DTR/RTS activos y envio acompasado. Se mantienen DIO, 40 MHz y flash 4 MB, con bootloader a 0x1000, particiones a 0x8000, boot_app0 a 0xe000 y aplicacion a 0x10000. El respaldo original de la CAM y el diagnostico v2 se conservan.

## Arranque y diagnostico

Tras verificar la carga, desconectar USB, retirar solo IO0-GND de la CAM, reconectar USB y pulsar RST en la CAM. Conservar las conexiones de alimentacion, tierra comun y UART para la verificacion inicial.

INFO por UART muestra IP, estado de Wi-Fi y camara, seÃƒÂ±al, razon de ultima desconexion, identificador de arranque y motivo de reset. No se espera indefinidamente a que aparezca la red: la CAM sigue atendiendo UART y reintenta la conexion. En v8, REINIT reinicia todo el dispositivo; WIFI solicita reconectar a la red configurada; SNAP conserva la captura de diagnostico por UART. Las credenciales no se imprimen.

## Verificar HTTP

```powershell
.\.venv\Scripts\python.exe scripts/verify_camera_wifi.py --url http://IP_DE_LA_CAMARA --samples 10 --interval 3 --expected-firmware ruta-salud-camera-wifi-v8-uxga-espnow --width 1600 --height 1200
```

La prueba usa solo HTTP para consultar la pagina, estado y JPEG. Comprueba tipo de contenido, longitud, dimensiones, numero de captura y que boot_id permanezca igual durante el ensayo. Guarda JPEG y un manifest con SHA-256 en `.secrets/camera-wifi-tests/`. Se revisan despues la decodificacion y las imagenes reales.

La alimentacion compartida de 3.3V fue reportada por el usuario y funciono en la prueba anterior por UART. La comprobacion con Wi-Fi es un ensayo adicional; no equivale a medir tension, corriente o capacidad maxima del regulador. Tampoco acredita aun la carga de futuros modelos de IA.

## Estado de esta implementacion

**Paso 1 completado el 25 de noviembre de 2026 (America/Bogota).** Firmware v2 cargado en ESP32-D0WD-V3 / MAC 58:2a:bd:79:70:c8 a traves de COM5, con verificacion de hashes. Registro privado: `.secrets/camera-wifi-v2-upload.log`. El usuario retiro IO0-GND y pulso RST; la CAM arranco y obtuvo 192.168.20.133.

La prueba HTTP completa recibio diez JPEG consecutivos de 320 x 240. Todos tienen longitud, cabeceras, dimensiones, SHA-256 y decodificacion comprobados. El mismo boot_id permanecio durante todo el ensayo. Se comprobaron ademas el visor con una nueva captura y su descarga desde el navegador; no aparecieron errores de consola. La foto descargada tambien decodifica a 320 x 240. Health respondio HTTP 200.

Al cerrar la verificacion: 12 capturas correctas (10 del ensayo y 2 del visor), 0 fallidas, una sola conexion Wi-Fi, uptime de 286.757 ms y reset_reason=1 (arranque por alimentacion). No se observaron reinicios en ese intervalo. El visor queda con actualizacion automatica desactivada.

Evidencias privadas: `.secrets/camera-wifi-tests/wifi-test-20261126T013523117812Z.json`, sus diez JPEG, `.secrets/camera-wifi-tests/browser-download-2026-11-25.jpg` y `.secrets/camera-wifi-status.json`. El nombre del manifest usa UTC del 26; el ensayo corresponde a la noche del 25 en Colombia.

En el primer arranque Wi-Fi (v1) la CAM obtuvo 192.168.20.133 y respondio con OV2640, 4 MB de PSRAM y reset_reason=1. Se recibio una primera imagen HTTP y el visor abrio con imagen real. La prueba de diez imagenes fallo en la segunda: se recibieron 4.096 de los 6.045 bytes anunciados. El dispositivo no se reinicio, pero registro fallos de transferencia. El ensayo se conserva como fallido en `.secrets/camera-wifi-http-test.log`.

La v2 amplia el margen de envio del JPEG completo, conserva y reintenta los bytes pendientes, usa TCP sin Nagle y desactiva el ahorro de energia Wi-Fi siguiendo CameraWebServer. El visor distingue una imagen recibida de un error posterior al consultar estado. Con estos cambios paso la secuencia de diez capturas y la comprobacion del visor; no se aislo experimentalmente el efecto de cada ajuste.

Para obtener la direccion despues del arranque: `.\.venv\Scripts\python.exe scripts/camera_status.py --port COM5 --wait-wifi`. El analizador de dimensiones del verificador HTTP se comprobo con tres JPEG reales de la prueba anterior; eso no sustituye la prueba de la red.

Al cerrar aquel paso 1, la S3 conservaba el puente temporal; posteriormente se restauro su adquisicion de sensores y se integro ESP-NOW. El funcionamiento por HTTP no requiere abrir un puerto serie, pero la CAM sigue necesitando alimentacion. Si cambia la concesion DHCP, usar `scripts/discover_camera.py --interface IP_LOCAL_DEL_PC` para localizar y verificar la CAM.

## Referencias

- [API Wi-Fi de Espressif](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/wifi.html).
- [WebServer del core Espressif](https://github.com/espressif/arduino-esp32/tree/master/libraries/WebServer).
- [Controlador esp32-camera](https://github.com/espressif/esp32-camera).
