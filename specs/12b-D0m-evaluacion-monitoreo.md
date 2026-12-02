# D0m · Ground truth y evaluación del monitoreo

- **Archivos:**
  - `backend/src/oversaight/monitoreo/evaluacion/` (subpaquete nuevo): `casos.py` (los casos y su ground truth),
    `corrida.py` (reusar o correr el monitoreo de la población), `juez.py` (juez LLM de las causas), `costos.py`
    (estimaciones antes de gastar) y `score.py` (métricas y reporte);
  - `backend/src/oversaight/monitoreo/recorrido.py` (la detección se separa del análisis, para correr primero la de
    todos los casos);
  - `backend/src/oversaight/monitoreo/prompt_juez.md` (prompt versionado del juez) y
    `backend/src/oversaight/monitoreo/GUIA_ALERTAS.md` (cómo se anotan `gt_alertas.csv` y `gt_causas.csv`);
  - `backend/src/oversaight/llm.py` (la configuración del juez y su modelo);
  - `config/sistema/agentes/juez_causas.yaml` y `config/sistema/precios.yaml` (el precio de
    `anthropic/claude-haiku-5.5`);
  - `backend/src/oversaight/cli.py` (el comando `evaluar-monitoreo`, y `evaluar` pasa a `evaluar-extractor`);
  - `backend/tests/test_repo_rules.py` (quién lee el ground truth);
  - tests unitarios y de funcionamiento, y los que hoy nombran `evaluar` (`backend/tests/funcionamiento/test_evaluar.py`,
    `backend/tests/gt_falso.py`, `backend/tests/unitarios/test_evaluacion.py`);
  - `SPECS.md`, `ARCHITECTURE.md`, `DISTANCIA.md`, `AGENTS.md`, `README.md`, `docs/particion.md`,
    `docs/abierto.md`, `CHANGELOG.md` y las specs pendientes que nombren el comando `evaluar` (decisión 13).
- **Depende de:** D0h y D0i (monitoreo y su JSON), D0e (`evaluacion/dataset.py`: cruce del ground truth con el
  catálogo por `sha256`), D0g (partición).
