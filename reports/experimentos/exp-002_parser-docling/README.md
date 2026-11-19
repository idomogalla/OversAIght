# EXP-002 · Mismas reglas, dos parsers: `pdftotext` contra Docling · corpus de 126 · sin LLM

| | |
|---|---|
| Fecha de las corridas | 2026-11-19 |
| Commit | `c7eecf5` (rama `ingesta`) más el registro de errores por documento de `predict` (sin commitear al correr) |
| Entorno | Imagen Docker `oversaight` construida desde ese commit; las dos corridas en el mismo contenedor |
| Ground truth | `data/ground_truth/`, los 126 informes revisados |
| Particiones | `dev` 107 y `test` 19; se procesan los 126 y cada partición se puntúa por separado |

## Qué hace el experimento

Corre el mismo extractor por reglas, sin LLM, sobre el texto de dos parsers distintos, y compara lo que extrae
contra el ground truth. Como las reglas no cambian, la diferencia entre las dos corridas mide el efecto del parser.

| Sistema | Parser | Qué es |
|---|---|---|
| B2 | `pdftotext -layout` de poppler 25.03, el de la imagen. En los 126 da el mismo texto que la 25.07 de EXP-001 | Reglas sobre las tablas de resumen financiero y regex para las calificaciones de la portada. Ubica cada columna por la posición de los caracteres en el texto con layout |
| B2b | Docling: los artefactos ya convertidos de la ingesta (`artifacts/ingesta/`, convertidos en GPU) | Las mismas reglas de B2, sin cambios, sobre un texto con layout dibujado desde Docling: cada ítem, en orden de lectura, es una línea, y cada fila de tabla, una línea con las columnas alineadas. El dibujo se fijó antes de correr y no se retocó mirando cifras |

Además se mide la **calidad de las tablas de Docling** con `oversaight eval-ingesta`, sin ningún extractor. Para
cada dato numérico del ground truth mira dónde lo dejó Docling: en la celda correcta de la tabla (`CELDA_OK`), en
una celda mezclada con otra (`CELDA_MEZCLADA`), en otra celda o en ninguna. Es el techo de lo que cualquier
extractor puede leer de las tablas de Docling.

**Pregunta:** ¿cuánto cambia lo que extraen las reglas cuando leen el texto de Docling en lugar del de
`pdftotext`, y de dónde vienen las diferencias?

## Métricas

- **Métricas tabulares:** los indicadores de las tablas (EBITDA, deuda/EBITDA, ventas…) en cada período.
  - Una predicción **acierta** (TP) si coincide con un dato del ground truth en indicador y período, y además en
    valor (con la tolerancia que dan los decimales del informe) y en escala (miles, millones).
  - **Estricto:** el período se compara por fecha de cierre, cantidad de meses y tipo (ejercicio, parcial o
    últimos 12 meses).
  - **Relajado:** igual, sin el tipo de período.
  - **Falso positivo** (FP): un dato predicho que el ground truth no tiene, o con valor o escala incorrectos, o
    repetido. **Falso negativo** (FN): un dato del ground truth sin acierto.
  - **Precisión** = TP / (TP + FP); **recall** = TP / (TP + FN); **F1**, la media armónica de las dos.
- **F1 de calificaciones (nota):** cada nota predicha se empareja con la del ground truth por tipo de instrumento,
  nombre y ámbito de moneda, y acierta si la nota coincide (por ejemplo «A+(arg)»). Perspectiva, acción y nota
  anterior no entran en este F1.
- **Intervalos** (entre corchetes): intervalo de confianza del 95% por bootstrap. Se remuestrean los informes con
  reposición 1000 veces y se toman los percentiles 2,5 y 97,5 del F1 (o del recall). Muestran cuánto depende la
  cifra de qué informes tocaron: con pocos informes son anchos.
- **Informes con error:** el extractor lanzó una excepción. El informe puntúa como extracción vacía.
- **Segundos por página:** la suma de las latencias de extracción sobre la suma de páginas de los 126. En B2b se
  suma la conversión con Docling, que se hace una vez, en la ingesta.
- **Tasa de celdas OK:** datos numéricos del ground truth en `CELDA_OK` sobre el total.

## Regla de lectura (escrita antes de correr)

- Si en `test` B2b iguala o supera el F1 tabular estricto de B2 y en `dev` no queda por debajo, Docling no es un
  obstáculo para las reglas.
