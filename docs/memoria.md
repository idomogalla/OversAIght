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


## Abierto

Dudas y cosas que parecen necesarias y no están en la spec: se anotan acá y no se resuelven por cuenta propia.
Una línea por entrada: `**duda** — decide: quién; bloquea: qué o nada (fecha)`. Al resolverse, se borra.

- **`--extra docling` solo trae el torch de PyPI (en Linux, con CUDA): ¿fusionar Docling dentro de `cpu`/`cuda` para que
  CPU sea automático?** — decide: la persona; bloquea: nada, cambiaría los comandos de C04, C06 y C09 (2026-11-17).