- **Va después de:** 12-D11. Escrita el 2026-11-29 como 03o; reordenada el 2026-12-01 antes de D12, que la
  extiende a los tipos de alerta nuevos. Las métricas salen de los JSON de `runs/`; la detección y la clave de reutilización
  leen la base (decisión 11). Los casos se cruzan con la tabla `catalogo` de D0l.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`). La carga inicial corre `monitorear --all` y sube la base entera, así que las ejecuciones del monitoreo llegan al servidor (Incongruencia 8).

*Aviso de D01b (2026-11-30):* `llm.py` ya tiene `ConfigCompletado` (proveedor de destino, `reasoning_effort`, semilla, reintentos propios y tope) y `cargar_config(nombre, tipo)` para cualquier modelo de configuración: `ConfigJuez` puede seguir ese camino. `LLMFalso` se mudó a `llm.py`. `evaluar` ahora también lee `completado/` y desglosa por método y origen: el renombre a `evaluar-extractor` lo conserva.

*Aviso de D02 (2026-12-01):* D02 se hace antes que esta spec. `evaluar` suma `evaluacion/etiquetas.jsonl` (el
veredicto por dato de `dev`, con su clave, sus señales y `cerrado_candidato`) y la sección «¿Las señales sirven?»
de `reporte.md`. Las leen D03 (su gate) y 10b · D13 (seguimiento): el renombre a `evaluar-extractor` las conserva
y actualiza el nombre del comando en esas specs.

## Objetivo

Medir la calidad del agente de monitoreo con su propio ground truth y su propio comando, separado de la
extracción. Para que no se confundan, `evaluar` pasa a llamarse `evaluar-extractor`.

- **Detección:** ¿el código alerta cuando la nota de emisor de largo plazo bajó, y solo entonces, y con los notches
  bien? La alerta esperada de cada caso la anota una persona en `gt_alertas.csv`.
- **Causas:** ¿las causas que acepta el control son las que da el informe? Las anota una persona desde el PDF en
  `gt_causas.csv`, y un juez LLM de otra empresa compara cada causa del agente con las anotadas.

Resultado esperado a primera vista: `oversaight evaluar-monitoreo` (por defecto sobre `test`) busca una corrida de
monitoreo de esa población con la configuración actual. Si no la encuentra, corre la detección de los 46 casos de
`test`, sin costo, muestra cuántas bajas detectó y el costo estimado del análisis, y pide confirmación. Después
estima el costo del juez, pide confirmación y deja `runs/<run_id>/evaluacion_monitoreo/reporte.md` con la confusión
de la detección, los aciertos de notches y la precisión y el recall de las causas.

## Revisión previa

Decisiones de la persona (2026-11-29, antes de escribir la spec):
1. **Casos: los 126 informes anotados.** Cada uno es el informe nuevo de un caso, y su anterior es el último del
   catálogo con el mismo CUIT y calificadora, por `report_date`, esté anotado o no. El 2026-11-29 son 126 casos (80
   `dev`, 46 `test`):
   - 74 con el anterior anotado (46 `dev`, 28 `test`);
   - 23 con el anterior sin anotar (15 `dev`, 8 `test`);
   - 29 sin anterior en el catálogo (19 `dev`, 10 `test`), cuya alerta esperada es «no» y el motivo esperado,
     `sin_anterior`.

   Ningún anterior es del holdout.
2. **La alerta esperada se anota, no se calcula** (`gt_alertas.csv`, Cambios 1). Así no depende de las escalas del
   sistema, que es lo que se mide. Las notas de los 74 casos con el anterior anotado pueden copiarse de
   `gt_ratings.csv`, que ya es anotación humana desde el PDF, y la persona las revisa. Los notches los anota la
   persona. Un test `corpus` comprueba que las dos anotaciones no se contradigan (Criterio 2).
3. **Tarea de la persona antes de medir:** anotar en `gt_alertas.csv` los 23 casos cuyo anterior no está anotado,
   leyendo en el PDF del anterior su nota de emisor de largo plazo, y las causas de cada baja en `gt_causas.csv`. Lo
   que falte anotar no se puntúa: el reporte lo lista como `sin_anotar` (Cambios 6).
4. **Un solo comando: `oversaight evaluar-monitoreo [--split dev|test]`, por defecto `test`.** Reutiliza la corrida
   de monitoreo de esa población si ya existe con la misma configuración. Si no, la corre (Cambios 3) y después la
   mide. `evaluar-monitoreo` admite únicamente `dev` y `test`. El comando operativo `monitorear --doc`
   conserva la visibilidad de D0l según el entorno.
5. **`evaluar` pasa a `evaluar-extractor`.** Es el mismo comando con otro nombre, sin alias del viejo, y la
   documentación y las specs pendientes se actualizan.
6. **Estimar y confirmar antes de gastar:** antes del análisis del monitoreo y antes del juez (Cambios 4 y 5).
7. **Juez de un modelo distinto del que monitorea**, para que el modelo no se califique a sí mismo, y barato:
   `anthropic/claude-haiku-5.5` por OpenRouter. Es de otra empresa que el monitor (`openai/gpt-6-luna`), cuesta lo
   mismo (0,10 / 0,50 USD por millón de tokens de entrada / salida, según `https://openrouter.ai/api/v1/models` el
   2026-11-29) y admite salida estructurada. No admite `seed`. También se miraron
   `deepseek/deepseek-v4.1-flash-1017` (0,15 / 0,60, con `seed`), `qwen/qwen3.8-flash` (0,15 / 0,47, con `seed`) y
   `google/gemini-3.5-flash-lite` (0,30 / 2,50).
8. **Cuándo se llama al juez:** solo en un verdadero positivo (el sistema alertó y el ground truth tiene la baja)
   que tenga causas anotadas.
   - Con causas aceptadas, el juez las compara con las anotadas.
   - Sin causas aceptadas pero con causas descartadas por el control, el juez compara las descartadas. El reporte
     cuenta aparte las «causas correctas rechazadas por el control», que no suman a la precisión ni al recall.
   - Sin ninguna de las dos, no hay llamada: el recall es 0.
   - Una baja marcada en el ground truth como «el informe no da causas» (`causas = ninguna`) no lleva juez: el agente
     acierta si no dejó causas aceptadas, y cada causa aceptada cuenta como error.
   - Tampoco hay juez sin alerta ni en un falso positivo, cuyas causas no se puntúan porque ya cuentan como error de
     detección.
