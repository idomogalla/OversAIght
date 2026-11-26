# EXP-003 · Los sistemas de EXP-001 sobre los 126 informes, con dos parsers (`pdftotext` y Docling)

> Corridas del 19 y 20 de noviembre de 2026. Evaluación con el ground truth completo al 20 de noviembre de 2026.

## Resumen

Se procesaron 126 informes con `openai/gpt-6-luna`. B1 y el agente leyeron el texto de `pdftotext` y el de Docling en corridas separadas. B1.5 recibió el PDF y B2 y B2b aplicaron reglas a las salidas de los dos parsers.

- En los 126 informes, el F1 de métricas de los sistemas con LLM es 93,1–95,4%. Las reglas obtienen 41,3–41,8%.
- El F1 de calificaciones es 92,4–99,3% para los LLM con texto parseado y 85,6% para el PDF directo. El F1 de factores de los LLM es 95,7–97,2%.
- El agente con Docling logra 95,4% en métricas y 99,3% en calificaciones. Entre los sistemas con LLM registra el menor costo, USD 0,0052 por informe, y tarda unos 53 s con la conversión en GPU incluida.
- Las corridas con LLM costaron USD 4,69.

## Ficha técnica

| | |
|---|---|
| Fecha de las corridas | 2026-11-19 (B2, B2b, y B1 y agente con `pdftotext`) y 2026-11-20 (B1 y agente con Docling, y B1.5) |
| Código | rama `ingesta`, a partir del commit `d76bc48`; ese código quedó en el commit `f101b32`. Las corridas y la puntuación, en la imagen Docker construida con él |
| Modelo | `openai/gpt-6-luna`, por OpenRouter, en los tres sistemas con LLM |
| Semilla | 1: una sola corrida por sistema y parser |
| Esquema / prompts | esquema `0.3` · prompts `zeroshot-0.2.1` (B1), `zeroshot-pdf-0.1.1` (B1.5) y `agent-0.2.1` (agente) |
| Parsers | `pdftotext -layout` de poppler 25.03 (dentro de la imagen Docker; da el mismo texto que la 25.07 de EXP-001 en los 126) y Docling (artefactos en `artifacts/experimentos/ingesta/`, configuración `41803b8a…`, convertidos en GPU) |
| Ground truth | `data/experimentos/ground_truth/`, cotejado contra los PDF. Calificaciones en 126 informes, métricas en 119 y alcance de factores en 120. |
| Corpus | Los 126 informes, procesados y puntuados juntos. No se separan `dev` y `test`: ningún sistema se entrena, y los prompts y las reglas de B2 salieron de los 9 informes de Camuzzi y Mercado Pago (`lote` `grupo`), 7 de `dev` y 2 de `test` |

## Glosario

**Sistemas.** Extraen notas de calificación y métricas de las tablas financieras. Los sistemas con LLM también extraen factores cualitativos.

| Sistema | Qué es | Usa LLM | Lee |
|---|---|---|---|
| **B2** | Reglas escritas a mano sobre las tablas y expresiones regulares para las notas | No | Texto de `pdftotext` |
| **B2b** | Las mismas reglas que B2, sobre un texto armado desde Docling (EXP-002) | No | Texto de Docling |
| **B1** | Un solo pedido al LLM con el informe entero; devuelve todo de una vez, sin revisión | Sí | Texto parseado |
| **B1.5** | Igual que B1, pero el LLM recibe el PDF adjunto en lugar del texto | Sí | El PDF, sin parser |
| **Agente** | El LLM trabaja en varios pasos con herramientas, y el programa valida cada dato (ver abajo) | Sí | Texto parseado |

**Qué diferencia a B1 del agente.** Los dos usan el mismo modelo, el mismo texto y las mismas reglas de extracción
(`prompts.EXTRACTION_RULES`). Cambia la forma de trabajar:

- **B1** hace una sola llamada: recibe el informe y devuelve todo el resultado de una vez. Nada se revisa; solo se
  descartan los ítems que no cumplen el formato.
