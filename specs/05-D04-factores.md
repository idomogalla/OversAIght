# D04 · LLM solo para texto: factores cualitativos

- **Archivos** (paquete `backend/src/oversaight/`): `extraccion/factores.py`, su prompt versionado, tests unitarios y
  de funcionamiento con un LLM falso, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D0b (ítems narrativos con `bloque_ref`), D01 (contrato y catálogo de categorías), D01b (`llm.py`).
- **Va después de:** 04-D01b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01b (2026-11-30):* la política es una sola: lo que no verifica en ninguna lectura queda `null` con `llm_agotado` y su motivo, sin dato en la extracción. Lo que propuso el LLM (enunciado y cita) queda en las lecturas crudas de `propuesta_llm`, y de ahí lo muestra la revisión. Para la escalera, la verificación y las marcas, reusar `completado/lecturas.py`, `completado/verificar.py` y `completado/marcas.py`.

*Aviso de D01b (2026-11-30, tras el piloto):* `verificar` ya acepta varias citas en un dato (los atributos de una nota llevan de 1 a 3, cada una literal y de a lo sumo 400 caracteres): un factor cuyo enunciado y cita están separados puede usar lo mismo. Las llamadas del evento `llm` registran `reintentos_limite` y `reintentos_conexion`.

*Aviso de D01c (2026-11-28):* el glosario (`metodologia_glosario`) no es fuente de ninguna variable, por decisión de la persona. El LLM de factores no recibe texto de esa sección. `administrativo` no entra en la regla, porque en Moody's incluye la caja de notas de la portada.

*Aviso de la revisión de confianza (2026-11-30):* la persona decidió la autonomía ganada por grupo (D03) y una
segunda lectura por *loop* (el mismo modelo, tres lecturas) en los factores. Responde la decisión 2 y cambia la
«una sola llamada» por un pedido con tres lecturas. La política de cita no verificada es la de D01b: un reintento
con el error y después `llm_agotado`. No se pide confianza declarada (motivo en D01b).

*Ground truth del sistema:* los CSV de informes, calificaciones y métricas se preparan desde los PDF de `dev`.
Cuando D04 defina qué cuenta como factor, su taxonomía y cómo se guarda en la base, una persona completa y coteja
`data/sistema/ground_truth/gt_factores.csv` para los 250 informes del piloto de D01b, incluidos los históricos.
Registra la clase, la categoría, la polaridad, la página, la cita y la región. En `gt_informes.csv` actualiza
`alcance_factores` y
en `registro_validacion.csv` registra la versión de la guía, el resultado del cotejo y la evidencia de cualquier
ausencia verificada. Hasta entonces, `pendiente_D04` identifica los informes cuyo alcance de factores queda por
completar. La auditoría humana prevista queda asentada en el mismo registro.

## Objetivo

Extraer los factores cualitativos con **un pedido** al LLM, leído **tres veces** (las lecturas de D01b), y salida
estructurada:
- drivers, disparadores de suba y de baja;
- cada uno con categoría del catálogo, polaridad, cita literal y `bloque_ref`;
- con `origin = "inferred"` y `metodo_extraccion = "llm"`.

La entrada son solo los ítems narrativos de Docling, sin tablas, y el esquema que ve el LLM no tiene campos numéricos.
Python verifica que la cita esté en el bloque citado. Si no está, se aplica la política de D01b: un reintento con el
error concreto en esa lectura. Un factor cuya cita no verifica en ninguna lectura sale con la marca `llm_agotado` y
D03 lo manda a revisión, con el enunciado y la cita que propuso el LLM a la vista: no se descarta en silencio. Un
factor verificado sale con `revision.estado="pendiente"` y la marca `llm_propuesta_verificada`.

Las tres lecturas se emparejan por la cita (la misma cita, o citas que se solapan en el mismo bloque). Cada factor
sale con sus lecturas, para que D02 calcule si coinciden en categoría y polaridad. Un factor que aparece en menos de
tres lecturas no se descarta: sale con las que tiene y D02 lo marca no unánime.

Por qué un pedido y no el agente: en EXP-003, el F1 de factores de B1 (un solo pedido) fue 96,6–96,8% y el del
agente 95,7–97,1%, con intervalos solapados. B1 usó muchas menos fichas de entrada, y sin el texto de las tablas la
entrada es todavía menor. Por eso las tres lecturas cuestan poco más que una llamada del agente.

Resultado esperado a primera vista: los factores de un informe FIX y de uno Moody's, cada uno con su cita ubicable en
el bloque, su categoría del catálogo y sus tres lecturas.

## Revisión previa

Sección del diseño: 4.3. Qué consultar en experimentos: `baselines/zero_shot.py`, `agent.py` (`submit_factors`), `prompts.py` y `catalog.py`
(las 8 categorías). *Aviso de D07b (2026-11-26):* los fragmentos de texto ya traen una categoría de sección, armada
con los 1922 informes de FIX y Moody's (`config/sistema/secciones.yaml`, tabla en `SPECS.md`). Sus categorías temáticas
reusan los nombres de `FACTOR_CATEGORIES`, que se armó con los 126 informes del ground truth de experimentos. La persona
pide evaluar en esta spec si los factores adoptan la taxonomía de secciones (implica cambiar el contrato del sistema;
el ground truth de factores era para experimentos), y buscar los factores en los fragmentos `fundamentos` y
`sensibilidad`. *Aviso de D07c (2026-11-26):* en FIX, los factores de «Factores relevantes» y de las secciones de
perfil abren con un rótulo en negrita («Sólido perfil operativo:», «Elevado endeudamiento de corto plazo:») que ahora
queda en `fragmento.rotulo` y abre su propio fragmento: es un candidato directo a enunciado de factor.
*Aviso de D07d (2026-11-26):* se guardan todos los rótulos (también los del glosario y del dictamen), así que los
candidatos a factor son los rótulos de los fragmentos `fundamentos` (y, si se decide, de `sensibilidad` y de perfil),
filtrados por la categoría. Desde 2026, Moody's también abre cada factor del RESUMEN con un rótulo en negrita
(VISTA-ML-20260430), y «RESUMEN» con sus fortalezas queda en `fundamentos`. *Aviso de D01:* el `catalog.py` del sistema ya trae `FACTOR_CATEGORIES` (las 8), porque el
contrato del sistema (versión 0.1) las usa en `QualitativeFactor.category`.