9. **Sobre `test`, todas las métricas agregadas; el detalle por caso, solo en `dev`.** El reporte de `test` trae la
   confusión, los notches, las causas, el desglose por motivo y los costos, pero no la lista de casos con sus
   `doc_id`, causas y citas. Así se respeta `docs/particion.md`: del benchmark se mira el número, y los errores se
   estudian en `dev` para no ajustar el agente mirando `test`.
10. **Pocos positivos: alcanza para empezar.** `gt_eventos.csv` tiene 8 bajas `EMISOR_LP` entre `dev` y `test`. Las
    subas y los casos sin cambio son los negativos. El reporte aclara que, con tan pocos positivos, el número
    muestra tendencias.

Decisiones de la revisión del PR #27 (2026-11-30; ya decididas, se implementan así):

11. **La clave de reutilización incluye lo que lee la detección** (reemplaza la Incongruencia 4). La detección
    depende de más que `monitoreo.yaml`, el prompt y las skills: de los perfiles y las escalas
    (`recorrido.py` llama a `detectar(…, perfiles.cargar(), escalas.cargar())`), del código de `deteccion.py`, de
    las notas extraídas y de las decisiones humanas (`leer.notas` lee `v_nota_vigente`). Una corrida se reutiliza
    solo si coinciden, además:
    - el `informe.run_id` de cada caso y de su anterior (cambia con cada `extraer`);
    - un hash de `config/sistema/escalas.yaml` y de `config/sistema/perfiles/`;
    - una versión de la detección (constante en `deteccion.py`, que se sube al cambiarla);
    - la última `decision.id` de la base.

    `informe.config_hash` no sirve: es el de Docling y `VERSION_INGESTA`, no el de las reglas. `casos.json` guarda
    todo esto y las versiones del prompt y de las skills, porque el JSON de un caso sin alerta trae `versiones={}`.
12. **`anterior_distinto` solo cuando los dos anteriores existen y son distintos** (corrige la Incongruencia 3).
    Si el sistema no encuentra anterior (`previos` vacío: `sin_anterior`, `sin_calificadora` o `sin_fecha`) y el caso
    tiene uno, es un error de detección: falso negativo si había baja, error de motivo si no. Si el sistema
    encuentra un anterior en un caso sin anterior, es un error de motivo. Ninguno de los dos se saca de la
    confusión. La premisa de los 405 FIX era falsa: con `fecha_no_coincide`, la base guarda la fecha del `doc_id`
    (`base/escribir.py`), igual al `report_date`. La diferencia sale de la `calificadora`, que en la base viene de
    la extracción y no del catálogo, o de un anterior del catálogo que no está extraído (el sistema toma uno más
    viejo).
13. **Renombrar `evaluar` con una lista cerrada, no con el test** (corrige la Incongruencia 6).
    `test_subcomandos_de_la_documentacion_existen` solo mira los archivos de `DOCS` y solo detecta
    `oversaight <sub>`: no ve un `` `evaluar` `` suelto ni `DISTANCIA.md`, `docs/particion.md`, `CHANGELOG.md` o
    `specs/`. Las menciones del comando en `main` el 2026-11-30: `AGENTS.md` (Estado y Reglas), `ARCHITECTURE.md`,
    `SPECS.md` (evaluación y monitoreo), `DISTANCIA.md`, `docs/particion.md`, `docs/abierto.md`, `CHANGELOG.md`,
    `reports/experimentos/exp-004b_completado-llm/README.md`, el docstring y el comando de `cli.py`, y en
    los tests `gt_falso.py`, `test_evaluar.py` y `test_evaluacion.py`. Quedan como están la función
    `evaluacion.evaluar` del paquete, el verbo «evaluar» y `oversaight-exp`. La Verificación suma un `git grep`
    (03l y 04 · D01b están cerradas y sus specs ya no existen).

