# EXP-002 · Mismas reglas, dos parsers · corpus de 126 · sin LLM

Las corridas son del 19 de noviembre de 2026. Los resultados usan el ground truth revisado contra los PDF.

## Resumen

EXP-002 compara el mismo extractor por reglas (B2) con el texto de `pdftotext` y el de Docling. Las dos corridas usan las mismas reglas.

- **Métricas.** El F1 tabular es similar con ambos parsers en las dos particiones. En `test`, B2 obtiene 67,9% y B2b 67,5%. En `dev`, B2 obtiene 35,6% y B2b 36,3%.
- **Calificaciones.** B2b obtiene un F1 de 79,6% en `test` y 46,4% en `dev`, frente a 82,5% y 51,0% de B2. La caída se concentra en FIX.
- **Ingesta.** Docling conserva 90,5% de las observaciones numéricas en la celda esperada. Para los extractores, los falsos negativos superan ampliamente a los falsos positivos.

## Ficha técnica

| Elemento | Configuración |
|---|---|
| Corridas puntuadas | `runs/deterministic_pdftotext` y `runs/deterministic_docling`, las mismas que en EXP-003 |
| Entorno | Imagen Docker `oversaight-exp` (`backend/experimentos/Dockerfile`) para la extracción y la puntuación |
| Ground truth | `data/experimentos/ground_truth/`, con revisión visual de los PDF |
| Particiones | `dev` (107 informes, hasta 2025) y `test` (19 informes, de 2026) |

## Qué se compara

| Sistema | Parser | Extracción |
|---|---|---|
| **B2 · `pdftotext`** | `pdftotext -layout` de Poppler 25.03. En los 126 informes produce el mismo texto que la versión 25.07 de EXP-001. | Reglas que ubican las tablas, leen las columnas por posición en el texto y extraen las notas de la portada con expresiones regulares. |
| **B2b · Docling** | Artefactos de Docling de `artifacts/experimentos/ingesta/`, generados en GPU. | El mismo extractor aplicado al texto que se construye con los ítems de Docling en orden de lectura y con las columnas de cada fila de tabla alineadas. La representación se fijó antes de correr. |

## Cómo se mide

- **Alcance.** Se puntúan las tablas de resumen financiero en ARS de 119 informes y las calificaciones vigentes de los 126. Los seis informes de UNTREF carecen de tabla y de secciones de factores. La planilla `ALUAR-FIX-20221005` aporta calificaciones sin tabla de resumen financiero. Una extracción fuera de alcance se registra como no evaluada.
- **Métricas tabulares.** Un verdadero positivo (TP) coincide en indicador, período, valor con la tolerancia que dan los decimales impresos y escala. El período estricto usa fecha de cierre, cantidad de meses y tipo. El relajado omite el tipo. Un falso positivo (FP) incluye celdas inexistentes, datos duplicados y valores o escalas incorrectos. Un falso negativo (FN) es una celda anotada sin acierto.
- **Calificaciones.** Se emparejan por tipo de instrumento, nombre y ámbito de moneda. El F1 mide el acierto de la nota. Perspectiva, acción y nota anterior se auditan aparte.
- **Factores.** El alcance cubre 120 informes. De ellos, 119 tienen factores anotados y la planilla de Aluar tiene alcance sin filas. El F1 queda indefinido si el extractor no predice ninguno, porque la precisión carece de denominador.
- **Precisión, recall y F1.** La precisión es la proporción de aciertos de lo evaluado, el recall es la proporción de datos anotados recuperados y el F1 es su media armónica. Los corchetes muestran los límites del intervalo de confianza del 95% por bootstrap de 1.000 muestras de informes con reposición.
- **Errores del extractor.** Una excepción deja la extracción vacía a efectos de puntuación.
- **Segundos por página.** Se divide la suma de las latencias entre las páginas del corpus. La extracción con B2 incluye la llamada a `pdftotext`. Con B2b incluye leer los artefactos de ingesta y construir el texto. Se informa aparte la conversión con Docling, que se ejecuta una vez en la ingesta.
- **Calidad de las tablas de Docling.** `oversaight-exp eval-ingesta` busca cada observación numérica anotada en la celda identificada por su rótulo y período. `CELDA_OK` indica que el valor está en esa celda y es el único número allí. `CELDA_MEZCLADA` indica que comparte la celda con otros números. `OTRA_CELDA` indica que aparece en otra celda de las tablas evaluadas. El diagnóstico cruza ese estado con los aciertos estrictos de cada extractor.

## Regla de lectura fijada antes de correr

