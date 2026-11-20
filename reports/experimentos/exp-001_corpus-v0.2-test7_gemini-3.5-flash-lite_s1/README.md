# EXP-001 · Baselines vs. agente · corpus v0.2 · gemini-3.5-flash-lite · semilla 1

| | |
|---|---|
| Fecha de las corridas | 2026-11-12 |
| Rama | `agente-v0.3` (base `agente-v0.2`, f522586) |
| Modelo | `gemini-3.5-flash-lite` (Gemini API, plan gratuito, vía endpoint OpenAI-compatible) |
| Semilla | 1: una corrida por sistema. Gemini no acepta `seed`, así que el número solo identifica la repetición |
| Esquema / prompts | esquema `0.2` · `zeroshot-0.2.0` · `zeroshot-pdf-0.1.0` · `agent-0.2.0` |
| Parser | `pdftotext -layout` de poppler 25.07 (no el de xpdf) |
| Ground truth | `data/ground_truth/reports/` en estado `prefilled_needs_review`; 38 celdas verificadas contra la anotación manual |
| Partición puntuada | `test` (7 informes); los 9 se procesan en orden cronológico para el historial y las alertas |

## Informes

| doc_id | Emisor | Calificadora | Fecha | Tipo | Partición |
|---|---|---|---|---|---|
| camuzzi_fix_2025-02-13 | Camuzzi Gas Pampeana S.A. | FIX SCR | 2025-02-13 | Informe Integral | dev |
| camuzzi_fix_2025-04-21 | Camuzzi Gas Pampeana S.A. | FIX SCR | 2025-04-21 | Informe de Actualización | test |
| mercadopago_moodys_2025-07-10 | Mercado Pago Servicios de Procesamiento S.R.L. | Moody's Local AR | 2025-07-10 | Informe inicial completo | dev |
| camuzzi_fix_2025-07-28 | Camuzzi Gas Pampeana S.A. | FIX SCR | 2025-07-28 | Informe de Actualización | test |
| mercadopago_moodys_2025-09-24 | Mercado Pago Servicios de Procesamiento S.R.L. | Moody's Local AR | 2025-09-24 | Informe de revisión completo | test |
| camuzzi_fix_2025-10-13 | Camuzzi Gas Pampeana S.A. | FIX SCR | 2025-10-13 | Informe de Actualización | test |
| mercadopago_moodys_2025-10-16 | Mercado Pago Servicios de Procesamiento S.R.L. | Moody's Local AR | 2025-10-16 | Informe de revisión completo | test |
| mercadopago_moodys_2026-02-13 | Mercado Pago Servicios de Procesamiento S.R.L. | Moody's Local AR | 2026-02-13 | Informe de revisión completo | test |
| camuzzi_fix_2026-03-09 | Camuzzi Gas Pampeana S.A. | FIX SCR | 2026-03-09 | Informe de Actualización | test |

Hashes y fuente: `data/corpus/manifest.csv`.

**Partición actual (desde el 2026-11-17):** el manifiesto contiene 126 informes con una partición
temporal: `dev` hasta 2025 inclusive y `test` en 2026 (107/19). Los nueve informes de esta ficha
se identifican con `lote == grupo`: siete quedan en `dev` y dos en `test`
(`mercadopago_moodys_2026-02-13` y `camuzzi_fix_2026-03-09`). La tabla y los resultados de EXP-001 conservan
la partición histórica de siete informes `test`; no se recalcularon y no son directamente comparables con
una evaluación que use la partición actual.

## Sistemas y corridas

| Sistema | Corrida | Qué es |
|---|---|---|
| B2 | `deterministic` | Reglas sobre las tablas y regex para las calificaciones; sin LLM |
| B1 | `zero_shot_gemini-3.5-flash-lite` | Un único prompt con el texto parseado; sin herramientas ni validación |
| B1.5 | `zero_shot_pdf_gemini-3.5-flash-lite` | Igual que B1, pero con el PDF adjunto y sin parser |
| Agente (validación original) | `agent_gemini-3.5-flash-lite` | Tool calling con validación y reintento; controles de v0.2 |
| Agente (validaciones nuevas) | `agent_gemini-3.5-flash-lite_valcol` | El mismo agente, con `value_wrong_column` y `label_not_alias` |

Las predicciones no se versionan (contienen texto de los informes). Se guardan en la carpeta de corridas del equipo
(`OVERSAIGHT_RUNS_DIR`).