Incongruencias a revisar:
1. **Quién lee el ground truth.** `test_repo_rules.py::test_quien_lee_el_ground_truth` permite solo la subcarpeta
   `evaluacion` del sistema (mira `parts[0]`). Hay que sumar `monitoreo/evaluacion` como ruta permitida, sin abrir
   el resto de `monitoreo/`. Los casos los arma `monitoreo/evaluacion/casos.py`: ni `cli.py` ni `recorrido.py` leen
   el ground truth.
2. **`ConfigAgente` es del monitor.** Exige `seed: int`, `previos`, `max_pasos` y `reintentos_control`, y
   `llm.modelo` siempre manda `seed`. El juez necesita su propia configuración (`ConfigJuez`: `proveedor`,
   `modelo`, `temperatura` y `seed` opcional), y `seed` no se manda si es `null`. Hay que consultar la documentación
   vigente de OpenRouter para saber si un modelo de Anthropic que recibe `seed` lo ignora o falla.
3. **Anterior del caso y anterior del sistema.** El caso se arma con el `report_date` del catálogo, y la detección
   busca el anterior en la tabla `informe` por CUIT, calificadora extraída y `fecha_publicacion`. Si los dos existen
   y el que usó el sistema (`previos[0].doc_id` del JSON) no es el del caso, el caso es `anterior_distinto`: se
   cuenta aparte y no se puntúa. Si falta uno de los dos, se puntúa (decisión 12).
4. **Qué es «la misma corrida».** Una corrida se reutiliza solo si es de la misma partición, con los mismos
   `doc_id`, la misma configuración del monitor (`monitoreo.yaml` entero), las mismas versiones del prompt y de
   las skills y el mismo estado de lo que lee la detección (decisión 11), y si tiene un JSON por caso con el
   análisis completo. Si no, se corre de nuevo. Una corrida en la que la persona dijo «no» al análisis no se
   reutiliza para las causas.
5. **Estimar el costo del análisis.** El historial son los eventos `llm` (`costo_usd`) de las corridas de
   `monitoreo` en `runs/`. Una corrida vieja puede ser de otro modelo: solo cuentan los eventos del mismo `modelo`
   que la configuración actual.
6. **Renombrar `evaluar`.** La lista de archivos es la de la decisión 13. El `CHANGELOG.md` de la raíz edita la
   entrada del tema, y las filas cerradas de `specs/CHANGELOG.md` son historia y no se tocan. `test_docs.py` no
   alcanza para comprobarlo: lo comprueba el `git grep` de la Verificación.
7. **Revisar antes del plan: el holdout en los previos.** Desde D0l, `extraer --all` recorre las cuatro
   particiones. Fuera de producción, `leer.informes_previos` excluye el holdout antes de elegir los previos
   de la detección y las herramientas del analista. En producción se usa el historial completo. La evaluación
   debe decidir cómo puntuar una ejecución de producción que ya usó un previo del holdout. Comprobarlo con
   un previo de fixture y revisar la entrada «Revisión del PR #14» de `docs/abierto.md` sobre decisiones
   humanas y vigencia del informe.
8. **Revisar antes del plan: cómo llegan las ejecuciones del monitoreo a la base del servidor.** Esta spec mide
   desde los JSON de `runs/` locales y no lo necesita. Pero la web del servidor no muestra ninguna ejecución:
   `tareas` no corre `monitorear` (llama al LLM) y los `runs/` locales no llegan al servidor (`cargar --run` los
   cargaría, pero solo en la base de quien los tiene). Que los casos que se corran acá se vean en la web depende de
   la entrada de `docs/abierto.md` sobre las ejecuciones en el servidor. No se resuelve en esta spec,
   pero conviene confirmar antes del plan que no cambia nada de lo que guarda `casos.json` ni de la escritura en la
   base de `recorrido.guardar`.

## Cambios

