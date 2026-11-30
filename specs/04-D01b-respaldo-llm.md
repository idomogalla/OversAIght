# D01b · Respaldo LLM acotado: los `null` y los datos con incidencia

- **Archivos** (paquete `backend/src/oversaight/`):
  - `llm.py`: el único módulo que importa el SDK del proveedor;
  - `extraccion/respaldo_llm.py`;
  - el prompt versionado;
  - `config/sistema/agentes/respaldo.yaml` (nuevo) y `config/sistema/precios.yaml` si hace falta;
  - `evaluacion/score.py` y `evaluacion/matching.py` (desglose por método y por origen del pedido);
  - `pyproject.toml` (SDK con cota);
  - tests unitarios y de funcionamiento con un LLM falso;
  - `ARCHITECTURE.md`, `SPECS.md`.
- **Depende de:** D01 (lista de `null` con su fragmento), D0b (registro de corrida), D0e (`evaluar`), D0h
  (`llm.py`).
- **Va después de:** 03f-D0e.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07b (2026-11-26):* la persona decidió que la revisión con LLM no se limite a la extracción determinística:
también revisa la clasificación del texto. Cada fragmento de la tabla `fragmento` trae una `categoria` de sección
(`config/sistema/secciones.yaml`; tabla y regla de asignación en `SPECS.md`, «Categorías de sección»), y lo que
ninguna regla reconoce queda en `otra` (2,1 % del texto de FIX y 0,8 % del de Moody's). Hay que decidir qué revisa el
LLM (los fragmentos en `otra`, títulos dudosos), cómo queda registrada su propuesta y cuándo pasa a una persona, de modo
que las revisiones queden completas o lleguen a un humano.

*Aviso de D07c (2026-11-26):* cada fragmento trae además `seccion_padre` (dos niveles de títulos, de la tipografía del
PDF) y `rotulo` (el rótulo en negrita que lo abre, también en `texto`), y el `documento.md` de cada artefacto marca
secciones con `##`, subsecciones con `###` y rótulos en negrita: es mejor contexto para el LLM que el texto plano. Con
la herencia de la categoría, `otra` bajó a 0,23 % del texto de FIX y 0,73 % del de Moody's.

*Aviso de D07d (2026-11-26):* la caja de la portada de Moody's (la tabla de notas, que ya leen las reglas, con su nota
«(*)», contactos y servicio al cliente) ya no cuenta como texto: queda en `administrativo`, que `buscar` saltea, en
los dos formatos de portada. El texto anterior al primer título toma la categoría `sin_titulo` de su calificadora
(`fundamentos` en FIX). `otra` queda en 0,16 % del texto de FIX y 0,57 % del de Moody's, sobre todo fideicomisos
(`SPECS.md`, «Texto narrativo»).

*Aviso de D0e (2026-11-27):* va antes de esta spec el benchmark del extractor (`03f-D0e`): `oversaight evaluar --run
<run_id>` mide las reglas contra el ground truth de los 126 informes (recall, precisión y F1 por variable, costos y
partición `dev`/`test`). La medición opcional EXP-004b (decisión 7) se hace con ese comando, y los tokens, el costo
y la latencia que escribe `llm.py` en el registro de la corrida (criterio 6) son los que el reporte suma.

*Aviso de cierre de D0e (2026-11-29):* la línea de base está en la fila de 03f de `specs/CHANGELOG.md`. `evaluar` cuenta la acción `not_stated` como `null` (faltante): las reglas aciertan la acción cuando la leen (85,7 %) pero la encuentran en el 6,5 % de las notas emparejadas, así que el respaldo se mide por cuánto sube ese recall. Lo `pendiente` no acierta nunca porque le falta justo la clave (cierre, meses, tipo o escala) que el evaluador exige: completarla es lo que lo vuelve puntuable. El evento `llm` del monitoreo todavía escribe `entrada`/`salida` (ver «Abierto» en `docs/memoria.md`): esta spec usa los campos que lee `evaluar`.

