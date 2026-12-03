# Arquitectura de OversAIght

El repo es un workspace de uv con dos miembros:
- **Experimentos** (`backend/experimentos/`, paquete `oversaight_experimentos`, CLI `oversaight-exp`): el código
  que produjo EXP-001 a EXP-003, **congelado**. Nada en experimentos cambia, salvo para corregir un fallo que
  impida reproducir una ficha; ese cambio se anota en la ficha.
- **Sistema** (`backend/src/oversaight/`, paquete `oversaight`): el sistema final. Cada spec de la fase D suma sus
  módulos acá. Puede consultar experimentos para ver cómo se resolvió algo, pero no importa de ahí ni copia
  archivos enteros.

Las capas son las mismas en los dos paquetes y van de adentro hacia afuera: **0 contrato y catálogo → 1 configuración → 2 entrada → 3 extracción → 4 control → 5 salida y orquestación → 6 evaluación → 7 CLI**.
Cada módulo importa solo de su capa o de las anteriores, salvo las parejas documentadas en las excepciones de su
paquete. Las tablas de cada paquete son la fuente de verdad de `backend/tests/test_repo_rules.py`.

## Experimentos (congelado)

Recorrido: CLI → `pipeline` → hash y parseo del PDF → agente y validación → router → SQLite e historial → alertas → narrativa con grounding → archivos de salida. Los baselines permiten comparar extracciones;
`evaluation` ejecuta corridas y las puntúa contra anotaciones humanas, sin alimentar la extracción con ellas.
Solo `evaluation/` lee el ground truth dentro del paquete; `backend/experimentos/scripts/`, fuera del pipeline,
también puede leerlo. La CLI delega la evaluación y obtiene sus rutas desde `evaluation.dataset`.

## Módulos · experimentos

Los nombres son relativos a `oversaight_experimentos`; los inicializadores se nombran explícitamente.
El paquete está congelado: no se crean módulos ni se cambian filas.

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

## Excepciones · experimentos

Son deuda actual, no permisos para capas enteras. El test exige que cada pareja siga siendo necesaria.

| Origen  | Destino      | Motivo                                                                             |
|---------|--------------|------------------------------------------------------------------------------------|
| `agent` | `validation` | Las herramientas validan propuestas y devuelven incidencias durante la extracción. |
| `agent` | `store`      | La herramienta de historial consulta informes previos e identifica al emisor.      |

`pipeline` está en la capa 5 porque coordina todas las etapas previas.

## Módulos · oversaight

Los nombres son relativos a `oversaight`. Cada spec de la fase D suma las filas de sus módulos.

Recorrido de la descarga: CLI `descargar` → búsqueda global de calificaciones de la CNV (de la más nueva a la más
vieja, hasta `--desde`) → presentaciones de Empresas sin URL vista en la base → XML de la presentación
(CUIT y razón social del emisor y GUID del adjunto) → PDF en la carpeta de PDF y su fila en `catalogo` (SQLite). Después
corren `ingestar` y `extraer`; el disparo (cron o a demanda) queda fuera del programa.

Recorrido de la ingesta: CLI `ingestar` → hash del PDF y de la configuración → conversión con Docling (o
reutilización del artefacto) → escritura del artefacto → tipografía del PDF (tipografia.json, también sobre un
artefacto reutilizado). Las etapas siguientes (`extraer`, `cargar`) leen el artefacto solo con
`documento.leer`. Cada paso deja su evento en `runs/<run_id>/eventos.jsonl`. Qué hace cada paso con el texto y por
qué: `backend/src/oversaight/ingesta/README.md`.

Recorrido de la extracción por reglas: CLI `extraer` → `documento.leer` del artefacto vigente → perfil de la
calificadora y su variante de diseño → **ubicar** las tablas que dice la variante → **leer** celdas, notas y datos
del informe en registros crudos (con alias, números por celda y período reconocido) → **construir** cada registro
en el contrato del sistema (0.2): lo que no pasa queda pendiente con su error y lo no encontrado, `null` con su
fragmento → `runs/<run_id>/predictions/`, `runs/<run_id>/reglas/`, `runs/<run_id>/observaciones.csv` y `runs/<run_id>/meta.json` → **base** (etapa `base`):
una ejecución nueva con cada dato versionado (UUID, versiones `reglas` y `ruteo`; lo que aprueba el router y lo
que va a revisión, en la misma tabla) y el texto en fragmentos con FTS5. Para un informe sin extracción,
`oversaight cargar --run <run_id>` puede importarla desde `runs/<run_id>/predictions/` de `extraer` y la ingesta.
Las versiones del LLM y las revisiones se trasladan con una copia de SQLite. Las regex viven en `config/sistema/perfiles/`, las
escalas en `config/sistema/escalas.yaml` y las categorías de sección en `config/sistema/secciones.yaml`. El
recorrido del texto, de punta a punta (tipografía, fragmentos, categoría y búsqueda), está en `SPECS.md`, «Texto
narrativo».