- Si B2b pierde, se separa cuánto de la pérdida cae en celdas que Docling no deja en `CELDA_OK` (límite de
  Docling) y cuánto en filas que el texto de cada parser presenta distinto, como rótulos partidos por `pdftotext` o
  instrumento y nota en ítems separados de Docling. B2b no adapta reglas: corre las de B2.
- El experimento no decide el parser por defecto.

## Antes de correr

- **Ground truth:** se puntúan los 126 informes. 118 tienen métricas tabulares. Los 8 sin métricas son los 6 de
  UNTREF (B2 no tiene reglas para esa calificadora) y dos de `dev`, uno FIX y uno Moody's: ahí toda métrica
  predicha sería un falso positivo. Ninguno de los dos sistemas les saca métricas.
- **Ground truth de los 9 informes de EXP-001:** se comparó con el que usó EXP-001, en lo que se puntúa. No falta
  ningún valor. Las diferencias son correcciones de la revisión: 20 filas de `cfo_deuda` agregadas en Moody's, el
  ámbito de moneda de 8 notas, 5 eventos clave más y 4 regiones de factores sin restos del párrafo vecino.

## Resultados

Los dos sistemas procesaron los 126. B2 lanzó una excepción en 4 informes de Moody's de 2022–23, al armar la cita
de una calificación con un nombre de instrumento de 1 carácter: esos 4 puntúan como extracción vacía. B2b no tuvo
errores. Sacaron métricas: B2 en 64 informes, B2b en 65.

| | B2 `dev` | B2b `dev` | B2 `test` | B2b `test` |
|---|---|---|---|---|
| Informes | 107 | 107 | 19 | 19 |
| F1 tabular estricto | 45,1% [30–57] | 43,6% [30–54] | 64,3% [46–76] | 62,2% [45–73] |
| Precisión / recall | 49,3% / 41,6% | 46,9% / 40,7% | 53,7% / 80,0% | 52,2% / 76,9% |
| TP / FP / FN | 798 / 821 / 1119 | 781 / 885 / 1136 | 356 / 307 / 89 | 342 / 313 / 103 |
| F1 tabular relajado | 45,1% | 43,6% | 64,3% | 62,2% |
| F1 de calificaciones (nota) | 47,4% | 42,0% | 46,7% | 40,4% |
| Informes con error / sin predicción | 4 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

El relajado coincide con el estricto: ningún sistema acierta un dato con otro tipo de período.

**Segundos por página:** B2 0,027. B2b 0,045 de extracción, más 0,539 de conversión con Docling en GPU: 0,583.

**Tasa de celdas OK de Docling:** `dev` 98,0% (1878/1917), `test` 97,1% (432/445), total 97,8% (2362 datos).

### Por calificadora

| | Informes | F1 métricas B2 | F1 métricas B2b | F1 calificaciones B2 | F1 calificaciones B2b |
|---|---|---|---|---|---|
| `dev` · FIX | 71 | 42,6% | 40,0% | 48,6% | 42,8% |
| `dev` · Moody's | 31 | 48,4% | 48,4% | 47,1% | 42,4% |
| `dev` · UNTREF | 5 | sin reglas | sin reglas | sin reglas | sin reglas |
| `test` · FIX | 10 | 46,0% | 41,5% | 43,1% | 27,3% |
| `test` · Moody's | 8 | 74,7% | 74,0% | 50,9% | 50,8% |
| `test` · UNTREF | 1 | sin reglas | sin reglas | sin reglas | sin reglas |

F1 métricas: tabular estricto.

### Por lote del corpus

`grupo` son los 9 informes de EXP-001, con los que se armaron las reglas de B2. `LOTE_1` y `LOTE_2` son los
informes que se sumaron después.

| | Informes | F1 métricas B2 | F1 métricas B2b | F1 calificaciones B2 | F1 calificaciones B2b |
|---|---|---|---|---|---|
| `grupo` | 9 | 100% (658 TP, 0 FP) | 96,2% (610 TP, 0 FP) | 97,4% | 91,7% |
| `dev` · `LOTE_1` | 1 | — | — | — | — |
| `dev` · `LOTE_2` | 99 | 22,7% | 23,4% | 37,5% | 31,1% |
| `test` · `LOTE_1` | 2 | 52,6% | 52,6% | 18,2% | 15,4% |
| `test` · `LOTE_2` | 15 | 51,5% | 50,6% | 37,3% | 33,3% |

