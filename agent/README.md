# OversAIght — agente de extracción, alertas y evaluación (`oversaight-agent`)

Paquete del workspace `uv` que implementa el pipeline del Proyecto IAA sobre el contrato de extracción **v0.2**:

```
PDF ─► parseo (pdftotext -layout) ─► agente LLM con herramientas ─► validación + router ─► SQLite (historial)
                                        ▲          │                                         │
                                        └─ errores ┘ (reintento)                             ▼
                                                                          alertas determinísticas ─► justificación con grounding
```

Este es el único pipeline del repositorio. El contrato está en `schema.py`.

## Qué hay

| Módulo | Rol |
|---|---|
| `schema.py` | Contrato v0.2 (Pydantic): calificaciones con perspectiva/acción/nota anterior, 13 métricas de catálogo con período, escala y base monetaria, factores cualitativos, evidencia obligatoria (página + cita literal), origen `extracted`/`derived`/`inferred`. |
| `catalog.py` | Catálogo cerrado de métricas y alias por agencia; categorías de factores. El LLM no crea conceptos. |
| `parsing.py` | PDF → texto por página con layout (pdftotext → pdfplumber → pypdf). Docling se enchufa como otro backend. |
| `llm.py` | Cliente agnóstico (API compatible con OpenAI): **openai, openrouter, gemini, ollama**. Registra tokens, latencia y costo por etapa (`pricing.json`). |
| `agent.py` | Agente con tool calling. Herramientas: `submit_report_info`, `get_issuer_history`, `submit_ratings`, `submit_financial_table`, `submit_factors`, `search_document`, `read_pages`, `finish`. Cada `submit_*` valida contra el PDF y devuelve los errores para que el modelo corrija. |
| `validation.py` | Controles determinísticos: cita literal en la página, valor presente en la página, escala de rating por agencia, coherencia acción ↔ nota anterior, período, margen ≈ EBITDA/ventas, deuda neta ≤ deuda bruta, **valor bajo el encabezado de período correcto** (`value_wrong_column`, por alineación del layout) y **rótulo dentro de los alias del catálogo** (`label_not_alias`, advertencia). |
| `router.py` | Aprobar / revisión humana / bloquear por observación; modos `calibration`, `supervised`, `autonomous`. |
| `store.py` | Historial por emisor (CUIT del nombre de archivo CNV): informes, JSON crudo, observaciones tipadas, alertas. Sin fuga temporal. |
| `ratings.py` | Escalas FIX (`(arg)` LP y CP) y Moody's Local (`.ar`, `ML A-x.ar`); notches. Escala desconocida = error, no se adivina. |
| `alerts.py` | Cambio de nota (notches), de perspectiva, retiro; umbrales de apalancamiento y cobertura; caída de margen; caída real de EBITDA/ventas **dentro del mismo informe**; reexpresiones vs. discrepancias. Tolerancia según la precisión publicada. |
| `narrative.py` | Justificación por plantilla; redacción LLM opcional que se descarta si menciona cifras o páginas que no están en la alerta. |
| `baselines/zero_shot.py` | **B1**: mismo modelo y reglas, un único prompt, sin herramientas, validación ni historial. **B1.5** (`extract_zero_shot_pdf`): igual que B1 pero con el PDF adjunto y sin parser, como haría alguien que le pasa el informe a un LLM. |
| `baselines/deterministic.py` | **B2**: reglas sobre las tablas (columnas por posición, filas por alias exacto) y regex para ratings. Sin LLM. |
| `evaluation/` | Matching, P/R/F1 con IC bootstrap por documento, alertas derivadas, eventos clave, latencia, tokens, costo y minutos humanos. |

## Uso

```bash
make setup                                  # uv sync (requiere poppler-utils para pdftotext)
make test                                   # tests del agente, sin llamadas pagas
export OPENAI_API_KEY=...                   # o GEMINI_API_KEY / OPENROUTER_API_KEY; ollama no requiere key
make all PROVIDER=openai MODEL=gpt-5-mini   # B2 + B1 + B1.5 + agente + reporte en reports/evaluacion.md
make all PROVIDER=gemini MODEL=gemini-3.5-flash-lite   # plan gratuito de Gemini
make agent PROVIDER=gemini MODEL=gemini-3.5-flash-lite RESUME=1   # retoma tras agotar la cuota diaria
make ingest PDFS='data/corpus/pdf/*.pdf'    # pipeline completo con historial y alertas (runs/oversaight.sqlite)
```