- **El agente** trabaja en varias llamadas (unas 7 por informe en este experimento):
  - carga los datos por partes (`submit_report_info`, `submit_ratings`, `submit_financial_table`,
    `submit_factors`);
  - consulta el historial del emisor (`get_issuer_history`): las notas y las columnas de sus informes anteriores,
    para saber la nota previa y armar las alertas;
  - busca y relee partes del texto (`search_document`, `read_pages`);
  - el programa valida cada envío (que la cita esté literal en la página, los valores, las unidades) y le devuelve
    los errores para que los corrija. Al final, `finish` corre la validación completa.
  - Cada métrica sale con un estado: **aprobada** o **en revisión** (va a una persona). Eso lo decide el «router».

**Parsers.** Un parser convierte el PDF en texto para que lo lea el sistema.
- **`pdftotext`** (de poppler): saca el texto respetando la disposición en la página. Es rápido. No lee informes
  escaneados.
- **Docling**: analiza la página, reconoce tablas y aplica OCR a los informes escaneados. Es más lento y en este
  experimento corrió en GPU.

**Corpus.**
- **`lote`:** de qué tanda de anotación viene cada informe. **`grupo`** son los 9 informes de EXP-001 (2 emisores,
  Camuzzi y Mercado Pago); con ellos se armaron las reglas de B2. `LOTE_1` y `LOTE_2` son el resto del corpus,
  que se sumó después.
- **Ground truth.** Referencia anotada y cotejada contra los PDF.
- **Alcance del ground truth.** Los campos `alcance_*` de `gt_informes.csv` indican si se evalúan las celdas interpretables de los indicadores del catálogo en la tabla principal en ARS, todas las calificaciones vigentes publicadas y las secciones de factores y sensibilidad.
- Los seis informes UNTREF tienen calificaciones. Una planilla FIX carece de tabla financiera y de las secciones de factores. Tiene alcance de calificaciones y de factores, con cero factores esperados.

**Cómo se mide.** En cada informe, cada dato extraído se compara con el ground truth:
- **No evaluado.** El informe deja el dato fuera de alcance. Los reportes lo cuentan aparte.
- **Verdadero positivo (TP):** el dato está en el ground truth y el valor coincide.
- **Falso positivo (FP):** un dato dentro del alcance que no coincide: un período que el ground truth no tiene, otro
  valor u otra escala, o un dato repetido.
- **Falso negativo (FN):** el dato está en el ground truth y el sistema no lo extrajo.
- **Precisión** = TP / (TP + FP): de lo que extrajo y se evaluó, cuánto era correcto.
- **Recall** = TP / (TP + FN): de lo que había que extraer, cuánto encontró.
- **F1:** el promedio armónico de precisión y recall, en un solo número. Es alto solo si los dos son altos.
- **F1 de métricas (estricto):** una métrica cuenta como acierto si coinciden el indicador, el período (fecha,
  meses y tipo), el valor y la escala.
- **F1 de calificaciones (notas):** cada nota se empareja con la del ground truth por tipo de instrumento, nombre y
  ámbito de moneda, y acierta si la nota coincide.
- **F1 de factores:** compara la clase del factor y si la cita coincide con su región anotada. Se mide en los 120 informes con alcance de factores.
- **Recall de alertas:** el motor de alertas compara cada informe con el anterior del mismo emisor (suba o baja de
  nota, cambios fuertes en un indicador). Se corre sobre lo que extrajo cada sistema y sobre el ground truth; el
  recall dice qué parte de las alertas «correctas» aparecen.
- **Eventos clave:** cambios importantes marcados a mano (por ejemplo, una baja de nota). Se cuentan los que el
  sistema detecta.
- **Evidencia verificada:** porcentaje de citas del sistema que aparecen literalmente en la página indicada del
  texto. Es un control de que el dato salió del informe; no mide si es correcto.

**Los corchetes indican el intervalo de confianza del 95%.** Se remuestrean informes con reposición 1.000 veces y se toman los percentiles 2,5 y 97,5. La regla de lectura pide intervalos sin solapamiento para atribuir una diferencia al parser en métricas o calificaciones.

## Diseño

Vuelve a correr los sistemas con LLM de EXP-001 sobre el corpus de 126, una vez con cada parser y con los mismos
prompts. El prompt no se adapta al parser: lo único que cambia entre las dos corridas de un sistema es el texto que
lee el modelo.

