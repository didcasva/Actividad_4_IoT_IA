# Calidad y enfoque de la OV2640

Estado del 26 de noviembre: CAM v8 y S3 sensores v2 activas, sin puente UART. Se selecciono y guardo JPEG 8 / XCLK 10 MHz despues de superar la prueba conjunta con ambos radios. La persistencia quedo comprobada tras reiniciar y repetir RST por un fallo de deteccion del sensor. Los sensores de la S3 siguen activos y la UART esta retirada.

La OV2640 permite hasta 1600 x 1200 pixeles, frente a los 320 x 240 anteriores: 25 veces mas pixeles. Su especificacion es de aproximadamente 2 megapixeles; el tamano del archivo JPEG depende de la escena. Fuente: [controlador oficial de Espressif](https://github.com/espressif/esp32-camera).

## Configuracion

| Parametro | Valor |
| --- | --- |
| Firmware CAM | ruta-salud-camera-wifi-v8-uxga-espnow |
| Resolucion / formato | UXGA, 1600 x 1200, JPEG |
| Perfil seleccionado y guardado en esta CAM | JPEG 8 / XCLK 10 MHz |
| Inicio del controlador | JPEG 6 / XCLK 20 MHz; luego aplica el perfil guardado mediante callbacks del sensor |
| Buffers | Dos de 1.5 MiB en PSRAM; CAM con 4 MiB detectados |
| Envio HTTP | Bloques no bloqueantes de hasta 1024 bytes, presupuesto global de 60 segundos |
| Visor | Dimensiones reales, descarga y enlace para abrir el JPEG a tamano original |

En la escala JPEG 0-63 de este controlador, un numero menor indica mayor calidad. La seleccion es empirica para esta CAM y estas escenas; no demuestra un optimo universal. Se conserva la resolucion maxima aunque el nivel de compresion cambia. Las fotos completas siguen por HTTP; ESP-NOW transporta ordenes y resultados de 48 bytes. FOMO todavia no esta instalado y `model_ready=false` se mantiene explicito.

`POST /quality` cambia el perfil sin desmontar el controlador. `POST /quality/save` exige tres capturas validas sin fallos del perfil actual; esa condicion es una comprobacion inicial, no una garantia de estabilidad prolongada. Se guardo JPEG 8 despues de la prueba conjunta, que incluyo tres JPEG completamente decodificados y otras tres capturas solicitadas por ESP-NOW. `GET /status` publica calidad, reloj, memoria, contadores y si el perfil esta guardado. `REINIT` por UART reinicia todo el dispositivo.

## Pruebas y descartes

- V7, JPEG 3/10: tres fotos completas en caliente, pero fallos despues de reiniciar. Evidencia: `.secrets/camera-quality-tests/20261126T155425143798Z/quality-test.json`.
- V8, JPEG 3/10: primeras tres fotos completas durante movimiento; fallo HTTP 503 despues de reiniciar. Evidencia: `.secrets/camera-v8-reboot-profile3-test.json`.
- Ajuste v8: JPEG 3, 4 y 5 a 20/10 MHz, y 6 a 20 MHz, no completaron la secuencia. JPEG 6/10 completo tres fotos. Evidencia: `.secrets/camera-quality-tests/20261126T172741218068Z/quality-test.json`.
- JPEG 6/10 tras reinicio por software: ocho fotos de 1600 x 1200, de 250624 a 272127 bytes, sin fallos y con decodificacion completa. Evidencia: `.secrets/camera-v8-reboot-test.json` y `.secrets/camera-wifi-tests/wifi-test-20261126T172946622715Z.json`.
- Al restaurar la S3 y alimentar de nuevo, un arranque no detecto el sensor (error 262). RST en la CAM resolvio la deteccion; despues completo tres JPEG. Se conservan `.secrets/camera-v8-after-power-cycle-status.json`, `.secrets/camera-v8-after-rst-status.json` y `.secrets/camera-wifi-tests/wifi-test-20261126T173403506612Z.json`.
- JPEG 6/10 en la prueba conjunta: 30 PONG y dos JPEG recibidos; la tercera foto fallo con HTTP 503. Por eso se descarto ese perfil, pese a la prueba anterior de ocho fotos. Evidencia: `.secrets/espnow-tests/espnow-20261126T173429549729Z.json`.
- JPEG 8/10: 30/30 PING/PONG sin reintentos, tres JPEG de 178584, 182475 y 179536 bytes completamente decodificados, y tres ordenes de captura confirmadas. RTT medio 10.2205 ms, p95 21.124 ms. Evidencia: `.secrets/espnow-tests/espnow-20261126T173544312904Z.json`. Perfil guardado y posteriormente recuperado tras RST.

Los binarios y fuentes v4 conocidos se conservan en `.secrets/known-camera-wifi-v4/`; compilaciones posteriores, hashes y ensayos fallidos permanecen en `.secrets/`. Los archivos privados no se publican. La compilacion v8 termino sin advertencias y ambas escrituras se verificaron mediante cuatro hashes cada una.

## Enfoque y movimiento

El usuario indico inicialmente una distancia inferior a 20 cm. Se propuso comparar a 40-60 cm con buena luz y camara inmovil; es un punto de prueba, no una distancia minima certificada para su lente. Aumentar resolucion o calidad JPEG no cambia el enfoque optico. Esta version no incorpora enfoque automatico, interpolacion ni filtros para inventar detalle.

Las primeras fotos a unos 50 cm mostraron estelas y el usuario confirmo que movia la camara. Con la camara inmovil se distinguen la ampolleta y el fondo. La ultima muestra del ensayo JPEG 8 vuelve a mostrar el fondo mas nitido que la ampolleta cercana; se solicito recolocar y mantener ambos inmoviles para la comprobacion final. La nitidez del montaje definitivo se debe comprobar antes de recoger el dataset.

## Comprobacion final del perfil guardado

El primer RST con JPEG 8 guardado volvio a producir error 262 de deteccion; el perfil seguia presente en NVS. Se mantuvo RST dos segundos y, tras soltarlo y esperar, la CAM detecto la OV2640. No se declara resuelto el fallo intermitente de arranque ni comprobado el arranque desatendido.

Con el nuevo boot_id `382de00e4fd4df50`, JPEG 8 / XCLK 10 y NVS guardada, el ensayo completo cinco PING/PONG, tres JPEG HTTP de 140714, 142565 y 141325 bytes, y tres ordenes ESP-NOW. Sin nuevos fallos ni reinicios durante el ensayo; los tres JPEG se decodificaron completamente. Evidencias: `.secrets/espnow-tests/espnow-20261126T174214194876Z.json` y `.secrets/camera-v8-profile8-reboot-test.json`.

En la ultima escena, el fondo tiene mas detalle que la ampolleta, que ademas queda parcialmente fuera del borde superior. La mejora de resolucion y transporte esta comprobada; quedan por ajustar el encuadre y el enfoque fisico a la distancia definitiva antes de entrenar o evaluar el modelo. El firmware no puede mover el foco de este lente.

El visor se recargo y mostro una foto recibida correctamente, con dimensiones naturales de 1600 x 1200 y enlaces de descarga y tamano original habilitados. Se descargo el JPEG de 168176 bytes, se verifico su decodificacion completa y se dejo el visor abierto con actualizacion automatica desactivada. Registro: `.secrets/camera-v8-browser-verification.json`.