Cada corrida queda en `runs/<sistema>_<modelo>/` (`meta.json` + una predicción por informe con tokens, latencia y traza
de herramientas). `make eval` compara todas las corridas presentes.

**El `pdftotext` tiene que ser el de poppler.** En Windows, Git trae el de xpdf (`Git\ucrt64\bin`) y, si queda primero en el
PATH, cambia el layout del texto: B2 pierde filas y la evaluación deja de ser comparable con el ground truth
(`pdftotext -v` debe decir poppler).

Los PDFs van en `data/corpus/pdf/` (no se versionan; `data/corpus/manifest.csv` tiene los hashes y la partición).

## Evaluación

- Ground truth: `data/ground_truth/` (guía en `GUIA_ETIQUETADO.md`). 9 informes, 650 celdas, 39 calificaciones, 62 factores,
  5 eventos clave. **Estado: pre-anotado, pendiente de revisión humana.**
- Partición: `dev` = primer informe de cada emisor; `test` = 7 restantes. Todos los sistemas procesan el corpus completo en
  orden cronológico (las alertas dependen del informe anterior); la partición define qué se puntúa.
- Grupos: métricas tabulares (estricto y relajado), calificaciones, factores (no aplica a B2), evidencia verificada,
  alertas vs. referencia, eventos clave, latencia, llamadas, tokens, costo y minutos de revisión.

### Resultado con B2 sobre el corpus actual

| | B2 (reglas) |
|---|---|
| Métricas tabulares, F1 estricto | **100%** (501/501 en test) |
| Calificaciones, F1 | 96,9% (no lee instrumentos con el nombre partido en dos líneas) |
| Eventos clave | 5/5 |

Con dos emisores y dos calificadoras de tablas muy regulares, **las reglas ya resuelven las variables tabulares**: la
hipótesis (b) no se puede sostener para lo tabular con este corpus. El aporte medible del LLM está en factores cualitativos,
acciones de calificación y robustez ante formatos nuevos. Ver la sección «Próximos pasos».

## Decisiones de diseño

1. **Tabla como estructura, no como celdas sueltas.** El agente declara las columnas una vez (cierre, duración, tipo) y
   envía filas con valores literales; Python expande a observaciones. Menos tokens de salida y menos errores
   período ↔ valor.
2. **Montos solo se comparan dentro del mismo informe.** Cada informe reexpresa en otra moneda constante/homogénea
   (EBITDA dic-24 de Mercado Pago: 47.981 → 50.866 → 53.901 en tres informes); entre informes solo se comparan ratios, y
   las diferencias de montos se registran como `data_restatement` informativa, no como variación económica.
3. **Tolerancia según la precisión publicada.** FIX imprime `(1)` donde la tabla en USD dice `(0,67)`: un salto de
   apalancamiento tiene que superar el umbral descontando medio dígito impreso.
4. **SQLite en lugar de PostgreSQL** para que el TP corra con `make` sin servicios; el esquema lógico es el de la
   sección 6 del documento de arquitectura y migra cambiando el driver.
5. **Sin framework de agentes.** El loop de tool calling tiene ~150 líneas, es auditable y corre igual contra los cuatro
   proveedores.

## Próximos pasos

La distancia a la propuesta está en [`DISTANCIA.md`](../DISTANCIA.md).

- Revisar el ground truth (estado `prefilled_needs_review`) y adjudicar una muestra con dos anotadores.
- Correr `make all` con el modelo elegido, y con un modelo local vía Ollama para la comparación de costo.
- **Ampliar el corpus** con emisores de otros sectores y otras calificadoras/formatos (otras plantillas de FIX y Moody's,
  informes con cambio de cierre de ejercicio, informes abreviados) para que la comparación contra B2 sea informativa.
- Medir minutos de revisión humana (`data/ground_truth/review_log.csv`) por sistema.
- Ablaciones del agente: sin `get_issuer_history`, sin validación en `submit_*` (equivale a E1/E2 del documento).