| Sistema | Carpetas de las corridas |
|---|---|
| B1 | `zero_shot_openai-gpt-6-luna_pdftotext_s1`, `zero_shot_openai-gpt-6-luna_docling_s1` |
| Agente | `agent_openai-gpt-6-luna_pdftotext_s1`, `agent_openai-gpt-6-luna_docling_s1` |
| B1.5 | `zero_shot_pdf_openai-gpt-6-luna_s1` (no usa parser: una sola corrida, como referencia) |
| B2 y B2b | `deterministic_pdftotext`, `deterministic_docling` (las reglas de EXP-002, corridas otra vez para que registren el parser) |

**Pregunta:** cuando el extractor es un LLM, ¿cuánto cambia lo que extrae cada sistema al leer el texto de Docling
en lugar del de `pdftotext`? ¿El cambio es mayor o menor que el de las reglas (B2 contra B2b)?

**B1.5 necesita un modelo que lea PDF de forma nativa.** Por OpenRouter, si el modelo no acepta archivos, el PDF se
convierte con `mistral-ocr` y el modelo recibe ese texto, así que B1.5 dejaría de ser «sin parser». De los modelos
candidatos, solo `openai/gpt-6-luna` acepta archivos.

**Métricas:** las de EXP-002 (F1 de métricas estricto y relajado, F1 de calificaciones, intervalos por bootstrap,
informes con error), más el F1 de factores, el recall de alertas y eventos clave, la evidencia verificada (contra el
texto del parser de cada corrida; B1.5 se verifica contra `pdftotext`), el costo y uso (llamadas, tokens y USD por
informe, según informa OpenRouter) y la latencia por informe.

## Regla de lectura

- Por sistema (B1, agente), se compara sobre los 126 informes el F1 de métricas estricto y el de calificaciones con
  cada parser. Si los intervalos de confianza se solapan, la diferencia no se atribuye al parser.
- La regla escrita antes de correr comparaba por partición (`dev` y `test`). Se pasó a los 126 después de correr,
  porque ningún sistema se entrena ni se ajusta con `dev`, y `test` incluye 2 de los informes con los que se
  armaron los prompts y las reglas.
- La diferencia de cada sistema con LLM se pone al lado de la de B2 contra B2b. Si el LLM pierde menos con Docling
  que las reglas, se lee como que el LLM compensa la disposición del texto que las reglas necesitan; si pierde más,
  se busca en qué filas, como en EXP-002.
- La evidencia verificada es un diagnóstico, no un criterio: cada parser se verifica contra su propio texto.
- B1.5 es la referencia sin parser y no entra en la comparación entre parsers.
- El desglose por `lote` solo sirve para ver si un sistema se degradó en los 9 informes iniciales respecto de EXP-001; no
  pesa en la lectura.
- El experimento no decide el parser por defecto: eso lo hace la fase D con EXP-002 y EXP-003.

## Preparación y presupuesto

- **Corpus y referencia.** Se procesan los 126 informes. Se puntúan según el alcance de la ficha técnica.
- **OCR:** `ARCOR-ML-20221104` es el único de los 126 escaneado, y el OCR lee las viñetas como `《`/`》`. Con
  Docling, una cita de ese informe puede no ubicarse por esa diferencia: hay que revisarlo antes de atribuirle al
  sistema un fallo de cita.
- **Volumen y costo estimados** (con lo medido en EXP-001 por informe: B1, 1 llamada y unos 14 mil tokens de
  entrada; agente, unas 11 llamadas y unos 200 mil tokens; B1.5, 1 llamada). Se procesan los 126.

  | | Llamadas | Tokens de entrada |
  |---|---|---|
  | B1, por parser | 126 | ≈ 1,8 millones |
  | Agente, por parser | ≈ 1.350 | ≈ 25 millones |
  | B1.5 (una vez) | 126 | depende de cómo cuente las páginas el modelo |
  | **Total** | **≈ 3.080** | **≈ 54 millones, más B1.5** |

  Con `openai/gpt-6-luna` (USD 0,10 por millón de tokens de entrada y 0,50 por millón de salida), unos USD 10. Se
  esperaba que el agente fuera casi todo el gasto. Los tokens de razonamiento se cobran como salida.

## Resultados

Las cinco corridas con LLM procesaron los 126 informes sin errores. Los reportes detallados están en `reports/exp003_grupo9.md`, `reports/exp003_todos126.md` y `reports/exp003_anotacion_manual.md`.

### 1. EXP-001 emulado en los 9 informes de Camuzzi y Mercado Pago y en los 126

