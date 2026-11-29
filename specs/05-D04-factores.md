# D04 · LLM solo para texto: factores cualitativos

- **Archivos** (paquete `backend/src/oversaight/`): `extraccion/factores.py`, su prompt versionado, tests unitarios y
  de funcionamiento con un LLM falso, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D0b (ítems narrativos con `bloque_ref`), D01 (contrato y catálogo de categorías), D01b (`llm.py`).
- **Va después de:** 04-D01b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01c (2026-11-28):* el glosario (`metodologia_glosario`) no es fuente de ninguna variable, por decisión de la persona. El LLM de factores no recibe texto de esa sección. `administrativo` no entra en la regla, porque en Moody's incluye la caja de notas de la portada.

## Objetivo

Extraer los factores cualitativos con **una sola llamada** al LLM y salida estructurada:
- drivers, disparadores de suba y de baja;
- cada uno con categoría del catálogo, polaridad, cita literal y `bloque_ref`;
- con `origin = "inferred"` y `metodo_extraccion = "llm"`.

La entrada son solo los ítems narrativos de Docling, sin tablas, y el esquema que ve el LLM no tiene campos numéricos.
Python verifica que la cita esté en el bloque citado. Si no está, se aplica la política única que fijó D01b (por
ejemplo, el factor se descarta y el motivo va al log y a `revision.senales`).

Por qué una llamada y no el agente: en EXP-003, el F1 de factores de B1 (un solo pedido) fue 96,6–96,8% y el del
agente 95,7–97,1%, con intervalos solapados. B1 usó muchas menos fichas de entrada, y sin el texto de las tablas la
entrada es todavía menor.

Resultado esperado a primera vista: los factores de un informe FIX y de uno Moody's, cada uno con su cita ubicable en
el bloque y su categoría del catálogo.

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

Decisiones de la persona:
1. **Viñetas de Moody's.** En EXP-001, el formato de viñetas de Moody's llevó al agente a citar párrafos narrativos
   en lugar de las viñetas. ¿Hace falta una pista en el perfil?
2. **Aprobación de factores.** Los factores también son `metodo_extraccion="llm"`. ¿Un factor con cita verificada
   se puede aprobar solo (y en qué modo), o va siempre a revisión? Mandar todos a revisión choca con la «revisión
   por excepción» del diseño (3.1). Lo aplica D03.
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
3. Una llamada con `llm.py`. Validar con el contrato y verificar la cita contra el texto del bloque citado.
4. Completar en Python `origin`, `metodo_extraccion`, `revision` y `bbox`. Un factor con cita no encontrada sigue
   la política de D01b.

## Criterios de aceptación

1. El pedido no contiene texto de tablas: con la fixture, ningún contenido de celda aparece en el mensaje al LLM.
2. El esquema que ve el LLM no tiene ningún campo de tipo número.
3. Un factor cuya cita no está en el bloque citado sigue la política de D01b, con su motivo; uno cuya cita sí está
   pasa verificado. Python completa `origin="inferred"` y `metodo_extraccion="llm"`, aunque el LLM falso mande
   otros valores.
4. Una categoría fuera del catálogo no valida: el factor no se acepta y el motivo queda en el registro.
5. Un informe sin ítems narrativos no llama al LLM y devuelve una lista vacía.
6. Funcionamiento: extracción de factores sobre la fixture con el LLM falso, con registro de tokens y costo.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
La persona corre la extracción con LLM real sobre un informe, si se decide. Revisión independiente con subagentes
(checklist de `specs/README.md`).

## Fuera de alcance

- Métricas y notas (D01 y D01b).
- Aprobar factores (D03 y D06).
- Cambiar las categorías del catálogo sin decisión humana.
