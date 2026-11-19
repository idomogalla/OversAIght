# Memoria

Lo que hay que saber antes de trabajar y no se ve en el código. Se lee en cada sesión, así que es corta:
60 líneas como máximo (lo comprueba `backend/tests/test_docs.py`). Si está llena, se poda antes de sumar.

## No repetir

Fallos reales que ya tienen solución: no los vuelvas a implementar ni a proponer. Una línea por entrada:
`**qué falló** → qué se hace en su lugar (fecha, dónde verlo)`. Si un test o una regla de lint ya lo impide,
la entrada se borra: el test es la memoria.

- **Ground truth en 7 tablas enlazadas por `dato_id`/`orden`, con escritor e importadores en el repo** → una
  fila por dato con su evidencia en la misma fila, y el paquete solo lee (2026-11-17, `backend/GUIA_GROUND_TRUTH.md`).
- **410 tests que probaban a pydantic y a los propios tests** → un test por criterio de aceptación
  (2026-11-17, `AGENTS.md`, «Cómo se trabaja»).
- **ruff desde la raíz marcó `I001` en 10 tests: tomaba `oversaight_agent` como paquete de terceros** →
  `src = ["backend/src"]` en `[tool.ruff]` (2026-11-18, `pyproject.toml`).
- **`docker build` falla al bajar RapidOCR: `CERTIFICATE_VERIFY_FAILED`, certificado `blocking.asus.hns.tm`** → es el
  router ASUS (AiProtection) en la red de la máquina, no el `Dockerfile`: `docker build --add-host
  cdn-lfs-cn-1.modelscope.cn=<IP del host>` con la IP que da `nslookup` en Windows (2026-11-19, `Dockerfile`).


## Abierto

Dudas y cosas que parecen necesarias y no están en la spec: se anotan acá y no se resuelven por cuenta propia.
Una línea por entrada: `**duda** — decide: quién; bloquea: qué o nada (fecha)`. Al resolverse, se borra.

- **`--extra docling` solo trae el torch de PyPI (en Linux, con CUDA): ¿fusionar Docling dentro de `cpu`/`cuda` para que
  CPU sea automático?** — decide: la persona; bloquea: nada, cambiaría los comandos de C04, C06 y C09 (2026-11-17).
- **`ingestar` lee `version("docling")` fuera del `try`: sin el extra lanza en vez de dejar `ERROR`. ¿Moverlo
  adentro?** — decide: la persona; bloquea: nada (los tests lo reemplazan con monkeypatch) (2026-11-18).
- **Si un informe viejo se carga después de uno nuevo del mismo emisor, las alertas del nuevo no se recalculan:
  ¿spec con un test de carga en orden inverso?** — decide: la persona; bloquea: nada (2026-11-18).
- **El motor lee mal el apalancamiento negativo: no distingue caja neta de EBITDA negativo, no alerta cuando el
  EBITDA pasa a negativo (CEL-ML-20260304, FIPLASTO-ML-20250804) y marca «suba» cuando sigue negativo
  (FIPLASTO-ML-20260428). ¿Spec para el motor?** — decide: la persona; bloquea: nada (2026-11-18).
- **`data/ground_truth/gt_ratings.csv`: varias notas Moody's 2026 dicen `MANTIENE` con `rating_anterior` igual a la nota actual,
  distinta del informe previo del corpus (CGC, YPFEE, ACA, CEL, FIPLASTO): falta un informe intermedio. ¿Sumarlo?**
  — decide: la persona; bloquea: nada (2026-11-18).
- **`backend/README.md` muestra «Eventos clave 5/5» de B2, medido con los 5 eventos viejos: volver a correr B2
  con poppler sobre los 84 y actualizar la tabla** — decide: la persona; bloquea: nada (2026-11-18).
- **El parser `docling` lee el markdown por página de la ingesta, que no trae encabezados ni pies de página
  (capa `furniture`): una cita tomada de ahí no se ubica. ¿Sumarlos a la ingesta?** — decide: la persona; bloquea: nada (2026-11-18).
- **El OCR automático decide por documento entero (`umbral_caracteres_ocr`): una página escaneada dentro de un PDF
  con texto no recibe OCR. En los 126 no pasó. ¿OCR por página?** — decide: la persona; bloquea: nada (2026-11-18).
- **`data/corpus/manifest.csv`: `agency` mezcla `FIX_SCR` con `FIX SCR` y `MOODYS_LOCAL_AR` con `Moody's Local AR` (las 9 del
  grupo usan la segunda). ¿Unificar en el manifest (B02)?** — decide: la persona; bloquea: nada, EXP-002 normaliza en su script (2026-11-19).
- **`data/ground_truth/review_log.csv` tiene solo el encabezado: sin minutos de revisión humana. ¿Recuperarlos para
  EXP-003?** — decide: la persona; bloquea: la métrica de revisión de EXP-003, no a B2 ni B2b (2026-11-19).
