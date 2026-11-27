# Primera captura local con ESP32-CAM

El firmware `firmware/esp32cam_diagnostic/` comprueba la camara y permite solicitar JPEG reales por UART, a traves de la S3. Todavia no incluye un modelo de IA. No inicia Wi-Fi ni enciende el LED flash. La version v2 usa imagenes JPEG de 320 x 240, dos buffers de 65.536 bytes en PSRAM y una espera inicial de 800 ms para ajuste de exposicion.

## Preparacion comprobada

- Placa CAM identificada por UART: ESP32-D0WD-V3 revision v3.1, flash de 4 MB, MAC 58:2a:bd:79:70:c8.
- Puente S3 en COM5 con UART fija de 115200 baudios.
- Alimentacion compartida 3V3 reportada por el usuario; no se midieron tension ni corriente.
- Compilacion v2 aprobada con core Espressif 3.3.12 y perfil `esp32:esp32:esp32cam:DebugLevel=none`: 373.393 bytes de programa y 34.132 bytes globales. Binario de aplicacion: 373.536 bytes.
- Respaldo completo de la CAM guardado: 4.194.304 bytes, con tamano y SHA-256 registrados en `.secrets/backups/`.
- Diagnostico cargado en la CAM mediante el puente: hashes verificados para bootloader, particiones, boot_app0 y aplicacion. Parametros de escritura: DIO, 40 MHz, flash de 4 MB. Registro en `.secrets/camera-diagnostic-upload.log`.
- Diagnostico v2 cargado y arrancado tras retirar IO0-GND y pulsar RST. El firmware de la S3 sigue siendo el puente.
- PSRAM real: 4.194.304 bytes. Sensor PID 38 / 0x26, correspondiente a OV2640.
- Capturas reales v2: tres JPEG distintos de 320 x 240, de 7.143, 8.154 y 8.195 bytes. Se verificaron SHA-256, decodificacion y escena visible en los tres archivos. INFO al terminar: frames_ok=3, frames_failed=0, initializations=1.

El registro de la prueba correcta es `.secrets/camera-captures/capture-20261125T184101018837Z.json`; incluye las rutas privadas de las imagenes. El log de la carga v2 esta en `.secrets/camera-diagnostic-v2-upload.log`.

## Falla inicial y correccion

La version v1 detecto el sensor y la PSRAM, pero solo obtuvo un JPEG oscuro de 160 x 120 y 1.168 bytes. La segunda solicitud devolvio ERROR NO_FRAME; la tercera no se envio. Ese ensayo se registra como fallido, conservando su imagen y manifest por separado.

El SDK instalado usa CONFIG_CAMERA_JPEG_MODE_FRAME_SIZE_AUTO. Con la resolucion inicial el calculo del controlador era 160*120/5 = 3.840 bytes por JPEG. La v2 reserva explicitamente 65.536 bytes, usa dos buffers con CAMERA_GRAB_LATEST y espera al ajuste de exposicion antes de aceptar comandos. Las imagenes de la prueba correcta superan el tamano reservado por v1. Estos cambios permitieron tres capturas consecutivas; no se aislo experimentalmente el efecto de cada ajuste ni se midio la alimentacion.

Se agrego REINIT para reinicializar el controlador desde UART y contadores de exito/fallo en INFO. REINIT no se necesito en el ensayo correcto. El script de PC registra status=failed si una secuencia queda incompleta, conservando las imagenes que si llegaron.

La asignacion de pines procede del bloque AI Thinker del ejemplo CameraWebServer instalado con el core Espressif. El controlador es `esp_camera.h`, incluido con ese core.

## Compilar

Desde Taller 4:

```powershell
$cliPath = 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
& $cliPath compile --fqbn 'esp32:esp32:esp32cam:DebugLevel=none' --output-dir '.secrets/build-camera-diagnostic-v2' 'firmware/esp32cam_diagnostic'
```

## Carga a traves de la S3

El puente de IO0 a GND en la CAM debe estar puesto al entrar a su cargador; pulsar su RST. Cerrar cualquier monitor serie antes de usar COM5. Primero se identifica y respalda la CAM; despues se escriben los binarios con el wrapper del proyecto. El wrapper mantiene la velocidad de 115200 y evita saturar el puente. Se carga el bootloader del ESP32 clasico a 0x1000, las particiones a 0x8000, boot_app0 a 0xe000 y la aplicacion a 0x10000.

La S3 debe conservar el firmware puente. El wrapper fija `--chip esp32` y no sirve para cargar el ESP32-S3. Los respaldos privados se guardan en `.secrets/backups/`.

## Arrancar la prueba

Despues de una carga verificada:

1. Desconectar el USB.
2. Retirar solamente el puente IO0-GND de la CAM. Conservar la tierra comun y las conexiones de alimentacion y UART.
3. Reconectar el USB y pulsar RST en la CAM.
4. Solicitar tres imagenes desde el PC:

```powershell
.\.venv\Scripts\python.exe scripts/capture_camera.py --port COM5 --count 3
```

El script activa DTR/RTS para abrir el CDC del puente, solicita INFO y comprueba que corresponde al firmware esperado. Si la camara no inicializa, informa el error en lugar de declarar una captura correcta. Para cada SNAP recibe una longitud acotada, exactamente esa cantidad de bytes y el delimitador de cierre; exige los marcadores JPEG antes de guardar.

Las imagenes quedan en `.secrets/camera-captures/`, con un registro JSON que incluye la informacion del chip, PSRAM, identificador del sensor, hora UTC, bytes y SHA-256 de cada imagen. Se inspeccionan las imagenes guardadas para comprobar que decodifican y muestran la escena real. La llegada de bytes UART o una compilacion correcta no sustituyen esa comprobacion.

## Limites de esta prueba

Una captura correcta acredita sensor, memoria usada y comunicacion bajo esta carga concreta. No acredita la alimentacion durante Wi-Fi, LED flash, inferencia de IA o uso prolongado. Antes de incorporar esos consumos se revisa la alimentacion.

## Referencias

- [Controlador oficial esp32-camera y uso de PSRAM](https://github.com/espressif/esp32-camera).
- [Pines AI Thinker del ejemplo CameraWebServer](https://github.com/espressif/arduino-esp32/blob/master/libraries/ESP32/examples/Camera/CameraWebServer/camera_pins.h).
- [Asignacion de memoria JPEG en el controlador oficial](https://github.com/espressif/esp32-camera/blob/master/driver/cam_hal.c).
