# OversAIght

Un informe de calificación crediticia entra como PDF y sale como una ficha estructurada, con alertas trazables. Trabajo final de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (FCEN, UBA). Grupo 4.

Hay un solo pipeline, en `backend/`. El contrato es el v0.2 (`SPECS.md`).

| Carpeta                 | Contenido                                                                                     |
|-------------------------|-----------------------------------------------------------------------------------------------|
| `backend/`              | Pipeline, baselines B1, B1.5 y B2, y evaluación. Ver [`backend/README.md`](backend/README.md) |
| `data/`                 | Manifiesto del corpus, ground truth y guía de etiquetado                                      |
| `assets/`               | Documento de arquitectura y plan de evaluación                                                |
| `reports/experimentos/` | Fichas de experimentos. EXP-001 es la primera corrida                                         |

## Cómo ejecutarlo

```bash
make setup
make test
```

`make test` no llama a ningún modelo. `pdftotext` tiene que ser el de poppler (`pdftotext -v`). Los PDF del corpus van en `data/corpus/pdf/` y el manifiesto está en `data/corpus/manifest.csv`. `data/` es local: no se versiona.

Cada persona usa el proveedor que tenga. El default del `Makefile` es OpenAI. La clave va en el entorno y no se escribe en el código.

| Proveedor      | Comando                                                | Clave                |
|----------------|--------------------------------------------------------|----------------------|
| OpenAI         | `make all PROVIDER=openai MODEL=gpt-5-mini`            | `OPENAI_API_KEY`     |
| OpenRouter     | `make all PROVIDER=openrouter MODEL=openai/gpt-5-mini` | `OPENROUTER_API_KEY` |
| Gemini         | `make all PROVIDER=gemini MODEL=gemini-3.5-flash-lite` | `GEMINI_API_KEY`     |
| Ollama (local) | `make agent PROVIDER=ollama MODEL=qwen2.5:14b`         | ninguna              |

El programa lee la clave del entorno de la terminal. No lee un archivo `.env`. En la misma terminal donde vas a correr `make`, y con la clave del proveedor que elijas:

```bash
export OPENAI_API_KEY='la-clave'
# export OPENROUTER_API_KEY='la-clave'
# export GEMINI_API_KEY='la-clave'
```

Eso vale solo para esa terminal. Para que quede en las terminales nuevas de macOS, la misma línea va en `~/.zshrc` y después se abre otra terminal. En PowerShell, para esa ventana: `$env:OPENAI_API_KEY = 'la-clave'`.

Para comprobar que está definida, sin imprimirla: `[ -n "$OPENAI_API_KEY" ] && echo definida`. Si falta, `make` corta con `Falta OPENAI_API_KEY para el proveedor openai.` Gemini también acepta `GOOGLE_API_KEY` si `GEMINI_API_KEY` no está.

`make all` corre B2, B1, B1.5 y el agente, y escribe el reporte. `make b2` no llama a ninguna API. `make b1` y `make agent` corren con cualquiera de los cuatro. B1.5 manda el PDF crudo y no corre con Ollama.

Si se agota la cuota diaria de Gemini, `make agent PROVIDER=gemini MODEL=gemini-3.5-flash-lite RESUME=1` retoma los informes que faltan. EXP-001 se corrió con Gemini; es una corrida, no el proveedor del proyecto.
