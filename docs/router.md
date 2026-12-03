# Cómo funciona el router de OversAIght

El router decide qué datos de una extracción se publican y cuáles llegan a la bandeja de revisión. Evalúa cada métrica, calificación y factor al guardar el informe. La versión `ruteo` del dato conserva el resultado, el motivo y las señales que lo justifican. [Reglas del router](../backend/src/oversaight/router.py)

## Cómo decide sobre un dato

Las condiciones se aplican en este orden.

| Primera condición que se cumple | Qué hace el sistema |
|---|---|
| La cabecera necesita revisión | Envía los datos a la bandeja con `informe_pendiente`. Al resolver el informe se aplica el ruteo propio de cada dato. |
| Falló una comprobación que bloquea la evidencia | Bloquea el dato con motivo `bloqueado`. La persona puede inspeccionar la página y la cita. |
| Dos lecturas de una misma clave discrepan | Pide revisar el `duplicado`. Las lecturas consistentes entre tablas se concilian al guardar. |
| Intervino el LLM | Pide revisión con motivo `llm`, incluso si el modelo verificó que el dato está ausente. Si agotó sus intentos, el motivo es `llm_agotado`. |
| La lectura está incompleta o tiene una duda de extracción o validación | Pide revisión con motivo `duda_router`. |
| Pasaron los controles de una lectura de reglas | Aprueba el dato. Queda disponible en las consultas de datos vigentes. |

La configuración del MVP mantiene desactivadas la autonomía por grupo y la vigilancia. El comando `uv run oversaight autonomia` informa ese estado. Los resultados de evaluación de candidatos en desarrollo sirven para estudiar la calidad de las señales. [Guía de métricas](metricas.md)

## Qué ve quien revisa

La bandeja muestra el motivo, las señales, la página y la cita. El puntaje ordena la cola. Quien revisa puede confirmar, corregir o indicar que el dato no está. Para completar una fila vacía hacen falta el valor, la página y la cita.

Cada revisión agrega una versión al UUID del dato y conserva quién la hizo. En la ficha del emisor se puede consultar la historia de métricas, notas y factores y revisar de nuevo una decisión humana. Las lecturas retiradas conservan su historia. Una revisión humana alcanza: si dos revisores discrepan sobre la misma cifra, queda la más reciente.

Cuando un cambio de período impide calcular un ratio, la ficha y los operandos afectados muestran la fórmula y los períodos. El aviso se determina al consultar las lecturas vigentes. [Contrato del sistema](../SPECS.md) · [Esquema SQLite](../backend/src/oversaight/base/README.md)
