# Detector de cambios del ambiente con DHT11

Estado actual al 27/11/2026: los mismos parámetros v1 se conservan en S3 v10 junto a MQTT, MCP y alarmas. Las pruebas de la primera integración v5 se mantienen como antecedentes. Véanse [resultados consolidados](resultados.md) y [reproducción](reproduccion.md).

El usuario eligio detectar cambios respecto del ambiente habitual. El modelo aprende de lecturas fisicas del DHT11 y produce `habitual`, `atipico` o `unavailable` cuando falta una lectura valida reciente. Estas clases describen semejanza con la grabacion de referencia; no determinan conservacion, integridad o seguridad de medicamentos.

## Modelo y datos

Se implementa un detector gaussiano regularizado de dos variables: temperatura en grados C y humedad en puntos porcentuales RH. El entrenamiento estima media y covarianza conjunta. La inferencia calcula distancia de Mahalanobis al cuadrado y la divide por el umbral; un score mayor que 1 indica una observacion atipica. Es aprendizaje estadistico local, sin red neuronal ni entrenamiento en AWS o Edge Impulse para este modelo. La [documentacion de deteccion de novedades](https://scikit-learn.org/stable/modules/outlier_detection.html#fitting-an-elliptic-envelope) explica la familia de metodos basada en ubicacion, covarianza y distancias; esta implementacion usa covarianza empirica regularizada, no el estimador robusto EllipticEnvelope de scikit-learn.

La configuracion de `config/environment-training.json` se fijo antes de evaluar la prueba reservada. A la diagonal de la covarianza se agregan 0.2^2 C^2 y 1^2 RH^2, para evitar matrices singulares y sensibilidad excesiva a la cuantizacion. Son hiperparametros de ingenieria, no exactitud atribuida al DHT11 ni limites farmaceuticos. El umbral al cuadrado es -2 ln(0.01) = 9.210340372, correspondiente a una cola nominal de una gaussiana bidimensional. La distribucion real, la regularizacion y la correlacion temporal impiden interpretar ese 0.01 como una tasa de error medida o confianza calibrada.

Entrenamiento: una grabacion habitual de 180 s, confirmada por el operador, con 72 lecturas nuevas cada 2.5 s. Temperatura 29.8-30.2 C; humedad 67-69 %RH; cinco pares distintos. No se duplicaron observaciones por sondeo ni se agregaron muestras sinteticas. Media aprendida: 29.888889 C y 67.972222 %RH. Las lecturas sucesivas estan correlacionadas y solo cubren unos minutos de un ambiente; hace falta mas diversidad para usos prolongados o ubicaciones diferentes.

Prueba reservada posterior de 60 s: 24 lecturas nuevas a 29.8 C y 69 %RH; 24 habituales y cero alarmas en esa grabacion. El score fue 0.081903. Esto acredita ausencia de falsas alarmas en un unico minuto, no exactitud general ni deteccion de cambios. La prueba posterior de cambio controlado detecto condiciones atipicas y la recuperacion quedo confirmada al enfriarse el sensor. El modelo y su umbral no se ajustaron con la prueba reservada.

## Reproduccion y trazabilidad

Los CSV y sus manifiestos estan en `.secrets/environment-data/raw/training` y `testing`. El colector registra contador DHT, timestamp de la lectura y boot_id; exige continuidad y ausencia de errores nuevos de sensores, USB, colas y modelo de movimiento. Cada CSV tiene SHA-256. El entrenamiento admite solo capturas aprobadas, reales y etiquetadas habitual/training; rechaza datos constantes sin variacion, solapamientos, duplicados e integridad alterada. La evaluacion comprueba que las lecturas no aparecen en entrenamiento. Se comprobaron rechazos de captura duplicada, CSV alterado y entrada no finita usando copias temporales, sin agregarlas al dataset.

```powershell
.\.venv\Scripts\python.exe scripts/capture_environment.py --seconds 180 --split training --label habitual
.\.venv\Scripts\python.exe scripts/train_environment_model.py
.\.venv\Scripts\python.exe scripts/capture_environment.py --seconds 60 --split testing --label habitual
.\.venv\Scripts\python.exe scripts/evaluate_environment_model.py --capture RUTA_AL_MANIFIESTO_DE_PRUEBA
```

Modelo original: `.secrets/environment-model-v1.json`; SHA-256 del contenido canonico `fc8fa784f249ff3ac352922ef7787667c36a31817942525af16341a6359877c4`. El generador produce `firmware/esp32s3_sensors/EnvironmentParams.h` con parametros float para la S3. No sobreescribe un modelo existente. Evaluacion reservada: `.secrets/environment-initial-heldout-evaluation.json`. Comprobaciones de integridad: `.secrets/environment-validation.json`.

## Integracion

En la integración inicial, el firmware `ruta-salud-sensors-v5-environment-motion-espnow` ejecutó el detector despues de cada lectura DHT, fuera de la seccion critica. Conserva adquisicion MPU a 100 Hz, inferencia de movimiento y ESP-NOW. El modelo queda fijo: no aprende automaticamente de las anomalias ni cambia su referencia en cada reinicio. El resultado incluye lectura de origen, timestamp, version, hash del modelo, score y tiempos. El score no es una probabilidad. Una lectura fallida o con edad mayor de 3 s invalida la clasificacion.

`STATUS` incluye `environment` y `ENV STATUS` devuelve solo ese resultado. Se compararon 107 predicciones de la S3 con el calculo Python sobre la misma lectura real, con coincidencia de hash, contador, timestamp, clase y score dentro de la tolerancia float. Las fuentes v4 y sus binarios se conservan como respaldo. S3 v5 compilo con 1003032 bytes de programa y 61312 globales: 1652 y 56 bytes adicionales respecto a v4. Hubo 134 advertencias del SDK de movimiento y cero del codigo propio. Se identifico la MAC de la S3 y se verificaron cuatro hashes de escritura. Arranque ae180556.

Durante 30 s se recibieron 3001 muestras MPU a 100 Hz, sin perdidas; DHT produjo 12 lecturas nuevas. Las 12 predicciones ambientales fueron habituales y coincidieron con Python sobre la misma lectura, hash y timestamp, usando tolerancia numerica float. La inferencia ambiental midio 0-1 us con el temporizador de microsegundos; 0 significa menor que la resolucion o entre ticks del reloj. Movimiento genero 60 resultados, media de 7470 us. El MPU tuvo una inicializacion fallida al arrancar y se recupero automaticamente antes de la prueba: el contador quedo en 1, sin incrementarse durante la prueba. No hubo errores nuevos de lectura, colas, USB o modelos.

ESP-NOW paso 30/30 PONG, sin reintentos, RTT medio 6.3714 ms y maximo 11.186 ms. Se confirmaron tres capturas y tres JPEG HTTP, y otro analisis de la CAM v11 se recibio en la S3. Se conserva la limitacion de exactitud del modelo de imagenes; esta comprobacion acredita transporte y ejecucion. Evidencias: `.secrets/environment-builds.json` y `.secrets/environment-device-normal-evaluation.json`. La exposicion controlada de 60 s produjo 24 lecturas, con temperatura 30.2-30.8 C y humedad 68-78 %RH. Hubo 16 predicciones habituales durante la transicion y ocho atipicas al final; la primera atipica llego aproximadamente 40.1 s despues del inicio de la captura. Este tiempo incluye el cambio gradual del aire y la respuesta fisica del DHT11, no la latencia de calculo. Score maximo 11.7233. Las 24 predicciones coincidieron con Python, sin cambiar pesos, covarianza o umbral. Las 16 lecturas iniciales no se cuentan como errores: la condicion evolucionaba y no se dispone de una etiqueta externa de anomalia por lectura. Evidencia: `.secrets/environment-controlled-exposure-evaluation.json`. La primera captura de recuperacion de 60 s tuvo 24 lecturas atipicas: el DHT aun estaba a 31.8-32.8 C y 67-73 %RH. Esto describe el enfriamiento del sensor, no falsas alarmas con el ambiente ya restablecido. Las 24 predicciones coincidieron con Python. Se amplio la observacion al aire sin cambiar el modelo ni el umbral. Evidencia: `.secrets/environment-recovery-initial-evaluation.json`.

## Recuperacion y resultado final

La captura adicional de 120 s guardo 47 lecturas nuevas, de 29.3-31.8 C y 67-70 %RH. Las primeras 23 siguieron atipicas durante el enfriamiento y las ultimas 24 fueron habituales. La primera habitual se observo aproximadamente 59.9 s despues del inicio de esta captura adicional; no mide el tiempo exacto desde que se retiraron las manos. Las 47 predicciones coincidieron con Python. La primera captura de recuperacion se conserva integra, sin sustituirla por el resultado posterior. Evidencia: `.secrets/environment-recovery-final-evaluation.json`.

| Condicion observada | Lecturas | Habitual | Atipico | Coincidencias S3/Python |
| --- | ---: | ---: | ---: | ---: |
| Habitual reservado previo a la carga | 24 | 24 | 0 | No ejecutado aun en S3 |
| Habitual durante regresion en S3 | 12 | 12 | 0 | 12 |
| Exposicion controlada y transicion | 24 | 16 | 8 | 24 |
| Primera recuperacion, sensor caliente | 24 | 0 | 24 | 24 |
| Enfriamiento adicional | 47 | 24 | 23 | 47 |

Esta tabla describe predicciones por condicion, no una matriz de confusion con verdad de terreno por lectura. Las transiciones termicas y de humedad se conservan. No se interpreta el 33.3 % atipico durante la exposicion como exactitud o recall del modelo. Tampoco se interpreta el 100 % de coincidencia Python/S3 como exactitud del clasificador: verifica la integracion numerica.

Se preservaron cinco grabaciones CSV con 191 lecturas reales: 72 training y 119 testing. Adicionalmente, la regresion de sensores aporta 12 lecturas nuevas deduplicadas para comprobar la S3. Todas estan separadas por identificadores y tiempos; las pruebas no se usaron para reentrenar. El modelo sigue con el mismo hash, parametros y umbral. Indice de datos: `.secrets/environment-dataset.json`; resultado completo: `.secrets/environment-final-verification.json`; estado actual: `.secrets/environment-status.json`.

Estado final: detector ambiental v1 instalado en S3 v5, ciclo habitual-atipico-habitual observado, modelo de movimiento conservado y CAM v11 operativa por ESP-NOW. No hay solicitud fisica pendiente para este paso. Las pruebas en vivo de movimiento suave y agitacion y las limitaciones de exactitud de imagenes siguen documentadas en sus apartados. La integracion AWS/base de datos/dashboard, alarmas y MCP corresponde a pasos posteriores.


Actualizacion AWS: el modelo se conserva sin cambios en S3 v7 y publica sus resultados en AWS junto a los otros sensores y modelos. Se verificaron persistencia y visualizacion; ver [AWS y dashboard](aws-dashboard.md). Los resultados historicos de este documento conservan la version de firmware con que fueron medidos.
