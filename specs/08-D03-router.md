# D03 · Router y autonomía por grupo

- **Archivos:** `backend/src/oversaight/router.py`, `backend/src/oversaight/base/escribir.py`,
  `config/sistema/autonomia.yaml` (nuevo: modo, versión y umbrales de cada grupo), las listas de códigos en
  `config/`, el reporte de estado por grupo (dónde, en la revisión previa), `deploy/rutas-*.txt` si el router cambia
  lo que se escribe en la base, tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D02 (incidencias, señales, `cerrado_candidato` y puntaje), D01b y D04 (marcas de resultado,
  lecturas y versión de la corrida), D06 (tabla `decision`).
- **Va después de:** 07-D02.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01b (2026-11-30):* el grupo sale de `propuesta_llm`: origen del pedido (`null` o `incidencia`), tipo, campo y marca de cada pedido, y la versión (modelo, destino, esfuerzo, semilla, lecturas y prompt) para comparar con la de la calibración; `runs/<run_id>/meta.json` de `completar` trae además el hash de cada perfil. Todo lo del LLM entra `pendiente`: el estado lo pone esta spec.

*Aviso de D01b, atributos sin aplicar (2026-11-30):* el LLM propone la acción, la perspectiva y la nota anterior que faltan en las notas que las reglas leyeron sin incidencia, pero no se aplican: el estado de revisión es uno por nota y aplicarlas mandaría la nota aprobada a `pendiente` (fuera del registro final y del monitoreo). Quedan en `propuesta_llm` (tipo `atributos`, marca `llm_propuesta_verificada`, con cita). Revisar acá cómo entran: aprobarlas por grupo sin tocar el estado de la nota, un estado por campo, u otra salida. Lo mismo vale para el emisor y la fecha propuestos sobre un informe aprobado.
- `evaluar` las mide como si se aplicaran (tabla «Atributos que el LLM verificó sobre una nota sin incidencia»,
  con la cifra en la ficha EXP-004b): la acción es la variable más floja de las reglas (recall 4,2 % en `dev`) y
  el LLM propuso una en 723 notas de FIX. Pedirlas es un 25 % del costo de cada corrida.
- **Moody's:** sus 503 pedidos de atributos en `dev` dieron `null_confirmado`. La acción de Moody's suele estar
  en un párrafo de los fundamentos («…sube las calificaciones… a AAA.ar… desde…»), fuera de `calificaciones`,
  que es el fragmento del pedido: esas ausencias pueden ser falsas. No las tomes como ausencias confirmadas
  para la muestra al azar hasta revisarlas.

*Aviso de D02 (2026-12-01):* las señales de confianza, `cerrado_candidato`, lo que le faltó para serlo y el
puntaje quedan fuera del contrato: en `runs/<run_id>/confianza/<doc_id>.json` y en `pendiente` (migración
`0010`: `confianza`, `cerrado_candidato` y `puntaje`). Los «indicadores sin etiquetas» (lecturas no unánimes,
desacuerdo entre reglas y LLM, % de candidatos) se cuentan de ese archivo. `revision.senales` sigue con
incidencias y marcas. `evaluar` ya trae, solo de `dev`, la tabla «¿Las señales sirven?» por grupo (candidatos,
cuántos bien y cobertura). La decisión 6 (dónde vive el reporte de estado por grupo) puede apuntar a 10b · D13
(seguimiento en el tiempo, con su página en Streamlit).
- **Desarrollo y producción (decisión de la persona):** el ground truth sirve solo mientras se desarrolla: para
  la calibración inicial y para recalibrar tras un cambio de versión. En producción, las alarmas verdaderas son
  los indicadores sin etiquetas y la auditoría al azar y a ciegas de esta spec. Las correcciones de `duda_router`
  van al reporte y no al gate. Lo explica el mapa de alarmas de D02.
- **Documento de métricas:** D02 crea `docs/metricas.md`. Al cerrar, esta spec actualiza ahí el gate
  (cobertura, riesgo y cota), los indicadores con sus bandas y la auditoría.