*Aviso de D07a (2026-11-26):* ya existe la base SQLite (`backend/src/oversaight/base/`). `extraer` escribe cada informe en ella, y todo dato con `revision.estado = pendiente` (o de un informe pendiente) va a la tabla de staging `pendiente`, no al registro final. Lo que complete el LLM sale `pendiente` de esta spec (el estado final lo pone D03) y entra ahí solo si pasa por `base.escribir.informe`. La decisión 5 queda respondida por esa tabla.

*Aviso de D0h (2026-11-28):* `llm.py` ya existe y lo creó el monitoreo, con LangChain (`ChatOpenAI` de `langchain-openai`) y no con el SDK de OpenAI directo. Arma el modelo de un agente desde `config/sistema/agentes/<nombre>.yaml` y calcula tokens y costo con `config/sistema/precios.yaml`, que también ya existe. Esta spec construye sobre ese módulo. La regla de imports ahora cubre `openai` y `langchain_openai`.

*Aviso de D01c (2026-11-28):* una nota de emisor leída de una frase «a X desde Y» queda `pendiente` con la señal `nota_con_desde`, y dos notas de emisor distintas del mismo tipo y alcance van las dos a `pendiente` con `clave_repetida`. Esta spec decide cómo las revisa el LLM: cuál es la vigente, cuál la anterior y qué acción hubo, con la cita. Lo que proponga sale pendiente; el estado final lo pone D03.

*Aviso de la revisión del monitoreo (2026-11-29):* tema a tratar en esta spec. El monitoreo ve solo notas
vigentes, así que una baja escrita «bajó a BBB(arg) desde A(arg)» en un informe sin tabla queda pendiente por
`nota_con_desde`, y `monitorear` responde `nota_nueva_sin_aprobar`: no se alerta. Esa baja entra al monitoreo
cuando esta spec la proponga y D03 la apruebe (su grupo en `autonomous`) o una persona la valide; la detección no lee notas pendientes. Además, `llm.uso`
ya devuelve `tokens_entrada`, `tokens_salida`, `tokens_cache` y `tokens_cache_escrita` (`null` sin datos de uso),
y el evento `llm` del monitoreo guarda `costo_usd` como número: el formato que suma `evaluar`.

*Decisiones de la revisión de confianza (2026-11-27 y 2026-11-30):* la persona pasó de «lo del LLM nunca se
aprueba solo» a **autonomía ganada por grupo** (D03): un grupo (calificadora × tipo de dato × origen del pedido)
empieza en `calibration`, donde todo lo del LLM va a una persona, y pasa a `autonomous` cuando se mide que se
equivoca poco. Esta spec no decide estados: entrega a D02 y D03 la propuesta, su marca y sus lecturas. Lo decidido
para esta spec está en el Objetivo, los Cambios y los Criterios:
- al LLM van los `null` **y los datos que las reglas resolvieron con una incidencia**; estos, **a ciegas**;
- **segunda lectura:** en los datos con incidencia es la de las reglas; en los `null`, tres lecturas del mismo
  modelo (*loop*). La coincidencia la calcula D02, no el LLM;
- **escalera:** un reintento con el error concreto, sin cascada a otro modelo; lo que lo agota sale `llm_agotado` y
  D03 lo manda siempre a una persona. Precedente propio: `reintentos_control` del monitoreo
  (`backend/src/oversaight/monitoreo/grafo.py`);
- **descartados, con su motivo:**
  - la confianza declarada por el LLM no se pide: tiende a la sobreconfianza (Xiong et al., ICLR 2024), sigue más la
    decisión de responder que el acierto (Kumaran, 2026) y en extracción de campos de documentos no separó lo bien
    de lo mal (Kumar, 2026);
  - los logprobs: con `openai/gpt-6-luna` por OpenRouter, un blog de terceros reporta error 400, y el profesor
    advirtió que algunos modelos de Amazon Bedrock (uno de los proveedores de Luna) no los exponen. Sin verificar:
    ver las fuentes de la Revisión previa;
  - un segundo LLM como juez: hay que calibrarlo contra personas y se parece a la segunda lectura, que es más
    simple de medir.