Si B2b iguala o supera el F1 tabular estricto de B2 en `test` y tampoco queda por debajo en `dev`, Docling no supone una barrera para aplicar estas reglas. Si B2b queda por debajo, se revisa qué parte de la diferencia coincide con celdas que Docling no deja en `CELDA_OK` y qué parte se observa con la celda correcta. El parser por defecto queda fuera de esta comparación.

## Resultados

Se intentó procesar los 126 informes con cada sistema. B2 extrajo métricas en 64 y B2b en 65. B2 lanzó cuatro excepciones en informes Moody’s de 2022 y 2023 al armar citas para nombres de instrumento de un carácter. Esos informes puntúan como extracciones vacías. B2b terminó sin errores. Los reportes `reports/exp002_test.md` y `reports/exp002_dev.md` incluyen el detalle por informe.

| Indicador | B2 · `pdftotext`, `test` | B2b · Docling, `test` | B2 · `pdftotext`, `dev` | B2b · Docling, `dev` |
| --- | --- | --- | --- | --- |
| Informes | 19 | 19 | 107 | 107 |
| F1 de métricas (estricto) | 67,9% [51–81] | 67,5% [52–80] | 35,6% [28–43] | 36,3% [29–43] |
| Precisión de métricas | 97,3% | 97,6% | 95,8% | 95,4% |
| Recall de métricas | 52,1% | 51,7% | 21,8% | 22,4% |
| Métricas · TP / FP / FN | 645 / 18 / 592 | 639 / 16 / 598 | 1.551 / 68 / 5.552 | 1.590 / 76 / 5.513 |
| Métricas no evaluadas | 0 | 0 | 0 | 0 |
| F1 de notas | 82,5% [70–91] | 79,6% [60–92] | 51,0% [43–60] | 46,4% [37–56] |
| Precisión de notas | 98,7% | 97,4% | 87,6% | 88,4% |
| Recall de notas | 70,9% | 67,3% | 36,0% | 31,4% |
| Notas · TP / FP / FN | 78 / 1 / 32 | 74 / 2 / 36 | 183 / 26 / 326 | 160 / 21 / 349 |
| Notas no evaluadas | 0 | 0 | 0 | 0 |
| F1 de factores | — | — | — | — |
| Precisión de factores | — | — | — | — |
| Recall de factores | 0,0% | 0,0% | 0,0% | 0,0% |
| Factores · TP / FP / FN | 0 / 0 / 138 | 0 / 0 / 138 | 0 / 0 / 758 | 0 / 0 / 758 |
| Factores no evaluados | 0 | 0 | 0 | 0 |
| Informes con alcance de factores | 18 | 18 | 102 | 102 |
| Informes con error | 0 | 0 | 4 | 0 |

El F1 tabular relajado coincide con el estricto en las cuatro mediciones. B2 y B2b dejan sin recuperar todos los factores anotados. El guion indica un valor que el evaluador deja indefinido.

**Segundos por página.** B2 tarda 0,029 en extracción. B2b tarda 0,048 en extracción y 0,539 en conversión de Docling una vez durante la ingesta (0,586 en total).

**Tasa de celdas OK de Docling.** En `dev`, 89,6% (6.364 de 7.103). En `test`, 95,9% (1.186 de 1.237). En total, 90,5% (7.550 de 8.340).

**Evidencia literal.** La cita coincide con el texto de la página indicada en el 100% de los casos de los dos sistemas y las dos particiones.

### Por calificadora

| Partición y calificadora | Informes | F1 métricas B2 | F1 métricas B2b | F1 notas B2 | F1 notas B2b |
| --- | --- | --- | --- | --- | --- |
| `dev`, FIX | 71 | 34,1% | 35,1% | 59,2% | 50,3% |
| `dev`, Moody's | 31 | 39,2% | 39,2% | 32,2% | 39,3% |
| `dev`, UNTREF | 5 | — | — | — | — |
| `test`, FIX | 10 | 45,9% | 45,7% | 75,0% | 63,9% |
| `test`, Moody's | 8 | 92,4% | 91,9% | 92,9% | 97,7% |
| `test`, UNTREF | 1 | — | — | — | — |

### Por lote del corpus

El `grupo` reúne los 9 informes de EXP-001 con los que se escribieron las reglas de B2, 7 de `dev` y 2 de `test`. `LOTE_1` y `LOTE_2` son grupos del corpus.

| Lote | Informes | F1 métricas B2 | F1 métricas B2b | F1 notas B2 | F1 notas B2b |
| --- | --- | --- | --- | --- | --- |
| `grupo` (`dev` y `test`) | 9 | 100,0% | 96,2% | 97,4% | 91,7% |
| `dev`, `LOTE_1` | 1 | — | — | — | — |
| `dev`, `LOTE_2` | 99 | 27,0% | 28,6% | 47,1% | 42,5% |
| `test`, `LOTE_1` | 2 | 92,3% | 92,3% | 85,7% | 95,7% |
| `test`, `LOTE_2` | 15 | 59,5% | 60,1% | 80,3% | 76,4% |

