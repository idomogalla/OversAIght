# D02 · Validación y señales de confianza

- **Archivos** (paquete `backend/src/oversaight/`): `validacion.py` y `confianza.py` (nombres finales en la revisión
  previa), los pesos del puntaje en `config/`, `evaluacion/matching.py` y `evaluacion/score.py` (veredicto por dato
  con sus señales), tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D01 (registro crudo y hechos de la regla), D01b y D04 (evidencia del LLM), D10 (comparaciones).
- **Va después de:** 06-D10.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01b (2026-11-30):* las lecturas crudas de cada pedido (respuesta, si verificó, motivo y reintento) están en `propuesta_llm.lecturas` y en `runs/<run_id>/completado/<doc_id>.json`: la coincidencia entre lecturas se calcula de ahí. D01b solo elige el contenido más repetido de cada clave; no decide «cerrado candidato».

*Aviso de D04 (2026-11-30):* para factores (`tipo = 'factores'`), `propuesta_llm.datos` guarda `[{"factor": <QualitativeFactor>, "lecturas": [{"lectura": i, "category": …, "polarity": …, "quote": …}]}]`, de donde se calcula `lecturas_unanimes`. Ante un empate sin mayoría entre lecturas, D04 deja `category` y/o `polarity` en `None` y suma `empate_categoria` y/o `empate_polaridad` en `revision.senales` (el factor igual entra a `pendiente` y nunca es `cerrado_candidato`). Cada evento `llm` lleva además `tipo` y `prompt`, y `meta.json` / `completado/<doc_id>.json` llevan `version_factores` y `prompt_factores`.