- **Lo que `llm.py` todavía no tiene** (lo pide el cambio 1): salida estructurada con un esquema, reintentos acotados
  y configurables por límite y por conexión (hoy solo los implícitos de `ChatOpenAI`, sin tope propio ni test),
  varias lecturas, proveedor fijo, `duracion_ms` y el modelo falso dentro del módulo (hoy el del monitoreo está en
  `backend/tests/monitoreo_falso.py`).

## Objetivo

Proponer con un LLM los datos del catálogo que D01 dejó `null` o resolvió con una incidencia, cada propuesta con su
cita verificada, su marca y sus lecturas, para que D02 calcule señales y D03 decida su estado. **D01b nunca aprueba
nada.**
- **Entrada, dos clases:**
  - **`null`:** los campos que D01 no encontró y el fragmento que ubicó (la tabla o la sección, con su `bloque_ref`).
    Si D01 no ubicó nada, la sección que indica el perfil;
  - **con incidencia:** los datos que D01 resolvió con `revision.estado = "pendiente"` y una incidencia en
    `revision.senales` (`monto_sin_escala`, `periodo_sin_cierre`, `nota_con_desde`, `clave_repetida`…), con su
    fragmento. Se piden **a ciegas**: el pedido nombra el campo y el período, pero no el valor que leyeron las
    reglas, para que el LLM no confirme lo que ve (anclaje). Python compara después las dos lecturas.
  *Aviso de D01:* los `null` están en `runs/<run_id>/reglas/<doc_id>.json` (`nulos`: `campo` como
  `metrics.ebitda` o `report.issuer_name`, `periodo`, `fragmento`, `bloque_ref`, `pagina`), uno por métrica y por
  tabla ubicada.
  *Aviso de D01 (2026-11-26):*
  - el contrato del sistema es la versión 0.2: «todo entra». El período se guarda como figura (`period_raw`) y
    cierre, meses, tipo, escala, instrumento y emisor pueden quedar `null`;
  - la entrada suma los valores con `revision.estado = "pendiente"` y el motivo en `revision.senales`
    (`periodo_sin_cierre`, `monto_sin_escala`, `nota_sin_instrumento`…), en `predictions/<doc_id>.json` y en
    `runs/<run_id>/observaciones.csv`;
  - solo FIX y Moody's tienen perfil (UNTREF salió). Un informe de otra calificadora sale con
    `extraction: null` y lista todos los campos como `null`: hay que decidir si se saltea (decisión 2).
- **Salida:**
  - el mismo contrato, con esquema estricto y cita literal obligatoria;
  - `metodo_extraccion = "llm"` y `revision.estado = "pendiente"`: el estado final lo pone D03, según la regla de
    «cerrado candidato» de D02 y el modo del grupo;
  - el **origen del pedido** de cada dato (`null` o `incidencia`), que arma el grupo de D03 y el desglose de
    `evaluar`;
  - una **marca de resultado** en `revision.senales`, una sola por dato. No es una señal de confianza (D02): la
    lee el router;
    - `llm_propuesta_verificada`: hay valor y su cita está literal en el fragmento;
    - `null_confirmado`: el LLM dice que no está. Una ausencia no tiene cita, así que no es verificable;
    - `llm_agotado`: el reintento con el error no alcanzó, o la llamada o el JSON fallaron hasta el tope;
  - **las lecturas crudas** de cada dato (las tres del *loop* en un `null`; la del LLM en un dato con incidencia),
    en la salida de la corrida, para que D02 calcule la coincidencia.
