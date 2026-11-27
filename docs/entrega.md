# Cierre de la entrega del Taller 4

Estado documental al **27/11/2026**. Esta lista distingue implementación, evidencia registrada y actividades aún pendientes. La guía pide repositorio GitHub, demostración completa en clase el viernes y pitch de tres minutos el sábado; no se añade un informe PDF ni un video como requisitos obligatorios.

## Contenido del repositorio · punto 7 de la guía

- [x] Caso de análisis: [README](../README.md).
- [x] Diagrama de arquitectura: [arquitectura](arquitectura.md).
- [x] Código de S3/CAM, enlace ESP-NOW, dashboard, notificador y scripts, con [guía de reproducción](reproduccion.md).
- [x] Inconvenientes y soluciones: [bitácora resumida](problemas-y-soluciones.md).
- [x] Resultados con métricas, matrices y alcance de los ensayos: [resultados](resultados.md).
- [x] Conclusiones: [README](../README.md).
- [x] Repositorio público creado y archivos publicados: [didcasva/Actividad_4_IoT_IA](https://github.com/didcasva/Actividad_4_IoT_IA). Rama predeterminada: `codex/taller4-entrega`; commit inicial local/remoto coincidente.

La infraestructura de mediciones y su API se reutilizan de la actividad 3. Sus identificadores están en `deploy/`; este repositorio no incluye un aprovisionamiento completo desde cero. Los exports privados y los datos originales no se publican: sus versiones, hashes y acceso requerido se explican en [modelos](../models/README.md).

## Implementación y comprobaciones

- [x] Sensores y tres análisis en Edge implementados.
- [x] Wi-Fi, MQTT TLS/QoS 1, almacenamiento DynamoDB y dashboard implementados y probados en las fases documentadas.
- [x] Servidor MCP en la S3 y consultas reales desde cliente mediante herramientas.
- [x] Alarmas de modelos con notificaciones Discord y recuperación; formato visual desplegado.
- [x] Detector R3 en CAM v12, recepción en S3 v10 y representación válida de cero detecciones.
- [ ] Probar en vivo, con acción confirmada por el operador, movimiento suave y agitación.
- [ ] Ensayar el recorrido conjunto con las versiones finales, mostrando medición → predicción → base de datos/dashboard → aviso y recuperación.
- [ ] Seleccionar capturas públicas del dashboard, datos almacenados, consulta MCP y Discord, evitando secretos y escenas personales.

## Demostración en clase · punto 8

1. Mostrar las versiones de S3/CAM y una lectura reciente de ambos sensores.
2. Consultar temperatura/humedad y alarmas mediante MCP, mostrando pregunta, herramienta y respuesta basada en el resultado.
3. Mostrar predicciones de ambiente, movimiento e imagen, con sus limitaciones; incluir una escena de imagen con ampolleta y otra vacía.
4. Comprobar el mismo evento en la base de datos y en el dashboard.
5. Mostrar un aviso real de modelo y su recuperación en Discord; si no se provoca durante la clase, identificar expresamente la evidencia como un evento anterior.

La demostración permanece pendiente hasta realizarse. Datos vencidos, una vista previa del diseño o una confianza alta no se presentan como una nueva detección correcta.

## Pitch · punto 9

- [ ] Preparar y ensayar una presentación de **tres minutos**.

Guion sugerido: problema y usuario (30 s), solución/arquitectura (45 s), evidencia del sistema (60 s) y resultados, limitaciones y siguiente mejora (45 s). El material y el ensayo aún no están terminados; esta lista no acredita una presentación realizada.
