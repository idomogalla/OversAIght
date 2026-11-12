# Anotación manual vs. ground truth y corridas

Filas manuales comparadas: 38 (de Reportes_anotacion_manual.xlsx). Filas omitidas: 42.

## Resumen (filas que coinciden con la anotación manual)

| Fuente | Coinciden | Distintas | Faltan |
|---|---|---|---|
| GT (Hugo) | 38 | 0 | 0 |
| deterministic | 38 | 0 | 0 |
| zero_shot_gemini-3.5-flash-lite | 38 | 0 | 0 |
| zero_shot_pdf_gemini-3.5-flash-lite | 13 | 5 | 20 |
| agent_gemini-3.5-flash-lite | 38 | 0 | 0 |
| agent_gemini-3.5-flash-lite_valcol | 37 | 0 | 1 |

## Detalle

| Fila | Informe | Métrica | Período | Manual | GT (Hugo) | deterministic | zero_shot_gemini-3.5-flash-lite | zero_shot_pdf_gemini-3.5-flash-lite | agent_gemini-3.5-flash-lite | agent_gemini-3.5-flash-lite_valcol |
|---|---|---|---|---|---|---|---|---|---|---|
| 44 | camuzzi_fix_2026-03-09 | ebitda | 2025-09 ltm | 101978.0 | ok | ok | ok | falta | ok | ok |
| 45 | camuzzi_fix_2026-03-09 | margen_ebitda | 2025-09 ltm | 0.1474 | ok | ok | ok | falta | ok | ok |
| 46 | camuzzi_fix_2026-03-09 | deuda_total_ebitda | 2025-09 ltm | 1,25x | ok | ok | ok | falta | ok | ok |
| 47 | camuzzi_fix_2026-03-09 | deuda_neta_ebitda | 2025-09 ltm | 0,60x | ok | ok | ok | falta | ok | ok |
| 48 | camuzzi_fix_2026-03-09 | ebitda_intereses | 2025-09 ltm | 4,14x | ok | ok | ok | falta | ok | ok |
| 49 | camuzzi_fix_2026-03-09 | ebitda | 2025-09 interim | 85293.0 | ok | ok | ok | distinto (101.978) | ok | ok |
| 50 | camuzzi_fix_2026-03-09 | margen_ebitda | 2025-09 interim | 14.79 | ok | ok | ok | distinto (14,74) | ok | ok |
| 51 | camuzzi_fix_2026-03-09 | deuda_total_ebitda | 2025-09 interim | 1,12x | ok | ok | ok | distinto (1,25) | ok | ok |
| 52 | camuzzi_fix_2026-03-09 | deuda_neta_ebitda | 2025-09 interim | 0,54x | ok | ok | ok | distinto (0,60) | ok | ok |
| 53 | camuzzi_fix_2026-03-09 | ebitda_intereses | 2025-09 interim | 3,73x | ok | ok | ok | distinto (4,14) | ok | ok |
| 54 | camuzzi_fix_2026-03-09 | ebitda | 2024-12 fiscal_year | 97816.0 | ok | ok | ok | falta | ok | ok |
| 55 | camuzzi_fix_2026-03-09 | margen_ebitda | 2024-12 fiscal_year | 0.153 | ok | ok | ok | falta | ok | ok |
| 56 | camuzzi_fix_2026-03-09 | deuda_total_ebitda | 2024-12 fiscal_year | 0,30x | ok | ok | ok | falta | ok | ok |
| 57 | camuzzi_fix_2026-03-09 | deuda_neta_ebitda | 2024-12 fiscal_year | 0,20x | ok | ok | ok | falta | ok | ok |
| 58 | camuzzi_fix_2026-03-09 | ebitda_intereses | 2024-12 fiscal_year | 27,45x | ok | ok | ok | falta | ok | ok |
| 59 | camuzzi_fix_2026-03-09 | ebitda | 2023-12 fiscal_year | -7778.0 | ok | ok | ok | falta | ok | ok |
| 60 | camuzzi_fix_2026-03-09 | margen_ebitda | 2023-12 fiscal_year | -0.0174 | ok | ok | ok | falta | ok | ok |
| 61 | camuzzi_fix_2026-03-09 | deuda_total_ebitda | 2023-12 fiscal_year | 0,0x | ok | ok | ok | falta | ok | ok |
| 62 | camuzzi_fix_2026-03-09 | deuda_neta_ebitda | 2023-12 fiscal_year | 4,37x | ok | ok | ok | falta | ok | ok |
| 63 | camuzzi_fix_2026-03-09 | ebitda_intereses | 2023-12 fiscal_year | -2,11x | ok | ok | ok | falta | ok | ok |
| 64 | camuzzi_fix_2026-03-09 | ebitda | 2022-12 fiscal_year | 56658.0 | ok | ok | ok | falta | ok | ok |
| 65 | camuzzi_fix_2026-03-09 | margen_ebitda | 2022-12 fiscal_year | 0.1148 | ok | ok | ok | falta | ok | ok |
| 66 | camuzzi_fix_2026-03-09 | deuda_total_ebitda | 2022-12 fiscal_year | 0,0x | ok | ok | ok | falta | ok | ok |
| 67 | camuzzi_fix_2026-03-09 | deuda_neta_ebitda | 2022-12 fiscal_year | -0,34x | ok | ok | ok | falta | ok | ok |
| 68 | camuzzi_fix_2026-03-09 | ebitda_intereses | 2022-12 fiscal_year | 6,89x | ok | ok | ok | falta | ok | ok |
| 69 | camuzzi_fix_2026-03-09 | rating LP | - | AA- | ok | ok | ok | ok | ok | ok |
| 70 | mercadopago_moodys_2026-02-13 | margen_ebitda | 2025-09 interim | 25,4% | ok | ok | ok | ok | ok | ok |
| 71 | mercadopago_moodys_2026-02-13 | deuda_total_ebitda | 2025-09 interim | 2,3x | ok | ok | ok | ok | ok | ok |
| 72 | mercadopago_moodys_2026-02-13 | deuda_neta_ebitda | 2025-09 interim | 1,2x | ok | ok | ok | ok | ok | ok |
| 73 | mercadopago_moodys_2026-02-13 | margen_ebitda | 2024-12 fiscal_year | 52,9% | ok | ok | ok | ok | ok | ok |
| 74 | mercadopago_moodys_2026-02-13 | deuda_total_ebitda | 2024-12 fiscal_year | 0,0x | ok | ok | ok | ok | ok | ok |
| 75 | mercadopago_moodys_2026-02-13 | deuda_neta_ebitda | 2024-12 fiscal_year | -1,3x | ok | ok | ok | ok | ok | ok |
| 76 | mercadopago_moodys_2026-02-13 | margen_ebitda | 2023-12 fiscal_year | 23,1% | ok | ok | ok | ok | ok | ok |
| 77 | mercadopago_moodys_2026-02-13 | deuda_total_ebitda | 2023-12 fiscal_year | NA | ok | ok | ok | ok | ok | falta |
| 78 | mercadopago_moodys_2026-02-13 | deuda_neta_ebitda | 2023-12 fiscal_year | -1,5x | ok | ok | ok | ok | ok | ok |
| 79 | mercadopago_moodys_2026-02-13 | margen_ebitda | 2022-12 fiscal_year | 53,3% | ok | ok | ok | ok | ok | ok |
| 80 | mercadopago_moodys_2026-02-13 | deuda_total_ebitda | 2022-12 fiscal_year | 0,0x | ok | ok | ok | ok | ok | ok |
| 81 | mercadopago_moodys_2026-02-13 | deuda_neta_ebitda | 2022-12 fiscal_year | -1,1x | ok | ok | ok | ok | ok | ok |

