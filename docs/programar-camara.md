# Programar la ESP32-CAM usando la ESP32-S3

Fecha: 25 de noviembre de 2026, America/Bogota.

**Actualizacion del 26 de noviembre:** CAM v11 con FOMO v5 y S3 sensores v3 estan cargadas y comprobadas. El puente ya esta retirado: UART GPIO17/18 e IO0-GND de la CAM desconectados; S3 en COM4, alimentacion y sensores conservados. Se verificaron inferencias reales, recepcion en S3, capturas HTTP, enlace y muestreo. La clasificacion de la v5 todavia no es fiable. Ver [inferencia y evidencias](inferencia-ampolletas.md). Los estados de v2/v1 y procedimientos iniciales que siguen son historicos; una futura carga de la CAM requiere reinstalar temporalmente el puente.

**Estado historico despues del paso 2:** la CAM ejecutaba `ruta-salud-camera-wifi-v2` y la S3 ejecutaba `ruta-salud-sensors-v1` en COM4, con DHT11 y MPU-6050 verificados. Los cables UART de GPIO17/18 estaban retirados. La guia siguiente conserva el procedimiento y las pruebas del puente temporal; para volver a programar la CAM hay que reinstalar ese puente y reconectar la UART, y despues devolver el firmware actual de sensores a la S3. Ver [resultados de sensores](sensores-s3.md).

## Estado observado

La CAM fotografiada tiene un modulo ESP-32S y camara OV2640. No se observa un puerto USB ni una base programadora en esas fotos. El proyecto anterior documenta una S3 con USB nativo, 16 MB de flash, DHT11 en GPIO4 y LED en GPIO2.

En la preparacion inicial no se detectaron puertos serie ni placas. Tras conectar el dispositivo, el 25 de noviembre se identifico en COM4 una ESP32-S3 revision v0.2, MAC 7c:0c:5f:5b:14:fc, flash de 16 MB y PSRAM integrada de 8 MB, mediante esptool 5.3.1. El puerto usa USB-Serial/JTAG. Esta identificacion no determina la posicion fisica de los pines de una placa de desarrollo.

Posteriormente se cargo el firmware puente en la S3 y el puerto cambio a COM5/TinyUSB. Esptool verifico los hashes de bootloader, particiones, boot_app0 y aplicacion. Antes de cargar se comprobaron tambien los SHA-256 de las fuentes, binarios y respaldo completo. Los archivos de las actividades anteriores se conservan en sus carpetas; en esa etapa la S3 ejecuto el puente temporal.

El usuario indica que conecto S3 3V3 con CAM 3V3. Aun no se dispone de una foto actual de la S3 ni se midieron tension o corriente. La primera consulta de identificacion por COM5, UART 115200, chip esp32, no-reset y sin stub termino con `No serial data received` (salida 2). En ese primer intento no se escribio la flash de la CAM. La enumeracion USB de la S3 por si sola no demostraba que la CAM estuviera bien alimentada.

Tras el RST indicado por el usuario, se recibio `DOWNLOAD_BOOT` al abrir COM5 con DTR/RTS activos. Esptool 5.3.1 abre el puerto con ambas senales desactivadas en Windows; `--before no-reset` no las vuelve a activar. Eso dejaba sin salida el CDC del puente. La configuracion `config/esptool-bridge.cfg` aplica D1|R1 con `--before default-reset` y mantiene `--after no-reset`. Este cambio permitio identificar la CAM: ESP32-D0WD-V3 revision v3.1, MAC 58:2a:bd:79:70:c8, flash de 4 MB. El texto USB-Serial/JTAG que muestra esptool describe el USB del puente, no un puerto USB nativo de la CAM.

Una primera carga del stub a RAM fallo por checksum. USB entrega bloques mas deprisa que la UART de 115200 y el buffer del puente es finito. `scripts/camera_tool.py` limita el envio desde el PC a 10.000 bytes/s en fragmentos de 128 bytes. Con ese ajuste se cargo el stub correctamente y se leyeron los 4.194.304 bytes de flash en 384,1 segundos, sin reprogramar la S3. Respaldo privado: `.secrets/backups/esp32cam-582abd7970c8-2026-11-25-pre-diagnostic.bin`; SHA-256 `A28F660194DCCB8444CCE2BDB54D73D8E8B6CD5A932FB75BD3F5F68A7960AF64`.