*Aviso de D01b, lo que la verificación no mira (2026-11-30, corrida del prompt 3, `dev`):* la cita literal
prueba que el texto está, no que el valor sea el de la fila y la columna pedidas. Lo propuesto sobre los `null`
acertó en 580 de 1073 (54 %), y de los 493 errores:
- 407 (83 %) traen el período sin cierre, meses o tipo: el LLM no aplica la convención de las reglas («May-2023»
  en Moody's es un ejercicio de 12 meses), así que el dato no empareja aunque el número esté bien. Errores de
  valor, 2;
- una métrica `null` se pide una vez por tabla ubicada: en Moody's, portada y anexo dan dos propuestas de la misma
  clave (127 duplicados);
- el mismo valor aparece en dos columnas de período («2T 2022 (Últ. 12 meses)» y «2T 2022 (6)»).
Señales candidatas: período completo, valor en la celda de la columna pedida y propuesta repetida en otra tabla.

*Aviso de D10 (2026-12-01):* cada comparación de `ratios/` (`ratios/comparar.py`) devuelve `consistente`, `inconsistente` o
`no_calculable` (con su razón), las dos cifras, la tolerancia y los datos involucrados (clave natural y
`bloque_ref`), para poner la señal en cada uno. «Resumen contra anexo» pasó a **mismo dato en dos tablas**
(cualquier calificadora: FIX también tiene resumen en la pág. 1, en millones, y tabla completa en la pág. 3, en
miles): renombrar sus señales a `coincide_en_otra_tabla` / `difiere_en_otra_tabla`. Además:
- **Guardar uno solo (decisión a revisar a fondo acá):** hoy la base manda los dos a `pendiente` con `clave_repetida`
  si difieren en valor o escala. En `dev`, de 4206 grupos con `clave_repetida`, 2126 son el mismo número en otra
  escala (BOLDT-FIX-20241105: 67.363 millones y 67.363.141 miles), 917 difieren de verdad entre tablas y 957 dentro
  de una misma tabla. La persona propone que, si D10 dice `consistente`, se guarde uno solo: **el de más precisión**
  (67.363.141 miles). Cambia lo que se escribe en la base (`base/escribir.py`, `deploy/rutas-extraccion.txt`) y
  puede mover `evaluar`: revisar qué tabla anota el ground truth.
- Los derivados (`origin="derived"`, método `regla`) entran solo donde la columna no publica el ratio y heredan el
  estado de sus operandos (`operando_pendiente`). No son del LLM: nunca son `cerrado_candidato`.

*Aviso de D07a (2026-11-26):* la base ya tiene la tabla de staging `pendiente`, con el dato del contrato en JSON y `senales` (JSON). Si el puntaje vive fuera del contrato, va en una migración nueva (la siguiente libre; hoy existen hasta la `0007`) como columna de `pendiente`. Revisar el criterio de hoy: lo que no está `pendiente`, de un informe aprobado, va al registro final.

*Decisiones de la revisión de confianza (2026-11-27 y 2026-11-30):* la persona eligió **autonomía ganada por
grupo** (D03) con una **regla transparente**, no un modelo entrenado: un dato del LLM se puede cerrar solo si es
«cerrado candidato» (esta spec) y su grupo ya ganó autonomía (D03). Ya está en el Objetivo y los Criterios:
- **coincidencia entre lecturas:** la calcula Python sobre valores normalizados (`numbers.py`) y **sí** entra, como
  señal y como condición del cerrado candidato. Lo que no entra es una confianza declarada por el LLM, que además
  D01b no pide. Ojo: si las dos lecturas toman la misma columna equivocada, coinciden en el error; por eso la
  coincidencia no reemplaza a la señal de período;
- **qué ve quien revisa:** las señales. El puntaje **solo ordena la cola** y no se muestra: un porcentaje empuja a
  confirmar sin mirar. Hoy la interfaz de D06 muestra solo señales (`frontend/paginas/bandeja_hitl.py`);
- **marcas de resultado de D01b y D04:** `llm_propuesta_verificada`, `null_confirmado` y `llm_agotado` no son
  señales de confianza: las lee el router. Van en `revision.senales` y por eso la bandeja las muestra y se copian a
  `decision.senales_vistas`. Está bien: dicen dónde mirar. Ni el puntaje ni `cerrado_candidato` las cuentan;
- **señales que miran qué número es, no solo si existe.** En EXP-003, con el agente y Docling, de 7.847 métricas
  aprobadas con celda en el ground truth, 298 estaban mal (3,8 %; ficha de EXP-003 en `reports/experimentos/`), y
  ese router ya bloqueaba una cita o un valor que no estaban en la página. No se desglosó qué tipo de error tuvieron
  los 298: que fueran de interpretación (período, fila, escala) o del propio ground truth es una *hipótesis*.
  Además, ese agente extraía todos los campos, no solo los `null`, que son los más difíciles: no es una línea de
  base comparable. Entran número en la cita, período, fila y escala. El salto contra el informe anterior necesita
  D11, que va después: queda fuera de la regla de partida;
- **evolución anotada:** si la regla deja muy pocos datos cerrándose solos, una regresión logística sobre las mismas
  señales («Abierto» de `docs/memoria.md`).

## Objetivo

Validar cada dato y devolver la lista de sus **señales determinísticas**, la condición **`cerrado_candidato`** y un
**puntaje 0–1 derivado de las señales**.
- **Validación:** esquema, cita en la página o en el bloque citado, valor en la columna del período declarado y
  coherencia.
- **Señales de partida:**
  - de tabla:
    - `alias_exacto` o `alias_parcial`;
    - `celda_con_un_solo_numero`;
    - `periodo_reconocido`;
    - `literal_ambiguo`;
    - `tabla_sospechosa`: dos números en una celda, fila corrida o encabezado vacío;
    - `celdas_descartadas`;
    - `tabla_partida_entre_paginas`;
    - `ocr_aplicado`: el dato está en una página de `Documento.paginas_ocr` (D0b dice qué páginas dispararon el OCR);
  - de coherencia, desde D10, con tres resultados por comparación (consistente, inconsistente o no calculable, sin
    señal):
    - `coincide_en_otra_tabla` o `difiere_en_otra_tabla` (el mismo dato en dos tablas del informe);
    - `margen_consistente` o `margen_inconsistente`;
    - `deuda_neta_menor_que_bruta` o `deuda_neta_mayor_que_bruta`;
  - de evidencia (D01b y D04): `cita_literal_encontrada` en el bloque citado, `bloque_existe`, `numero_en_cita` (el
    número de la cita es el valor), `periodo_en_encabezado` (el período pedido está en el encabezado de la columna
    del valor), `escala_en_encabezado` (la escala sale del encabezado de la tabla del fragmento), `fila_con_alias`
    (el rótulo de la fila de la cita coincide con un alias del catálogo del campo pedido: ataca la confusión con la
    fila vecina) y `clave_completa` (cierre, meses, tipo y, en un monto, escala; en una nota, instrumento);
  - de segunda lectura (D01b y D04): `coincide_reglas_llm` (dato con incidencia: la lectura a ciegas del LLM da lo
    mismo que las reglas **en lo que las reglas sí leyeron**: con `monto_sin_escala` se comparan valor y período, no
    la escala que faltaba) y `lecturas_unanimes` (`null` o factor: las tres lecturas coinciden; en un factor, en
    categoría y polaridad);
  - de método: `metodo_extraccion`.
- **`cerrado_candidato`** (booleana, solo en datos del LLM), una regla escrita, sin pesos:
  - sin ninguna incidencia que bloquee. En un dato con incidencia, la incidencia de D01 se da por cerrada si la
    lectura a ciegas del LLM completa lo que faltaba (`clave_completa`) y `coincide_reglas_llm`; si no, el dato no es
    candidato;
  - métrica o nota: `cita_literal_encontrada`, `numero_en_cita` y `clave_completa`; en una métrica, además,
    `periodo_en_encabezado`, `fila_con_alias` y `escala_en_encabezado` (esta, solo en montos);
  - ninguna comparación de D10 **inconsistente** (una «no calculable» no cuenta en contra);
  - la segunda lectura coincide: `coincide_reglas_llm` en un dato con incidencia, `lecturas_unanimes` en un `null`;
  - factor: `cita_literal_encontrada`, categoría del catálogo y `lecturas_unanimes`.

  Si una condición no se cumple, la lista dice cuál: es el motivo que D03 muestra.
- **Sin confianza del LLM:** no se usa una confianza declarada por el LLM, ni se pide (D01b).
- **Puntaje:** pesos de partida a mano, en `config/`, con el motivo de cada uno. Solo ordena la cola de revisión: no
  decide nada y no se le muestra a quien revisa.
- **Etiquetas de `dev`:** `oversaight evaluar` escribe, por dato, su veredicto contra el ground truth (todos los
  tipos de `Dato`: `acierto`, `valor`, `escala`, `periodo`, `inexistente`, `duplicado`, `faltante`, `no_puntuada`,
  y en factores `respaldado`/`encontrado` de `evaluacion/factores.py`) con su `doc_id`, su `clave`, su calificadora,
  su método, su origen del pedido, sus señales y `cerrado_candidato`. Es la tabla con la que D03 mide el error de los
  candidatos de cada grupo. **Solo de `dev`**, como hoy la lista de errores de `score.py`: de `test` y del holdout
  no se escribe dato por dato (`AGENTS.md`).

Resultado esperado a primera vista: un dato de regla con alias exacto, un solo número y período reconocido tiene más
puntaje que uno del respaldo LLM con cita parcial. Un dato del LLM con todas las condiciones sale
`cerrado_candidato`; uno con la columna de otro período, no, y la lista dice «período no confirmado».

## Revisión previa

Sección del diseño: 5.1 y 5.2. Qué consultar en experimentos: `validation.py` (códigos y severidades de
`check_evidence`, `validate_ratings` y `validate_metrics`) y `router.py` (`BLOCKING_CODES`, `LOW_RISK_WARNINGS`).

La spec se aparta del diseño (5.2) a propósito: el diseño calibra los pesos con `dev`. Acá la decisión no sale de
pesos sino de la regla de `cerrado_candidato`, y lo que se calibra con `dev` es el error de esa regla por grupo
(D03). Los pesos del puntaje son a mano y solo ordenan la cola.

Fuentes (revisión de confianza, 2026-11-27 y 2026-11-30):
- **Señales que se pueden comprobar, no confianza del modelo.** OpenAI advierte, en una receta archivada, que «la
  confianza mide certeza en la clasificación, no si la clasificación es correcta» (traducción propia,
  https://developers.openai.com/cookbook/examples/using_logprobs), y
  LlamaExtract, que un puntaje de 0,8 no es 80 % de acierto
  (https://developers.llamaindex.ai/python/cloud/llamaextract/features/extensions). Kumar (2026, taller) propone
  combinar varias señales en extracción de campos (https://arxiv.org/abs/2606.24420).
- **Ubicar cada valor en el texto:** la API de Citations de Anthropic garantiza punteros válidos, no buena
  interpretación (https://platform.claude.com/docs/en/build-with-claude/citations); LangExtract deja sin posición
  lo que no ubica (https://github.com/google/langextract).
- **Coincidencia:** ver Ding et al. (2026) en D01b: débil sola, útil junto a la señal de período.
- **No mostrarle a quien revisa un porcentaje:** dar la respuesta de un LLM subió el acierto de las personas pero
  más que duplicó su sobreconfianza (Sun et al., 2025, https://arxiv.org/abs/2505.02151); las explicaciones de la IA
  aumentaron la aceptación también cuando estaba equivocada (Bansal et al., CHI 2021,
  https://arxiv.org/abs/2006.14779; mide explicaciones, no un porcentaje de confianza: aplicarlo acá es una
  extrapolación); mostrar la confianza no mejora las decisiones de forma confiable (Zhang, Liao y Bellamy, FAT*
  2020, https://arxiv.org/abs/2001.02114; estudia un modelo de IA en general, no un LLM). Las señales dicen dónde
  mirar; un porcentaje dice que no hace falta.
- **Cada tipo de campo pide su propio corte:** LlamaExtract (campos largos puntúan más bajo) y Shrestha y Kim (2026,
  *preprint* de extracción médica, https://arxiv.org/abs/2603.00924): el modelo era subconfiado en etiquetas de
  medicamentos y sobreconfiado en informes de radiología. Es otro dominio.
- **Evolución (fuera de alcance):** regresión logística sobre las señales y predicción conforme (MAPIE,
  https://github.com/scikit-learn-contrib/MAPIE; crepes, https://github.com/henrikbostrom/crepes; Su et al., *API Is
  Enough*, https://arxiv.org/abs/2403.01216), cuando haya cientos de etiquetas por grupo. La garantía conforme
  supone datos intercambiables, vale en promedio y no por grupo (salvo que se calibre por grupo), y se pierde si
  cambian el modelo, el prompt o el tipo de documento.
- **Alcance de la evidencia:** no se encontró ningún trabajo sobre confianza en extracción de informes de
  calificación crediticia ni en castellano. Todo extrapola desde la extracción de documentos en general.

Incongruencias de partida:
1. **El puntaje no tiene campo en el contrato.** El v0.3 tiene `revision.senales: list[str]`, pero no tiene dónde
   guardar el puntaje. ¿Se agrega un campo (v0.4) o el puntaje vive fuera del contrato, en la salida de la corrida y
   en la base?
2. **Las señales de tabla salen de lo que D01 expone en el registro crudo** (alias, números por celda, período) y
   de lo que D0b expone del documento (OCR, página de cada fila de una tabla unida). No se recalculan leyendo de
   nuevo la tabla. *Aviso de D01:* el registro crudo (`runs/<run_id>/reglas/<doc_id>.json`) trae `alias`,
   `coincidencia` (exacto o parcial), `numeros_en_celda`, `periodo_reconocido`, `estado` y `error`, y
   `celdas_descartadas` por informe (vacías o que repiten el rótulo). No trae «fila corrida» ni «encabezado vacío»:
   decidir si `tabla_sospechosa` los necesita. El contrato del sistema es la versión 0.2, no v0.3.
   *Aviso de D01 (2026-11-26):* el registro crudo suma `periodo_por_convencion` (la duración salió de la
   convención `ejercicio` del perfil, como Moody's «Jun-2024» = 12 meses).
3. **Dos clases de señales en `revision.senales` (aviso de D01, 2026-11-26).** D01 ya escribe ahí las
   **incidencias** de las reglas, lo que le falta o no cierra a un dato: `periodo_sin_cierre`,
   `periodo_sin_meses`, `periodo_sin_tipo`, `periodo_sin_encabezado`, `monto_sin_escala`, `ltm_no_dura_12`,
   `nota_sin_instrumento`, `instrumento_sin_escala`, `sin_fecha_del_informe`, `nota_fuera_de_escala` e
   `informe_sin_emisor`, más el aviso `periodo_por_convencion`. Con una incidencia el dato queda `pendiente`.
   ¿Las señales de **confianza** de esta spec van en la misma lista o aparte, junto al puntaje? Ejemplo:
   «Ventas (en el país) | 4.591.024 (11.252.700)» no tiene incidencias, pero sí `alias_parcial` y dos números
   en la celda. *Aviso (2026-11-30):* la lista de incidencias está incompleta: faltan `nota_con_desde` (D01c),
   `clave_repetida` (la agrega la base al escribir, en `pendiente.senales`) y las de informe que guarda
   `informe.senales` (`sin_cuit`, `cuit_invalido`, `sin_fecha`, `fecha_invalida`, `fecha_no_coincide`,
   `sin_extraccion`). Y las marcas de D01b (`llm_propuesta_verificada`, `null_confirmado`, `llm_agotado`) son una
   tercera clase: marcas de resultado para el router.
4. **«Resumen contra anexo»** no existe en experimentos. Depende de lo que decidió D01 (leer o no las dos tablas):
   si no se leen, la señal queda fuera. *Aviso de D01:* se leen las dos; cada valor trae el `bloque_ref` de su
   tabla. *Aviso de D10 (2026-12-01):* pasó a «mismo dato en dos tablas», para FIX y Moody's (ver el aviso de D10
   arriba).

Decisiones de la persona:
1. **Pesos y umbral.** *Respondida (2026-11-30):* no hay umbral de puntaje. Lo que decide es la regla de
   `cerrado_candidato`, y su error por grupo lo mide D03 con las etiquetas de `dev` (y de `test` solo el número). Los
   pesos del puntaje son de partida, en `config/`, con su motivo, y solo ordenan la cola. Una regresión logística
   sobre las señales queda como evolución en «Abierto» de `docs/memoria.md`.
2. Qué códigos de validación se conservan de experimentos y cuáles son señales nuevas.
3. **La condición exacta de cada señal ambigua:**
   - `literal_ambiguo`: el literal admite dos lecturas, como «2.4885»;
   - `tabla_sospechosa`: cuántas celdas raras hacen falta;
   - `celdas_descartadas`: qué cuenta como descartada;
   - `periodo_en_encabezado`, `escala_en_encabezado` y `fila_con_alias`: cómo se ubican el encabezado de la columna
     y el rótulo de la fila del valor citado en el fragmento, y qué pasa si el fragmento no es una tabla;
   - `coincide_reglas_llm` y `lecturas_unanimes`: qué se compara (valor normalizado, cierre, meses, tipo, escala) y
     con qué tolerancia de redondeo.

   Se escribe en la spec antes de programar.

## Cambios

1. Validación por dato, que produce incidencias con código y severidad. Los nombres de código se mantienen donde ya
   existen en experimentos.
2. Señales: una función por familia (tabla, coherencia, evidencia, segunda lectura, método). Cada señal tiene un
   nombre que se explica solo.
3. `cerrado_candidato`: una función que aplica la regla del Objetivo y devuelve la condición y la lista de lo que
   no se cumplió.
4. Puntaje derivado de las señales con los pesos de configuración, acotado a 0–1.
5. Guardar señales, `cerrado_candidato` y puntaje según lo decidido sobre el contrato.
6. `oversaight evaluar` escribe el veredicto por dato de `dev` con su `doc_id`, su `clave`, su calificadora, su
   método, su origen del pedido, sus señales y `cerrado_candidato`, en un archivo de la corrida, fuera de git. D01b
   ya sumó a `Dato` (`evaluacion/matching.py`) el método y el origen; esta spec suma la clave, las señales y
   `cerrado_candidato`, también en los factores (`evaluacion/factores.py`).

## Criterios de aceptación

1. Cada señal aparece cuando su condición se da y no aparece cuando no se da. Hay una fixture mínima por señal.
2. **Citas:**
   - una cita que no aparece en el documento produce `quote_not_found`, con la severidad que bloquea;
   - una cita en otra página produce `quote_wrong_page`, con la severidad que manda a revisión.

   Qué hace cada severidad se prueba en D03.
3. El puntaje es reproducible: los mismos datos y los mismos pesos dan el mismo número, y cambiar un peso en la
   configuración lo cambia sin tocar código.
4. Ningún campo que venga del LLM entra al cálculo del puntaje ni de `cerrado_candidato` como confianza. La
   coincidencia entre lecturas sí entra, calculada por Python.
5. **`cerrado_candidato`:** con fixtures mínimas, un dato del LLM que cumple todas las condiciones lo es, y por cada
   condición hay uno al que solo le falta esa y no lo es, con esa condición en la lista. Un dato de regla nunca lo
   es. Una comparación de D10 «no calculable» no lo impide; una «inconsistente», sí.
6. `evaluar` sobre una corrida de la fixture escribe un veredicto por dato con su clave, su calificadora, su método,
   su origen, sus señales y `cerrado_candidato`, y cada dato extraído de `dev` aparece una vez, factores incluidos.
   Con una corrida que incluye un informe de `test`, sus datos no aparecen en ese archivo.
7. **Coherencia en tres estados:** una comparación de D10 inconsistente deja su señal negativa; una no calculable
   no deja señal.
8. Funcionamiento: extracción, señales, `cerrado_candidato` y puntaje sobre la fixture, con las señales visibles por
   dato en la salida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna señal dependa de un
informe concreto y en que no se escriban veredictos dato por dato de `test`.

## Fuera de alcance

- Decidir aprobar, revisar o bloquear, y medir el error por grupo: es de D03.
- Entrenar un modelo con las señales (regresión logística): «Abierto» de `docs/memoria.md`.
- La señal contra el informe anterior del emisor (necesita D11).
