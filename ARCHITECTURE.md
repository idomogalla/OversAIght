# Arquitectura de OversAIght

El paquete único `backend/src/oversaight_agent/` extrae datos de informes crediticios con evidencia.
Recorrido: CLI → `pipeline` → hash y parseo del PDF → agente y validación → router → SQLite e historial → alertas → narrativa con grounding → archivos de salida. Los baselines permiten comparar extracciones;
`evaluation` ejecuta corridas y las puntúa contra anotaciones humanas, sin alimentar la extracción con ellas.

Las capas van de adentro hacia afuera: **0 contrato y catálogo → 1 configuración → 2 entrada → 3 extracción → 4 control → 5 salida y orquestación → 6 evaluación → 7 CLI**.
Cada módulo importa solo de su capa o de las anteriores, salvo las parejas documentadas abajo. Solo `evaluation/` lee el ground truth dentro del paquete; `backend/scripts/`, fuera del pipeline, también puede leerlo según `backend/tests/test_repo_rules.py`. La CLI delega la evaluación y obtiene sus rutas desde `evaluation.dataset`.

## Módulos

Los nombres son relativos a `oversaight_agent`; los inicializadores se nombran explícitamente.
Esta tabla y la de excepciones son la fuente de verdad de `backend/tests/test_repo_rules.py`.

| Capa | Módulo                    | Responsabilidad                                                                     |
|------|---------------------------|-------------------------------------------------------------------------------------|
| 0    | `__init__`                | Exporta la versión del contrato y el modelo de extracción.                          |
| 0    | `schema`                  | Contrato v0.3: literal y valor normalizado, revisión y Watch; esquema para el LLM sin el valor calculado. |
| 0    | `catalog`                 | Define indicadores, alias por agencia y categorías de factores.                     |
| 0    | `numbers`                 | Normaliza texto, números, escalas y períodos.                                       |
| 0    | `rutas`                   | Ubica la raíz del repo, la configuración, los PDF, las corridas y los artefactos.    |
| 1    | `ratings`                 | Interpreta escalas de calificación y calcula cambios de nota.                       |
| 1    | `perfiles`                | Carga perfiles, detecta calificadoras y consulta escalas por objeto.                |
| 1    | `prompts`                 | Define pedidos y versiones de extracción y narrativa.                               |
| 1    | `runlog`                  | Agrega registros de corridas y captura logs de texto por etapa.                     |
| 2    | `parsing`                 | Calcula hashes y extrae texto por página conservando tablas; el backend `docling` lee los artefactos de `ingesta`: tablas unidas entre páginas; texto por página e ítems sin unir. |
| 2    | `ingesta`                 | Convierte PDF con Docling en artefactos por documento, reutilizables por hash y configuración; une las tablas partidas entre páginas. |
| 3    | `baselines.__init__`      | Delimita el subpaquete de sistemas de comparación.                                  |
| 3    | `baselines.deterministic` | Extrae datos mediante reglas sin LLM (B2); con `docling`, sobre el texto con layout dibujado desde la ingesta (B2b). |
| 3    | `baselines.zero_shot`     | Extrae con LLM desde texto (B1) o PDF (B1.5).                                       |
| 3    | `agent`                   | Ejecuta herramientas de extracción, consulta historial y valida durante el diálogo. |
| 3    | `llm`                     | Encapsula proveedores, llamadas, uso y costos del modelo.                           |
| 4    | `validation`              | Comprueba evidencia, valores y coherencia de la extracción.                         |
| 4    | `router`                  | Clasifica datos para aprobar, revisar o bloquear según modo e incidencias.          |
| 5    | `store`                   | Persiste informes, observaciones e historial en SQLite.                             |
| 5    | `alerts`                  | Detecta cambios de notas, indicadores y reexpresiones entre informes.               |
| 5    | `narrative`               | Justifica alertas con plantillas o redacción LLM sujeta a grounding.                |
| 5    | `pipeline`                | Orquesta ingesta, control, persistencia, alertas y escritura de resultados.         |
| 6    | `evaluation.__init__`     | Delimita el subpaquete de evaluación.                                               |
| 6    | `evaluation.dataset`      | Lee y valida el ground truth CSV, con el alcance de cada informe; carga manifiesto, rutas y partición. |
| 6    | `evaluation.matching`     | Empareja predicciones con anotaciones dentro del alcance del informe y calcula conteos de aciertos y de no evaluados. |
| 6    | `evaluation.run`          | Ejecuta sistemas sobre el corpus y registra predicciones y uso; en `deterministic`, un informe que lanza queda con `error` y la corrida sigue. |
| 6    | `evaluation.score`        | Puntúa corridas, agrega métricas (con los no evaluados por grupo) y genera reportes comparativos. |
| 6    | `evaluation.e1_ingesta`   | Mide qué recupera la ingesta de Docling contra el ground truth: presencia, celdas, encabezados, ratings y rendimiento. |
| 7    | `cli`                     | Expone los comandos ingest, parsear, predict, score y eval-ingesta y sus argumentos. |
| 7    | `__main__`                | Habilita la ejecución del paquete como módulo.                                      |

## Excepciones

Son deuda actual, no permisos para capas enteras. El test exige que cada pareja siga siendo necesaria.

| Origen  | Destino      | Motivo                                                                             |
|---------|--------------|------------------------------------------------------------------------------------|
| `agent` | `validation` | Las herramientas validan propuestas y devuelven incidencias durante la extracción. |
| `agent` | `store`      | La herramienta de historial consulta informes previos e identifica al emisor.      |

## Módulos previstos que todavía no existen

`escalas` no existe como módulo: hoy `ratings` lee las escalas de `config/escalas.yaml` y `prompts`
configura los pedidos. `pipeline` pertenece a salida y orquestación porque coordina todas las etapas previas. No se crean módulos ni se reordenan dependencias.