Despues de verificar el respaldo y los binarios se cargo `esp32cam_diagnostic`: bootloader, particiones, boot_app0 y aplicacion con hashes comprobados por esptool. Se uso flash DIO, 40 MHz y 4 MB. Al terminar esa carga, la CAM quedo en su cargador hasta que el usuario retiro IO0-GND y la reinicio. La comprobacion de captura se describe en [diagnostico de camara](diagnostico-camara.md).

Posteriormente el usuario arranco la prueba. V1 recibio un JPEG oscuro y fallo en la segunda captura. Se preparo y cargo v2 con mayor reserva JPEG, dos buffers y ajuste inicial de exposicion. Tras retirar de nuevo IO0-GND y pulsar RST se comprobaron OV2640, 4 MB de PSRAM y tres imagenes reales distintas de 320 x 240. En esa etapa la CAM ejecuto el diagnostico v2 y la S3 fue el puente en COM5. Los limites y evidencias se registran en la guia de diagnostico.

Se completo una lectura de los 16.777.216 bytes de flash anteriores al puente. Respaldo privado: `.secrets/backups/esp32s3-7c0c5f5b14fc-2026-11-25-pre-bridge.bin`. SHA-256: `399F3EB91B974BB265F3ACEC8220610FCE64AE638AB28DF39E2811EFB6E9E812`. El comando termino correctamente y se comprobaron el tamano y el hash del archivo; aun no se ha ensayado su restauracion.

## Funcionamiento

```text
PC -- USB nativo --> ESP32-S3 con firmware puente -- UART --> ESP32-CAM
```

La S3 reenvia bytes entre USB y UART1 a 115200 baudios. La CAM ejecuta su propio firmware. Al terminar la programacion podemos restaurar la S3 y utilizar ambas placas con sus respectivas funciones en el proyecto.

El programa usa USB-OTG/TinyUSB y desactiva el reinicio por DTR/RTS para que una apertura del puerto de la CAM no reinicie el puente. No incluye control automatico del arranque de la CAM: se usa su IO0 y su boton RST. La velocidad fija evita cambiar la UART a mitad de la programacion; esptool y el monitor deben usar 115200.

## Confirmar la placa y la alimentacion

Antes de conectar ambas placas hace falta una foto actual de la S3, con sus conectores USB y etiquetas de pines visibles. Debemos localizar el USB nativo, GPIO17, GPIO18, GND y el rail de 5V. Los dos GPIO propuestos no coinciden con el DHT11/GPIO4, LED/GPIO2 ni MPU/SDA8-SCL9 del montaje previsto.

Hay dos alternativas de alimentacion en el esquema de referencia ESP32-CAM v1.6:

- **5V al pin 5V**, usando el regulador de la CAM. Si se propone usar el rail USB de 5V de la S3, primero hay que verificar su disponibilidad y la capacidad del suministro para ambas placas. La etiqueta 5Vin/5Vn por si sola no demuestra que entregue 5V desde USB.
- **3.3V regulados al pin 3V3**, conectado directamente al rail interno de 3.3V en ese esquema. En esta alternativa el pin 5V de la CAM queda sin conexion. El 3V3 de la S3 es una fuente candidata, pero aun no se ha identificado su regulador ni comprobado su margen de corriente para alimentar ambas placas. No se declara validada esta alimentacion compartida.

Se elige una alternativa, sin alimentar simultaneamente por 5V y 3V3. Nunca aplicar 5V a 3V3. Si usamos una fuente independiente para la CAM, se comparte GND y se mantienen separadas las salidas de alimentacion de las dos fuentes. Las senales UART son de 3.3V. El pin rotulado VCC en la CAM no se usa como sustituto de las entradas identificadas.

Conectar y retirar cables con las placas sin alimentacion. La tabla es el cableado propuesto; requiere confirmar fisicamente la S3 antes de aplicarla.