- **Qué valor lleva el dato** (propuesta, a confirmar en la revisión previa, decisión 9):
  - **`null`, tres lecturas:** `null_confirmado` solo si las tres dicen que no está; entonces el dato sigue `null` y
    D03 lo mete en la muestra al azar. Si al menos una lectura trae un valor verificado, sale
    `llm_propuesta_verificada` con el valor más repetido entre las verificadas (empate: la primera), y D02 lo marca
    no unánime. Si ninguna verifica tras su reintento, `llm_agotado`: sigue `null` y D03 lo manda siempre a una
    persona;
  - **con incidencia:** el dato **conserva el valor de las reglas**, y la lectura del LLM va en las lecturas. Si
    coinciden en lo que las reglas sí leyeron, la clave se completa con lo que aportó el LLM (por ejemplo, la
    escala). Si el LLM dice que no está o se agota, no se borra nada: el dato sigue `pendiente` con el valor de las
    reglas y va a revisión (`duda_router` o `llm_agotado`), nunca a la muestra de `null`.
- **Sin evidencia, `null`:** un valor sin evidencia verificable queda `null`. Nunca un placeholder.

Resultado esperado a primera vista: los `null` de un informe con tabla ubicada salen con valores propuestos, cada uno
con una cita literal en el fragmento, su marca y sus tres lecturas; un dato con incidencia sale con la lectura del
LLM al lado de la de las reglas; ninguno sale aprobado.

## Revisión previa

Sección del diseño: 4.2 y 4.4. Qué consultar en experimentos: `llm.py` (proveedores, reintentos, `UsageTracker`, `ScriptedChatModel`), `prompts.py`,
`baselines/zero_shot.py` y `schema.llm_json_schema`.

Fuentes (revisión de confianza, 2026-11-27 y 2026-11-30; volver a abrirlas antes de implementar):
- **Salida estructurada y parámetros por OpenRouter** (búsqueda del 2026-11-30, sin segunda verificación). El
  soporte depende del modelo y del proveedor de destino: `supported_parameters` de cada modelo en `/api/v1/models`, y
  `require_parameters: true` para que lo no soportado falle en vez de ignorarse.
  https://openrouter.ai/docs/api/reference/parameters · https://openrouter.ai/openai/gpt-6-luna/llms.txt (la página
  de Luna lista como proveedores a OpenAI y Amazon Bedrock).
- **OpenAI Structured Outputs:** la respuesta puede traer `refusal`, que hay que manejar; las reglas de negocio que
  el esquema no expresa se validan aparte; todas las propiedades en `required` y `additionalProperties: false`.
  https://developers.openai.com/api/docs/guides/structured-outputs. El esquema estricto da forma, no verdad: evita
  errores de parseo, pero no es una señal de confianza.
- **Logprobs:**
  - un blog de terceros (búsqueda del 2026-11-30, sin verificar) reporta error 400 con `logprobs: true` en GPT-6
    Luna por OpenRouter: https://www.datallmlab.com/blog/chat-completions-api.html;
  - en el foro de OpenAI (no es documentación oficial) hay reportes de que los modelos de razonamiento no los
    ofrecen y de errores al pedirlos en la serie GPT-5:
    https://community.openai.com/t/logprobs-deprecated-for-gpt-5-models/1355427 ·
    https://community.openai.com/t/gpt-5-2-logprobs-support-removed/1378114 (el segundo reporta errores 500 y 400,
    no un retiro);
  - el profesor advirtió que algunos modelos de Amazon Bedrock no los exponen; no se verificó para Luna.
- **Abstención y citas:** darle permiso explícito para decir «no sé», extraer primero citas textuales y retirar lo
  que no tenga cita (Anthropic, «Reduce hallucinations»,
  https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations). La cita
  literal verifica que el texto existe, no que el número sea el del período o la fila pedida: eso lo miran las
  señales de D02.
