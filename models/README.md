# Inventario de modelos

Los exports originales y los datos de entrenamiento se conservan de forma privada. Para reproducir exactamente los binarios hay que disponer de los ZIP indicados; el repositorio por sí solo no descarga los proyectos privados de Edge Impulse. No se sustituyen por el ZIP v5 antiguo.

| Modelo activo | Identidad | Preparación |
| --- | --- | --- |
| Movimiento | Proyecto 1175229, entrenamiento revisión 2, deployment 1 INT8 | `scripts/setup_motion_model.py` |
| Imágenes | Aplicación v6 / demo R3, proyecto 1174166, impulso 5, deployment 2 float32, umbral 0,2 | `scripts/setup_ampoule_demo_model.py` |
| Ambiente | Detector gaussiano regularizado v1 | Parámetros aprendidos incluidos en `firmware/esp32s3_sensors/EnvironmentParams.h`; configuración en `config/environment-training.json` |

## Artefactos exactos

| Export | Ubicación local prevista | SHA-256 |
| --- | --- | --- |
| `ruta-salud-motion-int8-deploy1.zip` | `.secrets/models/` | `f818c57893902d88169d5e42c04e56b559823392f8f22e87896c8683e9abaf31` |
| `ampoule-demo-r3-float32-v2.zip` | `.secrets/ampoule-retraining-r1/` | `d47c9b9ce681fd1f9b5043baa6516ecf2be8c5b57ea0a3ba453f3088e5c9b789` |

El hash canónico del modelo ambiental v1 es `fc8fa784f249ff3ac352922ef7787667c36a31817942525af16341a6359877c4`. Sus parámetros ya están incorporados en la cabecera pública; las capturas originales y el JSON de entrenamiento permanecen privados. Para reentrenar se usa el flujo documentado en [ambiente](../docs/ambiente-dht11.md), con nuevas capturas etiquetadas y prueba reservada.

Las bibliotecas generadas `RutaSaludMotion`, `RutaSaludAmpouleDemoR3` y la anterior `RutaSaludAmpouleV5` se excluyen de Git. Los preparadores conservan los pesos y adaptan las fuentes/port Arduino con kernels de referencia; no entrenan ni cargan firmware. Los avisos y licencias de las fuentes incluidas en el export se conservan. `RutaSaludLink` es código propio y sí se versiona.

`scripts/setup_ampoule_model.py` prepara únicamente el antiguo v5 INT8 del proyecto 1170182; queda como herramienta histórica. No prepara el detector activo. Las métricas y los límites del modelo elegido están en [resultados](../docs/resultados.md).

Para obtener una copia del export privado debe solicitarse al responsable del proyecto o usarse una copia autorizada con el mismo hash. Un export nuevo, incluso del mismo proyecto, exige revisar metadatos y volver a validar antes de atribuirle los resultados de esta entrega.