## Resultados (partición test)

| | B2 | B1 | B1.5 | Agente (val. original) | Agente (val. nuevas) |
|---|---|---|---|---|---|
| F1 métricas tabulares | 100% | 83,4% | 63,9% | 98,8% | 98,8% |
| F1 calificaciones | 96,9% | 98,5% | 100% | 100% | 100% |
| F1 factores cualitativos | n/a | 97,9% | 100% | 71,6% | 84,1% |
| Recall de alertas | 100% | 58,8% | 88,2% | 100% | 100% |
| Latencia media por informe | 0,1 s | 36 s | 34 s | 62 s | 81 s |
| Llamadas al LLM por informe | 0 | 1 | 1 | 10,7 | 9,9 |
| Tokens de entrada por informe | 0 | 14.228 | 9.253 | 215.064 | 191.644 |

Detalle completo, con intervalos de confianza por bootstrap: [`evaluacion.md`](evaluacion.md). Verificación contra la
anotación manual: [`anotacion_manual.md`](anotacion_manual.md).

### Router contra el ground truth (métricas, 9 informes)

| Agente | Aprobadas correctas | Aprobadas incorrectas | En revisión, correctas | En revisión, incorrectas |
|---|---|---|---|---|
| Validación original | 636 | 6 | 8 | 0 |
| Validaciones nuevas | 636 | 0 | 4 | 6 |

### Validación de columna sobre el ground truth

- Falsos positivos: 0 de 650 celdas.
- Cruces de columna sintéticos detectados: 85,5% (Moody's 98,1%, FIX 78,9%).

## Observaciones

1. En métricas tabulares, B2 alcanza el máximo con este corpus (2 emisores, tablas regulares).
2. Entre los sistemas con LLM, el parser y la validación pesan en las cifras: B1.5 redondea valores, toma la tabla
   resumida de la página 1 y confunde columnas; B1 omite tablas completas en 2 informes.
3. En factores cualitativos, los sistemas de un solo prompt superan al agente. En Moody's el agente cita párrafos
   narrativos en lugar de las viñetas de fortalezas y debilidades.
4. El error del agente en métricas es de concepto: carga «Flujo generado por las Operaciones (FGO)» como
   `flujo_caja_operativo` (6 celdas de camuzzi_fix_2026-03-09). Con `label_not_alias` esas celdas pasan de aprobadas
   a revisión humana.
5. El F1 de factores del agente cambia entre corridas con el mismo modelo y prompt (71,6% contra 84,1%): la diferencia
   no se puede atribuir a las validaciones sin repetir las corridas.

## Limitaciones

- Una corrida por sistema, salvo el agente; hacen falta repeticiones para estimar la varianza.
- 7 informes puntuados de 2 emisores y 2 calificadoras: los intervalos de confianza son anchos.
- El ground truth está pre-anotado; la verificación manual cubre 38 celdas de 2 informes.
- Las conclusiones valen para `gemini-3.5-flash-lite`, que es el modelo más chico de la familia.

## Reproducción

```bash
export OVERSAIGHT_RUNS_DIR=<carpeta de corridas>   # opcional; por defecto runs/
make b2
make b1  PROVIDER=gemini MODEL=gemini-3.5-flash-lite
make b15 PROVIDER=gemini MODEL=gemini-3.5-flash-lite
make agent PROVIDER=gemini MODEL=gemini-3.5-flash-lite
uv run oversaight score <corridas...> --split test --out <carpeta>/evaluacion.md
uv run python backend/scripts/compare_manual_annotation.py --runs <corridas...> --out <carpeta>/anotacion_manual.md
```

El Makefile se retiró el 2026-11-18. Equivalentes con la CLI:

```bash
uv run oversaight predict --system deterministic --split test --run-name deterministic
uv run oversaight predict --system zero_shot --split test --provider gemini --model gemini-3.5-flash-lite --run-name zero_shot_gemini-3.5-flash-lite
uv run oversaight predict --system zero_shot_pdf --split test --provider gemini --model gemini-3.5-flash-lite --run-name zero_shot_pdf_gemini-3.5-flash-lite
uv run oversaight predict --system agent --split test --provider gemini --model gemini-3.5-flash-lite --run-name agent_gemini-3.5-flash-lite
```

Con el manifiesto actual, `predict` procesa los 126 informes y `--split test` puntúa 19: estos comandos no
reproducen la partición de siete informes de esta ficha.
