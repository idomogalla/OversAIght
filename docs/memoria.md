# Memoria

Lo que hay que saber antes de trabajar y no se ve en el código. Se lee en cada sesión, así que es corta: 60 líneas como máximo (lo comprueba `backend/tests/test_docs.py`). Si está llena, se poda antes de sumar.

## No repetir

Fallos reales que ya tienen solución: no los vuelvas a implementar ni a proponer. Una línea por entrada: `**qué falló** → qué se hace en su lugar (fecha, dónde verlo)`. Si un test o una regla de lint ya lo impide, la entrada se borra: el test es la memoria.

- **410 tests que probaban a pydantic y a los propios tests** → un test por criterio de aceptación (2026-11-17, `AGENTS.md`, «Cómo se trabaja»).
- **ruff desde la raíz marcó `I001` en 10 tests: tomaba el paquete como de terceros** → `src` con las carpetas de los dos paquetes en `[tool.ruff]` (2026-11-18, `pyproject.toml`).
- **Leer el año con punto («2.018») como período hizo que filas de montos («2.045») pasaran por filas de períodos y cambiaran el encabezado de ~4900 celdas** → no se lee; comparar cada ajuste contra la corrida anterior, celda por celda (2026-11-25, `config/sistema/perfiles/FIX_SCR.yaml`).
- **`uv run pytest` falló con «uv trampoline failed to canonicalize script path»: el `.venv` venía de otra copia del repo** → `uv sync --all-packages --extra cpu --reinstall-package pytest` (o el paquete cuyo ejecutable falle) (2026-11-25).


## Abierto

Dudas y cosas que parecen necesarias y no están en la spec: se anotan acá y no se resuelven por cuenta propia. Una línea por entrada: `**duda** — decide: quién; bloquea: qué o nada (fecha)`. Al resolverse, se borra.

