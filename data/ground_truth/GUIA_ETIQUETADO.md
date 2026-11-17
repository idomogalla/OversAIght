# Guía de etiquetado — ground truth v0 (versión de la guía 0.1)

Esta guía define qué es "correcto" para la evaluación. Si se cambia una regla, se sube la versión y se
re-etiquetan los informes afectados.

## 1. Archivos

- `reports/<doc_id>.json`: un archivo por informe. Contiene:
  - `extraction`: la ficha correcta en el **mismo esquema** que producen los sistemas (`oversaight_agent/schema.py`, v0.2).
  - `factor_regions`: el párrafo de cada factor cualitativo (mismo orden que `extraction.factors`), usado para el matching.
  - `key_events`: eventos que un analista esperaría ver alertados en ese informe.
  - `annotation`: estado, anotadores y fecha de revisión.
- `review_log.csv`: minutos de revisión humana por informe y sistema (métrica de costo por tarea).
- `../corpus/manifest.csv`: hash, emisor, agencia, fecha y **partición fija** (`dev` / `test`).

Estado actual: los 9 archivos están en `prefilled_needs_review`. La pre-anotación la generó
`backend/scripts/build_ground_truth_prefill.py`: la semántica de columnas, las calificaciones, los factores y los eventos clave
se escribieron a mano en ese script a partir de la lectura de los PDFs; el script solo copió los valores de las celdas.
Se verificaron celda por celda contra la imagen del PDF dos tablas (Mercado Pago feb-26 y Camuzzi feb-25). **Falta la
revisión humana de todo lo demás.**

## 2. Procedimiento de revisión

1. Abrir el PDF y el JSON lado a lado.
2. Revisar en este orden: datos del informe → calificaciones → columnas de la tabla (cierre, duración, tipo) → valores
   → factores → eventos clave.
3. Corregir en el JSON (o en el script y regenerar con `make gt-prefill`, que **pisa** los JSON).
4. Completar `annotation.annotators`, `annotation.reviewed_at` y pasar `status` a `reviewed`.
5. Muestra difícil: al menos 2 informes (uno por agencia) etiquetados por dos personas de forma independiente; las
   diferencias se adjudican y se registran en `annotation.notes`. Estado final: `adjudicated`.
6. Anotar en `review_log.csv` los minutos que llevó revisar cada informe **para cada sistema** cuando se mida tiempo humano
   (sección 10.3 del documento de arquitectura).

## 3. Métricas financieras

