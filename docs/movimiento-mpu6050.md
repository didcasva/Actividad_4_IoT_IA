# Clasificacion de movimiento con MPU-6050

Estado actual al 27/11/2026: el modelo de movimiento INT8 de la segunda revisión (proyecto 1175229, deployment 1) se conserva en S3 v10; CAM v12 ejecuta el detector de imágenes v6/R3. INT8 obtuvo 91,50 % en nueve clips nuevos de prueba; reposo se comprobó en vivo, y movimiento suave/agitación siguen pendientes de prueba controlada en vivo. Los ensayos v4/v5/v7 que siguen son antecedentes con sus propias versiones. Véanse [resultados](resultados.md) y [reproducción actual](reproduccion.md).

Seis grabaciones reales, 3001 muestras cada una, completaron 18006 muestras a 100 Hz. Una grabacion de 30 s por clase se reservo para entrenamiento y otra grabacion posterior de 30 s para prueba. Se generaron 18 JSON de 10 s: nueve training y nueve testing. Todas pasaron continuidad, tiempos y ausencia de errores nuevos de lectura, colas o USB. El movimiento suave de entrenamiento incluyo 16 filas saturadas (0.53 %); las otras cinco grabaciones no tuvieron saturaciones. Este limite de calidad se conserva y debe revisarse al evaluar el modelo.

El exportador paso la comprobacion con los seis CSV reales y los 18 JSON, incluyendo hashes y esquema. Tambien se comprobo que rechaza copiar una misma grabacion a entrenamiento y prueba y que rechaza un CSV alterado. Los 18 archivos se subieron al proyecto privado, con sus etiquetas y splits verificados en Studio. Evidencia de estado: `.secrets/motion-status.json`.

## Clases acordadas

El usuario confirmo que no tiene un modelo previo y aprobo tres clases para el prototipo Ruta Salud:

| Clase | Accion durante la captura |
| --- | --- |
| reposo | MPU apoyado e inmovil |
| movimiento_suave | Desplazamientos e inclinaciones lentos y continuos |
| agitacion | Movimientos repetidos mas rapidos, de poca amplitud, sin golpes |

Estas etiquetas describen acciones del ensayo. No demuestran que un medicamento este danado ni establecen limites de transporte o conservacion.

## Adquisicion y exportacion

Se conserva el cableado de S3: SDA8, SCL9, AD0-GND, MPU a 3V3/GND y DHT11 en GPIO4. El firmware toma seis ejes a 100 Hz, aceleracion en m/s2 y velocidad angular en rad/s. Rangos actuales: +/-2 g y +/-250 grados/s. Los datos exportados conservan las unidades, el orden de ejes y el intervalo nominal de 10 ms. No se normalizan ni convierten a grados/s durante la exportacion.

`scripts/verify_sensors.py` captura CSV y manifiesto de calidad, comprueba continuidad y tiempos, errores de sensores, colas y USB, y registra saturaciones. Para una captura preparada y confirmada por el usuario:

```powershell
.\.venv\Scripts\python.exe scripts\verify_sensors.py --port COM4 --seconds 30 --label reposo --expected-firmware ruta-salud-sensors-v3-espnow-fomo --output .secrets\motion-data\raw\training
```

Usar las otras etiquetas segun la accion realmente realizada. Para prueba se realizan grabaciones posteriores y se cambia el directorio a `raw/testing`; no se duplican grabaciones de entrenamiento.

```powershell
.\.venv\Scripts\python.exe scripts\prepare_motion_dataset.py --require-complete
```

El exportador admite solo capturas aprobadas, verifica SHA-256 del CSV, orden y unidades, frecuencia 98-102 Hz, secuencia, ausencia de reinicios o errores de lectura y ausencia de muestras compartidas entre grabaciones. Rechaza datos con mas del 1 % de filas cerca del limite de alguno de los seis ejes. No agrega ruido, datos sinteticos ni ejemplos de diagnostico sin etiqueta del operador.

