# Inferencia de ampolletas en la ESP32-CAM

Estado actual (27/11/2026): CAM v12 con detector de demo R3, modelo de aplicacion v6 float32, y S3 sensores v10 estan cargados. Se comprobaron tres lecturas con ampolleta y tres sin ella, recepcion ESP-NOW y ausencia visible en el dashboard. Los apartados previos conservan el historial del modelo v5.

La preparación reproducible del modelo actual se documenta en [reproducción](reproduccion.md), usando `scripts/setup_ampoule_demo_model.py`. Las métricas float32 y sus límites están en [resultados](resultados.md). El preparador `setup_ampoule_model.py` de los apartados históricos solo corresponde al antiguo v5 INT8.

## Historial v5: modelo y memoria

Se adapta el ZIP C++ v5 del usuario con `scripts/setup_ampoule_model.py`, que verifica SHA-256, conserva los pesos y genera `firmware/libraries/RutaSaludAmpouleV5`. Usa kernels de referencia para mantener compatibilidad con Arduino-ESP32 3.3.12; se seleccionan fuentes portables y se omiten fuentes para otras arquitecturas. Los dos cambios de configuracion del SDK quedan inventariados en `.secrets/ampoule-v5-import.json`. El export original sigue intacto.

El modelo FOMO INT8 usa 96 x 96, escala de grises, clases Ampolla/Ampolla_rota y umbral 0.5. La arena y reservas del SDK se asignan en PSRAM mediante sus allocadores debiles; el controlador y Wi-Fi conservan memoria interna. El arranque hace un self-test con un buffer negro para comprobar la inicializacion: sus salidas no cuentan como observaciones ni se envian a la S3.

La camara conserva JPEG de 1600 x 1200. El decodificador de Espressif reduce a 200 x 150 (escala 1/8), el SDK recorta el cuadrado central y redimensiona a 96 x 96. El callback entrega pixeles RGB empaquetados; el DSP original del SDK aplica gris y cuantizacion. En coordenadas de la foto, la zona central es x=200, y=0, ancho=alto=1200. La reduccion JPEG evita reservar los 5.76 MB de una imagen RGB completa.

## API y visor

| Ruta | Funcion |
| --- | --- |
| POST /infer | Captura nueva, preprocesamiento, inferencia y envio del resultado a S3 |
| GET /inference/status | Ultima observacion con sequence, frame_id, tiempos y detecciones |
| GET /inference/frame.jpg?seq=N | JPEG exacto del analisis N; 409 si ya expiro |
| GET /inference/input.bmp?seq=N | Vista gris 96 x 96 del area usada, con los coeficientes del DSP |
| GET /status | model_ready, version, self-test, errores y contadores reales |

El visor conserva Tomar foto y agrega Analizar ampolletas. Muestra detecciones sobre el mismo JPEG analizado, el limite central y una vista del area de entrada. Las cajas de FOMO representan regiones de activacion alrededor de centros; no son una medida precisa del contorno de la ampolleta. Descargar foto conserva el JPEG original sin anotaciones.

Se retiene temporalmente un frame del controlador para vincular foto y resultado sin copiar otro JPEG grande. La siguiente inferencia lo devuelve al controlador. Los errores conservan su estado y las escenas sin detecciones no se convierten en una clase positiva.

## Resultado en ESP-NOW

Se conserva el paquete de 48 bytes y el cifrado. El mensaje Detection publica el resultado de mayor confianza; HTTP conserva todos los objetos disponibles (hasta 32, con total_count separado). La S3 publica tambien status, width y height del resultado.

| status | label | Significado |
| --- | --- | --- |
| 0 | 1 o 2 | Deteccion real: Ampolla o Ampolla_rota |
| 1 | 0, confianza 0 | Inferencia completada sin objetos por encima del umbral |
| 2 | 0, confianza 0 | Error de captura/preprocesamiento/inferencia |

