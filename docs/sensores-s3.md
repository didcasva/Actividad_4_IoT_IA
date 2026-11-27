# Paso 2: DHT11 y MPU-6050 en la ESP32-S3

**Actualizacion del 26 de noviembre:** S3 sensores v3 esta activa en COM4 y CAM v11 ejecuta FOMO v5, con UART retirada. La S3 recibio tres observaciones reales sin detecciones por ESP-NOW, con sus referencias y tiempos coincidentes. La regresion de sensores paso con 3000 muestras a 99.999987 Hz, cero saltos de secuencia, intervalos de 9408-10592 us y 12 lecturas nuevas validas de DHT11; sin nuevos errores de sensores, colas o USB. Evidencia: `.secrets/sensor-tests/diagnostico-20261126T215607476456Z.json`. Ver [inferencia y limites de clasificacion](inferencia-ampolletas.md) y [ESP-NOW](espnow.md). Los resultados originales de esta guia son historicos.

Estado: paso 2 completado para adquisicion local. Firmware compilado sin advertencias y cargado en la S3 (COM4, MAC 7c:0c:5f:5b:14:fc), con hashes de escritura y lecturas fisicas de ambos sensores verificados.

## Conexiones confirmadas por el usuario

Realizar cambios de cables con el USB desconectado. La S3 deja de ser el puente UART de la camara.

| Modulo | Pin | ESP32-S3 |
| --- | --- | --- |
| MPU-6050 | VCC | 3V3 |
| MPU-6050 | GND | GND |
| MPU-6050 | SDA | GPIO8 |
| MPU-6050 | SCL | GPIO9 |
| MPU-6050 | AD0 | GND |
| DHT11 | DATA | GPIO4, conexion anterior |
| DHT11 | Alimentacion/GND | Conservar conexion anterior a 3V3/GND |

XDA, XCL e INT del MPU quedan libres. Se retiraron los dos cables UART de GPIO17/18 a la CAM. La CAM conserva 3V3 y GND y su firmware Wi-Fi. No conectar simultaneamente su pin 5V a otra fuente sin revisar el circuito de alimentacion.

## Firmware

`firmware/esp32s3_sensors/esp32s3_sensors.ino` usa Arduino-ESP32 3.3.12 y Wire, sin bibliotecas adicionales. Reutiliza el lector DHT con tiempos limitados que funciono en la actividad 3. No espera a Serial, Wi-Fi, NTP ni AWS para medir.

El MPU se inicializa y lee en core 0, y el DHT en core 1. Se comprueban el identificador 0x68, los registros de configuracion y los 14 bytes de cada lectura. Una lectura I2C fallida se registra y provoca un nuevo intento de inicializacion; no se publica como una muestra nueva. Se prueban las direcciones 0x68 y 0x69.