| ESP32-S3 | ESP32-CAM | Funcion |
| --- | --- | --- |
| GPIO17, TX del puente | U0R / GPIO3 | PC hacia CAM |
| GPIO18, RX del puente | U0T / GPIO1 | CAM hacia PC |
| GND | GND | Referencia comun |
| Alimentacion 5V verificada | 5V | Alimentacion de la CAM |
| Sin conexion | IO0 a GND en la propia CAM | Solo al entrar al cargador |

Si se confirma la alternativa de 3.3V, la fila de alimentacion se sustituye por fuente regulada 3.3V -> CAM 3V3, dejando CAM 5V libre. Las conexiones UART, GND e IO0 son las mismas.

No se requiere conectar EN a GND en la S3: esta solucion necesita que la S3 ejecute el programa puente. Durante la prueba inicial, retirar temporalmente DHT11, LED y MPU despues de registrar sus conexiones facilita identificar el montaje.

## Preparacion y copia antes de cargar

1. Conectar solamente la S3 al PC, sin la CAM ni conexiones nuevas. Identificar el COM actual; no asumir que sigue siendo COM4.
2. Confirmar mediante esptool que el chip es ESP32-S3 y verificar el tamano de flash.
3. Guardar una copia de la flash antes de cargar el puente. Para la flash de 16 MB documentada se leerian los 16 MB completos; ajustar el tamano si la identificacion devuelve otro valor. Guardar la copia y su SHA-256 en `.secrets/backups/`, junto con el perfil de placa. Una copia completa tambien puede contener secretos: no subirla a Git.
4. Conservar el codigo y configuracion privada de Actividad 3. Sus binarios historicos no sustituyen una copia del estado actual del dispositivo.

## Compilar el puente

Arduino CLI esta instalado en el PC en `C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe`; el core Espressif disponible es 3.3.12. Desde la carpeta Taller 4:

```powershell
$cliPath = 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe'
$bridgeProfile = 'esp32:esp32:esp32s3:FlashSize=16M,PSRAM=disabled,USBMode=default,CDCOnBoot=cdc,DebugLevel=none'
& $cliPath compile --fqbn $bridgeProfile --output-dir '.secrets/build-bridge' 'firmware/esp32s3_uart_bridge'
```

En Arduino IDE: ESP32S3 Dev Module; Flash Size 16 MB si se confirma; PSRAM Disabled; USB Mode USB-OTG (TinyUSB); USB CDC On Boot Enabled; Core Debug Level None. El sketch rechaza la compilacion si se elige otra familia de chip o Hardware CDC en lugar de TinyUSB.

Cargar este binario en la **S3**, despues de identificarla y respaldarla. El programa reemplaza temporalmente la aplicacion anterior. El puerto COM puede cambiar al enumerar TinyUSB. Conservar BOOT y RST accesibles: el reinicio automatico del puente esta desactivado a proposito. Para volver al cargador de la S3, mantener BOOT, pulsar y soltar RST y soltar BOOT.

## Validar el puente y programar la CAM

1. Con la CAM desconectada, comprobar primero un bucle UART en la S3 uniendo temporalmente GPIO17 y GPIO18. Abrir su puerto TinyUSB a 115200 y verificar que devuelve exactamente los bytes enviados, incluidos 0x00, 0xC0 y 0xDB. Retirar el puente entre GPIO17 y GPIO18 antes de conectar la CAM. El programa no imprime un mensaje de bienvenida; su silencio es esperado.
2. Aplicar el cableado ya confirmado, sin alimentacion. Unir IO0 con GND **en la CAM**.
3. Alimentar ambas placas y pulsar RST **en la CAM** para entrar en su cargador.
4. Instalar las herramientas en el entorno local con `python -m venv .venv` y `.\.venv\Scripts\python.exe -m pip install -r requirements-tools.txt`. Identificar la CAM con `.\.venv\Scripts\python.exe scripts/camera_tool.py --port COM5 flash-id`. El wrapper fija chip esp32 y baud 115200, activa DTR/RTS mediante la configuracion del proyecto y acompasa los bloques. No usarlo para cargar la S3.
5. Cargar el firmware de la CAM con ese mismo wrapper. Para generar binarios se usa `esp32:esp32:esp32cam`; comprobar despues el sensor y la PSRAM reales. Evitar el upload generico de Arduino CLI hacia la CAM, que puede solicitar otra velocidad: este puente esta fijado a 115200.
6. Tras una carga verificada, retirar IO0-GND y pulsar RST en la CAM. El monitor a 115200 mostrara la salida de su firmware a traves del puente.