Una secuencia cero sigue indicando que no se recibio una observacion. La S3 v3 evita conservar una deteccion anterior como si fuera nueva cuando la siguiente escena no tiene objetos. El ACK confirma recepcion; no certifica que la clase predicha sea correcta.

## Comprobacion

`scripts/verify_ampoule_inference.py --url URL --port COM4 --expected diagnostico --samples 3` comprueba el modelo inicializado, JPEG 1600 x 1200, vista gris 96 x 96, referencias de foto/resultado, cambio de secuencia, recepcion en S3 y ausencia de errores/reinicios durante el ensayo. Guarda originales, entradas, JSON y hashes en `.secrets/inference-tests/`.

Para contrastar una escena preparada por el usuario, usar `--expected Ampolla`, `--expected Ampolla_rota` o `--expected vacio`. Una prediccion distinta conserva la evidencia y hace fallar esa expectativa; no se modifica la etiqueta del resultado para hacer coincidir la prueba. Estas pocas observaciones no sustituyen una evaluacion con dataset independiente.

Despues de cargar y arrancar, verificar primero INFO por la UART conservada y una inferencia HTTP. Solo entonces retirar UART y restaurar S3 sensores v3. Ejecutar el verificador de inferencia real y las regresiones pertinentes de camara, enlace y sensores. La deteccion intermitente de OV2640 observada anteriormente queda pendiente de comprobar: v9 agrega espera inicial y hasta tres intentos acotados si el controlador informa sensor no soportado.

## Correccion de arranque v10

V9 entro en reinicios antes de setup(). El backtrace y el ELF coincidente identificaron ei_impulse_state_t, un constructor global del SDK que solicitaba memoria cuando PSRAM aun no estaba habilitada. El adaptador ya no fuerza PSRAM en esa fase: las reservas iniciales usan RAM interna y la politica cambia a PSRAM al iniciar el modelo en setup(). Los pesos y el SDK importado se conservan. V10 compilo (1181229 bytes de programa, 67368 globales) y resolvio ese fallo de arranque; el siguiente apartado documenta el fallo distinto al analizar. Evidencia fallida v9: `.secrets/camera-fomo-v9-boot-raw.log`, `.secrets/failed-camera-fomo-v9/` y `.secrets/fomo-v5-builds-v9-failed.json`.

## Correccion de preprocesamiento v11

V10 resolvio el arranque: el primer INFO informo OV2640 lista, modelo v5 INT8 inicializado, calidad 8/XCLK 10, y cero inferencias reales. La prueba `.secrets/inference-tests/20261126T210914150323Z/inference-test.json` fallo al solicitar POST /infer. UART registro un assert del heap; el backtrace coincidente con el ELF v10 se conserva en `.secrets/camera-fomo-v10-heap-backtrace.txt`.

La funcion original del SDK crop_and_interpolate_rgb888 escribe primero el recorte 150 x 150 en destino y luego reduce en el mismo buffer a 96 x 96. El adaptador reservaba 27648 bytes para la imagen final, insuficientes para los 67500 del paso intermedio. V11 reserva el staging completo y 16 bytes de guarda por buffer. Tambien comprueba integridad del heap despues de inferir; el verificador exige preprocess_buffers_intact y heap_intact.

El self-test de arranque ahora ejecuta la funcion real de recorte sobre una imagen negra y comprueba sus guardas antes de probar la red neuronal; sus salidas siguen sin publicarse. Los pesos v5 no se modificaron. V11 compilo con 1182596 bytes de programa y 67432 globales. Se cargo con cuatro hashes verificados y arranco con OV2640 y modelo listos en el primer intento de este arranque.

Para aislar la CAM mientras S3 permanece como puente: `verify_ampoule_inference.py --url URL --camera-only --samples 3`. Este modo declara espnow_verified=false. La comprobacion completa requiere restaurar sensores v3 y usar --port COM4.

## Primer ensayo real v11