La emulación usa las corridas de `gpt-6-luna` sobre los nueve informes de EXP-001 y sobre todo el corpus. EXP-001 puntuó siete informes con otro modelo. La tabla del grupo muestra estimaciones puntuales y la de 126, intervalos de confianza.

**Los nueve informes de EXP-001**

|  | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F1 métricas | 100% | 96,2% | 100% | 100% | 100% | 100% | 100% |
| F1 calificaciones | 97,4% | 91,7% | 100% | 100% | 100% | 100% | 100% |
| F1 factores | n/a | n/a | 97,5% | 100% | 98,4% | 97,8% | 100% |
| Recall de alertas | 100% | 76,5% | 100% | 100% | 100% | 100% | 100% |
| Eventos clave detectados | 11 de 11 | 7 de 11 | 11 de 11 | 11 de 11 | 11 de 11 | 11 de 11 | 11 de 11 |
| Evidencia verificada | 100% | 100% | 96,9% | 100% | 98,1% | 99,9% | 96,6% |
| Latencia media por informe | 0,3 s | 0,6 s | 82 s | 72 s | 74 s | 38 s | 72 s |
| Llamadas al LLM por informe | 0 | 0 | 1 | 1 | 9,1 | 6,1 | 1 |
| Tokens de entrada por informe | 0 | 0 | 15.126 | 14.426 | 174.218 | 99.026 | 48.130 |
| Costo por informe (USD) | 0 | 0 | 0,0080 | 0,0080 | 0,0074 | 0,0047 | 0,0120 |

**Los 126 informes**

|  | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- |
| F1 métricas | 41,3% [33–48] | 41,8% [34–49] | 93,1% [89–96] | 93,7% [90–97] | 95,1% [92–98] | 95,4% [92–98] | 95,1% [92–98] |
| Precisión de métricas | 96,2% | 96,0% | 93,3% | 95,0% | 95,5% | 95,4% | 95,4% |
| Recall de métricas | 26,3% | 26,7% | 92,8% | 92,5% | 94,8% | 95,3% | 94,9% |
| Métricas no evaluadas | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| F1 calificaciones | 57,6% [50–65] | 53,4% [44–62] | 95,9% [93–98] | 92,4% [86–98] | 98,3% [97–100] | 99,3% [99–100] | 85,6% [78–92] |
| Precisión de calificaciones | 90,6% | 91,1% | 96,3% | 92,4% | 99,0% | 99,7% | 85,5% |
| Recall de calificaciones | 42,2% | 37,8% | 95,6% | 92,4% | 97,6% | 98,9% | 85,6% |
| Calificaciones no evaluadas | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| F1 factores | n/a | n/a | 96,6% [95–98] | 96,8% [95–98] | 95,7% [94–97] | 97,1% [96–98] | 97,2% [96–98] |
| Recall de alertas | 29,3% | 27,1% | 93,8% | 92,4% | 96,9% | 97,8% | 91,6% |
| Eventos clave detectados | 39 de 84 | 33 de 84 | 80 de 84 | 80 de 84 | 83 de 84 | 84 de 84 | 77 de 84 |
| Evidencia verificada | 100% | 100% | 95,7% | 99,3% | 93,5% | 99,9% | 91,6% |
| Latencia media por informe | 0,3 s | 0,5 s | 71 s | 75 s | 63 s | 47 s | 76 s |
| Llamadas al LLM por informe | 0 | 0 | 1 | 1 | 7,8 | 6,6 | 1 |
| Tokens de entrada por informe | 0 | 0 | 14.497 | 14.198 | 140.735 | 108.256 | 45.628 |
| Costo por informe (USD) | 0 | 0 | 0,0071 | 0,0071 | 0,0066 | 0,0052 | 0,0111 |

**Router del agente**

Cada métrica extraída que tiene una celda correspondiente en el ground truth se cuenta según el estado del router y la coincidencia de valor y escala.

|  | Aprobadas y correctas | Aprobadas e incorrectas | En revisión y correctas | En revisión e incorrectas |
| --- | --- | --- | --- | --- |
| Agente · `pdftotext`, 9 informes | 658 | 0 | 0 | 0 |
| Agente · Docling, 9 informes | 639 | 0 | 19 | 0 |
| Agente · `pdftotext`, 126 informes | 7.277 | 284 | 626 | 14 |
| Agente · Docling, 126 informes | 7.549 | 298 | 403 | 25 |

