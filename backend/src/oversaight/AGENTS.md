# Sistema

Reglas del paquete `oversaight`. Capas, imports y topes: `ARCHITECTURE.md` y `ruff.toml`, controlados por tests.

- El contrato 0.2 (`schema.py`) cambia solo si lo pide una spec.
- Solo `llm.py` importa `openai` y `langchain_openai`. Ningún CUIT ni `doc_id` concreto en el código.
- Nunca lee `data/experimentos/`: lo que necesite se copia a los CSV del sistema.
- Si cambiás un archivo que cambia lo que se extrae o se ingiere, sumalo a `deploy/rutas-extraccion.txt` o
  `deploy/rutas-ingesta.txt` (un test lo exige).
- Si cambia lo que el programa hace, en el mismo cambio: `SPECS.md`, la fila de `DISTANCIA.md` y el documento que
  `docs/impacto.txt` asocia a lo que tocaste.
- La base local migra al escribir, no al leer: ver el paso 2 de la revisión previa en `specs/README.md`.
