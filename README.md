# OversAIght

Sistema agéntico que transforma informes públicos de calificación crediticia (CNV) en datos estructurados y alertas
trazables. Trabajo final de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del
Conocimiento (FCEN, UBA). Grupo 4.

| Carpeta | Contenido |
|---|---|
| `agent/` | Pipeline agéntico (contrato v0.2), baselines B1/B2 y evaluación — ver [`agent/README.md`](agent/README.md) |
| `workflow/` | MVP zero-shot (contrato v0.1: EBITDA + ratings) — ver [`workflow/README.md`](workflow/README.md) |
| `data/` | Manifiesto del corpus, ground truth y guía de etiquetado |
| `assets/` | Documento de arquitectura y plan de evaluación |

```bash
make setup && make test
make all PROVIDER=openai MODEL=gpt-5-mini     # B2 + B1 + agente + reporte
```