Evidencia: `.secrets/inference-tests/20261126T214942242938Z/inference-test.json`. Tres analisis de la escena con ampolleta, mano y teclado completaron el flujo con JPEG original 1600 x 1200 y entrada gris 96 x 96; guardas y heap intactos en los tres casos, cero inferencias fallidas y el mismo boot_id. Preprocesamiento: 544-546 ms. Inferencia: 4096.1-4096.8 ms. No se verifico recepcion en S3 porque seguia como puente.

El ensayo valida ejecucion y memoria, no exactitud: las tres tomas marcaron una zona del teclado como Ampolla_rota (0.8281, 0.8828 y 0.8086). La tercera tambien produjo Ampolla (0.5547) sobre el objeto. Las fotos y entradas se inspeccionaron visualmente. Se pidio una escena con una ampolleta intacta sobre fondo liso para contrastar la clasificacion; no se cambiaron pesos, umbral ni etiquetas. La captura normal posterior tambien paso: `.secrets/camera-wifi-tests/wifi-test-20261126T215038861264Z.json`.

El usuario confirmo ampolleta intacta y cambio de escena. El ensayo `.secrets/inference-tests/20261126T215234626886Z/inference-test.json` termino failed_expected_detection: las tres inferencias completaron el flujo y conservaron guardas/heap, pero ninguna cumplio la expectativa de solo Ampolla. La primera imagen conserva el encuadre anterior con teclado; las otras dos muestran la ampolleta cerca del borde superior, estanterias de fondo y ninguna deteccion. No se considera un ensayo controlado de fondo liso. Al cambiar la escena se debe inspeccionar el JPEG asociado y descartar cualquier cuadro de la escena anterior; el firmware v11 no publica la edad del frame del controlador.

El boton Analizar ampolletas tambien se comprobo en el navegador: secuencia 7, sin detecciones, 4096 ms mostrados, JPEG decodificado a 1600 x 1200 y entrada gris a 96 x 96. No se modificaron los resultados para hacer pasar la clasificacion. El modelo ejecuta correctamente, pero su utilidad para distinguir estados sigue sin acreditarse.

## Restauracion de sensores y recepcion en S3

Se identifico ESP32-S3 MAC 7c:0c:5f:5b:14:fc antes de cargar sensores v3; las fuentes y binarios coincidieron con el manifiesto y se verificaron cuatro hashes de escritura. Se retiraron UART e IO0-GND de la CAM; la S3 dejo de ejecutar el puente y volvio a COM4.

El ensayo `.secrets/inference-tests/20261126T215538893721Z/inference-test.json` completo tres inferencias reales y su recepcion por ESP-NOW, con camera_boot_id y arranque S3 estables. Los tres resultados fueron sin objetos, status=1, etiqueta/confianza cero, dimensiones 96 x 96 y tiempo de inferencia coincidente. Se comprobo la correspondencia de secuencia y frame_id, no solo el callback de radio. Esta prueba no acredita la recepcion de una clase positiva ni una clasificacion correcta de ampolletas.

La regresion `.secrets/sensor-tests/diagnostico-20261126T215607476456Z.json` paso con 3000 muestras de seis ejes, 99.999987 Hz, cero saltos de secuencia, intervalos de 9408-10592 us y 12 lecturas nuevas validas de DHT11. No hubo nuevos errores del MPU, DHT, colas o USB durante el ensayo.

La prueba conjunta `.secrets/espnow-tests/espnow-20261126T215733682116Z.json` paso con 30/30 PING/PONG, cero reintentos, RTT medio 5.454 ms y maximo 10.996 ms, tres JPEG HTTP 1600 x 1200 y tres ordenes de captura confirmadas. Los 30 PING se solaparon con las descargas. No se generaron inferencias nuevas por solicitar CAPTURE; se conservaron los estados y arranques de ambas placas. Este RTT no mide inferencia ni constituye una comparacion contra otro transporte.

