# Resultados y limitaciones

Corte de documentación: 27/11/2026. Este documento reúne resultados ya registrados; su preparación no implica nuevas capturas, entrenamiento ni pruebas sobre las placas. El [resumen seleccionado](evidencias/resumen-verificado.json) conserva los números y la procedencia sin copiar secretos ni fotografías privadas.

## Movimiento · revisión 2, deployment 1 INT8

Proyecto Edge Impulse 1175229. Seis ejes a 100 Hz, ventana de 2000 ms y desplazamiento de 500 ms. El entrenamiento final reúne 24 clips de 10 s; la prueba usa nueve clips de tres grabaciones posteriores de 30 s, una por clase. Las grabaciones de prueba no se usaron para ajustar esta revisión.

| Medida de prueba INT8 | Valor |
| --- | ---: |
| Ventanas correctas / evaluadas | 140 / 153 |
| Exactitud observada | 91,50 % |
| Precisión ponderada | 0,94 |
| Recall ponderado | 0,92 |
| F1 ponderado | 0,92 |

Matriz: filas = etiqueta real; columnas = salida del modelo, con umbral 0,6.

| Real / predicha | agitación | movimiento suave | reposo | incierta |
| --- | ---: | ---: | ---: | ---: |
| agitación | 51 | 0 | 0 | 0 |
| movimiento suave | 8 | 38 | 0 | 5 |
| reposo | 0 | 0 | 51 | 0 |

El recall de movimiento suave es 38/51 = 74,5 %. Las ventanas se solapan y están correlacionadas: **153 ventanas no equivalen a 153 ensayos independientes**. Solo hay tres grabaciones independientes de prueba. El cambio de conjunto entre revisiones impide interpretar la diferencia frente al primer modelo como una comparación sobre el mismo test.

En vivo se observaron 42/42 ventanas de reposo durante una acción preparada por el operador. Faltan las pruebas controladas en vivo de movimiento suave y agitación. La entrega de un aviso de agitación no sustituye esa evaluación etiquetada. [Datos, entrenamiento y antecedentes](movimiento-mpu6050.md).

## Ambiente · detector gaussiano v1

El modelo aprendió de 72 lecturas reales durante 180 s. Usa temperatura y humedad, media/covarianza regularizada y un índice basado en distancia de Mahalanobis al cuadrado. El índice mayor que 1 indica una condición atípica respecto de la referencia aprendida; **no es una probabilidad ni un límite farmacéutico**.

| Ensayo | Observación |
| --- | --- |
| Habitual reservado | 24 lecturas nuevas en 60 s; 24 habituales, cero avisos de anomalía en ese minuto |
| Cambio controlado | Se observaron condiciones atípicas; la alerta ambiental ya estaba activa al comenzar la grabación posterior, por lo que no se atribuye al gesto un tiempo de activación |
| Recuperación al aire | 85 lecturas; recuperación a los 209,15 s desde el inicio de esa observación, con tres resultados habituales y aviso de Discord confirmado |

Las lecturas son temporalmente correlacionadas y la referencia comprende unos minutos de un único ambiente. No existe una etiqueta independiente por lectura durante el calentamiento/enfriamiento que permita construir una matriz de confusión válida para toda la transición. No se inventa esa matriz ni se interpreta la fracción nominal de cola del modelo como tasa de error medida. [Método y evaluaciones](ambiente-dht11.md).

## Imágenes · aplicación v6 / R3 float32

Modelo activo: proyecto 1174166, impulso 5, deployment 2, entrada gris 96 × 96, clases `Ampolla` y `Ampolla_rota`, umbral 0,2. El entrenamiento reúne 138 imágenes, incluidas originales, capturas de la CAM y variaciones. El test registrado contiene 30 imágenes: 22 positivas y ocho vacías.

El evaluador de Edge Impulse reporta para **float32**, excluyendo fondo: precisión **0,6429**, recall **0,8438** y F1 **0,7297**. La matriz de su evaluación FOMO es:

| Real / predicha | fondo | Ampolla | Ampolla_rota |
| --- | ---: | ---: | ---: |
| fondo | 4273 | 10 | 5 |
| Ampolla | 4 | 20 | 0 |
| Ampolla_rota | 1 | 0 | 7 |

Los conteos del evaluador FOMO incluyen fondo; no son 30 decisiones independientes por imagen. La diagonal dominada por fondo no debe convertirse en una supuesta exactitud de detección cercana al 100 %.

**El umbral 0,2 y la variante float32 se eligieron usando comprobaciones del montaje.** Por tanto, este test describe el ajuste de demostración y no constituye una evaluación final independiente de todas las decisiones de selección. Las variaciones y fotos de una misma escena tampoco son escenas independientes.

En la CAM se comprobaron tres capturas nuevas con ampolleta y tres vacías del montaje, sus resultados por ESP-NOW y unos 3,96 s de inferencia media. Persisten falsos positivos en otros fondos; en las comprobaciones registradas, cinco fotogramas vacíos de otros fondos produjeron detecciones. Esos fotogramas no representan cinco escenas independientes. Una confianza alta en un frame no corrige ese problema.

S3 v10 distingue el estado válido sin detecciones de un análisis no disponible. La observación física, la API y el dashboard coincidieron para un frame vacío con modelo v6. La versión v5 INT8 queda como antecedente y no es el detector activo. [Integración y reentrenamiento](inferencia-ampolletas.md).

## Integración, MCP, AWS y Discord

| Verificación registrada | Resultado y versión |
| --- | --- |
| Sensores y carga MCP simultáneos | S3 v8: 207 consultas y 3001 muestras durante la captura de 30 s, aproximadamente 100 Hz, cero saltos; 12 lecturas DHT nuevas |
| Transporte completo | S3 v8: 180 s, 18 publicaciones físicas completas coincidentes entre USB, DynamoDB y API; nueve resultados de imagen distintos |
| Dashboard | Sensores, tres modelos, histórico, filtros, alarmas y exportación; CSV de 55 filas y 21 columnas coincidente con API en la prueba registrada |
| MCP | Inicialización y cuatro herramientas por HTTP y stdio; consultas reales de sensores, predicciones, estado y alarmas |
| Cámara actual | S3 v10 / CAM v12: resultado de modelo v6 recibido; caso válido sin detecciones conservado en nube/dashboard |
| Discord | Avisos reales de modelos y recuperación ambiental confirmados; formato visual publicado con hash de código verificado y configuración conservada |
| Pruebas del formato Discord | 15 pruebas locales aprobadas; vista previa identificada como prueba de diseño, sin fabricar telemetría ni activar una alarma |

Las pruebas de transporte no miden exactitud. Las pruebas históricas v8 no se presentan como una nueva regresión completa de v10. Falta ensayar el recorrido completo con las versiones finales durante la preparación de la demostración.

## Conclusión de los resultados

El prototipo acredita inferencia local e integración con servicios de consulta, persistencia y notificación. La adquisición y el transporte cuentan con verificaciones separadas. La generalización de los modelos, en especial imágenes fuera del montaje y movimiento suave con otras personas u orientaciones, sigue limitada por el tamaño y la diversidad de las capturas.