- **Reintento con el error concreto:** `instructor` agrega el error de validación a la conversación y vuelve a pedir
  (sus ejemplos usan 1 a 3 reintentos; no hay un número estándar) y su ejemplo de citas lanza un error si la cita no
  está literal en la fuente; Pydantic AI hace lo mismo con `ModelRetry`. Al agotarse, las dos lanzan una excepción y
  lo que sigue lo decide el código (`InstructorRetryException` en una, `UnexpectedModelBehavior` en la otra).
  https://python.useinstructor.com/concepts/reask_validation ·
  https://python.useinstructor.com/concepts/retrying/ (`max_retries`) ·
  https://python.useinstructor.com/blog/2023/11/18/validate-citations/ ·
  https://pydantic.dev/docs/ai/core-concepts/retries/. En las páginas revisadas de AWS, Azure, LlamaExtract y
  Unstract, ninguno dice que mande «reintentos agotados» a una persona: escalan por confianza baja, por un campo
  faltante o por una muestra al azar. Mandar lo agotado a una persona es diseño propio.
- **A ciegas (anclaje):** un modelo tiende a confirmar lo que le muestran. Valencia-Clavijo, *Anchors in the
  Machine* (2025), https://arxiv.org/abs/2511.05766. No hay estudios en extracción de números: es una extrapolación.
  *Hipótesis, sin medir:* comparar una regla con un LLM podría valer más que comparar dos LLM, porque es difícil
  que fallen en lo mismo. Es el fundamento de `coincide_reglas_llm` (D02).
- **Abstención:** OpenAI («Why language models hallucinate», 2025-09-05) dice que el entrenamiento y las
  evaluaciones «premian adivinar» y recomienda «penalizar los errores confiados más que la incertidumbre»
  (traducción propia): https://openai.com/index/why-language-models-hallucinate/. En `evaluar`, un valor mal pesa
  más que un `null_confirmado`.
- **«No está» y «inventado» se miden aparte:** la omisión no es lo mismo que la alucinación. Ferguson et al.,
  *ExtractBench* (2026), https://arxiv.org/abs/2602.12247.