### Lectura

La diferencia de `test` activa la revisión prevista. Los intervalos del F1 tabular se solapan en ambas particiones. El estado de las celdas de Docling ayuda a explicar parte de los aciertos exclusivos.

| Acierto estricto exclusivo y estado en E1 | `dev` | `test` |
| --- | --- | --- |
| Solo B2 · `CELDA_MEZCLADA` | 38 | 12 |
| Solo B2 · `OTRA_CELDA` | 4 | 0 |
| Solo B2 · `CELDA_OK` | 0 | 6 |
| Solo B2b · `CELDA_OK` | 71 | 12 |
| Solo B2b · `OTRA_CELDA` | 10 | 0 |

- **Celdas mezcladas.** De los 50 aciertos exclusivos de B2 en esta categoría, 48 corresponden a `patrimonio` y `flujo_fondos_libre` en informes FIX de las distribuidoras Camuzzi. Los otros corresponden a patrimonio en Molinos Río de la Plata.

- **Rótulos largos.** Entre las 83 celdas OK que solo acierta B2b, 72 son ratios de deuda bruta o neta sobre EBITDA. En casos revisados, `pdftotext` parte el rótulo en dos líneas y el alias de B2 deja de coincidir.

- **Aciertos con E1 en otra celda.** B2b recupera 10 observaciones de `dev` que E1 clasifica como `OTRA_CELDA`. La verificación de una celda en Docling y el acierto estricto del extractor tienen criterios distintos.

- **Falsos positivos.** En `test`, los errores de escala suman 18 para B2 y 16 para B2b. En `dev`, los respectivos conteos son 54 y 54. Los restantes provienen de celdas inexistentes o valores incorrectos.

- **Notas.** Con FIX, el F1 de B2b cae a 63,9% frente a 75,0% en `test` y a 50,3% frente a 59,2% en `dev`. Docling puede separar el instrumento y la nota en ítems distintos, mientras las reglas los buscan en una línea. Con Moody’s, B2b tiene mayor F1 de notas en las dos particiones.

En `dev`, `LOTE_2`, el recall tabular es 15,8% con B2 y 16,9% con B2b.

## Limitaciones

- La tabla evaluada es el resumen financiero en ARS. Los períodos extraídos de otras tablas pueden contar como falsos positivos si el indicador está dentro del alcance.
- Las reglas se escribieron con 9 informes de dos emisores. Sus resultados en ese grupo reflejan los diseños usados para desarrollarlas.
- El experimento usa una corrida por sistema. Los dos extractores son determinísticos.
- Las alertas tienen una referencia separada y quedan fuera de esta ficha.

## Reproducción

Desde la raíz del clon, en PowerShell, con Docker, `data/` y `artifacts/experimentos/ingesta/` preparados. Para volver a puntuar corridas guardadas, alcanza con ejecutar los dos comandos `score`.

```powershell
docker build --add-host cdn-lfs-cn-1.modelscope.cn=<IP del host> -f backend/experimentos/Dockerfile -t oversaight-exp .
$m = "--mount", "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly", "--mount", "type=bind,source=$($PWD.Path)/artifacts,target=/app/artifacts,readonly", "--mount", "type=bind,source=$($PWD.Path)/runs,target=/app/runs", "--mount", "type=bind,source=$($PWD.Path)/reports,target=/app/reports"
docker run --rm --network none @m oversaight-exp uv run oversaight-exp predict --system deterministic --parser pdftotext --split all
docker run --rm --network none @m oversaight-exp uv run oversaight-exp predict --system deterministic --parser docling --split all
uv run --no-sync oversaight-exp eval-ingesta
docker run --rm --network none @m oversaight-exp uv run oversaight-exp score runs/deterministic_pdftotext runs/deterministic_docling --split test --out reports/exp002_test.md
docker run --rm --network none @m oversaight-exp uv run oversaight-exp score runs/deterministic_pdftotext runs/deterministic_docling --split dev --out reports/exp002_dev.md
```

Desde que el código quedó congelado en `backend/experimentos/`, `eval-ingesta` escribe en `reports/e1_ingesta.md` la ruta nueva de sus definiciones (`backend/experimentos/src/oversaight_experimentos/evaluation/e1_ingesta.py`): esa línea difiere del informe original; las cifras no cambian.

Los desgloses agrupan los conteos por calificadora y por `lote` del manifiesto antes de calcular el F1. El cruce con E1 identifica los aciertos de cada sistema por observación y conserva los que acierta solo uno de los dos.