*Aviso de D07a (2026-11-26):* hoy `base/escribir.py` reparte sin router: lo que no tiene `revision.estado = pendiente`, de un informe aprobado, va al registro final (`hecho`, `nota`, `factor`) y lo demás a `pendiente`. El router reemplaza ese criterio en ese módulo. Guardar sus decisiones pide una migración nueva.

*Decisiones de la revisión de confianza (2026-11-27 y 2026-11-30):* la persona pasó de «lo del LLM nunca se
aprueba solo» a **autonomía ganada por grupo**, la «revisión por excepción» del diseño (3.1). Ya están en el
Objetivo, los Cambios y los Criterios:
- **grupo:** calificadora × tipo de dato × origen del pedido. Por ejemplo, «FIX · métrica · `null`», «Moody's ·
  nota · incidencia» y «FIX · factor»;
- **gate:** un grupo queda habilitado para pasar de `calibration` a `autonomous` cuando la cota superior unilateral
  al 95 % del error de sus «cerrados candidatos» (D02) queda en **2 % o menos, con al menos 150 casos**. Con 150
  casos sin error, la cota es 2 %; con 1 error en 300, ≈ 1,6 %. El pase lo confirma la persona: queda escrito en
  `config/sistema/autonomia.yaml`;
- **calibración inicial con el ground truth de `dev`** (etiquetas de `evaluar`, D02). De `test` se mira solo el
  número de `evaluar`, como confirmación. En producción, las decisiones de D06 recalibran (ver la incongruencia 5);
- **auditoría al azar y a ciegas:** el 5 % de lo que un grupo en `autonomous` cierra solo y el 10 % de los
  `null_confirmado` van a revisión. Quien revisa no sabe que el dato fue aprobado solo (D05, decisión 8);
- **degradación:** un grupo vuelve solo a `calibration` si la cota sobre su ventana de auditorías supera el 2 % (se
  evalúa recién con la ventana llena), si salta un indicador sin etiquetas o si cambia su versión (abajo).

## Objetivo

Decidir por código, para cada dato, si se **aprueba**, va a **revisión** o se **bloquea**, con su **motivo**. La
decisión sale de las incidencias que bloquean, de las marcas de resultado de D01b y D04, de `cerrado_candidato`
(D02) y del **modo de su grupo**.

**Cómo se dispara la revisión humana:** el router reemplaza el criterio de hoy en `base/escribir.py` (lo que no está
`pendiente`, de un informe aprobado, va al registro final; lo demás, a la tabla `pendiente`). Lo que el router manda
a revisión se escribe en `pendiente`, y la interfaz web lo muestra sola, porque su bandeja lee `v_pendiente_estado`:
la web no cambia. Lo que se aprueba va al registro final.

**Datos del LLM**, por grupo (calificadora × tipo de dato × origen del pedido), con dos modos:

| Modo del grupo | Qué se aprueba solo | Para qué |
|---|---|---|
| `calibration` | Nada: los cerrados candidatos van a revisión, marcados | Medir el error de los candidatos del grupo |
| `autonomous` | Los cerrados candidatos, con auditoría al azar del 5 % | Operación normal |

- `llm_agotado`: siempre a revisión, en cualquier modo;
- `null_confirmado`: queda `null`. El 10 % va a revisión al azar, con una fila `null` en `pendiente` (D05, decisión
  7); el resto queda `null` sin fila en staging, con su marca en la salida de la corrida;
- `llm_propuesta_verificada`: se aprueba solo si es `cerrado_candidato`, su grupo está en `autonomous` y la versión
  con que se calibró el grupo es la vigente. Si no, va a revisión.

**Datos de regla:** no tienen grupo. Sin incidencias, se aprueban como hoy; con incidencia, van al respaldo (D01b) y
después siguen la regla de los datos del LLM. El modo `supervised` del diseño («reglas inequívocas») queda como una
regla aparte para los datos de regla (incongruencia 3).

Lo que bloquea se bloquea en cualquier modo. **El LLM nunca decide:** decide esta regla, con lo que Python calculó.