Todavia no se incluye un firmware de IA para la CAM. El primer programa de camara debe comprobar sensor, PSRAM y captura antes de entrenar e integrar un clasificador. Una identificacion UART correcta por si sola no valida la captura de imagenes.

## Restaurar la S3

Desconectar el cableado hacia la CAM y cualquier alimentacion externa, poner la S3 en su cargador mediante BOOT/RST e identificar de nuevo su puerto. Restaurar su respaldo completo verificado y comprobar de nuevo el arranque y las mediciones reales de Actividad 3. No ejecutar una restauracion usando el puerto del puente con la CAM aun conectada: el destino de la escritura debe ser la S3.

## Verificacion local

- Inventario USB/serie: sin placa en la preparacion inicial; posteriormente S3 identificada en COM4 con flash de 16 MB y PSRAM de 8 MB.
- Compilacion del puente: aprobada con Arduino CLI 1.5.1 y core Espressif 3.3.12. Perfil S3, flash 16 MB, PSRAM deshabilitada, USBMode=default/TinyUSB, CDCOnBoot=cdc. Uso informado: 369.370 bytes de programa y 55.608 bytes globales. Aplicacion binaria: 369.520 bytes.
- Inspeccion con esptool 5.3.1: imagen para ESP32-S3, flash 16 MB, checksum y hash de validacion correctos. Esto verifica el archivo compilado, no el hardware ni la transferencia por UART.
- Binarios y registro de hashes SHA-256: `.secrets/build-bridge/`. Puente cargado en la S3 con verificacion de hashes; USB TinyUSB enumerado en COM5.
- Transferencia binaria: comprobada de extremo a extremo mediante respaldo de 4 MB y tres JPEG reales; no se realizo el bucle UART aislado.
- Identificacion de CAM: correcta tras activar DTR/RTS, con ESP32-D0WD-V3 y flash de 4 MB. Registro en `.secrets/bridge-camera-identification-dtr.log`. Los primeros fallos de apertura y checksum se resolvieron con configuracion DTR/RTS y envio acompasado; respaldo completo leido y guardado.
- Programacion de CAM: diagnostico v2 cargado correctamente por el puente; hashes verificados. Registro en `.secrets/camera-diagnostic-v2-upload.log`.
- Captura: tres JPEG reales correctos, 320 x 240; contador del dispositivo 3 correctos y 0 fallidos. Modelo de IA pendiente.

## Fuentes

- [ESP USB Bridge de Espressif: S2/S3 como puente de programacion](https://github.com/espressif/esp-usb-bridge).
- [API USB CDC: enableReboot, buffers y escritura](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/usb_cdc.html).
- [S3 DevKitC: USB nativo, alimentacion y pines](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html).
- [Entrada manual al cargador del ESP32](https://docs.espressif.com/projects/esptool/en/latest/esp32/advanced-topics/boot-mode-selection.html).
- [Manual de referencia de ESP32-CAM: UART, 5V e IO0](https://joy-it.net/files/files/Produkte/SBC-ESP32-Cam/SBC-ESP32-Cam_Manual_2023-09-15.pdf).
- [Esquema ESP32-CAM v1.6 publicado por Seeed: pin 3V3 conectado al rail de 3.3V y regulador desde 5V](https://github.com/SeeedDocument/forum_doc/blob/master/reg/ESP32_CAM_V1.6.pdf).
- [Alimentacion del ESP32: 3.3V regulados y capacidad de corriente de la fuente](https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32/schematic-checklist.html#power-supply).
- [Esptool 5.3.1: apertura del puerto en Windows, secuencias de reset y bloques](https://github.com/espressif/esptool/blob/v5.3.1/esptool/loader.py).