1. **Ground truth** (`data/monitoreo/ground_truth/`, local y fuera de git, como el resto de `data/`; guía en
   `monitoreo/GUIA_ALERTAS.md`):
   - `gt_alertas.csv`: una fila por caso y ámbito de moneda, con `doc_id`, `doc_id_anterior` (vacío si no hay),
     `ambito_moneda`, `nota_anterior`, `nota_nueva`, `pagina` y `cita` de cada nota, `notches` (positivo = baja;
     vacío si no hay par) y `causas` (`anotadas` o `ninguna`, solo en las bajas). La alerta del caso es «sí» si
     algún ámbito tiene notches mayores que 0.
   - `gt_causas.csv`: una fila por causa de una baja con `causas = anotadas`, con `doc_id`, `causa_id`, `enunciado`,
     `doc_id_fuente`, `pagina` y `cita`. Se anota desde el PDF del informe nuevo y de sus previos, sin partir de la
     salida del sistema ni de un LLM, con las causas que la calificadora presenta como motivo de la baja.
2. **Casos** (`monitoreo/evaluacion/casos.py`): con `evaluacion/dataset.py` (cruce por `sha256` y partición), un
   `Caso` por informe anotado (decisión 1), con su anterior del catálogo y, si está anotado, su alerta esperada, sus
   notches por ámbito y sus causas. Un caso sin filas en `gt_alertas.csv` es `sin_anotar`, y una baja con
   `causas = anotadas` y sin filas en `gt_causas.csv` es `sin_causas_anotadas`. Ningún informe del holdout entra.
3. **Corrida** (`monitoreo/evaluacion/corrida.py` y `recorrido.py`):
   - el recorrido se parte en `detectar_caso` (la detección y su evento) y `analizar_caso` (análisis, JSON y trazas
     de un caso con downgrade). `ejecutar`, el de `monitorear --doc`, sigue haciendo las dos cosas seguidas;
   - `evaluar-monitoreo` busca en `runs/` la corrida de monitoreo de la población (Incongruencia 4). Cada corrida de
     casos deja `casos.json` con la partición, los `doc_id`, la configuración, las versiones, el estado de lo que
     lee la detección (decisión 11) y si el análisis se completó;
   - si no hay una reutilizable, corre en una sola corrida nueva la detección de todos los casos. Un informe que no
     está en la base deja el evento `sin_extraer` y la corrida sigue, y los casos sin alerta escriben su JSON, como
     hoy. Después vienen la estimación y la confirmación (Cambios 4) y, con un «sí», el análisis de cada caso con
     downgrade. Con un «no», no se crea el modelo y la evaluación mide solo la detección.
4. **Estimación del análisis** (`costos.py`): muestra N (los casos con downgrade; con su `doc_id` solo en `dev`) y
   el costo estimado: N × el costo medio de una ejecución con alerta. Ese costo es la suma de `costo_usd` de sus
   eventos `llm`, en las corridas con el mismo `modelo` (Incongruencia 5). Sin historial, o si a alguna llamada le
   falta el costo, muestra el tope de llamadas (N × `max_pasos`) y que el costo no se puede estimar: no inventa una
   cifra. Después, `typer.confirm`. Con N = 0 no pregunta. Fuera de una terminal interactiva, `typer.confirm`
   aborta, y no hay opción para saltear la pregunta.
5. **Juez** (`juez.py`, `prompt_juez.md`, `config/sistema/agentes/juez_causas.yaml`; decisión 8):
   - una llamada por caso, con las causas anotadas (`causa_id`, `enunciado`, `cita`) y las del agente (aceptadas
     o, si no hay, descartadas; con `enunciado` y `cita`);
   - responde con salida estructurada: por cada causa del agente, el `causa_id` que le corresponde o `null`, y una
     justificación breve. Una respuesta inválida, o con un `causa_id` que no existe, deja el caso como
     `error_juez`, que no cuenta como acierto ni como fallo y se cuenta aparte;
   - configuración: `openrouter`, `anthropic/claude-haiku-5.5`, temperatura 0 y `seed: null` (Incongruencia 2).
     El modelo lo arma `llm.py`, con la clave solo del entorno;
   - cada llamada deja un evento `llm_juez` con los mismos campos numéricos que el evento `llm`;
   - antes de llamar, cuenta las llamadas y estima los tokens por la longitud del texto (prompt y causas, con
     caracteres / 4), con el precio de `precios.yaml`. Muestra la cifra y pide `typer.confirm`. Con 0 llamadas no
     pregunta, y con un «no» se mide solo la detección.
