# Inconvenientes y soluciones

Se conservan los ensayos fallidos y las versiones anteriores como antecedentes. Esta tabla explica las decisiones del prototipo; no atribuye causas que no se hayan comprobado.

| Inconveniente observado | Solución aplicada | Alcance o limitación restante |
| --- | --- | --- |
| No se disponía de un programador USB-UART separado para la CAM | Uso temporal de la S3 como puente UART con GPIO17/18 y entrada manual al cargador de la CAM | Hay que restaurar el firmware de sensores y retirar UART/IO0–GND al terminar; [procedimiento](programar-camara.md) |
| Captura oscura y fallos en descargas con ciertos perfiles JPEG | Espera de exposición, revisión de buffers, perfil UXGA JPEG 8/XCLK 10 MHz guardado y descargas verificadas | Mejor resolución no elimina el desenfoque cercano ni el movimiento; [calidad](calidad-camara.md) |
| La OV2640 no se detectó en algunos arranques, error 262 | Repetición de RST en la CAM permitió recuperar los ensayos | Fallo intermitente documentado; no se declara resuelta su causa eléctrica o de conexión |
| Constructor global del SDK y memoria del modelo durante el arranque | Uso de memoria interna antes de inicializar PSRAM y de PSRAM para el modelo después de setup | Verificado mediante arranque e inferencia; [integración de imágenes](inferencia-ampolletas.md) |
| Corrupción del buffer durante el recorte previo a inferencia | Reserva para el recorte intermedio completo antes del resize, más guardas y comprobación local | El self-test no se publica como una observación física |
| Primer modelo de movimiento confundía suave/agitación | Nuevas capturas con protocolo de ritmo, revisión del procesamiento y segunda revisión de entrenamiento | El test nuevo no es el mismo del primer candidato; movimiento suave tiene recall 74,5 %; [resultados](resultados.md) |
| Inferencias de imagen inestables en escenas reales | Reentrenamiento R3, negativos, variante float32 y selección de umbral para el montaje | Persisten falsos positivos en otros fondos; no se acredita exactitud de campo |
| Una inferencia válida con cero objetos se mostraba como no disponible | S3 v10 interpreta correctamente status 1 y publica `valid=true`, `label=sin_detecciones` | Se verificó el resultado físico en API y dashboard; no confundir ausencia de detecciones con ausencia garantizada del objeto |
| Una primera compilación MCP se reinició al consultar estado | Reducción de respuesta y consumo de pila; compilación corregida superó protocolo y carga concurrente | Sin traza que acredite una causa exacta del reinicio inicial; [MCP](mcp-alarmas.md) |
| Registro MCP y disponibilidad de herramientas en un chat podían diferir | Adaptador stdio, prueba SDK y comprobación en cliente compatible; consultas ligadas al resultado real | Registrar el servidor no demuestra por sí solo una llamada desde cada chat; [consultas](consultas-mcp.md) |
| Las direcciones DHCP podían cambiar | Descubrimiento local/mDNS de CAM y reserva de dirección en el montaje | Al cambiar de red se deben actualizar las URLs privadas de S3/CAM |
| Mensajes Discord difíciles de leer | Tarjetas nativas con color, iconos, mediciones, activación separada del estado actual y enlace al dashboard | La política de alarmas se conservó; valores ausentes no se sustituyen por cero |
| Credenciales temporales AWS vencidas al desplegar el formato | Renovación de la sesión del laboratorio y actualización de código con control de revisión, copia previa y verificación de hash | La sesión del laboratorio tiene vigencia limitada; no se publica en Git |

La necesidad de más datos, las pruebas pendientes y las limitaciones de cada modelo se detallan en [resultados](resultados.md) y [cierre de entrega](entrega.md).