**Motivo de llegada a revisión**, uno por dato, que D05 guarda: `duda_router` (no es candidato o tiene una
incidencia), `candidato_en_calibracion`, `auditoria_azar`, `muestra_null` o `llm_agotado`. Las decisiones de una
persona solo miden el error si estos orígenes no se mezclan en las cuentas: el error de un grupo se mide con
`candidato_en_calibracion` y `auditoria_azar`, nunca con `duda_router`.

**Versión de un grupo:** el modelo pedido, el modelo que respondió (`llm.respondio`), la versión del prompt y el
hash del perfil de la calificadora con que se calibró (los perfiles no tienen campo de versión; D01b registra el
hash en la corrida). Si alguna cambia, el grupo vuelve a `calibration`, y se recalibra corriendo `evaluar` sobre
`dev` con la versión nueva antes de esperar a D06.

**Dónde vive el modo:** el pase a `autonomous`, que confirma la persona, queda en `config/sistema/autonomia.yaml`
(versionado). La vuelta automática a `calibration` no puede reescribir `config/` (en el servidor, el deploy hace
`pull`): queda en la base o en el log de la corrida, y manda sobre el archivo hasta que la persona lo revise.

**Indicadores sin etiquetas** por grupo y por tanda, comparados con la línea de base de su calibración:
- % de datos que llegan `null` o con incidencia;
- % de cerrados candidatos;
- % de desacuerdo entre reglas y LLM, y de lecturas no unánimes;
- % `llm_agotado`.

Uno que se sale de su banda devuelve el grupo a `calibration` y deja el motivo. Aparte, con etiquetas: el % de
correcciones en D06 sobre lo que llega por `duda_router` se muestra en el reporte, pero no entra al gate. Ejemplo: FIX cambia el diseño del
«Resumen Financiero» y las reglas pasan de dejar `null` el 5 % de las métricas al 25 %: se ve en la primera tanda,
sin esperar meses de auditoría.

*Aviso de D01 (2026-11-26):* un dato de regla con una incidencia (le falta el cierre, la escala, el instrumento…)
llega con `revision.estado = "pendiente"` y el motivo en `revision.senales`; uno con solo la convención del perfil
llega `automatico`, con la señal `periodo_por_convencion` a la vista. Hay que decidir qué hace cada modo con los
dos. La persona decidió que lo pendiente espera en staging (D05) y la base guarda solo lo aprobado.

Resultado esperado a primera vista:
- con «FIX · métrica · `null`» en `calibration`, un cerrado candidato va a revisión con `candidato_en_calibracion`;
- con el mismo grupo en `autonomous`, se aprueba, salvo el 5 % que va con `auditoria_azar`;
- uno con una cita que no está en el documento se bloquea;
- el reporte de estado muestra, por grupo, su modo, n, errores, cota e indicadores.

## Revisión previa

Sección del diseño: 5.3 y 5.5. Qué consultar en experimentos: `router.py` y `validation.py`.