6. **Métricas** (`score.py`), en `runs/<run_id>/evaluacion_monitoreo/`, con `resultado.json` y `reporte.md`:
   - **Detección:** verdaderos y falsos positivos y negativos de `alerta`, precisión y recall, aciertos de notches
     en los verdaderos positivos (por ámbito) y aciertos de motivo en los casos sin anterior. Los errores van
     desglosados por el `motivo` del sistema. Se cuentan aparte `anterior_distinto` (solo con los dos anteriores
     presentes; decisión 12), `sin_extraer` y `sin_anotar`.
   - **Causas** (verdaderos positivos con causas anotadas): precisión (causas aceptadas emparejadas / causas
     aceptadas) y recall (causas anotadas con al menos una aceptada emparejada / causas anotadas). Además, los
     aciertos de las bajas con `causas = ninguna`, las causas correctas rechazadas por el control,
     `sin_causas_anotadas` y `error_juez`.
   - **Costo:** el del agente (eventos `llm`) y el del juez (`llm_juez`), por separado.
   - **Detalle:** en `dev`, la lista de casos con sus errores y las decisiones del juez; en `test`, solo las
     métricas agregadas (decisión 9).
7. **`evaluar-extractor`:** el comando `evaluar` cambia de nombre en `cli.py`, sin otro cambio de comportamiento.
8. **Regla del repo:** `test_quien_lee_el_ground_truth` permite en el sistema `evaluacion` y `monitoreo/evaluacion`,
   y nada más (Incongruencia 1).
9. **Documentación:**
   - `SPECS.md`: en la sección del monitoreo, la evaluación y el juez, y sale «un ground truth» de «Fuera del MVP».
     En la de la evaluación, el nombre nuevo;
   - `ARCHITECTURE.md`: el subpaquete y quién lee el ground truth;
   - `DISTANCIA.md`: la fila de alertas;
   - `AGENTS.md`: `evaluar-extractor` y `evaluar-monitoreo` en «Estado» y en los comandos que corre la persona,
     reemplazando texto para no pasar de 100 líneas;
   - `README.md`: `data/monitoreo/ground_truth/`;
   - `docs/particion.md`, `docs/abierto.md`, `CHANGELOG.md` y las specs pendientes (Incongruencia 6).

## Criterios de aceptación

1. `casos.py`, sobre un ground truth y un catálogo de fixture, da un caso por informe anotado con el anterior del
   catálogo (anotado o no), sin anterior cuando no hay, y ningún caso ni anterior del holdout. Un caso sin filas en
   `gt_alertas.csv` es `sin_anotar`.
2. La alerta y los notches esperados salen de `gt_alertas.csv` por ámbito: una baja de A+ a A con notches 1 da
   alerta, y un par sin cambio, no. Con un test `corpus`, en los casos con el anterior anotado, las notas de
   `gt_alertas.csv` coinciden con las `EMISOR_LP` de `gt_ratings.csv` y las bajas, con las filas
   `rating_change` / `EMISOR_LP` / `baja` de `gt_eventos.csv`. El mensaje nombra el caso que no coincide.
3. Sobre JSON de fixture, `score.py` da la confusión, la precisión, el recall, los aciertos de notches y los de
   motivo esperados. Un caso con otro anterior es `anterior_distinto` y uno sin JSON es `sin_extraer`: ninguno de
   los dos entra en la confusión. Un caso con anterior y una baja en el ground truth, en el que el sistema no
   encontró anterior, es un falso negativo; un caso sin anterior en el que el sistema encontró uno es un error de
   motivo.
4. Con un LLM falso, el juez recibe las causas anotadas y las aceptadas, y su respuesta da la precisión y el recall
   esperados. Sin aceptadas, recibe las descartadas, y su respuesta suma a «correctas rechazadas por el control».
   Una respuesta inválida o con un `causa_id` inexistente queda como `error_juez`.