En los 9, B2 mantiene el 100% de F1 de métricas de EXP-001. Fuera de esos 9 cae a la mitad o menos: con
cualquiera de los dos parsers, las reglas no generalizan a otros diseños de informe.

### Lectura

B2b queda por debajo de B2 en `test` (−2,1 puntos de F1 estricto) y en `dev` (−1,5): según la regla, la pérdida se
separa. Los intervalos se solapan casi por completo.

- **Aciertos que tiene uno solo de los dos**, cruzados con E1:

  | | `dev` | `test` |
  |---|---|---|
  | Solo B2, celda que E1 marca `CELDA_MEZCLADA` (límite de Docling) | 36 | 12 |
  | Solo B2, celda `CELDA_OK` (texto distinto) | 0 | 4 |
  | Solo B2b, celda `CELDA_OK` (texto distinto) | 19 | 2 |

  - Los 48 por límite de Docling son `patrimonio` y `flujo_fondos_libre` en los FIX del grupo: Docling mezcla la
    celda y B2b pierde la fila entera.
  - Los 4 de `test` por texto distinto son `margen_ebitda`.
  - Los 21 que solo acierta B2b son sobre todo `deuda_neta_ebitda` y `deuda_total_ebitda`: `pdftotext` parte el
    rótulo largo en dos líneas y el alias de B2 no coincide (diagnóstico de C10a).
- **Falsos positivos:** B2b suma 64 en `dev` y 6 en `test`, todos en FIX (filas que el ground truth no tiene). E1
  no los cubre, porque mide solo las celdas del ground truth.
- **Calificaciones:** la pérdida está en FIX. Docling deja el instrumento y la nota en ítems separados, y las regex de
  portada de B2 los esperan en la misma línea. En Moody's casi empatan en `test` (50,9% contra 50,8%) y B2b
  pierde en `dev` (47,1% contra 42,4%).
- **Moody's:** en métricas, los dos parsers dan lo mismo en `dev` y casi lo mismo en `test`.

En síntesis: con las mismas reglas, el parser cambia poco el F1 de métricas. Lo que pierde B2b en recall viene
sobre todo de celdas combinadas que Docling mezcla. Lo que gana viene de rótulos que `pdftotext` parte. La
diferencia mayor está en las notas de FIX, que dependen del orden de línea del texto. Todo esto es un insumo
para D1 y para la fase D; no cambia el parser por defecto.

## Limitaciones

- Una corrida por sistema; B2 y B2b son determinísticos.
- `meta.json` no registra el parser: B2 y B2b se distinguen solo por el nombre de la corrida.
- La «evidencia verificada» de `score` usa el `pdftotext` local, no el parser de la corrida: no se reporta.
- La latencia de B2 incluye `pdftotext`. La de B2b incluye leer la ingesta y dibujar el texto, no la conversión con
  Docling: esa se suma desde E1.
- `data/ground_truth/review_log.csv` tiene solo el encabezado: no hay minutos de revisión. No afecta a B2 ni a B2b.
- En `data/corpus/manifest.csv`, `agency` mezcla dos formas de cada nombre; el desglose por calificadora las
  normaliza.
- Las cifras de B2 por `lote` en los 9 del grupo no son comparables con EXP-001: allí la partición `test` era otra.

## Reproducción

Desde la raíz del clon, con Docker y `data/` y `artifacts/ingesta/` preparadas, en PowerShell:

```powershell
docker build --add-host cdn-lfs-cn-1.modelscope.cn=<IP del host> -t oversaight .
docker run --rm --network none --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" oversaight uv run oversaight predict --system deterministic --split all --run-name deterministic
docker run --rm --network none --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/artifacts,target=/app/artifacts,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" oversaight uv run oversaight predict --system deterministic --parser docling --split all --run-name deterministic_docling
uv run --no-sync oversaight eval-ingesta
uv run --no-sync oversaight score runs/deterministic runs/deterministic_docling --split dev --out reports/exp002_dev.md
uv run --no-sync oversaight score runs/deterministic runs/deterministic_docling --split test --out reports/exp002_test.md
```

Los desgloses por calificadora y por `lote` salen de un script de un solo uso que llama a `score_run` y
`_aggregate` (`evaluation/score.py`) con un manifest filtrado por grupo.