- **Lecturas repetidas:** autoconsistencia (Wang et al., ICLR 2023, https://arxiv.org/abs/2203.11171). Una auditoría
  de 2026 encontró que la coincidencia es «un predictor positivo pero débil» y «un sustituto condicional de la
  corrección» (Ding et al., https://arxiv.org/abs/2607.08065): si las lecturas leen la misma columna equivocada,
  coinciden en el error. **Tres lecturas del mismo modelo coinciden también en sus propios sesgos:** con dos modelos
  distintos los errores están menos correlacionados. Unstract hace extraer a un modelo y desafiar a otro, y si no
  hay consenso deja `null`
  (https://docs.unstract.com/unstract/unstract_platform/features/llm_challenge/llm_challenge_intro). Kumar (2026,
  taller) encontró que la consistencia sola no separa lo confiable de lo no confiable en extracción de campos. Por
  eso `lecturas_unanimes` nunca va sola en `cerrado_candidato` (D02): va con período, escala y fila.
- **Confianza declarada, descartada:**
  - Xiong et al., ICLR 2024 (sobreconfianza): https://arxiv.org/abs/2306.13063;
  - Kumaran, 2026 (sigue la decisión de responder más que el acierto): https://arxiv.org/abs/2606.29490;
  - Kim y Kang, 2026 (con la misma respuesta, la confianza cambia según la instrucción):
    https://arxiv.org/abs/2605.27752;
  - Kumar, 2026, taller (en extracción de campos de documentos, logprobs, confianza declarada y consistencia, cada
    una por su lado, no separan bien lo confiable de lo no confiable): https://arxiv.org/abs/2606.24420;
  - Anthropic, «Introspection» (2025-10-29): esa capacidad «todavía es muy poco confiable y de alcance limitado»
    (traducción propia): https://www.anthropic.com/research/introspection.
- **Clasificación del texto (aviso de D07b, sin resolver).** La misma lógica sirve para los fragmentos en `otra`: el
  LLM propone la categoría y las señales serían que dos lecturas coincidan y que la categoría sea compatible con
  `seccion_padre` y `rotulo`. *Hipótesis, sin medir:* como un error de categoría parece menos grave que un número
  mal leído, ese grupo podría ganar autonomía antes que las métricas.
- **Alcance de la evidencia:** no se encontró ningún trabajo sobre confianza en extracción de informes de
  calificación crediticia ni en castellano. Todo extrapola desde la extracción de documentos en general.
- **Costo:** en EXP-003, un informe entero costó del orden de USD 0,005–0,011 con `openai/gpt-6-luna`.

Incongruencias que no se repiten:
1. **Placeholder de evidencia.** Cuando falla la llamada o el JSON, `zero_shot.py` escribe una cita
   `"(sin evidencia)"`. En el sistema no existe: un test de reglas de D00 lo impide.
2. **Esquema que ve el LLM.** En experimentos, `llm_json_schema` y los esquemas de herramientas exponen
   `revision`, `metodo_extraccion`, `bloque_ref` y `bbox`. El LLM podría escribirlos. En el sistema el LLM no los
   ve: los llena Python.
3. **Modo JSON.** En experimentos solo hay `response_format={"type": "json_object"}`. Verificar en la documentación
   vigente si el proveedor elegido soporta un esquema estricto (`json_schema`) y cómo se simplifica para los que no.

Decisiones de la persona:
1. **Política única para una cita que no se verifica.** Vale también para D04, y D02 y D03 la toman como dada.
   *Respondida (2026-11-30):* un reintento con el error concreto («la cita que diste no está en el fragmento»); si
   tampoco verifica, el valor queda `null` con `llm_agotado` y el motivo en el registro. Lo que llega a D02 con
   valor ya pasó la verificación. `quote_not_found` en D02 queda como defensa: si aparece, es un error del
   extractor y bloquea.
2. **Qué es un «campo `null`»:**
   - la granularidad: ¿métrica por período (cierre, meses, tipo)?
   - ¿entran los campos de calificación (perspectiva, nota anterior, fecha, emisor)?
   - ¿qué pasa con un informe sin tabla esperada? Propuesta: si el perfil dice que la calificadora no publica
     tabla financiera, no se piden métricas, para no invitar al LLM a inventarlas;
   - ¿y con un informe fuera de alcance (sin perfil: S&P, PRS, Evaluadora, UNTREF)? Propuesta: se saltea, sin
     llamar al LLM;
   - ¿y con un valor que ya entró pendiente (le falta el cierre o la escala)? *Respondida en parte (2026-11-30):*
     se pide entero y a ciegas, no solo lo que falta; Python compara las dos lecturas.
3. **Tope de costo por corrida.** ¿Cuánto y qué pasa al alcanzarlo? Las tres lecturas triplican el costo de los
   `null`.
4. Proveedor y modelo por defecto (EXP-003 usó `openai/gpt-6-luna` por OpenRouter). *Respondida (2026-11-30):*
   `openai/gpt-6-luna` por OpenRouter, con el proveedor de destino fijo (sin *fallbacks*), porque OpenRouter lo sirve
   con más de un proveedor y un cambio de proveedor cambia lo que se calibró. Sin cascada a otro modelo. Verificar
   en la documentación vigente que acepta esquema estricto (`json_schema`) y la temperatura de las lecturas, con
   `require_parameters` para que un parámetro no soportado falle en vez de ignorarse.
5. **Dónde vive lo pendiente** hasta que existan base (D07) y staging (D05). Propuesta: en la salida de la corrida,
   marcado `pendiente`, para que D05 lo tome. *Aviso de D01:* así quedó en D01 (`predictions/` y
   `observaciones.csv`), y la persona decidió que la base guarda solo lo aprobado y lo pendiente espera en staging.
6. ¿Se prueba ScaleDown como alternativa barata? Es una duda abierta en `docs/memoria.md`.
7. **Medición (EXP-004b):** cuánto recall agrega el respaldo sobre D01 y cuántos de sus valores la persona
   corrige. Si se hace, la corre la persona porque tiene costo. *Aviso (2026-11-30):* es además la **métrica de
   evolución del LLM** (cambio 5): se repite con cada versión de prompt o de modelo, sobre `dev`, antes de usarla, y de
   `test` se mira solo el número. La calibración de D03 parte de esta corrida.
8. **Temperatura de las lecturas.** Con temperatura 0 y la misma semilla, las tres lecturas tienden a ser iguales y
   la coincidencia no mide nada. ¿Qué temperatura? Propuesta: la semilla de la lectura `i` es `seed + i`. Se fija
   antes de calibrar y queda en la versión.
9. **Qué valor lleva el dato cuando las lecturas no coinciden** (lecturas mixtas en un `null`; reglas contra LLM en
   un dato con incidencia). Propuesta en el Objetivo, «Qué valor lleva el dato». De esto dependen lo que puntúa
   `evaluar` y lo que ve D06.
10. **¿El respaldo corre dentro de `extraer` en el servidor?** `extraccion/` está en `deploy/rutas-extraccion.txt`:
    poner `respaldo_llm.py` ahí hace que el deploy reextraiga todo con `--all --force`, llamando al LLM sobre el
    catálogo entero (holdout incluido), con costo. Propuesta: un subcomando o una opción aparte que corre la
    persona, y el prompt y `respaldo.yaml` en la lista de rutas que corresponda solo si se decide que el servidor lo
    corra.

## Cambios

1. `llm.py`:
   - la clave solo del entorno, sin aparecer en logs ni errores;
   - salida estructurada con el esquema que se pase;
   - reintentos acotados por límite y por conexión;
   - la config del respaldo va en `config/sistema/agentes/respaldo.yaml`, con la cantidad de lecturas y el proveedor
     de destino fijo de OpenRouter (sin *fallbacks*, con `require_parameters`). `ConfigAgente` ya tiene
     `temperatura` y `seed`, pero tiene `extra="forbid"` y exige `previos`, `max_pasos` y `reintentos_control`, que
     son del monitoreo: o esos campos pasan a opcionales o el respaldo tiene su propio modelo de config;
   - tokens, costo y latencia al registro de corrida, sin el texto del informe, en los campos que suma
     `oversaight evaluar`: `tokens_entrada`, `tokens_salida`, `costo_usd` y `duracion_ms`, más el modelo que
     respondió (`llm.respondio`);
   - un modelo falso con respuestas fijas para los tests.
2. Prompt versionado, con el patrón de pedido del documento de diseño (sección 4.4):
   - solo los ids del catálogo que se piden;
   - cita copiada literal;
   - el número tal como figura;
   - `null` si no hay evidencia clara;
   - sin el valor de las reglas en un dato con incidencia, y sin ningún campo de confianza.
3. `respaldo_llm.py`:
   - arma el pedido con los `null` y los datos con incidencia, cada uno con su fragmento;
   - pide tres lecturas de cada `null` y una de cada dato con incidencia;
   - valida la respuesta con el contrato;
   - verifica que cada cita esté literalmente en el fragmento: si no está, vuelve a pedir una vez con el error
     concreto; si sigue sin estar, el valor queda `null` con `llm_agotado` y el motivo en el registro;
   - Python calcula el valor numérico (`numbers.py`) y completa `metodo_extraccion`, `revision` (con la marca de
     resultado), `bloque_ref` y `bbox`;
   - deja las lecturas crudas en la salida de la corrida.
4. Si falla la llamada o la respuesta no valida hasta el tope, el dato queda `null` con `llm_agotado`, el error
   queda en el registro y la corrida sigue con el informe siguiente.
5. `oversaight evaluar` desglosa por `metodo_extraccion` (regla o llm) y, en lo del LLM, por origen del pedido
   (`null` o incidencia) y por calificadora: de lo propuesto, cuánto está bien; cuánto quedó `null_confirmado` o
   `llm_agotado`, y cuánto recall suma sobre D01. Es la métrica de evolución del LLM. `Dato`
   (`evaluacion/matching.py`) suma el método y el origen del pedido; D02 le suma después la clave y las señales.
6. La versión de lo que se corrió queda en el registro de la corrida: modelo pedido, versión del prompt y hash de
   cada perfil usado (los perfiles no tienen campo de versión). D03 la compara con la de la calibración de cada
   grupo.

## Criterios de aceptación

1. El pedido al LLM contiene solo los campos `null` y los datos con incidencia, con su fragmento. Un campo que D01
   resolvió sin incidencia no se pide.
2. El esquema que recibe el LLM no tiene `revision`, `metodo_extraccion`, `bloque_ref`, `bbox` ni ningún campo de
   confianza.
3. **A ciegas:** en el pedido de un dato con incidencia de la fixture no aparece el valor que leyeron las reglas
   (ni su literal).
4. **Estado de lo que sale:**
   - todo valor del respaldo sale con `metodo_extraccion="llm"`, `revision.estado="pendiente"` y exactamente una
     marca de resultado;
   - ningún camino lo deja `automatico` ni aprobado, ni siquiera cuando el LLM falso responde con
     `revision.estado` en el JSON: eso lo decide D03.
5. **Escalera:** en una lectura, una cita que no está en el fragmento provoca un segundo pedido que contiene el
   error; si el segundo tampoco verifica, esa lectura no aporta valor. Por cada lectura, como mucho un reintento.
   Si ninguna lectura de un `null` verifica, el campo queda `null` con `llm_agotado` y el motivo en el registro.
6. Una respuesta inválida o una llamada fallida hasta el tope deja el campo `null` con `llm_agotado`, sin
   placeholder, y la corrida sigue.
7. **Marcas con lecturas mixtas** (según lo decidido en la decisión 9):
   - tres lecturas que dicen que no está dejan el dato `null` con `null_confirmado`;
   - dos lecturas con un valor verificado y una que dice que no está dejan `llm_propuesta_verificada` con ese valor;
   - en un dato con incidencia, un LLM que dice que no está o que se agota deja el valor de las reglas intacto,
     `pendiente`, y nunca `null_confirmado`.
8. **Lecturas y origen:** cada `null` pedido tiene tres lecturas en la salida de la corrida, y cada dato con
   incidencia, la del LLM junto a la de las reglas; cada dato lleva su origen del pedido.
9. El registro de corrida tiene modelo pedido, modelo que respondió, tokens, costo, `duracion_ms` y versión de prompt
   de cada llamada, y el hash de los perfiles usados, y no tiene el texto del informe ni la clave.
10. **Proveedor y lecturas:** el pedido a OpenRouter lleva el proveedor de destino fijo, sin *fallbacks* y con
    `require_parameters`, y la temperatura y la semilla de cada lectura salen de `respaldo.yaml`.
11. Ante un error de límite o de conexión del modelo falso, `llm.py` reintenta hasta el tope y después falla con un
    error que no contiene la clave.
12. Un informe sin tabla esperada, según su perfil, no genera pedidos de métricas.
13. `evaluar` sobre una corrida de la fixture con valores de regla y de LLM informa los dos métodos por separado, y
    lo del LLM por origen del pedido.
14. Funcionamiento: D01 seguida del respaldo, sobre la fixture y con el LLM falso, deja los valores de regla sin
    incidencia como estaban y los del respaldo pendientes, con su marca y sus lecturas.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
La persona corre, porque tiene costo, el comando que se decida en la decisión 10 (el modelo y el proveedor salen de
`config/sistema/agentes/respaldo.yaml`, no de opciones), primero sobre un informe y después sobre `dev`, y
`uv run oversaight evaluar --run <run_id> --split dev` de esa corrida (EXP-004b).
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la seguridad: salida del LLM
validada antes de usarse, clave fuera de logs y ninguna ruta de esta spec que apruebe un valor del LLM.

## Fuera de alcance

- Los factores (D04).
- Calcular la coincidencia entre lecturas y decidir si un dato es «cerrado candidato»: es de D02.
- Aprobar valores y la autonomía por grupo: es de D03 y D06.
- Persistir en la base (D07).