5. El juez no se llama sin alerta, en un falso positivo, en una baja con `causas = ninguna` ni en un verdadero
   positivo sin causas aceptadas ni descartadas: el LLM falso registra cero llamadas en esos casos. Con
   `causas = ninguna`, cero causas aceptadas es acierto.
6. `evaluar-monitoreo` reutiliza una corrida de la misma población y configuración sin crear el modelo del monitor.
   Con otra versión del prompt, otro modelo u otro conjunto de `doc_id`, corre una nueva. También corre una nueva
   si cambió el `run_id` de extracción de un caso o de su anterior, `escalas.yaml`, un perfil, la versión de la
   detección o la última decisión de la base.
7. En una corrida nueva, la detección de todos los casos va antes del análisis. Con N > 0 se muestran N y la
   estimación, y con un «no» no se crea el modelo y se mide solo la detección. Sin historial se muestran el tope de
   llamadas y que el costo no se puede estimar. Con N = 0 no se pregunta.
8. Antes del juez se muestran la estimación y la confirmación, y con un «no» se mide solo la detección. Con 0
   llamadas no se pregunta.
9. `evaluar-monitoreo` corre por defecto sobre `test`, acepta `--split dev` y excluye los grupos
   `holdout` y `produccion` en ambos entornos.
10. Sobre `test`, `reporte.md` y `resultado.json` traen todas las métricas agregadas y ningún `doc_id`, causa ni
    cita. Sobre `dev`, traen la lista de casos.
11. `oversaight evaluar-extractor --run <run_id>` hace lo que hacía `evaluar`, y `evaluar` ya no existe.
12. La regla del repo falla si un archivo del sistema fuera de `evaluacion/` y `monitoreo/evaluacion/` menciona
    `ground_truth`.
13. Funcionamiento: sobre una base y un ground truth de fixture, con LLM falsos para el monitor y para el juez, y las
    confirmaciones respondidas «sí», `evaluar-monitoreo --split dev` corre el monitoreo y llega al reporte con las
    métricas de detección y de causas esperadas. Una segunda ejecución reutiliza la corrida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
git grep -n -E '`evaluar`|oversaight evaluar([^-]|$)|\["evaluar"' -- . ':!specs/CHANGELOG.md' ':!specs/12b-D0m-evaluacion-monitoreo.md' ':!backend/experimentos'
```

El `git grep` no devuelve nada (decisión 13). El 2026-11-30, sobre `main` (sin las specs de este PR), devuelve 23 líneas.

Antes de los comandos de la persona: `gt_alertas.csv` y `gt_causas.csv` anotados (decisión 3).

Comandos de la persona (llaman al LLM y piden confirmación):

```powershell
uv run oversaight evaluar-monitoreo --split dev
uv run oversaight evaluar-monitoreo
```

Salida esperada: la primera ejecución sobre `dev` corre la detección de los 80 casos y muestra las bajas detectadas
y la estimación antes de llamar al LLM. Después, la estimación del juez y `reporte.md` con la detección, los notches
y las causas. Repetirla sin cambios reutiliza la corrida. La segunda (sobre `test`) da solo las métricas agregadas.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en:
- que solo `evaluacion/` y `monitoreo/evaluacion/` lean el ground truth;
- que de `test` no salgan `doc_id`, causas ni citas;
- que ningún camino llame al LLM sin pasar por la confirmación, y que el juez no se llame cuando no hay causas que
  evaluar;
- que no quede ninguna mención de `evaluar` con el nombre viejo;
- que la clave de reutilización cambie con cada cosa que lee la detección (decisión 11);
- que ningún error de detección quede escondido en `anterior_distinto` (decisión 12).

## Fuera de alcance

- Otros disparadores del monitoreo (perspectiva, Rating Watch, retiro, ratios).
- Guardar la evaluación en la base (03l guarda las ejecuciones, no su evaluación).
- Llevar las ejecuciones del monitoreo a la base del servidor (Incongruencia 8, `docs/abierto.md`).
- Casos fuera de los 126 anotados.
- Anotar `gt_alertas.csv` y `gt_causas.csv`: lo hace la persona desde el PDF, fuera de la implementación.
- Renombrar el paquete `evaluacion/` del extractor: cambia solo el nombre del comando.
- El paquete de experimentos.