**Alcance**: la tabla resumen financiero principal **en ARS** (FIX: «Anexo I. Resumen Financiero», tabla en millones de
ARS; Moody's Local: «Anexo I: Información contable e indicadores…»), **todas** sus columnas de período, solo las 13 métricas
del catálogo (`oversaight_agent/catalog.py`). Las tablas duplicadas en USD, las cifras del texto y las proyecciones quedan
fuera: si un sistema las extrae, no suman ni restan.

**Mapeo de rótulos** (decisión de catálogo; no son definiciones idénticas entre agencias):

| metric_id | FIX SCR | Moody's Local AR |
|---|---|---|
| ventas | Ventas Netas | Ventas netas |
| ebitda | EBITDA Operativo | EBITDA |
| margen_ebitda | Margen de EBITDA | EBITDA / Ventas netas |
| resultado_neto | Resultado Neto | Resultado neto |
| flujo_caja_operativo | Flujo de Caja Operativo (FCO) | CFO |
| flujo_fondos_libre | Flujo de Fondos Libre (FFL) | FCF |
| caja_inversiones | Caja e Inversiones Corrientes | Caja y equivalentes |
| deuda_total | Deuda Total | Deuda total |
| total_activos | Total Activos | Total activos |
| patrimonio | Total Patrimonio | Patrimonio neto |
| deuda_total_ebitda | Deuda Total con Deuda Asimilable al Patrimonio / EBITDA | Deuda ajustada / EBITDA |
| deuda_neta_ebitda | Deuda Neta Total con Deuda Asimilable al Patrimonio / EBITDA | Deuda neta ajustada / EBITDA |
| ebitda_intereses | EBITDA / Intereses Financieros Brutos | EBITDA / Gastos financieros |

«Deuda Total Ajustada / EBITDAR Operativo» (FIX) incluye deuda fuera de balance: **no** es `deuda_total_ebitda`.

**Cada celda**:
- `value_raw`: literal, con signo y formato del PDF: `(5.904)`, `11,06`, `-1,7x`, `>1000x`, `NA`, `-`.
  Las celdas `NA`/`-` se etiquetan pero **no se puntúan**.
- `period_end` (YYYY-MM), `period_months` y `period_type`:
  - «Año Móvil» / «Últ. 12 meses» → `ltm`, 12, con el cierre de la columna (en FIX feb-25 la columna «Año Móvil» no trae
    fecha: corresponde a sep-24, el mismo cierre de la columna de 9 meses).
  - «9 meses», «6M 2025», «3M 2025» → `interim` con esa duración.
  - Ejercicios anuales → `fiscal_year`, 12.
  - Los saldos de balance (caja, deuda, activos, patrimonio) heredan el período de su columna.
- `scale`: `millones` para montos; `null` para % y x. `currency`: `ARS` (también para los ratios de la tabla en ARS).
- `currency_basis`: «moneda constante <mes año>» (FIX: nota «Datos actualizados a moneda de…») o «moneda homogénea al
  <fecha>» (Moody's). Se evalúa como atributo (mes/año), no como condición de acierto.
- En Moody's, los indicadores de la columna intermedia están **anualizados** (nota (2)): se registran como figuran, con la
  duración de la columna.

## 4. Calificaciones

Una fila por instrumento calificado vigente en el informe (emisor largo plazo, emisor corto plazo, cada ON, acciones).

- `rating` literal (`AA-(arg)`, `AAA.ar`, `ML A-1.ar`, `1` para la categoría de acciones de FIX).
- `instrument_type`: `issuer_long_term`, `issuer_short_term`, `debt_instrument`, `equity`.
- `currency_scope`: `local` / `foreign` solo si el instrumento lo dice («en moneda local»); si no, `unspecified`.
- `outlook`: solo para notas de largo plazo que la tengan (FIX: «Perspectiva» de la portada, aplica a emisor y ON).
- `action`: FIX desde el dictamen («asignó», «confirmó», «subió», «bajó»); Moody's desde el cuadro «Información
  Complementaria» (anterior «-» → `assigned`; igual → `affirmed`) y el párrafo «Resumen» («asigna», «afirma»).
- `previous_rating`: solo si **este** informe la menciona (FIX oct-25: «subió … desde categoría A+(arg)»; Moody's:
  columna «Calificación anterior»). Nunca se completa desde otro informe.

## 5. Factores cualitativos

**Alcance**: FIX → cada factor de «Factores relevantes de la calificación» (`rating_driver`) y cada condición de
«Sensibilidad de la calificación» (`upgrade_trigger` / `downgrade_trigger`). Moody's → cada viñeta de «Fortalezas» y
«Debilidades crediticias» (`rating_driver`) y el párrafo de «Factores que pueden generar un deterioro / una mejora».

- Una entrada por factor (FIX: por título en negrita) o por oración/viñeta de sensibilidad.
- `polarity`: `positive` (fortaleza / suba), `negative` (debilidad / baja), `mixed` (el propio factor marca un límite,
  p. ej. «Mejor entorno operativo, limitado por vencimiento de concesión»).
- `category`: una de `catalog.FACTOR_CATEGORIES`. Si la condición combina varias, la del umbral cuantitativo si lo hay
  (p. ej. «apalancamiento mayor a 2x» → `endeudamiento_liquidez`); si no, la de la primera condición mencionada.
  Los párrafos que describen la acción de calificación («Suba de calificación», «Asignación de calificación») van en `otro`.
- `evidence.quote`: la frase inicial literal del factor. `statement`: síntesis propia (no se puntúa).

## 6. Reglas de puntuación (implementadas en `evaluation/matching.py`)

- **Métrica correcta** = misma celda (métrica + cierre + duración + tipo de período) **y** mismo valor dentro de la precisión
  impresa **y** misma escala. Una cifra parecida o en otra columna es un error. Se reporta también un recall relajado sin
  tipo de período.
- **Calificación correcta** = instrumento emparejado (tipo + nombre + alcance de moneda) **y** misma nota. Perspectiva, acción
  y nota anterior se informan como exactitud sobre los pares.
- **Factor correcto** = mismo tipo (driver / suba / baja) y la cita de la predicción cae dentro del párrafo del factor
  (≥ 70% de sus palabras, desempate por frase contigua). Si el sistema parte un factor en dos, ambas predicciones son
  correctas para precision y el factor cuenta una vez para recall. Categoría y polaridad se informan como exactitud.
- **Alertas**: el motor determinístico se aplica a las extracciones de cada sistema (en orden cronológico) y se compara
  con lo que produce sobre el ground truth; además se mide el recall de `key_events`.

## 7. Particiones

`dev` = el primer informe de cada emisor (Camuzzi feb-25, Mercado Pago jul-25): se usan para ajustar prompts y catálogo.
`test` = los 7 restantes. Con dos emisores no es posible separar por empresa; la partición es por bloque temporal y los
resultados son exploratorios. Ampliar el corpus con otros emisores y calificadoras antes de la entrega final.
