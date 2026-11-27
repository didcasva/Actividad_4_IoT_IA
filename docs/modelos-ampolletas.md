# Modelos de ampolletas y posibilidad de reentrenamiento

Revision del 26 de noviembre de 2026. Se inspeccionaron los dos ZIP aportados por el usuario, se verificaron las 62 imagenes locales y se consulto el proyecto publico 1170182. No se inicio entrenamiento ni se modifico el firmware de las placas durante esta revision.

## Que contienen los ZIP

Son exportaciones C++ para inferencia con EON Compiler: incluyen preprocesamiento, SDK y un modelo ya entrenado. No contienen las fotos, sus anotaciones ni un checkpoint de entrenamiento. La estructura coincide con la [exportacion C++ documentada por Edge Impulse](https://docs.edgeimpulse.com/hardware/deployments/run-cpp).

| Archivo | Version de despliegue | Tipo | Arena declarada por el export |
| --- | --- | --- | --- |
| captura_imagen_ampolletas-cpp-mcu-v4-impulse-#1.zip | 4 | float32, sin cuantizar | 672812 bytes, 657.0 KiB |
| captura_imagen_ampolletas-cpp-mcu-v5-impulse-#1.zip | 5 | INT8, cuantizado | 185036 bytes, 180.7 KiB |

Datos de `model-parameters/model_metadata.h` y `model_variables.h` dentro de cada ZIP. Ambos son FOMO, entrada 96 x 96 en escala de grises, resize `EI_CLASSIFIER_RESIZE_FIT_SHORTEST`, clases `Ampolla` y `Ampolla_rota`, umbral exportado 0.5. Las versiones son numeros de despliegue; los nombres de archivo no demuestran que v5 tenga mayor precision.

La arena no es la RAM total de la aplicacion: faltan los buffers de camara, conversiones, SDK, red y demas reservas. V5 es el primer candidato para comprobar en la CAM por su menor arena declarada; todavia no se han medido su latencia, consumo real o calidad de deteccion en esta placa. No se debe reservar una imagen RGB completa de 1600 x 1200 sin comprobar el presupuesto de memoria y el metodo de preprocesamiento. Las fotos para el visor y la entrada de 96 x 96 del modelo cumplen funciones distintas.

## Dataset disponible

La carpeta `Ampolleta o medicamento` contiene 62 JPEG validos, 59 contenidos unicos. Hay 42 imagenes de 320 x 240 y 20 de 480 x 320. No se encontraron anotaciones locales en esa carpeta ni dentro de los ZIP. Tres pares tienen contenido exactamente igual:

- 20261121091302.jpg y 20261121091305.jpg.
- 20261124202622.jpg y 20261124202624.jpg.
- 20261124202742.jpg y 20261124202743.jpg.

El [proyecto publico](https://studio.edgeimpulse.com/public/1170182/live) muestra 312 items, con pestanas Training (263) y Test (49), y etiquetas de las dos clases. Esas etiquetas permiten reentrenar desde el proyecto, o exportar un dataset anotado para otra herramienta. FOMO en Studio usa anotaciones de objetos mediante bounding boxes y aprende sus centros; ver [documentacion oficial](https://docs.edgeimpulse.com/studio/projects/learning-blocks/blocks/object-detection/fomo).

En las paginas revisadas aparecen variantes con el mismo identificador base repartidas entre entrenamiento y prueba. Por ejemplo, `20261124203145_rota_oscura` esta en entrenamiento y `20261124203145_rota_contraluz` en prueba; tambien se repite la base `20261124203140`. Los nombres sugieren aumentos de una misma foto original. Es un riesgo de fuga de informacion que requiere revisar el agrupamiento; esta revision no comparo todos los pixeles del dataset publico ni audito todas las cajas.

Algunas filas muestran etiquetas vacias. Pueden ser negativos correctos o anotaciones faltantes; se deben revisar visualmente antes de decidir. No se modificaron esas etiquetas.

## Evaluacion publica observada

La pagina Model testing, con Unoptimized (float32) seleccionado, mostro accuracy 71.43 %, precision no-fondo 0.87, recall no-fondo 0.81 y F1 no-fondo 0.84. Son metricas del estado actual del proyecto publico: no se acredito su correspondencia exacta con cada ZIP local ni se verificaron metricas de prueba INT8. Los valores de rendimiento del dashboard estan referidos a Cortex-M4F 80 MHz y no son mediciones de nuestra ESP32-CAM.

## Siguiente trabajo

Actualizacion de despliegue del 26 de noviembre: la v5 INT8 ya se integro en CAM v11 y completo seis inferencias verificadas por script mas una desde el visor, sin reinicios ni danos de memoria en esos ensayos. La clasificacion fallo con falsos positivos sobre el teclado y ausencia de deteccion en el nuevo encuadre de una ampolleta intacta. Estos resultados no acreditan exactitud; se conservan originales, entradas 96 x 96 y predicciones en [la evidencia de integracion](inferencia-ampolletas.md). El siguiente listado describe las tareas de validacion/reentrenamiento; la integracion local inicial ya esta hecha.

1. Validar v5 con capturas independientes de nuestra CAM, con enfoque y encuadre que permitan ver la ampolleta y su estado. Conservar los mismos recorte, escala y conversion a gris que el modelo espera.
2. Si se reentrena, agrupar por fotografia original antes de dividir entrenamiento y prueba; mantener duplicados y todas sus variantes en un mismo grupo. Conservar una prueba independiente y revisar cajas, negativos y balance de clases.
3. Entrenar en Edge Impulse con las anotaciones, evaluar float32 e INT8 y exportar el candidato elegido. Comparar con la version actual usando el mismo conjunto de prueba independiente.
4. Comparar cualquier modelo nuevo con la v5 ya integrada y medir deteccion, memoria y latencia reales junto a Wi-Fi y ESP-NOW. `model_ready=true` acredita inicializacion y ejecucion, no exactitud.

Los hashes e inventarios estan en `.secrets/model-audits/models-20261126T201029660840Z.json`; el estado de esta revision esta en `.secrets/models-status.json`. Los ZIP y las fotos originales se conservaron.
