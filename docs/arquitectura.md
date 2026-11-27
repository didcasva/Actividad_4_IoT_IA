# Arquitectura de Ruta Salud · Taller 4

Estado documentado al 27/11/2026: S3 v10, CAM v12 y detector de imagen de aplicación v6/R3 float32. Las versiones completas y el caso de uso están en el [README](../README.md).

```mermaid
flowchart TB
  subgraph EDGE[Dispositivos físicos]
    DHT[DHT11: temperatura y humedad] -->|GPIO4 / 2,5 s| S3[ESP32-S3: ambiente y movimiento]
    MPU[MPU-6050: acelerómetro y giroscopio] -->|I2C GPIO8/9 / 100 Hz| S3
    S3 -->|HTTP: solicitar análisis / unos 30 s| CAM[ESP32-CAM: OV2640 y FOMO R3]
    CAM -->|ESP-NOW cifrado: clase y procedencia| S3
  end
  subgraph CLOUD[AWS us-east-1]
    IOT[AWS IoT Core]
    RULE[Regla de mediciones]
    DATA[(DynamoDB: ruta-salud-a3-readings)]
    ARULE[Regla de alarmas]
    NOTIFY[Lambda: ruta-salud-a4-discord]
    ALARMS[(DynamoDB: ruta-salud-a4-alarms)]
    API[Lambda / API Gateway: valuesensor y alarms]
    WEB[Dashboard S3: actividad4]
    IOT --> RULE --> DATA --> API --> WEB
    IOT --> ARULE --> NOTIFY --> ALARMS --> API
  end
  S3 -->|Wi-Fi / MQTT TLS / QoS 1| IOT
  NOTIFY -->|HTTPS webhook| DISCORD[Discord: alerta y recuperación]
  CLIENT[Cliente de IA] <-->|MCP HTTP local o adaptador stdio| S3
  BROWSER[Navegador local] <-->|HTTP: JPEG, visor y análisis| CAM
```

## Responsabilidades

| Componente | Trabajo que realiza |
| --- | --- |
| S3 | Toma seis ejes del MPU, lee el DHT, ejecuta los modelos de movimiento y ambiente, recibe predicciones de la CAM, evalúa alarmas, publica telemetría y sirve MCP |
| CAM | Captura JPEG, prepara el recorte de entrada, ejecuta FOMO y transmite su resultado por ESP-NOW; conserva el visor HTTP local |
| IoT Core | Recibe MQTT autenticado con el certificado del dispositivo y enruta los mensajes |
| DynamoDB | Conserva telemetría y, por separado, estado/eventos de alarmas |
| Lambda/API | Expone mediciones y alarmas al dashboard; el notificador entrega mensajes a Discord |
| Cliente de IA | Interpreta la pregunta, consulta herramientas MCP y redacta la respuesta a partir de los datos devueltos |

Se reutilizan los recursos de telemetría de la actividad 3. `deploy/output.json` y `deploy/alarms-output.json` describen esa instalación; no son plantillas de infraestructura. El código de la Lambda de mediciones y su aprovisionamiento original pertenecen a la actividad 3 y no están duplicados en este repositorio.

## Trazabilidad y validez

El mensaje de telemetría usa `schema_version: 4`. Conserva identificador de evento, arranque, publicación, lectura DHT, ventana de movimiento y frame/secuencia de imagen. Un PUBACK acredita recepción en el broker; la persistencia se comprueba comparando la publicación con DynamoDB y la API.

El resultado de imagen viaja por ESP-NOW; la petición HTTP inicia el análisis. Los JPEG quedan en la red local y no se incorporan a la telemetría AWS. MCP consulta la misma observación recibida por la S3: no ejecuta una copia del detector.

`sin_detecciones` es un resultado de inferencia válido con cero objetos. Un análisis ausente, fallido o vencido es un estado distinto. La confianza del modelo no representa exactitud de campo. Las alarmas cuentan identificadores distintos de predicción y no suman confirmaciones al repetir un mismo resumen.

## Referencias de la instalación

- [Dashboard](http://ruta-salud-a3-023513628016-us-east-1.s3-website-us-east-1.amazonaws.com/actividad4/index.html)
- CAM local: `http://ruta-salud-cam.local`; dirección reservada en el montaje: `192.168.20.157`.
- MCP local de la S3: `http://192.168.20.144:8080/mcp`, con Bearer privado.

Las direcciones locales dependen de la red del montaje. Los archivos de credenciales son privados y están excluidos de Git. Véanse [reproducción](reproduccion.md), [AWS](aws-dashboard.md) y [MCP/Discord](mcp-alarmas.md).
