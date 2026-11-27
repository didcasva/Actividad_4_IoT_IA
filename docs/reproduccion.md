# Reproducción y verificación

Ejecutar los comandos desde la raíz **Taller 4**. El repositorio conserva el código de la implementación actual, no los secretos ni los exports privados. Para reproducir la integración se necesitan las dos placas, los sensores, la red local, los modelos del [inventario](../models/README.md) y acceso autorizado a la instalación AWS existente.

## Entorno utilizado

| Herramienta | Versión registrada |
| --- | --- |
| Python | 3.14.7 en el entorno local |
| Arduino CLI | 1.5.1 |
| Arduino-ESP32 | 3.3.12 |
| MQTT, de 256dpi | 2.6.0 |
| ArduinoJson | 7.4.3 |
| Herramientas Python | Versiones fijadas en los tres archivos `requirements-*.txt` |

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-tools.txt -r requirements-cloud.txt -r requirements-mcp.txt
```

Con Arduino CLI instalado y el índice de placas Espressif configurado:

```powershell
arduino-cli core install esp32:esp32@3.3.12
arduino-cli lib install "MQTT@2.6.0" "ArduinoJson@7.4.3"
```

Si `arduino-cli` no está en PATH, usar la ruta de su instalación. En el equipo de desarrollo se utilizó `C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe`.

## 1. Preparar modelos

Obtener los dos ZIP autorizados y ubicarlos según el inventario. No ejecutar el preparador histórico de imágenes v5 para compilar la CAM actual.

```powershell
.\.venv\Scripts\python.exe scripts/setup_motion_model.py --archive .secrets/models/ruta-salud-motion-int8-deploy1.zip --sha256 f818c57893902d88169d5e42c04e56b559823392f8f22e87896c8683e9abaf31
.\.venv\Scripts\python.exe scripts/setup_ampoule_demo_model.py --archive .secrets/ampoule-retraining-r1/ampoule-demo-r3-float32-v2.zip
```

El preparador de movimiento rechaza una biblioteca previa sin inventario o un export distinto. El preparador R3 acepta una biblioteca que coincida con el export y rechaza sobreescribir una diferente. Conservar los artefactos anteriores antes de preparar otra revisión. Los parámetros del modelo ambiental actual ya están incluidos; no hace falta reentrenarlo para compilar.

## 2. Preparar configuración privada

En una copia nueva, crear `firmware/esp32cam_wifi/credentials.h` a partir de `credentials.example.h` y completar la red Wi-Fi. La S3 utiliza la misma red. Preparar claves compartidas ESP-NOW y el token MCP:

```powershell
.\.venv\Scripts\python.exe scripts/setup_espnow.py
.\.venv\Scripts\python.exe scripts/setup_mcp.py --url http://192.168.20.144:8080/mcp
```

`setup_espnow.py` conserva las claves de `.secrets/espnow-keys.json` si existen y copia el Wi-Fi de CAM a S3 si falta la cabecera de S3. `setup_mcp.py` conserva el token existente. La URL es la del montaje documentado: reemplazarla si cambia la dirección de la S3. Estas preparaciones generan archivos locales; para una instalación nueva deben compilarse y cargarse ambas placas con sus claves correspondientes.

Para AWS se reutiliza un certificado IoT ya autorizado. La carpeta `.secrets/aws-device/` debe contener `device.json` con `AccountId`, `ThingName`, `CertificateId` y `CertificateArn`, además de `AmazonRootCA1.pem`, `certificate.pem.crt` y `private.pem.key`. Los identificadores deben coincidir con `deploy/output.json`. Las credenciales temporales de administración se cargan desde `.secrets/aws-credentials`, sección `[default]`, o desde la configuración estándar de boto3 si no existe ese archivo.

```powershell
.\.venv\Scripts\python.exe scripts/setup_aws_telemetry.py --camera-url http://192.168.20.157
```

Este comando valida el certificado/política existentes y genera `aws_device.h`; no crea toda la infraestructura. La URL debe corresponder a la CAM en esa red. En otro entorno hay que aprovisionar por separado IoT Core, reglas, tabla de mediciones y API, y adaptar `deploy/output.json` y `dashboard/config.js`. Sus recursos originales pertenecen a la actividad 3. [Arquitectura](arquitectura.md).

## 3. Compilar

```powershell
arduino-cli compile --fqbn "esp32:esp32:esp32s3:FlashSize=16M,PSRAM=disabled,USBMode=hwcdc,CDCOnBoot=cdc,DebugLevel=none" --libraries firmware/libraries --warnings all --output-dir .secrets/build-sensors-v10 firmware/esp32s3_sensors
arduino-cli compile --fqbn "esp32:esp32:esp32cam:DebugLevel=none" --libraries firmware/libraries --warnings all --output-dir .secrets/build-camera-v12 firmware/esp32cam_wifi
```

Los binarios contienen configuración privada y no se publican. La [guía de programación](programar-camara.md) explica el puente temporal de S3 para cargar la CAM, las conexiones y el retorno al firmware de sensores. No confundir los perfiles USB del puente y de sensores. Al operar, la CAM debe quedar sin IO0–GND y sin UART, y la S3 debe ejecutar el firmware de sensores.

## 4. Verificar la instalación

Con cableado correcto, placas encendidas y el PC en la misma red, identificar el puerto de sensores; COM4 fue el utilizado, pero puede cambiar.

```powershell
.\.venv\Scripts\python.exe scripts/verify_sensors.py --port COM4 --seconds 30 --label diagnostico --expected-firmware ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow
.\.venv\Scripts\python.exe scripts/verify_motion.py --port COM4 --expected diagnostico --expected-firmware ruta-salud-sensors-v10-mcp-alarms-ampoule-r3-f32-espnow
.\.venv\Scripts\python.exe scripts/verify_mcp.py
.\.venv\Scripts\python.exe scripts/verify_ampoule_inference.py --url http://192.168.20.157 --port COM4 --model-profile demo-r3 --expected diagnostico --samples 3
.\.venv\Scripts\python.exe scripts/verify_aws_telemetry.py --port COM4 --samples 3 --min-seconds 180 --timeout 240
```

Las capturas generan evidencia privada; no ejecutar dos colectores sobre el mismo puerto. Para etiquetar una acción de movimiento debe prepararla el operador y usar `verify_motion.py --expected reposo`, `movimiento_suave` o `agitacion`, según lo realizado. El acuerdo con una acción y el funcionamiento técnico se informan por separado.

MCP dispone de cuatro herramientas de lectura. `.vscode/mcp.json` usa el adaptador stdio con rutas del workspace. La configuración de otros clientes depende de su soporte de MCP; [preguntas y forma de demostrarlo](consultas-mcp.md). El servidor en la S3 no contiene un LLM.

## 5. Dashboard y notificaciones

`scripts/publish_dashboard.py` muestra el plan de publicación; `--apply` escribe en el prefijo `actividad4/` de la instalación declarada y conserva respaldo. No hace falta ejecutarlo para revisar el README o las métricas.

Las alarmas usan `scripts/deploy_discord_alarms.py` para preparar la integración AWS y el webhook privado de `.secrets/discord-webhook.txt`. Para actualizar solo el formato de una Lambda ya instalada se utiliza `scripts/update_discord_notifier.py`, con control de revisión y verificación posterior. Los comandos `--apply` modifican servicios; la opción `--send-test` o `preview_discord_alert.py` envían un mensaje al canal configurado. [Política y procedimiento](mcp-alarmas.md).

## Verificación local sin placas ni AWS

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_alarm_notifier.py
node --test tests/dashboard.test.cjs
```

Estas pruebas usan fixtures locales de interfaz/notificación; no son muestras de sensores ni resultados de evaluación de los modelos. No publican telemetría ni envían avisos al canal.
