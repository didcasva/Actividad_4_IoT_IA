# Taller 4 · Ruta Salud

Prototipo académico de monitoreo de condiciones ambientales, movimiento e imágenes de ampolletas. Una **ESP32-S3** procesa el DHT11 y el MPU-6050; una **ESP32-CAM con OV2640** ejecuta detección de imágenes. Las inferencias se calculan en las placas y sus resultados se consultan por MCP y se publican en AWS para visualización, almacenamiento y notificaciones en Discord.

**[Abrir dashboard del Taller 4](http://ruta-salud-a3-023513628016-us-east-1.s3-website-us-east-1.amazonaws.com/actividad4/index.html)** · [Arquitectura](docs/arquitectura.md) · [Resultados y matrices](docs/resultados.md) · [Reproducción](docs/reproduccion.md) · [Estado de la entrega](docs/entrega.md)

## Caso de uso

Ruta Salud explora cómo observar condiciones durante el manejo o transporte de medicamentos: cambios respecto de un ambiente aprendido, patrones de movimiento y presencia o apariencia de ampolletas en una escena controlada. Permite revisar mediciones y predicciones, recibir avisos y consultar el dispositivo mediante preguntas en lenguaje natural.

El prototipo **no determina la seguridad, integridad ni conservación de un medicamento**. Las etiquetas de los ensayos y los umbrales de las alarmas no sustituyen especificaciones de almacenamiento ni una inspección profesional.

## Estado de la implementación

Corte documental: **27 de noviembre de 2026**. Las pruebas corresponden a las versiones indicadas en cada evidencia; no se presentan todos los ensayos históricos como pruebas de la última compilación.

| Componente | Versión actual / funcionamiento |
| --- | --- |
| ESP32-S3 | `ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow` |
| ESP32-CAM | `ruta-salud-camera-wifi-v12-uxga-fomo-r3-f32-espnow` |
| Ambiente | Detector gaussiano regularizado v1, inferencia local en S3 |
| Movimiento | Edge Impulse 1175229, revisión de entrenamiento 2, deployment 1 INT8 |
| Imágenes | Modelo de aplicación v6 / demo R3, proyecto 1174166, impulso 5, deployment 2 **float32**, umbral 0,2 |
| Comunicación | ESP-NOW cifrado entre placas; Wi-Fi y MQTT TLS/QoS 1 hacia AWS |
| Almacenamiento y dashboard | DynamoDB, Lambda/API Gateway y sitio S3 con sensores, tres modelos, histórico, filtros y CSV |
| MCP | Servidor en la S3, cuatro herramientas de lectura y adaptador stdio para clientes |
| Notificaciones | Discord: tarjetas rojas de alerta y verdes de recuperación, mediciones y enlace al dashboard |

El MCP devuelve los datos y modelos de la S3, incluidos los resultados recibidos desde la CAM. No ejecuta otro modelo de imágenes. La fotografía permanece en la red local; a AWS se envían resultados y referencias de origen.

## Arquitectura

```mermaid
flowchart LR
  DHT[DHT11] --> S3[ESP32-S3: ambiente y movimiento]
  MPU[MPU-6050: seis ejes a 100 Hz] --> S3
  S3 -->|HTTP: solicitar análisis| CAM[ESP32-CAM: FOMO R3 float32]
  CAM -->|ESP-NOW cifrado: resultado| S3
  S3 -->|MQTT TLS / QoS 1| IOT[AWS IoT Core]
  IOT --> DATA[(DynamoDB: mediciones)]
  DATA --> API[Lambda / API Gateway]
  API --> WEB[Dashboard en S3]
  IOT --> ALERT[Lambda: notificaciones]
  ALERT --> ALARMS[(DynamoDB: alarmas)]
  ALERT --> DISCORD[Discord]
  ALARMS --> API
  CLIENT[Cliente de IA] <-->|MCP HTTP o adaptador stdio| S3
```

Los recursos de mediciones de la actividad 3 se reutilizan; el dashboard del Taller 4 se publica bajo `actividad4/`. [Detalle de componentes y trazabilidad](docs/arquitectura.md).

## Resultados principales

| Área | Resultado registrado | Alcance |
| --- | --- | --- |
| Ambiente | 72 lecturas de entrenamiento; 24/24 habituales en una grabación reservada; cambio y recuperación observados | Referencia corta de un ambiente; el índice no es una probabilidad |
| Movimiento | 140/153 ventanas correctas, **91,50 %** INT8; reposo 42/42 ventanas en vivo | Tres grabaciones de prueba con ventanas solapadas; falta la comprobación controlada en vivo de las otras dos acciones |
| Imagen R3 float32 | Precisión 0,643, recall 0,844 y F1 0,730 sin fondo, reportados por el evaluador; tres capturas positivas y tres vacías comprobadas en el dispositivo | Umbral elegido usando comprobaciones del montaje; persisten falsos positivos en otros fondos |
| Adquisición y MCP | 3001 muestras, aproximadamente 100 Hz y cero saltos, durante una prueba simultánea con 207 consultas MCP | Prueba de integración realizada con S3 v8, conservada como antecedente |
| AWS | Ensayo v8 de 180 s: 18 publicaciones físicas completas coincidentes entre USB, DynamoDB y API | Verifica transporte y persistencia, no exactitud de los modelos |
| Discord | Avisos reales de alerta y recuperación; formato visual desplegado y 15 pruebas locales aprobadas | La entrega del aviso no prueba que la clasificación que lo originó sea correcta |

[Resultados, matrices de confusión y limitaciones](docs/resultados.md) · [Resumen de evidencia sin credenciales](docs/evidencias/resumen-verificado.json).

## Hardware

| Elemento | Montaje utilizado |
| --- | --- |
| ESP32-S3 | USB nativo Hardware CDC/JTAG; flash 16 MB, PSRAM deshabilitada |
| MPU-6050 | VCC→3V3, GND→GND, SDA→GPIO8, SCL→GPIO9, AD0→GND |
| DHT11 | DATA→GPIO4; alimentación 3V3 y GND |
| ESP32-CAM | OV2640 y 4 MB de PSRAM; alimentación compartida 3V3/GND en el montaje ensayado; sin UART ni puente IO0–GND durante operación |

El montaje y las cargas funcionaron con esa alimentación; no se midió su margen eléctrico. El MPU entrega aceleración en m/s² y velocidad angular en rad/s a 100 Hz. El DHT se lee cada 2,5 s. La publicación de resumen es nominalmente cada 10 s y el análisis de cámara se solicita aproximadamente cada 30 s. La cámara conserva fotografía UXGA de 1600 × 1200; el modelo recibe el recorte central reducido a 96 × 96 en gris.

## Estructura del repositorio

```text
README.md                    Caso de uso, estado, resultados y navegación
docs/                        Arquitectura, resultados, reproducción y bitácoras
  evidencias/                Resúmenes seleccionados sin secretos ni fotos privadas
firmware/
  esp32s3_sensors/            Sensores, modelos, MQTT, MCP y política de alarmas
  esp32cam_wifi/              Captura, visor HTTP e inferencia FOMO
  esp32s3_uart_bridge/        Puente temporal para programar la CAM
  esp32cam_diagnostic/        Diagnóstico inicial, conservado como antecedente
  libraries/RutaSaludLink/    Biblioteca propia de comunicación ESP-NOW
scripts/                     Preparación, adquisición, evaluación y verificación
dashboard/                   Interfaz web y biblioteca Chart.js con su licencia
lambda/                      Notificador Discord y lectura de alarmas
config/                      Configuración de entrenamiento y del puente
deploy/                      Identificadores y endpoints de la instalación existente
models/                      Inventario de exports y condiciones de reproducción
tests/                       Pruebas locales de dashboard y notificaciones
.vscode/mcp.json              Adaptador MCP portable mediante workspaceFolder
```

Los sketches `firmware/acel_6050.ino` y `firmware/motion-classify.ino` son referencias anteriores; los puntos de entrada de la entrega son `esp32s3_sensors` y `esp32cam_wifi`.

## Reproducción

Desde la raíz del proyecto, crear un entorno Python e instalar las dependencias declaradas:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-tools.txt -r requirements-cloud.txt -r requirements-mcp.txt
```

El entorno utilizado tiene Python 3.14.7, Arduino CLI 1.5.1, Arduino-ESP32 3.3.12, MQTT 2.6.0 y ArduinoJson 7.4.3. Las bibliotecas generadas de los modelos y las credenciales se preparan por separado. **El repositorio no incluye los exports privados ni aprovisiona toda la infraestructura AWS desde cero.**

Seguir [la guía de reproducción](docs/reproduccion.md) para obtener los exports con sus hashes, preparar las cabeceras privadas, compilar cada placa y verificar la instalación existente. El [inventario de modelos](models/README.md) distingue la versión de aplicación, el impulso y el deployment para evitar instalar de nuevo el antiguo v5 INT8.

## Documentación de la entrega

| Contenido solicitado | Ubicación |
| --- | --- |
| Caso de análisis | Este README, sección «Caso de uso» |
| Diagrama de arquitectura | [Arquitectura](docs/arquitectura.md) |
| Código fuente e instrucciones | `firmware/`, `dashboard/`, `lambda/`, `scripts/` y [reproducción](docs/reproduccion.md) |
| Inconvenientes y soluciones | [Problemas y soluciones](docs/problemas-y-soluciones.md) |
| Resultados y matrices | [Resultados](docs/resultados.md) y [evidencia seleccionada](docs/evidencias/resumen-verificado.json) |
| Conclusiones | Sección siguiente |
| Demostración y pitch | [Lista de cierre de la entrega](docs/entrega.md) |

Guías técnicas: [ambiente](docs/ambiente-dht11.md), [movimiento](docs/movimiento-mpu6050.md), [imágenes](docs/inferencia-ampolletas.md), [AWS/dashboard](docs/aws-dashboard.md), [MCP y alarmas](docs/mcp-alarmas.md), [consultas en lenguaje natural](docs/consultas-mcp.md), [ESP-NOW](docs/espnow.md), [sensores](docs/sensores-s3.md), [programación de la CAM](docs/programar-camara.md), [calidad/enfoque](docs/calidad-camara.md). El [historial anterior a AWS](docs/historial-pre-aws.md) conserva las etapas previas.

## Conclusiones

1. Se integraron tres análisis locales con adquisición física, almacenamiento, visualización, consultas MCP y notificaciones externas. Las verificaciones distinguen predicción, transporte y persistencia.
2. Separar adquisición y tareas de red permitió conservar aproximadamente 100 Hz en el MPU durante las pruebas de concurrencia. Ese resultado corresponde al ensayo documentado, no a una garantía para cualquier carga.
3. El modelo de movimiento mejoró en una segunda revisión, pero su prueba comprende pocas grabaciones y el movimiento suave sigue siendo la clase más difícil. Hace falta ampliar diversidad y completar su comprobación en vivo.
4. El detector ambiental reconoce cambios respecto de una referencia estrecha. El detector de imágenes funciona en el montaje controlado y todavía produce falsos positivos en otros fondos; ninguno permite concluir seguridad farmacéutica.
5. Las alarmas conservan confirmaciones, vigencia y evidencia de activación. Las consultas MCP permiten explicar el estado observado sin entrenar ni ejecutar un LLM dentro de las placas.

## Pendientes de cierre

- Publicar o integrar esta versión del Taller 4 en el destino GitHub elegido y comprobar su contenido.
- Completar las acciones controladas en vivo de movimiento suave/agitación y el ensayo conjunto con las versiones actuales.
- Seleccionar las capturas públicas de la demostración, incluida una consulta MCP con su llamada y respuesta real.
- Realizar la demostración completa en clase y preparar el pitch de tres minutos.

Las credenciales, certificados, webhook, token MCP, binarios, datos originales y fotografías sin seleccionar permanecen fuera de Git. El estado detallado está en [entrega](docs/entrega.md).
