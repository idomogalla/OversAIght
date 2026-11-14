# Changelog

## Unreleased

### Changed

- Queda un solo pipeline: `agent/`, con el contrato v0.2.
- Se retiraron el MVP de `workflow/` (EBITDA y cambio de nota), la app de Replit y la API que no usaba ese pipeline.
- La sección 6.2 de la arquitectura describe el contrato de `agent/oversaight_agent/schema.py`.
- `make clean-runs` borra `runs/` y deja en su lugar las fichas de `reports/experimentos/`.

### Added

- `SPECS.md` con el contrato y el recorrido que el programa implementa.
- `AGENTS.md` con las reglas para trabajar en este repositorio.
- El `README.md` indica cómo correr con OpenAI, OpenRouter, Gemini u Ollama, y cómo definir la clave en la terminal.
