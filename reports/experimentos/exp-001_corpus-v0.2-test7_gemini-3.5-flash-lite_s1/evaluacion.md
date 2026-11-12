# OversAIght — resultados de evaluación

Partición: **test** · documentos: 7 · estado del ground truth: prefilled_needs_review

> ⚠️ El ground truth todavía no fue revisado por una persona: resultados preliminares.

## Modelos

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Modelo | — | gemini-3.5-flash-lite | gemini-3.5-flash-lite | gemini-3.5-flash-lite | gemini-3.5-flash-lite |
| Prompt | — | zeroshot-0.2.0 | zeroshot-pdf-0.1.0 | agent-0.2.0 | agent-0.2.0 |

## Métricas tabulares (estricto: celda + valor + escala)

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Precision | 100.0% | 100.0% | 93.8% | 98.8% | 98.8% |
| Recall | 100.0% [100–100] | 71.5% [32–100] | 48.5% [23–80] | 98.8% [96–100] | 98.8% [96–100] |
| F1 | 100.0% [100–100] | 83.4% [48–100] | 63.9% [35–89] | 98.8% [96–100] | 98.8% [96–100] |
| TP / FP / FN | 501 / 0 / 0 | 358 / 0 / 143 | 243 / 16 / 258 | 495 / 6 / 6 | 495 / 6 / 6 |
| exactitud `currency_basis_date` | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| exactitud `scale` | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| exactitud `value` | 100.0% | 100.0% | 96.0% | 98.8% | 98.8% |

## Métricas tabulares (relajado: sin tipo de período)

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Precision | 100.0% | 100.0% | 96.1% | 98.8% | 98.8% |
| Recall | 100.0% [100–100] | 71.5% [32–100] | 49.7% [25–80] | 98.8% [96–100] | 98.8% [96–100] |
| F1 | 100.0% [100–100] | 83.4% [48–100] | 65.5% [39–89] | 98.8% [96–100] | 98.8% [96–100] |
| TP / FP / FN | 501 / 0 / 0 | 358 / 0 / 143 | 249 / 10 / 252 | 495 / 6 / 6 | 495 / 6 / 6 |
| exactitud `currency_basis_date` | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| exactitud `scale` | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| exactitud `value` | 100.0% | 100.0% | 96.1% | 98.8% | 98.8% |

## Calificaciones (nota)

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Precision | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Recall | 93.9% [89–100] | 97.0% [88–100] | 100.0% [100–100] | 100.0% [100–100] | 100.0% [100–100] |
| F1 | 96.9% [94–100] | 98.5% [94–100] | 100.0% [100–100] | 100.0% [100–100] | 100.0% [100–100] |
| TP / FP / FN | 31 / 0 / 2 | 32 / 0 / 1 | 33 / 0 / 0 | 33 / 0 / 0 | 33 / 0 / 0 |
| exactitud `action` | 87.1% | 100.0% | 100.0% | 100.0% | 100.0% |
| exactitud `currency_scope` | 100.0% | 62.5% | 51.5% | 39.4% | 36.4% |
| exactitud `outlook` | 100.0% | 100.0% | 93.9% | 100.0% | 100.0% |
| exactitud `previous_rating` | 100.0% | 59.4% | 84.8% | 66.7% | 66.7% |

## Factores cualitativos

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Precision | n/a | 100.0% | 100.0% | 79.2% | 86.8% |
| Recall | n/a | 95.9% [88–100] | 100.0% [100–100] | 65.3% [45–86] | 81.6% [61–100] |
| F1 | n/a | 97.9% [93–100] | 100.0% [100–100] | 71.6% [51–91] | 84.1% [67–100] |
| TP / FP / FN | 0 / 0 / 49 | 57 / 0 / 2 | 57 / 0 / 0 | 38 / 10 / 17 | 46 / 7 / 9 |
| exactitud `category` | — | 73.7% | 71.9% | 65.8% | 69.6% |
| exactitud `polarity` | — | 93.0% | 93.0% | 84.2% | 91.3% |

## Evidencia, alertas y economía

| | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| Evidencia verificada literal | 100.0% | 77.2% | 85.2% | 93.4% | 92.8% |
| Fecha del informe correcta | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Alertas: precision vs. referencia | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| Alertas: recall vs. referencia | 100.0% | 58.8% | 88.2% | 100.0% | 100.0% |
| Eventos clave detectados | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 |
| Latencia media por informe (s) | 0.13 | 36.33 | 34.33 | 61.68 | 81.10 |
| Llamadas al LLM por informe | 0.00 | 1.00 | 1.00 | 10.71 | 9.86 |
| Tokens entrada / salida por informe | 0 / 0 | 14228 / 18443 | 9253 / 9855 | 215064 / 8245 | 191644 / 8591 |
| Costo USD por informe | 0.0000 | — | — | — | — |
| Minutos de revisión humana por informe | — | — | — | — | — |

## Errores más frecuentes

- **B2 reglas**: sin errores
- **B1 zero-shot**: sin errores
- **B1.5 zero-shot PDF**: metrics:valor_incorrecto (10), metrics:celda_inexistente (6)
- **Agente (agent_gemini-3.5-flash-lite)**: factors:factor_sin_correspondencia (10), metrics:valor_incorrecto (6)
- **Agente (agent_gemini-3.5-flash-lite_valcol)**: factors:factor_sin_correspondencia (7), metrics:valor_incorrecto (6)

## Por documento (F1 métricas / ratings / factores)

| Documento | B2 reglas | B1 zero-shot | B1.5 zero-shot PDF | Agente (agent_gemini-3.5-flash-lite) | Agente (agent_gemini-3.5-flash-lite_valcol) |
|---|---|---|---|---|---|
| camuzzi_fix_2025-04-21 | 100.0% / 100.0% / — | — / 100.0% / 100.0% | 57.1% / 100.0% / 100.0% | 100.0% / 100.0% / 92.3% | 100.0% / 100.0% / 100.0% |
| camuzzi_fix_2025-07-28 | 100.0% / 100.0% / — | 100.0% / 80.0% / 100.0% | 22.4% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| mercadopago_moodys_2025-09-24 | 100.0% / 100.0% / — | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 34.3% | 100.0% / 100.0% / 100.0% |
| camuzzi_fix_2025-10-13 | 100.0% / 100.0% / — | — / 100.0% / 83.3% | 34.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 95.7% |
| mercadopago_moodys_2025-10-16 | 100.0% / 92.3% / — | 100.0% / 100.0% / 100.0% | 96.7% / 100.0% / 100.0% | 100.0% / 100.0% / 40.0% | 100.0% / 100.0% / 36.4% |
| mercadopago_moodys_2026-02-13 | 100.0% / 93.3% / — | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 30.8% | 100.0% / 100.0% / 46.2% |
| camuzzi_fix_2026-03-09 | 100.0% / 100.0% / — | 100.0% / 100.0% / 100.0% | 8.5% / 100.0% / 100.0% | 92.3% / 100.0% / 92.3% | 92.3% / 100.0% / 100.0% |

IC 95% por bootstrap sobre documentos (1000 remuestreos). Con pocos documentos los intervalos son anchos: el estudio es exploratorio.