- **Si un informe viejo se carga después de uno nuevo del mismo emisor, las alertas del nuevo no se recalculan: ¿spec con un test de carga en orden inverso?** — decide: la persona; bloquea: nada (2026-11-18).
- **El motor lee mal el apalancamiento negativo: no distingue caja neta de EBITDA negativo, no alerta cuando el EBITDA pasa a negativo (CEL-ML-20260304, FIPLASTO-ML-20250804) y marca «suba» cuando sigue negativo (FIPLASTO-ML-20260428). ¿Spec para el motor?** — decide: la persona; bloquea: nada (2026-11-18).
- **Docling deja algunos textos como hijos de una figura (`iterate_items` no los recorre): no salen en `documento.items` ni cuentan para el OCR por página. ¿Recorrerlos (`traverse_pictures`)?** — decide: la persona; bloquea: nada (2026-11-25).
- **ScaleDown Extract (scaledown/extract en OpenRouter, USD 0,04 por M de entrada) como baseline barato de la fase D: devuelve fragmentos con posición, sin tool calling ni nuestro contrato; pediría un adaptador. ¿Probarlo en factores y citas?** — decide: la persona; bloquea: nada, no entra en EXP-003 (2026-11-19).
- **Alertas en `score`: no aplican el alcance. Con `*` en casi todo el corpus, solo importa en los 7 informes sin métricas (6 UNTREF y `ALUAR-FIX-20221005`): una alerta de un indicador ahí cuenta como error. ¿Aplicar el alcance a las alertas?** — decide: la persona; bloquea: nada (2026-11-20).
- **`test_evaluation.py::test_gt_scores_perfectly_against_itself` falló una vez en la suite completa de experimentos y pasó solo y al repetir la suite. ¿Es intermitente?** — decide: la persona; bloquea: nada (2026-11-25).
- **Medir el sistema contra el ground truth pide un evaluador propio del sistema (no `oversaight-exp score`): ¿spec aparte, después de D01?** — decide: la persona; bloquea: nada (2026-11-25).
- **Sin variante de diseño, las reglas no leen nada: un FIX sin «Resumen Financiero» (ALUAR-FIX-20221005) y 38 Moody's de `dev` salen sin notas, emisor ni fecha. ¿Separar lo que es de toda la calificadora (nota, emisor, fecha) de la variante de tablas?** — decide: la persona; bloquea: nada (2026-11-25).
- **`backend/experimentos/src/oversaight_experimentos/evaluation/dataset.py`: un informe con factores y todas sus `region` vacías queda con `factor_regions = []` y `match_factors` lanza `IndexError`. Hoy no pasa. ¿Exigir `region`?** — decide: la persona; bloquea: nada (2026-11-20).
- **FIX: en 405 informes la fecha impresa que leen las reglas no es la del `doc_id`, y en 300 la diferencia es de 30 días o más (p. ej. 2021-12-31 contra 2022-05-03: un cierre o el informe anterior). Quedan pendientes con `fecha_no_coincide`. ¿Spec para la fecha de FIX en `extraccion/campos.py`?** — decide: la persona; bloquea: nada (2026-11-26).
- **11106 datos con `clave_repetida` en 1049 informes: la misma métrica y período con otro valor o escala (67.363 millones contra 67.363.141 miles), y notas del mismo instrumento con otra nota (tablas de historia leídas como vigentes, como BOLDT-FIX-20230809, página 17). ¿Spec en las reglas (D01) o que los resuelva el router (D03)?** — decide: la persona; bloquea: nada (2026-11-26).
- **Catálogo: el CUIT de `30504077079-PECOM-FIX-20240925` tiene mal el dígito verificador (queda pendiente con `cuit_invalido`), y 9 `doc_id` usan `_AAAA-MM-DD` en lugar de `-AAAAMMDD`. ¿Corregir el catálogo?** — decide: la persona; bloquea: nada (2026-11-26).
- **Catálogo: el CUIT 33711316839 (`OILTANKINGEBYTEM` en el `doc_id`) agrupa informes de Moody's de cuatro emisores (Minera Exar, Tecnovax, Special Grains, Profertil), y el texto de `30708329122-TMFTRUST-ML-20250430` habla de PAE. ¿Corregir el catálogo?** — decide: la persona; bloquea: nada (2026-11-26).
- **Texto ilegible de Docling en `30708587415-HECTOR-SD-20230628`, `30619257487-TECNOMYL-SD-20231129` y `30525698412-MATBA-SD-20230703` (glifos sueltos, «Cree rear e soa…»): ¿OCR en esas páginas o dejarlos afuera?** — decide: la persona; bloquea: nada (2026-11-26).
- **En «Analistas» de casi todos los FIX aparece «asdasría» (texto oculto del PDF) y correos pegados al nombre siguiente («…@fixscr.comMar»). Hoy es texto fijo y la búsqueda lo saltea: ¿limpiarlo?** — decide: la persona; bloquea: nada (2026-11-26).
- **El texto anterior al primer título toma la categoría de la calificadora de la extracción: 17 Moody's de portada vieja sin extracción (MSU, SION, PROFERTIL, TECNOVAX, HECTOR, ROSARIO) dejan su portada en `otra`. ¿Pasar a `fragmentos.armar` la calificadora del perfil detectado aunque no haya extracción?** — decide: la persona; bloquea: nada (2026-11-26).
- **CONFLICTO de partición en 03f: la spec manda usar el `split` del catálogo del sistema y lo describe como temporal («`dev` hasta 2025, `test` 2026»), pero el del sistema es por emisor; el temporal es el de experimentos. En los 126 anotados no coinciden: 88 `dev` y 4 `test` en los dos, 19 `dev` en experimentos son `test` en el sistema y 15 al revés. Opciones: (a) medir con el del sistema y corregir la frase de la spec; (b) medir con el de experimentos, comparable con EXP-001 a EXP-003.** — decide: la persona; bloquea: 03f (2026-11-28).
