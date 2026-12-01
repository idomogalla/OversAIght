# EXP-005 · Factores cualitativos con LLM (D04): medición sobre los 305 informes de FIX y Moody's

> Corrida del 1 de diciembre de 2026 (`20261201-012618-completado-ad3f45`, `prompt_factores` 2). Evaluación con el
> ground truth del sistema (`data/sistema/ground_truth/`), completo con la guía `0.4-sistema` en los 305 informes.

## Resumen

`oversaight completar` extrae los factores cualitativos (`rating_driver`, `upgrade_trigger` y `downgrade_trigger`) con
un pedido por informe leído tres veces por GPT-6 Luna sobre las secciones `fundamentos` y `sensibilidad`, sin tablas,
furniture ni glosario. Python verifica cada cita literal en la entrada y la ubica en el único párrafo que la contiene o
que empieza con ella (si no hay uno solo, la cita vuelve al LLM). Toma de ahí página, `bloque_ref` y `bbox`, deja un
factor por cita en cada lectura, empareja las tres lecturas por solapamiento y deja cada factor `pendiente` (y `null`
con señal de empate si no hay mayoría en categoría o polaridad). En esta corrida, los pedidos de D01b ya vigentes en
`propuesta_llm` se saltearon: todas las llamadas al LLM fueron de `tipo = "factores"`.