Fuentes (revisión de confianza, 2026-11-30):
- **Lecturas repetidas** en una tarea de clasificación (categoría y polaridad): autoconsistencia (Wang et al., ICLR
  2023, https://arxiv.org/abs/2203.11171); la coincidencia es una señal débil y no garantiza acierto (Ding et al.,
  2026, https://arxiv.org/abs/2607.08065).
- **Verificadores chicos para texto**, una alternativa local para «¿la cita respalda el enunciado?»: MiniCheck
  (Tang et al., EMNLP 2024, https://arxiv.org/abs/2404.10774) y Vectara HHEM
  (https://huggingface.co/vectara/hallucination_evaluation_model). Están entrenados con texto general en inglés:
  sin medir en castellano. No entran en esta spec.
- La cita literal y el reintento con el error: ver las fuentes de D01b, que fija la política.

Decisiones de la persona:
1. **Viñetas de Moody's.** En EXP-001, el formato de viñetas de Moody's llevó al agente a citar párrafos narrativos
   en lugar de las viñetas. ¿Hace falta una pista en el perfil?
2. **Aprobación de factores.** Los factores también son `metodo_extraccion="llm"`. ¿Un factor con cita verificada
   se puede aprobar solo (y en qué modo), o va siempre a revisión? Mandar todos a revisión choca con la «revisión
   por excepción» del diseño (3.1). Lo aplica D03. *Respondida (2026-11-30):* como todo lo del LLM, por autonomía
   ganada por grupo (grupo `factor` por calificadora, en D03). Es «cerrado candidato» (D02) si la cita está literal
   en el bloque, la categoría es del catálogo y las tres lecturas coinciden en categoría y polaridad. Mientras su
   grupo esté en `calibration`, va a revisión.
3. **Informes sin factores.** El ground truth de factores tiene alcance en 120 informes, sin los 6 UNTREF.
   `ALUAR-FIX-20221005` tiene alcance y cero factores esperados. ¿Qué debe devolver el sistema en un informe sin
   sección de factores: vacío sin error?
4. **Furniture:** si un factor puede citar texto de encabezados o pies. D0b los conserva: cada `Item` trae su `capa`
   (`body` o `furniture`), y D04 decide si los filtra.
5. **Medición opcional (EXP-005):** ¿D04 iguala en factores a B1 y al agente con menos fichas? Si se hace, la corre
   la persona.

## Cambios

1. Seleccionar los ítems narrativos del documento (sin tablas ni capa excluida), con página y `bloque_ref`.
2. Esquema del pedido: clase, categoría (enumerada desde el catálogo), polaridad, enunciado, cita y `bloque_ref`. Sin
   campos numéricos.
3. Un pedido con `llm.py`, leído tres veces. Validar cada lectura con el contrato y verificar la cita contra el
   texto del bloque citado.
4. Emparejar las lecturas por la cita y dejar las de cada factor en la salida de la corrida.
5. Completar en Python `origin`, `metodo_extraccion`, `revision` (`pendiente`, con su marca de resultado) y
   `bbox`. Un factor con cita no encontrada sigue la política de D01b.

## Criterios de aceptación

1. El pedido no contiene texto de tablas: con la fixture, ningún contenido de celda aparece en el mensaje al LLM.
2. El esquema que ve el LLM no tiene ningún campo de tipo número ni de confianza.
3. Un factor cuya cita no está en el bloque citado provoca un reintento con el error; si sigue sin estar, sale con
   `llm_agotado` y su motivo, no se descarta. Uno cuya cita sí está sale con `llm_propuesta_verificada`. Python
   completa `origin="inferred"`, `metodo_extraccion="llm"` y `revision.estado="pendiente"`, aunque el LLM falso mande
   otros valores.
4. Una categoría fuera del catálogo no valida: el factor no se acepta y el motivo queda en el registro.
5. Un informe sin ítems narrativos no llama al LLM y devuelve una lista vacía.
6. **Lecturas:**
   - con un LLM falso que da tres lecturas, dos iguales y una con otra polaridad para el mismo factor, el factor
     sale una vez con sus tres lecturas emparejadas;
   - un factor que aparece en dos de tres lecturas sale con esas dos y no se descarta.
7. Un ítem de la capa excluida (según la decisión 4) no aparece en el mensaje al LLM.
8. Funcionamiento: extracción de factores sobre la fixture con el LLM falso, con registro de tokens y costo.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
La persona corre la extracción con LLM real sobre un informe, si se decide. Revisión independiente con subagentes
(checklist de `specs/README.md`).

## Fuera de alcance

- Métricas y notas (D01 y D01b).
- Aprobar factores y calcular si las lecturas coinciden (D02, D03 y D06).
- Cambiar las categorías del catálogo sin decisión humana.