**Comparación con la anotación manual.** El cotejo independiente reúne 39 filas. Los sistemas con LLM y B2 aciertan 38. B2b acierta 37 y omite una nota de Camuzzi. El margen EBITDA de 2019 de ACA queda ausente en las siete salidas y en el ground truth.

En los nueve informes de referencia los sistemas con LLM obtienen 100% de F1 en métricas y calificaciones. B2, cuyas reglas se escribieron con esos informes, obtiene también 100% en métricas.

En el corpus completo, las reglas logran 96,0–96,2% de precisión y 26,3–26,7% de recall en métricas. Los LLM alcanzan 93,3–95,5% de precisión y 92,5–95,3% de recall. B2 y B2b carecen de un extractor de factores, indicado con «n/a»; los factores se evalúan en 120 informes. El recall de alertas de los LLM es 91,6–97,8%.

Entre las métricas aprobadas por el agente en el corpus completo, 3,8% (284 de 7.561) difiere del ground truth con `pdftotext` y 3,8% (298 de 7.847) con Docling.

Al omitir el tipo de período, el F1 de métricas cambia como máximo 0,5 puntos porcentuales.

### 2. Desgloses por calificadora y por lote

Cada fila agrupa los informes de los 126 según el manifiesto. «—» indica que la medición no aplica o que el sistema carece de reglas para la calificadora.

**F1 de métricas (estricto) por calificadora**

|  | Informes | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIX | 81 | 35,7% | 36,5% | 93,5% | 91,8% | 94,6% | 94,2% | 94,1% |
| Moody's | 39 | 53,2% | 53,0% | 92,0% | 98,2% | 96,3% | 98,1% | 97,6% |
| UNTREF | 6 | — | — | — | — | — | — | — |

**F1 de calificaciones por calificadora**

|  | Informes | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FIX | 81 | 61,9% | 52,7% | 100% | 97,5% | 99,8% | 99,5% | 100% |
| Moody's | 39 | 49,8% | 56,0% | 87,9% | 82,2% | 95,3% | 98,8% | 57,1% |
| UNTREF | 6 | — | — | 100% | 100% | 100% | 100% | 100% |

B1 y el agente obtienen 91,8–94,6% de F1 de métricas en FIX y 92,0–98,2% en Moody’s. En calificaciones de Moody’s, el PDF directo queda en 57,1%, frente a 82,2–98,8% de los LLM con texto parseado.

**F1 de métricas (estricto) por lote**

El `grupo` son los 9 informes de EXP-001. Las demás filas corresponden a `LOTE_1` y `LOTE_2` del manifiesto.

|  | Informes | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `grupo` | 9 | 100% | 96,2% | 100% | 100% | 100% | 100% | 100% |
| `LOTE_1` | 3 | 92,3% | 92,3% | 100% | 100% | 100% | 100% | 100% |
| `LOTE_2` | 114 | 32,2% | 33,7% | 92,4% | 93,1% | 94,7% | 94,9% | 94,7% |

**F1 de calificaciones por lote**

|  | Informes | B2 · `pdftotext` | B2b · Docling | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `grupo` | 9 | 97,4% | 91,7% | 100% | 100% | 100% | 100% | 100% |
| `LOTE_1` | 3 | 81,8% | 91,7% | 100% | 100% | 100% | 100% | 100% |
| `LOTE_2` | 114 | 53,2% | 48,7% | 95,6% | 91,7% | 98,1% | 99,2% | 84,2% |

### 3. Costo medido

Suma del costo que informa OpenRouter en los 126 informes:

| | Llamadas al LLM | USD |
|---|---|---|
| B1 · `pdftotext` | 126 | 0,90 |
| B1 · Docling | 126 | 0,90 |
| Agente · `pdftotext` | 980 | 0,83 |
| Agente · Docling | 829 | 0,66 |
| B1.5 · PDF | 126 | 1,40 |
| **Total** | **2.187** | **4,69** |

Se estimaban unos USD 10 y 3.080 llamadas. Costó la mitad por dos razones. El agente hizo menos llamadas que en
EXP-001 (7,8 y 6,6 por informe, contra 10,7). Además, la mayor parte de lo que lee se cobró como caché, que es más
barata. En cambio, B1 costó más de lo previsto: el modelo escribe unos 11 mil tokens de salida por informe (incluido
el razonamiento), y quedó al nivel del agente.