- **F1 de factores en `dev`** (259 informes, 1923 factores anotados): **98,2 %** (recall **97,6 %**, precisión
  **98,8 %**; FIX **98,6 %**, Moody's **97,4 %**). Supera lo esperado respecto de EXP-003 (96–97 %).
- **F1 de factores en `test`** (46 informes, solo el número): **98,8 %**.
- **Atributos de factor en `dev`** (2154 citas respaldadas):
  - **polaridad:** exactitud **93,6 %** (2017 de 2154; FIX 90,9 %, Moody's 98,5 %; 0 confusiones `positiva` ↔ `negativa`,
    los 137 errores involucran `mixta`);
  - **categoría:** exactitud **75,3 %** sobre respaldados (**76,7 %** sobre los 2116 con categoría decidida, F1
    **76,0 %**; FIX 78,2 %, Moody's 70,2 %; 38 faltantes por empate y 494 desacuerdos entre categorías solapadas).
- **Coincidencia entre lecturas en `dev`** (`propuesta_llm.datos`, 2181 factores): **1598 (73,3 %)** tienen las tres
  lecturas coincidentes en categoría y polaridad (FIX 68,5 %, Moody's 81,9 %); **2035 (93,3 %)** aparecen en las tres
  lecturas. Hubo **38 empates de categoría** (`empate_categoria`: 29 de 3 lecturas y 9 de 2 lecturas) y **0 empates de
  polaridad** (`empate_polaridad`).
- **Costo y tiempo** (305 informes; 298 con llamada, 7 de `dev` sin extracción): **USD 0,5867** total (**USD 0,0019**
  por informe; FIX 0,0022, Moody's 0,0015), **1024 llamadas**, **0 errores**, **0 reintentos por límite o conexión**, y
  **7 min 33 s** de reloj con 15 lecturas en vuelo (1,48 s por informe; media de 6,38 s por llamada).

## Ficha técnica

| | |
|---|---|
| Fecha | 2026-12-01 |
| Código | rama `factores-llm` sobre `d3b81ac`, sin commitear (implementación completa de D04 con los arreglos de la revisión del código) |
| Corrida | `20261201-012618-completado-ad3f45` |
| Modelo | `openai/gpt-6-luna` por OpenRouter, destino `openai` fijo, sin *fallbacks*, `require_parameters`, esfuerzo `low`, sin temperatura |
| Semilla y lecturas | `seed` 1; tres lecturas por informe (`seed + i`), con hasta un reintento de corrección por lectura |
| Prompt | `completado/prompt_factores.md`, versión 2 (`version_factores`: `openrouter:openai/gpt-6-luna\|destino openai\|esfuerzo low\|seed 1\|lecturas 3\|prompt_factores 2`) |
| Perfiles | `FIX_SCR` `ece4db1b55fb`, `MOODYS_LOCAL_AR` `39ad82e5210d` |
| Configuración | `config/sistema/agentes/completado.yaml`: tope USD 5 por corrida, concurrencia 15 |
| Ground truth | `data/sistema/ground_truth/` (guía `0.4-sistema`, `alcance_factores = *` en los 305 informes, 2282 filas de factores: 1923 `dev`, 359 `test`; muestra sorteada de 30 auditada contra los PDF) |
| Corpus | 305 informes: 259 de `dev` (165 FIX, 94 Moody's) y 46 de `test` (31 FIX, 15 Moody's). Sin `holdout` |

## Glosario

- **Respaldado / encontrado:** regla `match_factors` (`evaluacion/factores.py`). Una cita extraída está respaldada si
  cae dentro del párrafo anotado (`region`) de la misma clase (al menos 70 % de sus palabras o la frase inicial). Varias
  predicciones pueden caer en el mismo factor anotado (cada una suma a precisión; el factor anotado cuenta una vez en
  recall).
- **Unánime (3/3):** factor emparejado en las 3 lecturas con la misma categoría y la misma polaridad.
- **Empate sin mayoría (`empate_categoria` / `empate_polaridad`):** las lecturas del grupo no forman mayoría (1-1-1 o
  1-1); el campo queda `null` para evitar sesgo de anclaje en la revisión humana y cuenta como `faltante` en la
  evaluación de atributos.

## Resultados

### 1. Factores y atributos en `dev` (259 informes)

| Variable / Grupo | Anotados | Extraídos | Aciertos | Recall | Precisión | F1 | Faltante | Valor | Inexistente |
|---|---|---|---|---|---|---|---|---|---|
| `factor_calificacion` | 1408 | 1386 | 1375 | 97,7 % | 99,9 % | 98,8 % | 33 | 0 | 1 |
| `condicion_suba` | 172 | 265 | 167 | 97,1 % | 96,2 % | 96,7 % | 5 | 0 | 10 |
| `condicion_baja` | 343 | 530 | 335 | 97,7 % | 97,0 % | 97,3 % | 8 | 0 | 16 |
| **Factores · total `dev`** | **1923** | **2181** | **1877** | **97,6 %** | **98,8 %** | **98,2 %** | **46** | **0** | **27** |
| `categoria` (sobre 2154 respaldados) | 2154 | 2116 | 1622 | 75,3 % | 76,7 % | 76,0 % | 38 | 494 | 0 |
| `polaridad` (sobre 2154 respaldados) | 2154 | 2154 | 2017 | 93,6 % | 93,6 % | 93,6 % | 0 | 137 | 0 |
| **Atributos de factor · total `dev`** | **4308** | **4270** | **3639** | **84,5 %** | **85,2 %** | **84,8 %** | **38** | **631** | **0** |

Desglose por calificadora en `dev`:

| Calificadora | Informes (llamados) | Factores GT | Extraídos | Recall | Precisión | F1 | Exactitud categoría | Exactitud polaridad |
|---|---|---|---|---|---|---|---|---|
| FIX SCR | 165 (163) | 1240 | 1402 | 99,1 % | 98,1 % | 98,6 % | 78,2 % (1075/1375) | 90,9 % (1250/1375) |
| Moody's Local AR | 94 (89) | 683 | 779 | 94,9 % | 100,0 % | 97,4 % | 70,2 % (547/779) | 98,5 % (767/779) |

En `dev`, los 252 informes llamados quedaron todos con marca `llm_propuesta_verificada` (0 `null_confirmado`, 0
`llm_agotado`). Los 7 restantes no generaron pedido porque las reglas no les reconocieron variante de diseño
(`extraction: null`): 2 de ellos efectivamente no tienen factores en el ground truth (`ALUAR-FIX-20221005` y
`PAESA-ML-20221116`), y los otros 5 (`MATBA-ML-20251211`, `TECNOVAX-ML-20250320`, `HECTOR-ML-20240607`,
`TELECOM-FIX-20231115`, `MSU7193-ML-20240408`) explican **40 de los 46 faltantes** de `dev` (87 %). Sobre los 252
informes llamados, faltaron solo 6 de 1883 factores (recall 99,7 %).

En las condiciones de suba y baja, el modelo extrae más ítems que los anotados (265 contra 172 y 530 contra 343) con
precisión alta (96,2 % y 97,0 %): desglosa en factores separados oraciones o condiciones que en el ground truth
comparten un párrafo (`region`).

### 2. Coincidencia entre las tres lecturas y empates (`dev`, `propuesta_llm.datos`)

| Métrica (`dev`, 2181 factores) | Total | % sobre 2181 | FIX (1402) | Moody's (779) |
|---|---|---|---|---|
| Presentes en 3 de 3 lecturas | 2035 | 93,3 % | 1280 (91,3 %) | 755 (96,9 %) |
| Presentes en 2 de 3 lecturas | 77 | 3,5 % | 61 (4,4 %) | 16 (2,1 %) |
| Presentes en 1 de 3 lecturas | 69 | 3,2 % | 61 (4,4 %) | 8 (1,0 %) |
| **3 lecturas coincidentes en categoría y polaridad** | **1598** | **73,3 %** | **960 (68,5 %)** | **638 (81,9 %)** |
| 3 lecturas coincidentes en categoría | 1705 | 78,2 % | 1067 (76,1 %) | 638 (81,9 %) |
| 3 lecturas coincidentes en polaridad | 1899 | 87,1 % | 1144 (81,6 %) | 755 (96,9 %) |
| Empate de categoría (`empate_categoria`) | 38 | 1,7 % | 23 | 15 |
| Empate de polaridad (`empate_polaridad`) | 0 | 0,0 % | 0 | 0 |

- De los **38 empates de categoría**, 29 ocurrieron en grupos de 3 lecturas (1-1-1) y 9 en grupos de 2 lecturas (1-1);
  los 38 correspondieron a factores respaldados (los 38 `faltante` de `categoria`).
- Por clase, la coincidencia 3/3 en categoría y polaridad fue de 75,8 % en `rating_driver` (1050/1386), 71,1 % en
  `downgrade_trigger` (377/530) y 64,5 % en `upgrade_trigger` (171/265).
- En las 756 lecturas de `dev`, 98 (13,0 %) dispararon el reintento de corrección (0 fallas de proveedor). Como la
  corrección reemplaza lo que no verificó, entre las 6350 respuestas crudas que quedaron solo 4 tienen
  `verificada: false` (citas de más de 400 caracteres que la corrección tampoco acortó).

Relación entre unanimidad y exactitud en `dev` (señal para D02):

| Subconjunto (`dev`) | Extraídos | Respaldados | Exactitud categoría | Exactitud polaridad | Ambos bien |
|---|---|---|---|---|---|
| 3/3 coincidentes en categoría y polaridad | 1598 | 1590 (99,5 %) | 82,8 % (1317/1590) | 95,3 % (1516/1590) | 78,7 % (1251/1590) |
| Resto (no unánime o < 3 lecturas) | 583 | 564 (96,7 %) | 54,1 % (305/564) | 88,8 % (501/564) | 46,3 % (261/564) |

### 3. Benchmark (`test`, 46 informes)

Solo el número, sin mirar tabla por variable ni errores: **F1 de factores = 98,8 %**.

### 4. Análisis de errores de atributos (`dev`, ground truth → extraído)

- **Polaridad (137 errores sobre 2154):** **ningún cruce `positiva` ↔ `negativa`**. Todos los desacuerdos involucran
  `mixta`: `mixta → positiva` (47), `positiva → mixta` (43), `negativa → mixta` (29) y `mixta → negativa` (18). En
  Moody's, donde fortalezas y debilidades vienen separadas por sección, la exactitud llega a 98,5 %.
- **Categoría (494 errores de valor sobre 2154):** se concentran en pares temáticamente solapados cuando un factor
  combina varios temas: `rentabilidad_flujos ↔ endeudamiento_liquidez` (42 y 41), `endeudamiento_liquidez →
  riesgo_regulatorio_sectorial` (33), `riesgo_regulatorio_sectorial → rentabilidad_flujos` (27), `rentabilidad_flujos
  → posicion_competitiva` (27) y `posicion_competitiva → otro` (26).

### 5. Costo y duración (eventos `llm` con `tipo = "factores"` y `meta.json`)

| | Total (305 informes) | FIX (196; 194 llamados) | Moody's (109; 104 llamados) |
|---|---|---|---|
| Llamadas `llm` (`tipo = "factores"`) | 1024 | 698 | 326 |
| Tokens de entrada (en caché lectura) | 2,27 M (1,47 M; 64,9 %) | 1,55 M (1,00 M) | 0,72 M (0,47 M) |
| Tokens de salida | 0,95 M | 0,69 M | 0,26 M |
| Costo USD total | 0,5867 | 0,4227 | 0,1640 |
| Costo USD por informe (sobre todos / llamados) | 0,0019 / 0,0020 | 0,0022 / 0,0022 | 0,0015 / 0,0016 |
| Suma de duración de llamadas (`eventos.jsonl`) | 6536,3 s (6,38 s/llamada) | 6,82 s/llamada | 5,44 s/llamada |
| Latencia media por informe (`etapa = "completado"`) | — | 10,94 s | 7,07 s |
| Tiempo de reloj (`meta.json`, concurrencia 15) | 7 min 33 s (1,48 s/informe) | — | — |
| Reintentos por límite / conexión | 0 / 0 | 0 / 0 | 0 / 0 |

Distribución de llamadas por informe llamado (298): 225 con 3 llamadas (sin reintento), 36 con 4, 17 con 5 y 20 con 6
(130 reintentos de corrección sobre 894 lecturas iniciales, 14,5 %). El costo unitario (USD 0,0019) quedó por debajo
de la estimación inicial (~USD 0,003), apoyado en el 64,9 % de entrada servida desde caché entre las tres lecturas del
mismo informe. Extrapolado a los ~2500 informes de FIX y Moody's del catálogo, solo factores costaría ~USD 4,80 (~1 h
de reloj con concurrencia 15).

### 6. Cambios respecto de la primera corrida (`prompt_factores` 1)

La primera medición (`20261201-003320-completado-d5cb8f`) usó el código anterior a la revisión: la cita iba al primer
párrafo que la contenía, una lectura podía proponer dos veces el mismo factor y la corrección no reemplazaba lo que no
había verificado. Con los arreglos y la versión 2 del prompt:

| `dev` (salvo test y costo) | Versión 1 | Versión 2 |
|---|---|---|
| F1 de factores | 97,9 % | 98,2 % |
| Precisión (inexistentes) | 98,3 % (38) | 98,8 % (27) |
| Factores extraídos | 2190 | 2181 |
| Exactitud de polaridad | 92,9 % | 93,6 % |
| F1 de categoría | 75,8 % | 76,0 % |
| F1 de factores en `test` | 98,7 % | 98,8 % |
| Reintentos de corrección (lecturas iniciales) | 109 (12,2 %) | 130 (14,5 %) |
| Costo total | USD 0,5556 | USD 0,5867 |

## Lectura

- **F1 de factores confirmado y superado:** el diseño acotado a `fundamentos` y `sensibilidad` con verificación literal
  de citas y tres lecturas supera la referencia de EXP-003 (98,2 % en `dev` y 98,8 % en `test` contra 96–97 % en
  EXP-003), con 0 `llm_agotado` y costo bajo (~USD 0,0019 por informe).
- **Dos hallazgos clave para las specs siguientes:**
  1. **Unanimidad 3/3 en D02/D03:** la coincidencia de las tres lecturas separa muy bien la calidad (99,5 % de respaldo
     frente a 96,7 %, 82,8 % vs 54,1 % en categoría y 95,3 % vs 88,8 % en polaridad), pero incluso con 3/3 unánime la
     categoría discrepa con el ground truth en el 17,2 % de los casos (y la polaridad en el 4,7 %, siempre por `mixta`).
     Para el gate de D03 (cota ≤ 2 %), la autonomía automática del grupo `factor` dependerá de si la cota exige
     exactitud de categoría o solo existencia y cita del factor.
  2. **Informes sin variante de diseño:** el 87 % de los factores faltantes en `dev` (40 de 46) viene de 5 informes con
     fragmentos de `fundamentos`/`sensibilidad` que quedaron con `extraction: null` porque las reglas no detectaron
     variante de diseño (ya anotado en `docs/memoria.md`).

## Limitaciones

- Una corrida por versión del prompt sobre los 305 informes; no se midió la variación entre corridas independientes
  (como sí se observó en EXP-004b para métricas), así que la diferencia entre la versión 1 y la 2 puede ser en parte
  variación entre corridas.
- `test` se miró solo en el F1 total de factores, y el `holdout` no se tocó.
- Los triggers subdivididos por el modelo sobre un mismo párrafo anotado cuentan como respaldados múltiples según
  `match_factors` (mismo criterio que EXP-003).

## Reproducción

```powershell
# Tiene costo: lo corre la persona (lo de D01b ya respondido en la base se saltea)
$docs = Import-Csv data\sistema\ground_truth\manifiesto_seleccion.csv | ForEach-Object { '--doc'; $_.doc_id }
uv run oversaight completar @docs
# Sin red ni LLM:
uv run oversaight evaluar --run 20261201-012618-completado-ad3f45 --split dev
uv run oversaight evaluar --run 20261201-012618-completado-ad3f45 --split test
```