Recorrido del monitoreo, después de `extraer`: CLI `monitorear` (un informe, lote de extraídos o pendientes del servidor) → filtra test y holdout fuera de producción → **detección** en código
(nota de emisor de largo plazo vigente contra la del informe anterior del mismo CUIT y calificadora, en notches) →
sin downgrade, el JSON con `alerta: false` y su motivo, sin LLM → con downgrade, el **grafo de LangGraph**: un
analista ReAct (`llm`) lee el documento.md del nuevo y de sus 2 previos, consulta el historial vigente, carga sus
skills (`monitoreo/skills/`) y entrega causas con cita; el **control** en código acepta solo las citas literales
en su página y devuelve los errores una vez → `runs/<run_id>/alertas/<doc_id>.json`, `eventos.jsonl` y un run de
MLflow en `artifacts/mlflow/`. Los parámetros fijos del agente (modelo, temperatura, seed y topes) están en
`config/sistema/agentes/monitoreo.yaml`. El detalle, en `SPECS.md`, «Monitoreo (MVP)».

Recorrido del flujo en vivo: página «En vivo» → subproceso `oversaight flujo --url|--doc` (un candado del sistema
operativo, uno a la vez) → descarga, ingesta, extracción, completado y monitoreo de ese informe, con las funciones
de sus comandos, en una corrida propia con un evento por paso → la página lee `eventos.jsonl` cada 2 segundos.
Es un adelanto de D08: el orden de los pasos está en código, sin un LLM que decida. El detalle, en `SPECS.md`,
«Flujo en vivo de un informe».

Recorrido del completado, después de `extraer`: CLI `completar` → las reglas en memoria sobre el artefacto vigente → comparación con la extracción original →
**pedidos**: los `null` con fragmento (tabla ubicada, primera página, sección `calificaciones` o la cita de la nota),
a ciegas los datos con incidencia, y un pedido de **factores cualitativos** por informe con los fragmentos
`fundamentos` y `sensibilidad` enteros → se saltea lo que `propuesta_llm` ya respondió con la misma huella y versión
del tipo (`completado/prompt.md` o `completado/prompt_factores.md`) → **lecturas** con salida estructurada estricta (tres por `null` y por
factores, una por incidencia; un reintento con el error) → **verificar** en Python la cita literal en el fragmento
(en factores, contra los ítems de la entrada para tomar página, `bloque_ref` y `bbox`) → **marcas** (en factores,
emparejamiento por solapamiento de citas en el mismo párrafo, dejando `null` y señal de empate si no hay mayoría) →
`propuesta_llm` (de solo alta) → en la base, sobre la extracción vigente, las versiones `llm` y `ruteo` de lo
que cambió (mismo UUID), todo a revisión; antes comprueba que las reglas lean lo que se guardó al extraer.
Después de reextraer, `completar` vuelve a aplicar lo guardado sin llamar al LLM. Los parámetros fijos (modelo, proveedor de destino, esfuerzo,
semilla, lecturas, tope por corrida y concurrencia) están en `config/sistema/agentes/completado.yaml`. Solo las
lecturas corren en hilos, con varios informes a la vez; la base y el registro, en el hilo principal. El detalle, en `SPECS.md`,
«Completado con LLM».

