# Cómo trabajar en este repo

OversAIght tiene un solo pipeline: `agent/`. El contrato es el v0.2 de `agent/oversaight_agent/schema.py`, descrito en `SPECS.md`.

## Qué hacer

- Un cambio de comportamiento va en el módulo que ya lo hace (`agent.py`, `validation.py`, `alerts.py`, `baselines/`). No abras un segundo paquete.
- En ese mismo cambio, actualizá la fila de `DISTANCIA.md` y, si cambia lo que el programa hace, `SPECS.md`. La arquitectura de `assets/` es la propuesta: no la reescribas para que describa el código.
- B1 y B1.5 viven en `baselines/zero_shot.py`. B2 vive en `baselines/deterministic.py`. Se eligen con `oversaight predict --system`.
- Corré `make test` antes de dar por cerrado un cambio. No llama a APIs.
- La clave va en el entorno. No la escribas en código, notebooks, commits ni en el chat, y no la imprimas.
- Si una corrida falla, el cambio siguiente agrega solo lo que esa falla pide.

## Qué no hacer

- No recrees `workflow/`, una UI ni una API.
- No cambies el pedido de extracción para que un número de evaluación quede mejor.
- No versiones PDFs, predicciones, `runs/` ni bases SQLite. Contienen texto de los informes.
- No uses `make clean-runs` para borrar `reports/experimentos/`.