Fuentes (revisión de confianza, 2026-11-27 y 2026-11-30):
- **El nombre de la idea:** predicción selectiva o clasificación con opción de rechazo, que se mide con cobertura
  (qué parte cierra solo) y riesgo (qué parte de lo cerrado está mal): Geifman y El-Yaniv (2017),
  https://arxiv.org/abs/1705.08500. Cuando el rechazo va a una persona, *learning to defer*: Madras, Pitassi y Zemel
  (NeurIPS 2018, https://papers.nips.cc/paper/2018/hash/09d37c08f7b129e96277388757530c72-Abstract.html); Mozannar y
  Sontag (ICML 2020, https://arxiv.org/abs/2006.01862).
- **Un puesto de control separado del extractor:** Anthropic distingue *routing* de *gate*, un chequeo
  programático entre pasos (https://www.anthropic.com/engineering/building-effective-agents); OWASP LLM05:2025 pide
  tratar la salida del modelo con confianza cero
  (https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/).
- **No hay umbral universal, y la calibración caduca:** Azure Content Understanding (blog de octubre de 2026; el
  día no se confirmó en la lectura) dice que el resultado «no salió de un único umbral mágico», que el puntaje no es
  portable entre documentos, analizadores o versiones de modelo, y que hay que calibrar con documentos de producción
  verificados por personas, validar con documentos apartados (el paralelo de `test`) y revalidar cuando cambian el
  esquema, la configuración, las fuentes o el LLM. Informan 41 % menos de valores a revisión dirigida atrapando más
  del 80 % de los errores conocidos, y aclaran que eso no es 41 % menos de tiempo de personal (traducciones propias;
  https://devblogs.microsoft.com/foundry/content-understanding-confidence-grounding-hitl/). AWS: umbral global más
  umbral por campo, un puntaje inválido se lee como 0 y va a revisión, y «comprobá cuántos valores que sabés que
  están mal quedan debajo de un umbral candidato» con tus documentos
  (https://aws-solutions-library-samples.github.io/accelerated-intelligent-document-processing-on-aws/human-review).
  AWS A2I tenía una condición de muestreo al azar para revisión (`Sampling`; ya no acepta clientes nuevos,
  https://docs.aws.amazon.com/sagemaker/latest/dg/a2i-json-humantaskactivationconditions-textract-example.html).
  Salvo esa, no se encontró ningún producto que publique cómo audita al azar lo que aprobó solo: el 5 % y el 10 % son
  diseño propio.
- **Etiquetas de producción.** En producción, el ground truth no desaparece: lo va produciendo la revisión (síntesis
  propia). Las fuentes lo dicen para calibrar **jueces LLM** contra personas, y aplicarlo al router es una
  extrapolación:
  - Anthropic, «Demystifying evals for AI agents» (2026-01-09): los juicios humanos son la referencia, y «20-50 simple
    tasks drawn from real failures is a great start»
    (https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents);
  - OpenAI, «Evaluation best practices»: el antipatrón es no calibrar las métricas automáticas contra personas
    (https://developers.openai.com/api/docs/guides/evaluation-best-practices);
  - la rúbrica de qué es un error se ajusta mirando casos (Shankar et al., 2024, https://arxiv.org/abs/2404.12272);
  - cada corrección se convierte en un caso de regresión (diseño 5.4, punto 4; applied-llms.org,
    https://applied-llms.org/).
- **Trampas de las etiquetas:**
  - sesgo de selección: si solo se revisa lo dudoso, nunca se ven los errores de lo aprobado (EXP-003: 298
    aprobados con error, vistos solo por el ground truth). Por eso la auditoría es al azar y a ciegas;
  - lo que queda `null` también es una población que nadie mira: se muestrea;
  - la persona se ancla en la propuesta y también se equivoca: medir el acuerdo entre dos revisores («Abierto» de
    `docs/memoria.md`), porque si es bajo las cotas quedan optimistas.
- **Estadística del gate:** se decide con la **cota superior unilateral al 95 %**, no con la tasa observada.
  - Regla del tres: con `n` casos sin error, la cota es ≈ `3 / n` (150 → 2 %; 300 → 1 %).
  - En 300 casos: 0 errores → ≈ 1,0 %; 1 → ≈ 1,6 %; 2 → ≈ 2,1 %; 5 → ≈ 3,5 % (aunque la tasa observada sea 1,7 %).
  - Los tamaños son **por grupo**: unos cientos en total, repartidos entre muchos grupos, dan cotas muy anchas.
  - Para estimar una tasa de ~3 % con ±2 puntos a dos colas hacen falta ≈ 280 casos.
  - **Consecuencia de la ventana de 150 auditorías:** un solo error en la ventana da una cota de ≈ 3,2 %, que pasa el
    2 %. En la práctica, cualquier error auditado devuelve el grupo a `calibration`. Y 150 auditorías al 5 % piden
    unos 3.000 datos cerrados solos: la auditoría es lenta, por eso existen los indicadores sin etiquetas.
  - Mejora posterior: *prediction-powered inference*, que combina la muestra revisada con el resto (Angelopoulos
    et al., 2023, https://arxiv.org/abs/2301.09633).
- **Calibrar por grupo, no global:** Azure prioriza la revisión dirigida donde hay una calibración válida para ese
  tipo de documento y configuración, y el resto sigue en la revisión estándar
  (https://learn.microsoft.com/en-us/azure/ai-services/content-understanding/document/analyzer-improvement;
  umbrales por criticidad del campo, ilustrativos:
  https://learn.microsoft.com/en-us/azure/ai-services/content-understanding/concepts/best-practices). LlamaExtract
  usa un corte por tipo de campo (https://developers.llamaindex.ai/python/cloud/llamaextract/features/extensions).
- **Alcance de la evidencia:** no se encontró ningún trabajo sobre confianza en extracción de informes de
  calificación crediticia ni en castellano. Todo extrapola desde la extracción de documentos en general. El tope de
  error no es técnico: es una decisión de riesgo (¿qué pasa si una alerta sale de un EBITDA mal leído?).

Incongruencias de partida:
1. **`calibration` en experimentos no manda todo a revisión.** Los códigos que bloquean se evalúan antes que el modo.
   *Respondida (2026-11-30):* lo que bloquea se bloquea en cualquier modo.
2. **Incidencias de informe.** En experimentos, las incidencias de nivel informe (`report.*`) y `core_metric_missing`
   no se asocian a ningún dato y el router las ignora. ¿Qué hace el sistema con ellas?
3. **`supervised`:** el documento de diseño dice «reglas inequívocas». Los datos del LLM tienen dos modos
   (`calibration` y `autonomous`), así que `supervised` queda, si se mantiene, como regla para los datos de regla.
   Propuesta: un dato de regla sin incidencias se aprueba, como hoy en `escribir.py`.
4. **El router no recibe `null`:** su entrada son datos con incidencias, señales y puntaje, y un `null` no tiene fila
   en la base. Lo que D01b marca `null_confirmado` (si sale en la muestra) o `llm_agotado` necesita una fila en
   `pendiente` (D05, decisión 7).
5. **Recalibración en producción sin datos legítimos todavía.** Todo lo que baja `descargar` desde el 2026-05-01 es
   holdout, que la interfaz oculta y `AGENTS.md` prohíbe mirar («Abierto» de `docs/memoria.md`, «Servidor, informes
   nuevos…»). Hasta que se decida el modo de operación separado de la evaluación, se calibra solo con `dev`, y el
   gate en producción se prueba con etiquetas fabricadas.
6. **Motivo en `decision`.** El gate en producción cuenta decisiones con motivo `candidato_en_calibracion` o
   `auditoria_azar`, pero la tabla `decision` (migración 0006) no tiene motivo: lo agrega D05 (decisión 5), que va
   después. Esta spec calcula el gate desde una lista de etiquetas con motivo; leer `decision` con su motivo es de
   D05.
7. **¿Alcanza `dev` para el gate?** Con 150 candidatos por grupo y solo `dev` (unos 74 informes anotados de FIX y
   Moody's), es probable que varios grupos chicos (por ejemplo, «Moody's · nota · incidencia») no lleguen nunca. Y
   con un 5 % de auditoría, juntar 150 auditorías pide unos 3.000 datos cerrados solos por grupo.
   *Propuesta (2026-11-30):*
   - **El gate cuenta casos por grupo, no informes.** Un informe de FIX puede aportar decenas de métricas con
     incidencia y casi ninguna nota de Moody's: anotar «500 informes» no tiene sentido como meta. Para una cota
     ≤ 2 % hacen falta 150 casos con 0 errores, ≈ 240 con 1 y ≈ 315 con 2.
   - **Primero, EXP-004b sobre `dev`:** contar cuántos cerrados candidatos da cada grupo por informe, y de ahí
     cuántos informes necesita cada uno.
   - **Para los grupos que no llegan, etiquetar en la interfaz web y no anotar ground truth completo.** Los informes
     de `dev` sin anotar se pueden mirar libremente (`docs/particion.md`). Se corre el respaldo sobre ellos con los
     grupos en `calibration`, y una persona confirma o corrige en la bandeja solo las propuestas del LLM. Cada
     decisión es una etiqueta para el gate (motivo `candidato_en_calibracion`). El sorteo de informes se apunta a
     los grupos que faltan. Nunca sobre `test` ni el holdout.
   - **Cuidado, anclaje:** quien revisa ve la propuesta y tiende a confirmarla, así que estas etiquetas son algo más
     optimistas que el ground truth anotado desde el PDF. Comparar los dos en los informes anotados de `dev` y, si
     se puede, medir el acuerdo entre dos revisores («Abierto» de `docs/memoria.md`).
   - **Un grupo que no llega se queda en `calibration`:** si es chico, la carga humana también lo es.

Decisiones de la persona:
1. **Umbral de puntaje por modo.** *Respondida (2026-11-30):* no hay umbral de puntaje; decide `cerrado_candidato`
   y el modo del grupo. El puntaje solo ordena la cola.
2. Lista de incidencias que bloquean y lista de advertencias de bajo riesgo. Se parte de experimentos:
   `quote_wrong_page` va a revisión y `quote_not_found` bloquea.
3. **Auditoría por muestreo:** *Respondida (2026-11-30):* se construye acá (el sorteo y el motivo), con 5 % de lo
   aprobado solo y 10 % de los `null_confirmado`, al azar y con semilla registrada. Que sea a ciegas en la
   interfaz es de D05.
4. **Medición (EXP-006):** *Respondida (2026-11-30):* es el gate. Sus métricas, por grupo: cobertura (qué parte
   cerraría solo), riesgo (qué parte de lo cerrado está mal) y cota superior. Punto de partida, en EXP-003 con el
   agente y Docling: de 7.847 métricas aprobadas con celda en el ground truth, 298 estaban mal (3,8 %), y de las
   323 incorrectas, 25 fueron a revisión. Ese router solo verificaba cita y valor en la página. No se desglosó qué
   tipo de error tuvieron los aprobados (que fuera de período, fila o escala es una hipótesis), y ese agente extraía
   todos los campos, no solo los `null`: no es una línea de base comparable.
5. **Banda de cada indicador sin etiquetas:** cuánto se puede mover respecto de la línea de base antes de bajar el
   grupo (por ejemplo, el doble o la mitad, con un mínimo de datos por tanda para no saltar por azar).
6. **Dónde vive el reporte de estado por grupo:** un comando nuevo, una sección del reporte de `evaluar` (para la
   calibración con `dev`) más el log de la corrida (para producción), o una página de la interfaz.
7. **Error en la cuenta:** ¿qué veredicto de D06 o de `evaluar` cuenta como error? Propuesta: `corregir` y
   `no_esta` sobre un candidato; en `evaluar`, todo lo que no es `acierto`. Contar aparte la **omisión** (en
   `muestra_null`, un `corregir`: el dato estaba) y el **invento** (sobre un candidato, `no_esta`), como pide
   ExtractBench (Ferguson et al., 2026, https://arxiv.org/abs/2602.12247), para no mezclarlos en la cota. Falta
   decir qué cuenta un `resolver_duplicado`.
8. **Tamaño de la ventana de degradación.** Con 150, un solo error auditado da una cota de ≈ 3,1–3,2 % y baja el
   grupo; con 300, un error da ≈ 1,6 % y se tolera. ¿150 o 300? Mientras la ventana no está llena, no se evalúa.
9. **Semilla del sorteo.** Hoy la corrida no registra una semilla (`registro.py`, `cli.py`). Propuesta: se genera al
   empezar la corrida y queda en su log, o va fija en `autonomia.yaml`.

## Cambios

1. Una función de ruteo por dato que recibe incidencias, marca de resultado, `cerrado_candidato`, método, grupo y el
   modo y la versión del grupo, y devuelve la decisión y el motivo.
2. `config/sistema/autonomia.yaml`: por grupo, modo confirmado por la persona, versión con que se calibró, fecha, n,
   errores y cota del gate; además los porcentajes de auditoría, el tope (2 %), el mínimo (150), la ventana y las
   bandas de los indicadores. Las listas de códigos también en configuración, no en el código.
3. El sorteo de la auditoría (5 % y 10 %), reproducible con la semilla registrada (decisión 9).
4. El cálculo del gate por grupo: cobertura, riesgo y cota superior unilateral al 95 % (Clopper-Pearson), desde una
   lista de etiquetas con su motivo: las de `dev` (D02) y, cuando D05 guarde el motivo en `decision`, las de D06
   con motivo `candidato_en_calibracion` o `auditoria_azar`.
5. La vuelta a `calibration`: por cota (con la ventana llena), por indicador fuera de banda o por cambio de versión,
   con su motivo, guardada en la base o en el log de la corrida, sin tocar archivos versionados.
6. El reporte de estado por grupo, donde se haya decidido (decisión 6).
7. `base/escribir.py` reparte con la decisión del router en lugar del criterio de hoy: lo que va a revisión, a
   `pendiente`; lo aprobado, al registro final.
8. Ruteo de un informe completo: cada dato con su decisión y su motivo, y las incidencias de informe según lo
   decidido.

## Criterios de aceptación

1. **Bloqueo:** una incidencia que bloquea bloquea el dato en cualquier modo, sea de regla o del LLM.
2. **`calibration`:** no aprueba nada del LLM; un cerrado candidato va a revisión con `candidato_en_calibracion`.
3. **Respaldo LLM:**
   - un `llm_agotado` va a revisión en cualquier modo;
   - una propuesta que no es `cerrado_candidato` va a revisión con `duda_router` en cualquier modo;
   - un cerrado candidato se aprueba solo si su grupo está en `autonomous` y la versión coincide. Con otra versión
     (otro modelo que respondió u otro prompt) va a revisión.
4. **Auditoría:** con una semilla fija, el sorteo manda a revisión con `auditoria_azar` una fracción de los
   aprobados de un grupo y con `muestra_null` una de los `null_confirmado`, cerca del 5 % y del 10 % sobre una
   muestra grande, y repetir con la misma semilla da los mismos datos. El 90 % restante de los `null_confirmado`
   queda `null`, sin fila en staging.
5. **Gate:** con etiquetas fabricadas, 150 candidatos sin error dan una cota ≤ 2 % y el grupo queda habilitado para
   pasar, pero sigue en `calibration` hasta que `autonomia.yaml` diga `autonomous`; 149 sin error no habilitan por
   el mínimo de 150 (su cota, ≈ 1,99 %, sí estaría debajo); 300 con 5 errores (cota ≈ 3,5 %) no habilitan. Las
   etiquetas con motivo `duda_router` no entran en la cuenta.
6. **Degradación:**
   - un grupo en `autonomous` vuelve a `calibration`, con su motivo, cuando la cota de su ventana llena pasa el 2 %,
     cuando un indicador se sale de su banda o cuando cambia su versión (modelo que respondió, prompt o hash del
     perfil);
   - con la ventana a medio llenar, la cota no se evalúa y el grupo sigue en `autonomous`;
   - la vuelta no modifica ningún archivo versionado.
7. **Datos de regla:** uno sin incidencias se aprueba según la regla decidida en la incongruencia 3, y uno con una
   incidencia que no pasó por el respaldo va a revisión.
8. **Incidencias de informe:** un informe con una incidencia de informe se rutea según lo decidido en la
   incongruencia 2, con su motivo.
9. Cada decisión lleva su motivo legible: qué incidencia, qué condición de `cerrado_candidato` faltó o qué modo de
   grupo la causó.
10. **Disparo:** con la fixture, lo que el router manda a revisión queda en `pendiente` y aparece en
    `v_pendiente_estado`; lo aprobado queda en el registro final y no en `pendiente`.
11. Funcionamiento: extracción, señales y router sobre la fixture, con la cantidad por decisión y por motivo en el
    log de la corrida y el reporte de estado por grupo.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
La persona corre, porque tiene costo, el respaldo LLM sobre `dev` (comando de D01b) y después, para el primer gate:
```powershell
uv run oversaight evaluar --run <run_id> --split dev
``` Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna rama apruebe
por defecto un dato que no cumple, y en que una versión distinta o un grupo sin calibrar nunca aprueben solos.

## Fuera de alcance

- Guardar las decisiones en la base y la auditoría a ciegas en la interfaz (D05).
- La revisión humana (D06, cerrada).
- Un modelo entrenado sobre las señales («Abierto» de `docs/memoria.md`).
- El acuerdo entre revisores («Abierto» de `docs/memoria.md`).