## Lectura

Cambio de F1 en puntos porcentuales al usar Docling sobre cada sistema en los 126 informes, tomando `pdftotext` como referencia.

|  | Métricas | Calificaciones | Factores |
| --- | --- | --- | --- |
| B1 | +0,6 | −3,5 | +0,2 |
| Agente | +0,2 | +1,0 | +1,4 |
| Reglas (B2b frente a B2) | +0,5 | −4,1 | n/a |

Los intervalos de B1 y del agente se solapan con ambos parsers en métricas y calificaciones. Con la regla de lectura, estas corridas no muestran una diferencia atribuible al parser en esas mediciones.
En métricas, ningún sistema pierde con Docling.
La pérdida de las reglas con Docling en calificaciones es mayor que la de B1 y la del agente.

B1 y el agente con Docling verifican 99,3–99,9% de sus citas. Con `pdftotext` verifican 93,5–95,7%. Cada sistema se verifica con el texto de su parser. Docling aplica OCR al informe escaneado de Arcor.

Los errores de escala son 270 de los 381–408 falsos positivos de métricas de B1 con Docling, del agente con Docling y de B1.5, y 216 de los 371 del agente con `pdftotext`.

## ¿Parsear primero o pasarle el PDF al LLM?

B1 y B1.5 hacen una sola llamada al mismo modelo. B1 recibe texto parseado y B1.5 recibe el PDF. El agente también lee texto y usa herramientas y validación. Se resumen las siete corridas en la sección 1. Aquí se comparan los cinco sistemas con LLM sobre los 126 informes.

|  | B1 · `pdftotext` | B1 · Docling | Agente · `pdftotext` | Agente · Docling | B1.5 · PDF |
| --- | --- | --- | --- | --- | --- |
| F1 métricas | 93,1% | 93,7% | 95,1% | 95,4% | 95,1% |
| F1 calificaciones | 95,9% | 92,4% | 98,3% | 99,3% | 85,6% |
| F1 factores | 96,6% | 96,8% | 95,7% | 97,1% | 97,2% |
| Recall de alertas | 93,8% | 92,4% | 96,9% | 97,8% | 91,6% |
| Tokens de entrada | 14.497 | 14.198 | 140.735 | 108.256 | 45.628 |
| Costo por informe (USD) | 0,0071 | 0,0071 | 0,0066 | 0,0052 | 0,0111 |
| Costo por 1.000 páginas (USD) | 0,66 | 0,66 | 0,61 | 0,49 | 1,03 |
| Tiempo del LLM | 71 s | 75 s | 63 s | 47 s | 76 s |
| Tiempo de parseo | menos de 0,3 s | 6,7 s (GPU) | menos de 0,3 s | 6,7 s (GPU) | — |
| Tiempo total por informe | ≈ 71 s | ≈ 82 s | ≈ 63 s | ≈ 53 s | ≈ 76 s |

El F1 de métricas de B1 es 93,1–93,7% y el de B1.5 es 95,1%. En calificaciones, B1 obtiene 92,4–95,9% y B1.5, 85,6%.

B1.5 costó USD 0,0111 por informe y B1, USD 0,0071 con `pdftotext` y USD 0,0071 con Docling. El agente con Docling registra el menor costo por informe (USD 0,0052) y el menor tiempo total (≈ 53 s) entre los sistemas con LLM. Alcanza 95,4% de F1 en métricas y 99,3% en calificaciones.

La conversión con Docling se mide en GPU y se reutiliza. El tiempo de `pdftotext` se estima con la latencia de B2, que incluye el parser. Las latencias también dependen de la carga de OpenRouter en cada corrida.

## Limitaciones