## Filas omitidas

- fila 2: archivo vacío o fuera del corpus
- fila 3: archivo vacío o fuera del corpus
- fila 4: archivo vacío o fuera del corpus
- fila 5: archivo vacío o fuera del corpus
- fila 6: archivo vacío o fuera del corpus
- fila 7: archivo vacío o fuera del corpus
- fila 8: archivo vacío o fuera del corpus
- fila 9: archivo vacío o fuera del corpus
- fila 10: archivo vacío o fuera del corpus
- fila 11: archivo vacío o fuera del corpus
- fila 12: archivo vacío o fuera del corpus
- fila 13: archivo vacío o fuera del corpus
- fila 14: archivo vacío o fuera del corpus
- fila 15: archivo vacío o fuera del corpus
- fila 16: archivo vacío o fuera del corpus
- fila 17: archivo vacío o fuera del corpus
- fila 18: archivo vacío o fuera del corpus
- fila 19: archivo vacío o fuera del corpus
- fila 20: archivo vacío o fuera del corpus
- fila 21: archivo vacío o fuera del corpus
- fila 22: archivo vacío o fuera del corpus
- fila 23: archivo vacío o fuera del corpus
- fila 24: archivo vacío o fuera del corpus
- fila 25: archivo vacío o fuera del corpus
- fila 26: archivo vacío o fuera del corpus
- fila 27: archivo vacío o fuera del corpus
- fila 28: archivo vacío o fuera del corpus
- fila 29: archivo vacío o fuera del corpus
- fila 30: archivo vacío o fuera del corpus
- fila 31: archivo vacío o fuera del corpus
- fila 32: archivo vacío o fuera del corpus
- fila 33: archivo vacío o fuera del corpus
- fila 34: archivo vacío o fuera del corpus
- fila 35: archivo vacío o fuera del corpus
- fila 36: archivo vacío o fuera del corpus
- fila 37: archivo vacío o fuera del corpus
- fila 38: archivo vacío o fuera del corpus
- fila 39: archivo vacío o fuera del corpus
- fila 40: archivo vacío o fuera del corpus
- fila 41: archivo vacío o fuera del corpus
- fila 42: archivo vacío o fuera del corpus
- fila 43: archivo vacío o fuera del corpus
