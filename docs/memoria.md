# Memoria

Lo que hay que saber antes de trabajar y no se ve en el código. Se lee en cada sesión, así que es corta: 60 líneas como máximo (lo comprueba `backend/tests/test_docs.py`). Si está llena, se poda antes de sumar.

## No repetir

Fallos reales que ya tienen solución: no los vuelvas a implementar ni a proponer. Una línea por entrada: `**qué falló** → qué se hace en su lugar (fecha, dónde verlo)`. Si un test o una regla de lint ya lo impide, la entrada se borra: el test es la memoria.

- **410 tests que probaban a pydantic y a los propios tests** → un test por criterio de aceptación (2026-11-17, `AGENTS.md`, «Cómo se trabaja»).
- **ruff desde la raíz marcó `I001` en 10 tests: tomaba el paquete como de terceros** → `src` con las carpetas de los dos paquetes en `[tool.ruff]` (2026-11-18, `pyproject.toml`).
- **`uv run pytest` falló con «uv trampoline failed to canonicalize script path»: el `.venv` venía de otra copia del repo** → `uv sync --all-packages --extra cpu --reinstall-package pytest` (o el paquete cuyo ejecutable falle) (2026-11-25).


## Abierto

Dudas y cosas que parecen necesarias y no están en la spec: se anotan acá y no se resuelven por cuenta propia. Una línea por entrada: `**duda** — decide: quién; bloquea: qué o nada (fecha)`. Al resolverse, se borra.

- **Si un informe viejo se carga después de uno nuevo del mismo emisor, las alertas del nuevo no se recalculan: ¿spec con un test de carga en orden inverso?** — decide: la persona; bloquea: nada (2026-11-18).
- **El motor lee mal el apalancamiento negativo: no distingue caja neta de EBITDA negativo, no alerta cuando el EBITDA pasa a negativo (CEL-ML-20260304, FIPLASTO-ML-20250804) y marca «suba» cuando sigue negativo (FIPLASTO-ML-20260428). ¿Spec para el motor?** — decide: la persona; bloquea: nada (2026-11-18).
- **El parser `docling` lee el markdown por página de la ingesta, que no trae encabezados ni pies de página (capa `furniture`): una cita tomada de ahí no se ubica. ¿Sumarlos a la ingesta?** — decide: la persona; bloquea: nada (2026-11-18).
- **El OCR automático decide por documento entero (`umbral_caracteres_ocr`): una página escaneada dentro de un PDF con texto no recibe OCR. En los 126 no pasó. ¿OCR por página?** — decide: la persona; bloquea: nada (2026-11-18).
- **ScaleDown Extract (scaledown/extract en OpenRouter, USD 0,04 por M de entrada) como baseline barato de la fase D: devuelve fragmentos con posición, sin tool calling ni nuestro contrato; pediría un adaptador. ¿Probarlo en factores y citas?** — decide: la persona; bloquea: nada, no entra en EXP-003 (2026-11-19).
- **Alertas en `score`: no aplican el alcance. Con `*` en casi todo el corpus, solo importa en los 7 informes sin métricas (6 UNTREF y `ALUAR-FIX-20221005`): una alerta de un indicador ahí cuenta como error. ¿Aplicar el alcance a las alertas?** — decide: la persona; bloquea: nada (2026-11-20).
- **`backend/experimentos/src/oversaight_experimentos/evaluation/dataset.py`: un informe con factores y todas sus `region` vacías queda con `factor_regions = []` y `match_factors` lanza `IndexError`. Hoy no pasa. ¿Exigir `region`?** — decide: la persona; bloquea: nada (2026-11-20).