- El F1 estricto exige la escala correcta y los períodos de la tabla principal en ARS. Un período ajeno a esa tabla o un error de escala cuenta como falso positivo.
- El recall de alertas compara la salida del motor sobre las extracciones con la obtenida sobre el ground truth. Los eventos clave se verifican por separado.
- Se usó un modelo y una sola corrida por sistema y parser. La variación entre corridas queda sin medir.
- `ARCOR-ML-20221104` es el informe escaneado. Docling aplica OCR y permite verificar las citas sobre su texto. Para B1.5, la verificación contra `pdftotext` queda sin texto de referencia en ese informe.
- `ARCOR-FIX-20221005` tiene alcance completo de métricas con una celda sin anotar, el EBITDA semestral, porque los cocientes del anexo no concilian con el balance. Si un sistema la extrae, cuenta como falso positivo.
- El resultado del router compara contra el ground truth. Las métricas aprobadas y discrepantes requieren una inspección individual para atribuir la causa.
- El costo se basa en el uso informado por OpenRouter y el tiempo de conversión con Docling corresponde a GPU. Los minutos de revisión humana quedan fuera de la medición económica. La reproducción fija la versión de poppler mediante la imagen Docker.

## Reproducción

Desde la raíz del repositorio, en PowerShell, con `data/` y `artifacts/experimentos/ingesta/` preparadas y la imagen construida
con el código del repositorio (`docker build --add-host cdn-lfs-cn-1.modelscope.cn=<IP del host> -f backend/experimentos/Dockerfile -t oversaight-exp .`).
Cada corrida usa el nombre de carpeta por defecto. Con `--resume`, una corrida interrumpida sigue con el mismo parser,
y si la carpeta tuviera predicciones de otro parser, `predict` falla sin gastar.

```powershell
$PROVIDER = "openrouter"
$MODEL = "openai/gpt-6-luna"
$env:OPENROUTER_API_KEY = "<clave>"  # solo en el entorno: no se escribe en archivos ni en el chat
$m = "--mount", "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly", "--mount", "type=bind,source=$($PWD.Path)/artifacts,target=/app/artifacts,readonly", "--mount", "type=bind,source=$($PWD.Path)/runs,target=/app/runs", "--mount", "type=bind,source=$($PWD.Path)/reports,target=/app/reports"

# B2 y B2b, sin LLM
docker run --rm --network none @m oversaight-exp uv run oversaight-exp predict --system deterministic --parser pdftotext --split all
docker run --rm --network none @m oversaight-exp uv run oversaight-exp predict --system deterministic --parser docling --split all

# Con pdftotext: en Docker (poppler 25.03)
docker run --rm -e OPENROUTER_API_KEY @m oversaight-exp uv run oversaight-exp predict --system zero_shot --split all --parser pdftotext --provider $PROVIDER --model $MODEL --seed 1 --resume
docker run --rm -e OPENROUTER_API_KEY @m oversaight-exp uv run oversaight-exp predict --system agent --split all --parser pdftotext --provider $PROVIDER --model $MODEL --seed 1 --resume

# Con Docling: en local (no usa poppler)
uv run --no-sync oversaight-exp predict --system zero_shot --split all --parser docling --provider $PROVIDER --model $MODEL --seed 1 --resume
uv run --no-sync oversaight-exp predict --system agent --split all --parser docling --provider $PROVIDER --model $MODEL --seed 1 --resume

# B1.5, una vez, con un modelo que lea PDF de forma nativa
uv run --no-sync oversaight-exp predict --system zero_shot_pdf --split all --provider openrouter --model openai/gpt-6-luna --seed 1 --resume

# Puntuar en Docker: cada corrida con el texto de su parser
docker run --rm --network none @m oversaight-exp uv run oversaight-exp score <carpetas> --split all --out reports/exp003_todos126.md

# Comparación con la anotación manual
uv run --no-sync python backend/experimentos/scripts/compare_manual_annotation.py --runs <carpetas> --out reports/exp003_anotacion_manual.md
```

`<carpetas>` son las siete de «Diseño», con la ruta `runs/<nombre>`. Tres scripts de un solo uso, fuera del repo,
dan el resto:
- la sección 1: reportes de `score` sobre los 9 informes iniciales y sobre los 126, más la tabla del router. Corre en Docker,
  reemplaza el filtro de partición de `evaluation/score.py` y cruza los `statuses` del agente con el ground truth;
- la sección 2: llama a `score_run` y `_aggregate` sobre los 126 y agrupa los informes por calificadora y `lote`;
- la tabla de «¿Parsear primero…?»: lo mismo sobre los 126, más la conversión de Docling de `runs/runs.jsonl`.

La ficha lleva solo totales y desgloses, sin filas por informe.
