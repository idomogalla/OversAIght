# OversAIght

Un informe de calificación crediticia entra como PDF y sale como una ficha estructurada, con alertas trazables. Trabajo final de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (FCEN, UBA). Grupo 4.

Hay un solo pipeline, en `agent/`. El contrato es el v0.2 (`SPECS.md`).

| Carpeta | Contenido |
|---|---|
| `agent/` | Pipeline, baselines B1, B1.5 y B2, y evaluación. Ver [`agent/README.md`](agent/README.md) |
| `data/` | Manifiesto del corpus, ground truth y guía de etiquetado |
| `assets/` | Documento de arquitectura y plan de evaluación |
| `reports/experimentos/` | Fichas de experimentos. EXP-001 es la primera corrida |

```bash
make setup
make test
make b2
make all PROVIDER=gemini MODEL=gemini-3.5-flash-lite
```

`make test` no llama a ningún modelo. `pdftotext` tiene que ser el de poppler (`pdftotext -v`). Las claves van en el entorno (`OPENAI_API_KEY`, `OPENROUTER_API_KEY` o `GEMINI_API_KEY`) y no se escriben en el código.

Los PDF del corpus no se versionan. El manifiesto está en `data/corpus/manifest.csv`.
