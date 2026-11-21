# Changelog

## Unreleased

### Changed

- Queda un solo pipeline: `agent/`, con el contrato v0.2.
- Se retiraron el MVP de `workflow/` (EBITDA y cambio de nota), la app de Replit y la API que no usaba ese pipeline.
- La arquitectura de `assets/` vuelve a ser el documento original del 29 de octubre de 2026. La distancia al programa está en `DISTANCIA.md`.
- `make clean-runs` borra `runs/` y deja en su lugar las fichas de `reports/experimentos/`.

### Added

- `SPECS.md` con el contrato y el recorrido que el programa implementa.
- `AGENTS.md` con las reglas para trabajar en este repositorio.
- El `README.md` indica cómo correr con OpenAI, OpenRouter, Gemini u Ollama, y cómo definir la clave en la terminal.
- `agent/scripts/revisar_gt_json.py` para auditar métricas, calificaciones y factores de los JSON del ground truth.

### Fixed

- Auditoría y validación manual (`status: "reviewed"`) de los 9 JSON del ground truth (5 de Camuzzi / Fix SCR y 4 de Mercado Pago / Moody's Local) contra los PDFs originales, con registro de tiempos y correcciones en `review_log.csv`.
- Corrección del texto truncado en el factor `downgrade_trigger` de los 4 informes de Mercado Pago.