No se reentreno el modelo ni se modificaron sus pesos o umbral. Queda por contrastar un montaje con la ampolleta completa en el centro y fondo realmente liso; revisar enfoque y las entradas de 96 x 96 antes de decidir si hace falta ampliar el dataset y reentrenar. En este ensayo inicial no se comprobo una escena de ampolleta rota ni la recepcion de una clase positiva en S3; la observacion posterior siguiente cierra la recepcion positiva.

## Prueba positiva posterior realizada por el usuario

El usuario mostro una captura del visor con Ampolla 90.2 % y 4096 ms. Una consulta posterior de solo lectura a la CAM y S3 confirmo el resultado conservado: Ampolla 0.9023, frame_id 15, secuencia de inferencia 5 y secuencia ESP-NOW 41. La S3 tenia status=0, label=1 y confianza 902/1000, con el mismo frame_id y tiempo 4095979 us. Las dimensiones recibidas eran 96 x 96 y las guardas/heap de la inferencia estaban intactos. Evidencia: `.secrets/inference-tests/user-positive-ampolla-verified.json` y `.secrets/delivery-review-latest-device.json`.

Esta observacion comprueba una deteccion positiva y su transporte a S3, ademas de los resultados sin objetos ya verificados. El 90.2 % es confianza de una prediccion, no exactitud general ni matriz de confusion. Sigue pendiente evaluar las dos clases y escenas negativas con datos independientes, y el camino fisico de error no fue probado.

## Reentrenamiento para la presentacion · 27/11/2026

Se entreno el impulso 5, FOMO - demostracion - revision 3, en el proyecto privado 1174166. Se conservaron los impulsos y pesos anteriores. El conjunto final de entrenamiento contiene 67 imagenes originales, 17 fotos reales de ampolletas de esta CAM, 34 variaciones de esas fotos y 20 capturas vacias de cuatro encuadres. Las variaciones y los fotogramas del mismo montaje no son escenas independientes.

Se eligio el export C++ float32, deployment 2, con umbral 0.2: detecto la ampolleta en tres fotos nuevas y mantuvo sin detecciones las tres fotos vacias de la mesa. La version int8 omitio esas ampolletas. El modelo conserva entrada gris 96 x 96 y las clases Ampolla/Ampolla_rota. La ausencia se representa por cero detecciones, sin agregar una tercera clase.

En el dispositivo se verificaron tres capturas positivas y tres vacias, guardas de memoria, arranques estables y coincidencia de etiquetas, confianza y referencia de imagen en la S3. La inferencia tarda aproximadamente 3.96 s. Las comprobaciones finales conservan el BMP de entrada del modelo; una descarga del JPEG original en el primer ensayo agoto el tiempo y no se declara verificada por estas pruebas. Evidencias en .secrets/ampoule-retraining-r1/runtime-tests/.

S3 v10 corrige imageStatusJson: status 1 significa una inferencia valida sin objetos. Antes se trataba como invalida y el dashboard mostraba Sin analisis reciente; ahora publica valid=true y label=sin_detecciones. El resultado fisico coincidio con la API y el dashboard mostro Sin detecciones, captura 34, modelo v6. Sensores, modelos de movimiento/ambiente y sus configuraciones se conservaron.

Este ajuste esta validado para el montaje de demostracion. Persisten falsos positivos en otras vistas de la estanteria. No acredita exactitud general ni reconocimiento fiable del estado de una ampolleta en cualquier escena.

El archivo .secrets/ampoule-demo-deployment.json identifica los firmwares actuales. El registro completo, export original, hashes, binarios y respaldos estan en .secrets/ampoule-retraining-r1/. Las fuentes activas se sincronizaron en firmware/esp32cam_wifi y firmware/esp32s3_sensors; el SDK nuevo esta en firmware/libraries/RutaSaludAmpouleDemoR3. Se conserva RutaSaludAmpouleV5 para retorno.