El muestreo del host es nominalmente 100 Hz; el script registra los tiempos reales. La salida interna del MPU se configura a 200 Hz, con rangos +/-2g y +/-250 grados/s y filtro DLPF 3 (44 Hz en acelerometro, 42 Hz en giroscopio). Las conversiones usan 16384 LSB/g, 131 LSB/(grados/s), 9.80665 m/s2 y radianes/s. Fuente: [mapa de registros original InvenSense, revision 4.2](https://hw101.tbs1.de/mpu6050/doc/MPU-6000-6050-Register-Map.pdf), secciones 4.2-4.5 y 4.17-4.19.

El DHT se lee cada 2500 ms, indicando por separado el resultado del ultimo intento y la edad del ultimo valor valido. La temperatura interna del MPU se llama `die_temperature_c` y no sustituye la temperatura ambiental del DHT. Los rangos elegidos deben conservarse en entrenamiento e inferencia; revisar el contador de saturacion antes de construir el dataset.

## Compilacion y carga

Perfil Arduino CLI:

```text
esp32:esp32:esp32s3:FlashSize=16M,PSRAM=disabled,USBMode=hwcdc,CDCOnBoot=cdc,DebugLevel=none
```

Compilar desde Taller 4 con Arduino CLI, `--warnings all` y `--build-path .secrets/build-sensors-v1`. La PSRAM no es necesaria para esta prueba. El puente TinyUSB anterior deshabilita el reinicio automatico: entrar manualmente al cargador de la S3 manteniendo BOOT, pulsando/soltando RST y soltando BOOT. Confirmar el puerto y el chip ESP32-S3 antes de escribir. No usar `camera_tool.py`: esa herramienta programa exclusivamente la CAM (ESP32 clasico).

Los cuatro offsets de la S3 son 0x0 (bootloader), 0x8000 (particiones), 0xe000 (boot_app0) y 0x10000 (aplicacion). Se conserva el respaldo completo de la S3 anterior al puente, de 16 MB, bajo `.secrets/backups/`.

## Protocolo USB y comprobacion

Abrir el puerto nativo de la S3 a 115200. Los comandos terminan en salto de linea:

- `STATUS`: JSON con identificacion, pines, seis ejes, edades, contadores y tiempos de muestreo.
- `STREAM ON`: cabecera y filas CSV de seis ejes con secuencia y tiempo en microsegundos desde el arranque.
- `STREAM OFF`: termina el CSV y confirma con el evento `stream_stopped`.

El firmware permanece silencioso si no se solicita informacion. La adquisicion continua aunque no haya monitor abierto. La cola es finita y se registran perdidas de cola/USB.

`scripts/verify_sensors.py --port PUERTO --seconds 30 --label diagnostico` captura el CSV y estados del DHT, y guarda un manifiesto con SHA256 en `.secrets/sensor-tests/`. Ejecutar usando `.venv/Scripts/python.exe`. El puerto real se identifica despues de salir del puente; no asumir COM5.

Se comprueba continuidad de secuencia, 98-102 Hz, intervalos de hasta 15 ms, valores finitos, avance del DHT cada 2.5 s, ausencia de reinicios y de nuevos errores o perdidas. El manifiesto conserva los datos incluso si la comprobacion falla. Las etiquetas del script describen la prueba indicada por el operador; estas capturas no constituyen todavia un dataset de entrenamiento ni un modelo validado.

## Resultados fisicos

La carga de `ruta-salud-sensors-v1` se verifico el 25 de noviembre de 2026. Tras pulsar RST sin BOOT, la S3 arranco y respondio por COM4. La prueba USB de 30 segundos termino con estado `passed`:

| Comprobacion | Resultado |
| --- | --- |
| MPU-6050 | Direccion 0x68, WHO_AM_I 0x68; aceleracion XYZ y giroscopio XYZ recibidos |
| Muestras CSV | 3001; secuencia continua, sin perdidas |
| Frecuencia medida | 99.999997 Hz |
| Intervalos entre muestras | 9998 a 10001 microsegundos |
| Errores I2C / reinicializaciones | 0 / 0 |
| Perdidas de cola / USB | 0 / 0 |
| DHT11 | 12 lecturas nuevas validas; 28.9 grados C y 68.0 % RH al finalizar |
| Errores DHT11 | 0 (20 intentos validos desde el arranque hasta el estado final) |
| Reinicios durante la prueba | 0; boot_id 5251c931 constante |

Evidencia local: `.secrets/sensor-tests/diagnostico-20261126T023059579490Z.json` y CSV del mismo nombre. SHA-256 del CSV: `339912b3a87867c4036683a494e05da2be981da7c10be32b18926d10e3fc7a87`. Las fechas de archivo estan en UTC y corresponden al 25 de noviembre en Colombia.

La magnitud media de aceleracion fue 10.2445 m/s2; esta prueba demuestra adquisicion y continuidad, sin calibracion de precision ni ensayo guiado de movimiento. El contador de saturacion permanecio en 44 antes y despues de la captura: no hubo nuevas saturaciones en estos 30 segundos. Revisar rangos y calibracion al preparar las clases de movimiento. La captura se etiqueta como diagnostico y no se usa automaticamente para entrenar.

En paralelo se comprobo que la CAM sigue funcionando de manera independiente: una captura HTTP de 4013 bytes, JPEG 320 x 240, y estado correcto, despues de sustituir el firmware puente de la S3. Evidencia: `.secrets/camera-wifi-tests/wifi-test-20261126T022805988849Z.json` (fecha UTC; 25 de noviembre en Colombia).

La integracion con AWS, los modelos de IA y MCP corresponde a pasos posteriores.