Cada grabacion de 30 s genera tres archivos de 10 s; todas sus partes conservan el mismo split. Las colas sobrantes de menos de 10 s se inventarian. El JSON usa el [formato oficial de adquisicion de Edge Impulse](https://docs.edgeimpulse.com/tools/specifications/data-acquisition/json-cbor), algoritmo none, sin firma criptografica. Los hashes locales permiten comprobar integridad de los artefactos. La etiqueta se toma del nombre antes del primer punto; el directorio indica training o testing.

Datos originales y exportados: `.secrets/motion-data/`, excluidos de Git. Manifiesto: `.secrets/motion-data/edge-impulse/motion-dataset.json`. No se ejecutan subidas ni se inicia entrenamiento desde el exportador.

## Entrenamiento y comprobacion

### Primer resultado y nueva fase de datos

El primer impulso usa seis ejes a 100 Hz, ventanas de 2000 ms, incremento 500 ms y sin zero-padding. Analisis espectral FFT 128, sin filtro adicional, logaritmo y solapamiento FFT activados. Se usa StandardScaler ajustado con entrenamiento. Un ajuste inicial de filtro se rechazo por enmascarar todos los bins y se corrigio antes de generar las caracteristicas; el impulso finalmente generado contiene 414 caracteristicas.

La red densa 414-20-10-3 se entreno en CPU, 100 ciclos, learning rate 0.001 y batch 16. De las 153 ventanas iniciales, 122 se usaron para aprendizaje y 31 para validacion interna; esta validacion puede contener ventanas correlacionadas de una misma grabacion y no es una prueba independiente. Studio mostro 100 % de validacion interna.

La prueba float32 con las nueve muestras separadas (153 ventanas) mostro 40.52 % de acierto, precision ponderada 0.38, recall ponderado 0.42, F1 ponderado 0.40 y AUC 0.69. El resultado INT8 de prueba no estaba habilitado en ese momento; no se atribuyen estos resultados a INT8. Conteos de la matriz observada:

| Real / predicha | agitacion | movimiento_suave | reposo | uncertain |
| --- | ---: | ---: | ---: | ---: |
| agitacion | 10 | 38 | 0 | 3 |
| movimiento_suave | 42 | 1 | 6 | 2 |
| reposo | 0 | 0 | 51 | 0 |

Evidencia inicial: `.secrets/motion-model-baseline-v1.json`. No se instalo ese candidato en la S3. Para ampliar el entrenamiento, las nueve muestras de la primera prueba se movieron a training mediante Studio: quedan 18 training y cero testing en ese corte. Los originales y el resultado inicial se conservan; esas grabaciones dejaron de ser prueba reservada. Se recogeran muestras nuevas para una evaluacion posterior que no se usara para ajustar esta revision.

La fase v2 conserva copias de las primeras seis grabaciones como entrenamiento y agrega nuevas capturas con ritmo definido: movimiento suave con orientacion estable e ida/vuelta de unos 5 cm en 2 s; agitacion con recorridos cortos de 1-2 cm y unas tres idas/vueltas por segundo. Datos y protocolo: `.secrets/motion-data-v2/`. Las etiquetas no se intercambiaron para mejorar las metricas.

### Segunda revision

Se agregaron dos grabaciones de entrenamiento y tres grabaciones nuevas de prueba. El conjunto final tiene 33010 muestras reales, 24 clips training (240 s) y nueve testing (90 s). Las seis grabaciones iniciales forman parte de training; los test iniciales dejaron de ser reservados. Por ello, los dos porcentajes de las revisiones no comparan el mismo conjunto. Las tres grabaciones nuevas de test no se usaron para ajustar esta revision.

Se mantuvieron seis ejes a 100 Hz, ventana 2000 ms, stride 500 ms, FFT 128, logaritmo y solapamiento FFT. El corte espectral de 10 Hz con orden 0 excluye bins superiores sin aplicar filtro temporal. Se generaron 108 caracteristicas, StandardScaler ajustado con training y red 108-20-10-3 (100 ciclos, LR 0.001, batch 16, pesos de clases automaticos). Las 408 ventanas se repartieron en 326 de aprendizaje y 82 de validacion interna. El 97.6 % interno no corresponde a grabaciones independientes.

La prueba nueva genero 153 ventanas solapadas (51 por clase). INT8: 140 correctas, 91.50 %, precision ponderada 0.94, recall 0.92, F1 0.92 y AUC 1.00. Float32: 138 correctas, 90.20 %, precision 0.92, recall 0.90, F1 0.90 y AUC 1.00. El umbral de Studio se leyo en 0.6 y se conserva en el export, sin ajustarlo contra la prueba.

| Real / predicha INT8 | agitacion | movimiento_suave | reposo | uncertain |
| --- | ---: | ---: | ---: | ---: |
| agitacion | 51 | 0 | 0 | 0 |
| movimiento_suave | 8 | 38 | 0 | 5 |
| reposo | 0 | 0 | 51 | 0 |

Movimiento suave tiene recall 74.5 %; ocho ventanas se confundieron con agitacion y cinco quedaron inciertas. Las ventanas de una grabacion se solapan y estan correlacionadas. Solo existen tres grabaciones independientes de prueba: estos porcentajes describen el ensayo y no acreditan precision de campo. El [tutorial de movimiento](https://docs.edgeimpulse.com/tutorials/end-to-end/motion-recognition) recomienda mas datos y variaciones de orientacion y velocidad.

Evidencia: `.secrets/motion-model-round2-evaluation.json`, `.secrets/motion-data-v2/edge-impulse/motion-dataset.json`. Export original conservado: `.secrets/models/ruta-salud-motion-int8-deploy1.zip`, SHA-256 `f818c57893902d88169d5e42c04e56b559823392f8f22e87896c8683e9abaf31`. Deployment 1 es la version del export; corresponde a la segunda revision de entrenamiento. La biblioteca incluye DSP, normalizacion y modelo EON INT8, conserva avisos y licencias y no modifica pesos. `scripts/setup_motion_model.py` adapta el port Arduino y los kernels de referencia a ESP32.

### Integracion preparada

S3 v4 usa una cola acotada de muestras independiente de la salida USB. Un worker en core 1 conserva una ventana de 200 muestras, ejecuta cada 50 muestras y recibe los valores en orden ax, ay, az, gx, gy, gz, en m/s2 y rad/s. Las discontinuidades invalidan la ventana; las salidas vencidas se marcan unavailable y las probabilidades menores a 0.6 quedan uncertain. `STATUS` incluye motion y `MOTION STATUS` lo consulta directamente. Se informan secuencias, tiempos, probabilidades, errores, colas, pila y memoria.

La compilacion uso 1001380 bytes de programa y 61256 bytes de variables globales. Arduino ESP32 3.3.12 emitio 134 advertencias de SDK y cero del codigo propio. Se verificaron fuentes y cuatro binarios antes de cargar y cuatro hashes de escritura; S3 identificada por MAC 7c:0c:5f:5b:14:fc. Arranque ee8beaa6, sin puente UART ni cambios en la CAM.

Prueba tecnica de 30 s: 3001 muestras a 100.0000067 Hz, cero saltos de secuencia, intervalos 9524-10476 us y 12 lecturas nuevas del DHT11. Se generaron 60 resultados de movimiento. En 30 snapshots, la inferencia completa tardo 7402-7583 us (media 7435.2 us); maximo desde arranque 11797 us. Heap integro, minimo libre 144780 bytes y minimo libre de pila del worker 14212 bytes. Cero errores nuevos de sensores, inferencia, colas, USB o ventanas. Estas medidas pertenecen a la S3, no al perfil Cortex-M4F mostrado por Studio.

Con la inferencia de movimiento activa se comprobaron 30/30 PONG ESP-NOW, cero reintentos, RTT medio 6.733 ms y maximo 10.999 ms, tres capturas ordenadas y tres JPEG por HTTP. Otro analisis real de la CAM v11 quedo recibido en la S3. Es una comprobacion de transporte, sin asignar etiqueta a la escena. Evidencia agrupada: `.secrets/motion-v4-regressions.json`; build y fuentes: `.secrets/motion-builds.json`. La prueba posterior de reposo confirmada por el operador produjo 42/42 ventanas reposo (media 7120.7 us, maximo 10623 us), sin errores nuevos, ventanas consecutivas cada 50 muestras y sin reinicio. Son ventanas solapadas de una unica accion, no 42 ensayos independientes. Evidencia: `.secrets/motion-live-tests/reposo-20261127T020544064281Z/motion-test.json`. Las acciones de movimiento suave y agitacion siguen pendientes.

Para reproducir la biblioteca y compilar con Arduino ESP32 3.3.12:

```powershell
.\.venv\Scripts\python.exe scripts\setup_motion_model.py --archive .secrets\models\ruta-salud-motion-int8-deploy1.zip --sha256 f818c57893902d88169d5e42c04e56b559823392f8f22e87896c8683e9abaf31
& 'C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe' compile --fqbn 'esp32:esp32:esp32s3:FlashSize=16M,PSRAM=disabled,USBMode=hwcdc,CDCOnBoot=cdc,DebugLevel=none' --libraries firmware/libraries --warnings all --output-dir .secrets/build-sensors-v4 firmware/esp32s3_sensors
```

`scripts/verify_motion.py --expected diagnostico` comprueba continuidad de ventanas, probabilidades y umbral, tiempos, memoria y ausencia de errores nuevos. Para comparar con una accion preparada por el operador se usa `--expected reposo`, `movimiento_suave` o `agitacion`. El programa conserva todas las observaciones y reporta acuerdo con la etiqueta; `runtime_passed` solo acredita funcionamiento tecnico, no exactitud de clasificacion. Solo considera ventanas posteriores al inicio de la accion, sin mezclar el movimiento anterior.


Actualizacion AWS: el modelo se conserva sin cambios en S3 v7 y publica sus resultados en AWS junto a los otros sensores y modelos. Se verificaron persistencia y visualizacion; ver [AWS y dashboard](aws-dashboard.md). Los resultados historicos de este documento conservan la version de firmware con que fueron medidos.