| Capa | Módulo                | Responsabilidad                                                                    |
|------|-----------------------|------------------------------------------------------------------------------------|
| 0    | `__init__`            | Delimita el paquete del sistema.                                                   |
| 0    | `schema`              | Contrato del sistema, versión 0.2: parte del v0.3 de experimentos, pero todo entra (lo que falta queda `null` y el dato, con `revision` pendiente y sus señales). |
| 0    | `catalog`             | Catálogo cerrado de métricas (nombre estándar y alias comunes) y de categorías de factores; reconoce un rótulo por su clave canónica, exacta o parcial. |
| 0    | `numbers`             | Normaliza textos y lee números con la convención argentina, meses y cuántos números trae una celda; mapea escalas a `Decimal` y formatea decimales sin notación científica. |
| 0    | `rutas`               | Ubica la raíz, los PDF, las corridas, los artefactos, la configuración (también la de cada agente y los precios), MLflow, las bases de Producción y Testing y la carpeta de respaldos. Lee `OVERSAIGHT_ENTORNO` y rechaza rutas de entrada fuera de las permitidas («Reglas del paquete nuevo»); también la del registro del deploy del servidor (`runs/despliegue.json`). |
| 1    | `registro`            | Log de corrida: `runs/<run_id>/eventos.jsonl`, una línea por evento, y `runs/<run_id>/resumen.json`, la última etapa por documento; al salir, el evento `cierre` (`completa` o `cortada`). `corridas` resume las últimas para la web; `candado_flujo`, un flujo a la vez. |
| 1    | `perfiles`            | Carga y valida los perfiles por calificadora: variantes de diseño con sus regex, alias, perspectivas, acciones e instrumentos; detecta la calificadora. |
| 1    | `escalas`             | Carga las escalas versionadas y dice si una nota está en la versión vigente en una fecha. |
| 1    | `secciones`           | Carga y valida las categorías de sección (`config/sistema/secciones.yaml`): normaliza un título, le da su categoría (`otra` si ninguna regla), dice si es falso, si un texto abre el descargo legal, la categoría del texto anterior al primer título y la de un rótulo (las definiciones de notas de FIX, en el texto fijo). |
| 2    | `ingesta.__init__`    | Ingesta un PDF en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/` (el hash incluye la versión de la ingesta); lo reutiliza si el manifest coincide en `sha256` y `config_hash`; sigue sin tipografía si PyMuPDF no abre el PDF. |
| 2    | `ingesta.conversion`  | Convierte con Docling en CPU, CUDA o MPS, con OCR de zonas si alguna página queda sin texto. |
| 2    | `ingesta.tablas`      | Agrupa los fragmentos de las tablas que Docling parte entre páginas.               |
| 2    | `ingesta.artefactos`  | Escribe docling.json, imagenes/, documento.md, tablas/*.csv y, al final, manifest.json; después, tipografia.json y documento.md con la tipografía aplicada. |
| 2    | `ingesta.tipografia`  | Lee del PDF (PyMuPDF) el nivel de cada título, los títulos que Docling partió en dos líneas y los rótulos en negrita: tipografia.json (reglas en `backend/src/oversaight/ingesta/README.md`). |
| 2    | `seccionado`          | La sección de cada ítem del cuerpo (título real, categoría de `secciones`, columna y subsección), y la categoría de cada ítem o tabla por su orden de lectura. La usan `base.fragmentos` y la extracción, que no lee variables del glosario. |
| 2    | `documento`           | Lee el artefacto: ítems y tablas (unidas) con su procedencia, orden de lectura y páginas con OCR; aplica tipografia.json en formato Docling y da el nivel y el rótulo de cada ítem. |
| 3    | `extraccion.__init__` | Delimita la extracción.                                                            |
| 3    | `extraccion.crudos`   | Modelos de los registros crudos (celda, nota, dato del informe), su estado al construir y los `null`. |
| 3    | `extraccion.ubicar`   | Paso 1: la variante de diseño del informe y las tablas que hay que leer, por su contexto, salvo las del glosario. |
| 3    | `extraccion.tablas`   | Paso 2: cada celda de una fila reconocida, con el período de su columna y la escala vigente. |
| 3    | `extraccion.notas`    | Paso 2: las notas de tablas y de ítems del mismo bloque, con instrumento, perspectiva, acción y nota anterior; la nota de emisor de una tabla gana sobre la del texto, la que sigue a «desde» no se lee (y la de emisor queda `nota_con_desde`), y no se leen definiciones ni el glosario. |
| 3    | `extraccion.campos`   | Paso 2: emisor, fecha y tipo de informe en la primera página.                      |
| 3    | `extraccion.construir`| Paso 3: cada registro crudo en el contrato, con la nota comprobada contra la escala vigente. |
| 3    | `llm`                 | El único módulo que conoce al proveedor del LLM: arma el `ChatOpenAI` (LangChain) de un agente desde `config/sistema/agentes/<nombre>.yaml`, con la clave solo del entorno, y calcula tokens y costo con lo que informa el proveedor o `config/sistema/precios.yaml`. Para el completado, el modelo con proveedor de destino fijo, semilla por lectura y salida estructurada estricta, y la llamada con reintentos propios por límite y conexión, cuyo error no lleva la clave. Tiene el `LLMFalso` de los tests. |
| 3    | `extraccion.reglas`   | Encadena los tres pasos para un informe y lista lo que quedó `null`.               |
| 4    | `ratios.__init__`     | Calcula ratios en `Decimal` con operandos de igual cierre, meses y tipo de período. Expone las comparaciones intra-informe. |
| 4    | `ratios.derivados`    | Calcula `margen_ebitda`, `deuda_total_ebitda`, `deuda_neta_ebitda` y `cfo_deuda` en `Decimal` (los tres últimos solo en 12 meses), sin `float`, solo si la columna y la clave natural no están publicadas; `recalcular` rehace un derivado con los operandos vigentes de su columna y `deriva_de` dice si un derivado sale de un operando. |
| 4    | `ratios.comparar`     | Comparaciones puras intra-informe: margen publicado contra fórmula (1 pp), deuda neta contra bruta (+0,05x) y mismo dato en dos tablas (`bloque_ref` distintos, 1 ULP en su escala). |
| 4    | `validacion`          | Reglas duras sobre página, cita literal, valor y rango (`bloquea` o `revision`) por ítem principal, sin depender de ground truth. |
| 4    | `confianza`           | Señales determinísticas de tabla, D10, evidencia y segunda lectura LLM; `cerrado_candidato` y puntaje lineal configurable (`config/sistema/confianza.yaml`), más formato legible para la bandeja HITL sin exponer el puntaje. |
| 4    | `router`              | Router determinístico (`aprobar`, `revisar`, `bloquear` con motivo): aprueba solo la lectura limpia de las reglas y todo lo del LLM va a revisión. El MVP mantiene desactivados la autonomía por grupo, los sorteos y el gate. |
| 4    | `vigilancia`          | Sin uso mientras la autonomía está desactivada (la CLI no la llama; hay que adaptarla al esquema de la migración 17). Vigilancia de la autonomía en producción (D03b): cinco indicadores sin etiquetas desde `runs/<run_id>/router/` (sumando a cada versión su variante `respondio -`, igual en la alarma y en la línea de base), alarma B por bandas (doble/mitad con piso 1 %, solo hacia arriba si la base es < 1 %, y mínimo 30 datos; corre aunque la corrida se corte), alarma C por ventana de las últimas 150 `auditoria_azar` de `ronda = 1` (cota > 2 %), registro solo-alta en `autonomia_baja` y reporte completo para `oversaight autonomia`. |
| 5    | `extraccion.salida`   | Escribe `runs/<run_id>/predictions/` (con los derivados agregados), `runs/<run_id>/confianza/<doc_id>.json`, `runs/<run_id>/reglas/`, `runs/<run_id>/observaciones.csv` (con `origen`) y `runs/<run_id>/meta.json`. |
| 4    | `base.__init__`       | Base SQLite del sistema (`OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`): conexión de escritura, conexión de solo lectura y migraciones `.sql` numeradas (`base/migraciones/`, `PRAGMA user_version`) y copia entera con la API de backup de SQLite (consistente aunque otra conexión escriba); antes de aplicar migraciones pendientes copia la base a `<base>.antes-v<N>` y deja solo esa copia. El respaldo diario copia sin bloquear producción y conserva siete copias y la inicial. Regenera Testing desde producción (botón de la web o `respaldar --pruebas`) mediante backup online, con los lectores en WAL; si Testing falta o está rota, la recrea. Esquema explicado en `backend/src/oversaight/base/README.md`. |
| 5    | `base.claves`         | Clave natural de cada dato dentro de su informe (indicador y período, instrumento, o tipo y alcance si es una nota de emisor, factor) y su contenido: dos lecturas de la misma ejecución con la misma clave y el mismo contenido son un dato; con otro, `clave_repetida`. |
| 5    | `base.fragmentos`     | Arma los fragmentos de texto narrativo por sección (capa body, sin tablas, furniture ni descargo legal), con su categoría, sección padre, rótulo, páginas y `bloque_ref` (reglas en `SPECS.md`, «Texto narrativo»). |
| 5    | `base.calculos`       | Vincula los operandos vigentes con cada fórmula, detecta diferencias de período y conserva la identidad de los derivados al recalcular. |
| 4    | `base.cierres`        | Guarda junto a cada base la hora de fin de una corrida antes del UPDATE. La siguiente apertura de escritura recupera los cierres pendientes. |
| 5    | `base.escribir`       | Da de alta informes del catálogo, fuentes y presentaciones salteadas, y registra cada ejecución (`ejecucion`). Escribe un informe en una transacción (`guardar` con un `Paquete`; la base tiene que estar migrada): en `extraer`, una extracción nueva con UUID nuevos, sus fragmentos y `catalogo.extraccion_id`; en `completar`, sobre la vigente, tras comparar la lectura original de las reglas con la versión que guardó `extraer`, también para los datos que completó el LLM. Reconoce cada dato por su `ruta`, le agrega solo las versiones que cambian (datos y `ruteo` de `router.decidir`, con `confianza`, `cerrado_candidato`, `puntaje` y `motivo`), resuelve duplicados consistentes entre tablas (dejando el de mayor precisión) y escribe `runs/<run_id>/router/<doc_id>.json`. |
| 5    | `base.ejecuciones`    | Escribe una ejecución del monitoreo (`monitoreo` y sus causas en `monitoreo_causa`) desde el contenido de su JSON, en una transacción; si `(run_id, doc_id)` ya está, la saltea. |
| 5    | `base.propuestas`     | Alta de las propuestas del completado en `propuesta_llm` (de solo alta, sin clave foránea al catálogo, incluyendo `modelo_respondio`) en una transacción; qué pedidos ya tienen respuesta con una versión y la última propuesta (con su versión, `perfil_hash` y `modelo_respondio`) de cada pedido cuya huella sigue vigente (un agotado por falla del proveedor no reemplaza la anterior). |
| 4    | `completado.__init__` | Delimita el completado con LLM de lo que las reglas dejaron `null` o con incidencia. |
| 4    | `completado.esquema`  | Lo único que ve el LLM: el esquema estricto de cada respuesta (métricas, notas, atributos de nota, datos del informe y factores), sin estado de revisión, método, ubicación ni confianza. |
| 5    | `completado.factores` | Factores cualitativos con LLM: entrada narrativa (`fundamentos` y `sensibilidad` sin tope ni encabezados repetidos), verificación y ubicación contra ítems del documento, solapamiento de citas y emparejamiento de lecturas con abstención (`None` + señal) ante empate sin mayoría. |
| 5    | `completado.pedidos`  | Los pedidos de un informe a partir de las reglas y el artefacto: campo, período tal como figura, fragmento, página, bloque y huella; nunca el valor de las reglas. Suma el pedido de factores y los agrupa por fragmento. |
| 5    | `completado.verificar`| Verifica cada respuesta contra su fragmento (cita literal, valor como token entero dentro de la cita; factores despachados a `completado.factores`) y la pasa al contrato con método `llm` y estado `pendiente`, con la página y el bloque del fragmento; si no verifica, el motivo. |
| 5    | `completado.lecturas` | Los prompts versionados (`completado/prompt.md` y `completado/prompt_factores.md`) y una lectura de un grupo: la llamada, la verificación y un solo reintento con el error concreto (en factores, conserva lo ya verificado que la corrección no vuelve a citar); registra tipo, prompt, modelo, tokens, costo y duración de cada llamada. |
| 5    | `completado.marcas`   | La marca de cada pedido a partir de sus lecturas (`llm_propuesta_verificada`, `null_confirmado`, `llm_agotado`) y el contenido más repetido de cada dato (en factores, emparejado por `completado.factores` conservando el índice real de cada lectura), con las lecturas crudas. |
| 5    | `completado.aplicar`  | Pone las propuestas en la extracción sin aprobar nada: un `null` verificado y los factores entran como datos `llm` pendientes; atributos y datos del informe, solo sobre un dato ya pendiente; una incidencia conserva el valor y el método de las reglas y se completa solo si el LLM coincide en lo que leyeron. Aplica lo guardado sin volver a llamar al LLM, devuelve el `ContextoLLM` (con la `propuesta_id`) de cada dato del LLM (fragmento y lecturas) para las señales de confianza y recalcula los derivados al final. |
| 5    | `base.retiros` | Concilia UUID de la misma extracción al completar o revisar. Retira copias y propuestas sustituidas, y suspende los datos con revisiones contradictorias. |
| 5    | `completado.informe`  | Comprueba la extracción antes de pedir lecturas, guarda cada grupo al terminar y cierra el informe con las respuestas vigentes para las huellas que se aplicaron. |
| 5    | `completado.corrida`  | `completar` de punta a punta: alarma C al inicio, varios informes a la vez con hasta `concurrencia` lecturas en hilos, el tope por corrida, alarma B al cierre y `runs/<run_id>/meta.json` con las versiones de ambos prompts y el hash de cada perfil. |
| 5    | `base.respaldo`       | Restaura los dos CSV en un catálogo vacío y exporta ambos desde SQLite. |
| 4    | `base.catalogo`       | El catálogo de informes en la base: la fila de un `doc_id` (con su CUIT), el PDF de cada uno, las URL ya vistas y los `doc_id` a ocultar según el entorno (ninguno en producción); sin catálogo cargado o sin migrar, falla con el mensaje que nombra `cargar --catalogo`. Aparte de `base.leer` porque decide qué se extrae. |
| 4    | `base.leer`           | Lecturas por emisor y fecha de corte sobre las vistas de lo vigente (solo lo aprobado o revisado): métricas como `Decimal` y búsqueda FTS5 en los fragmentos, por categoría (sin categoría, saltea el texto fijo); por informe: el informe (del catálogo, con su estado), sus notas y métricas, y sus previos del mismo emisor y calificadora; la historia de un dato (todas sus versiones); las alertas vigentes del monitoreo (`v_alerta`) y las causas de una ejecución. |
| 5    | `monitoreo.__init__`  | Delimita el agente de monitoreo y alertas. |
| 5    | `monitoreo.deteccion` | Detecta en código el downgrade de la nota de emisor de largo plazo contra el informe anterior (mismo CUIT y calificadora, por `fecha_publicacion`), en notches de la escala vigente, o el motivo fijo de que no haya alerta. |
| 5    | `monitoreo.skills`    | Carga las skills del agente (`monitoreo/skills/<nombre>/SKILL.md`, con frontmatter) y arma el prompt de sistema versionado (`monitoreo/prompt_sistema.md`) con su lista. |
| 5    | `monitoreo.control`   | Control determinístico de lo que propone el analista: la cita literal en su página del documento.md y cada cifra del resumen con fuente; esquema de la entrega. |
| 5    | `monitoreo.herramientas` | Tools del analista: leer solo los informes permitidos, el historial vigente por consultas fijas, cargar una skill y entregar. |
| 5    | `monitoreo.grafo`     | Grafo de LangGraph del análisis: analista ReAct, tools, control y reintento con los errores, con tope de pasos. |
| 5    | `monitoreo.salida`    | El JSON de cada ejecución en `runs/<run_id>/alertas/<doc_id>.json`, con o sin alerta: cuándo empezó, el run de MLflow, cada informe con sus notas (el nuevo con su CUIT), configuración, tiempos y el resumen de plantilla si el del analista no pasa el control. |
| 5    | `monitoreo.trazas`    | Runs y trazas de MLflow locales (`artifacts/mlflow/`), con la telemetría apagada; da el id del run. |
| 5    | `monitoreo.recorrido` | Una ejecución de punta a punta: detección, análisis solo con downgrade, JSON, eventos y trazas; `guardar` persiste el resultado del JSON con la conexión de escritura de la CLI. La CLI registra el inicio antes de la detección y cierra la ejecución al salir. |
| 6    | `monitoreo.lote` | Selecciona las extracciones sin monitoreo y vuelve a detectar en código las ya monitoreadas (una revisión humana no cambia la extracción) para monitorear las que cambiaron; ejecuta el monitoreo por informe y registra el presupuesto, los resultados y los informes que esperan antecedentes. |
| 6    | `revision.__init__`   | Delimita la capa de revisión humana (HITL) sobre los datos versionados: cada revisión es una versión nueva del dato. |
| 6    | `revision.despliegue` | Lee el registro del último deploy del servidor (`rutas.despliegue()`, lo escribe `deploy/desplegar.sh`): rama, commit, fechas y estado del intento. En local devuelve `None`. |
| 6    | `descarga`            | Descarga los PDF de la CNV y registra sus datos y URL en `catalogo`, y las presentaciones salteadas en `cnv_salteada`. Los informes nuevos desde el corte y los de emisores nuevos reciben `produccion`; antes del corte se conserva la partición de desarrollo o benchmark del emisor. Regenera los respaldos al terminar. |
| 6    | `lotes`               | Prepara informes con procesos `spawn` para extracción y recarga. El principal escribe en la base (`escribir.guardar_filas`) y los archivos comunes; la CLI trunca el WAL al cerrar. |
| 6    | `revision.particion`  | Rechaza la escritura de una revisión sobre un informe oculto en este entorno (`base.catalogo.ocultos`); sin catálogo, falla. |
| 6    | `revision.modelos`    | Contratos Pydantic de solicitudes (por `dato_id`; el informe, sin él), correcciones con convención argentina (`numbers`), evidencia opcional, resolución del informe (CUIT y fecha al catálogo, razón social a `emisor`) y filtros de la bandeja y de los informes. |
| 6    | `revision.consultas`  | Lecturas de solo lectura: la bandeja (`v_bandeja`, de menor a mayor `puntaje` con lo que no tiene puntaje primero; la UI no muestra el puntaje), los informes con su estado y sus señales (las que no son del dato, por `ruteo_sin_informe`), el resumen del corpus (lo vigente, la bandeja y las revisiones), los emisores, el buscador (nombre sin tildes, CUIT con o sin guiones o `doc_id`), lo que revisó una persona (`actividad`), la bandeja por motivo (`por_motivo`), los últimos informes extraídos (`ultimos_informes`), los avisos de fórmulas con períodos distintos (`avisos_periodo`), la historia de un dato (`leer.historia`) y las alertas del monitoreo (`v_alerta`, con sus causas) y eventos observables, excluyendo `holdout` fuera de producción. |
| 6    | `revision.lecturas_ficha` | Ficha de emisor (sin comparar ARS entre informes, con la lista de sus datos para ver su historia) y búsqueda FTS5 en el texto de sus informes, excluyendo `holdout` fuera de producción. |
| 6    | `revision.recorte`    | El recorte PNG (PyMuPDF) del bloque de la cita de un dato, con el renglón resaltado: la tabla (caja del documento de Docling, por `documento.leer`) o el párrafo; sin caja, la página entera. Da también una página entera del PDF (`pagina_pdf`). Lee el PDF de `rutas.carpeta_pdf()` y rechaza el `holdout` fuera de producción. |
| 6    | `revision.acciones`   | Valida la cabecera o versión vista y guarda cada decisión en una transacción `BEGIN IMMEDIATE`. Resolver el informe corrige `catalogo` y `emisor` y aplica el `ruteo_sin_informe`. Luego se pueden revisar sus datos, con decisión, evidencia, señales, autor, duración y notas. Corregir, descartar o restaurar un operando versiona los derivados que cambian con etapa `calculo` y autor `calculadora`. Una revisión alcanza: si contradice otra de la misma cifra, `base.retiros` deja la más reciente. |
| 6    | `evaluacion.__init__` | Puntúa una corrida de `extraer` o de `completar` contra el ground truth y escribe `runs/<run_id>/evaluacion/reporte.md`, `runs/<run_id>/evaluacion/resultado.json` y, solo para `dev`, `runs/<run_id>/evaluacion/etiquetas.jsonl` (cruzando `runs/<run_id>/confianza/`). Es el único módulo del sistema que lee el ground truth. |
| 6    | `evaluacion.dataset`  | Lee el ground truth de los informes anotados (datos del informe, celdas, notas con sus atributos y factores, validando fila a fila `data/sistema/ground_truth/gt_factores.csv` con `archivo:línea`) y lo cruza por `sha256` con `catalogo` en SQLite, de donde toma el `doc_id` y el `split`; falla si una fila no está en el catálogo, mide solo `dev` y `test` y cuenta por partición las calificadoras sin perfil, y rechaza un alcance con lista. |
| 6    | `evaluacion.matching` | Empareja las métricas (excluyendo `origin="derived"`) y los datos del informe con lo anotado y clasifica cada dato: acierto, faltante, valor, escala, período, inexistente o duplicado; puntúa `anualizado` y cualquier atributo de un dato emparejado. |
| 6    | `evaluacion.derivados`| Diagnóstico de derivados en `evaluar`: aplica las fórmulas de `ratios` sobre las celdas anotadas del ground truth y resume `coinciden`, `difieren` y `sin_referencia` por métrica y total. |
| 6    | `evaluacion.notas`    | Empareja las notas con las anotadas y puntúa sus cinco atributos. |
| 6    | `evaluacion.factores` | Empareja los factores con la regla de experimentos (cita dentro de la `region`, misma clase), conserva la procedencia en `encontrado` y puntúa categoría y polaridad (con `None` como faltante). |
| 6    | `evaluacion.score`    | Encontrados bien, correctos y F1 por variable, grupo y partición; precisión por estado de revisión; costos de `eventos.jsonl` (la duración, solo de las etapas); tabla «¿Las señales sirven?» (con cota al 95 % y si habilitaría) y `etiquetas.jsonl` (solo `dev`); reporte Markdown. |
| 6    | `evaluacion.metodos`  | Desglose por método (regla o LLM, incluidos los factores encontrados) y, de lo del LLM, por origen del pedido y por calificadora; métricas con incidencia según el LLM les completó la clave, y atributos sin aplicar, medidos como si se aplicaran; marcas de `completado/<doc_id>.json`. |
| 7    | `cli`                 | Expone `respaldar` (copias completas, `--inicial`, `--pruebas`), `cargar --catalogo` y `exportar --catalogo` para el respaldo, `oversaight descargar` (`--desde AAAA-MM-DD`), `oversaight ingestar` (`--doc <doc_id>`, que se puede repetir, `--all` o `--pendientes`, y `--force`), `oversaight extraer` (`--doc`, `--all` o `--pendientes`, `--force` y `--procesos`; saltea lo que ya está en la base y escribe cada informe nuevo, con las propuestas del LLM vigentes), `oversaight completar` (`--doc`, `--all` o `--pendientes`, con `--tope-usd N` o `--sin-tope`; completa con el LLM lo `null` o con incidencia, guarda las versiones del informe), `oversaight cargar --run <run_id>` (importa una extracción de `extraer` cuando el informe carece de ella, saltea la vigente idéntica o recupera las ejecuciones de `monitorear`), `oversaight evaluar --run <run_id>` (`--split` `dev`, `test` o `all`; mide la corrida contra el ground truth), `oversaight monitorear` (`--doc`, `--all` o `--pendientes`, con `--tope-usd N` o `--sin-tope`; registra la extracción que analizó; registra el inicio antes de detectar y el fin al salir; si falla la escritura del resultado, el JSON permite recuperarlo con `cargar --run`) y `oversaight autonomia` (informa que la autonomía está desactivada). |
| 7    | `__main__`            | Habilita `python -m oversaight`.                                                   |

## Excepciones · oversaight

Una excepción nueva se discute en su spec.

| Origen | Destino | Motivo |
|--------|---------|--------|

## Reglas del paquete nuevo

Las comprueban los tests de la spec que escriba el módulo correspondiente; el largo de las funciones,
`type: ignore` sin motivo, CUIT, `doc_id`, ground truth, openai e imports por capa, `backend/tests/test_repo_rules.py`,
y las de lint (también docstrings, `TODO`, `except: pass` e imports de experimentos),
`backend/src/oversaight/ruff.toml`.

- **Salida del LLM:** es entrada no confiable y pasa por el contrato Pydantic antes de usarse.
- **SQL:** siempre parametrizado. Las consultas de lectura usan una conexión de solo lectura.
- **Claves:** se leen solo del entorno y nunca aparecen en logs, errores ni artefactos.
- **Rutas de entrada:** se resuelven y se verifica que estén dentro de `data/`, `artifacts/` o `runs/` (o de las
  carpetas que fijen `OVERSAIGHT_DATA_DIR` y `OVERSAIGHT_RUNS_DIR`, o la de `OVERSAIGHT_BASE`).
- **Evidencia:** un dato sin evidencia es `null`. Nunca se inventan página ni cita.
- **Separación de experimentos:** el sistema no escribe en las carpetas que usa experimentos (`artifacts/experimentos/`)
  ni cambia los YAML que experimentos lee (`config/experimentos/`). Su configuración va en `config/sistema/`, y
  sus artefactos en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/`.
- **Trazabilidad:** cada corrida deja `runs/<run_id>/eventos.jsonl`, con una línea por evento.
  - Campos: `ts`, `run_id`, `doc_id`, `etapa`, `evento` (inicio, fin, reintento, error, saltado, baja) y `duracion_ms`.
  - En un error: tipo, mensaje y traceback.
  - Al empezar cada documento: etapa `documento` con `posicion` y `total`; el log la muestra como «(3/126)».
  - En una llamada al LLM: modelo, tokens, costo y versión de prompt, sin el texto del informe.
  - Además deja `runs/<run_id>/resumen.json`, con la última etapa alcanzada por documento.
  - Los logs de consola usan `logging` con el mismo `run_id` y `doc_id`.
- **Código:**
  - una función hace una cosa y su nombre lo dice;
  - antes de escribir, se busca si ya existe;
  - un fallo se arregla en su causa;
  - sin parámetros, opciones ni ramas «por si acaso».
