# Guía del ground truth

Define qué es «correcto» para la evaluación y cómo se carga. Reglas de anotación: versión 0.1 (la que figura en
`version_guia`). Si cambia una regla, se sube la versión y se vuelven a anotar los informes afectados.

Cinco tablas CSV en `data/experimentos/ground_truth/` (fuera de git) son la única fuente de anotaciones para evaluar B1, B1.5,
B2 y el agente. **Una fila es un dato**, con su página y su cita en la misma fila. Se editan a mano;
`evaluation/dataset.py` las lee y arma el contrato v0.3 en memoria. Los JSON de `reports/` de esa misma
carpeta son respaldo: no se editan ni se evalúan.

Los 126 informes están verificados (`reviewed` o `adjudicated`). Hay calificaciones en todo el corpus,
tablas financieras en 119 informes, factores en 119 y 84 eventos clave.

## 1. Formato

| Archivo | Una fila es | Columnas |
|---|---|---|
| `gt_informes.csv` | Un informe | `doc_id`, `archivo`, `sha256`, `emisor`, `calificadora`, `fecha_informe`, `tipo_informe`, `pagina`, `cita`, `estado_anotacion`, `anotadores`, `version_guia`, `revisado_en`, `alcance_metricas`, `alcance_ratings`, `alcance_factores`, `comparabilidad`, `notas` |
| `gt_ratings.csv` | La calificación de un instrumento | `doc_id`, `instrumento`, `objeto`, `ambito_moneda`, `rating`, `perspectiva`, `rating_watch`, `accion`, `rating_anterior`, `perspectiva_anterior`, `pagina`, `cita`, `estado_revision`, `verificado_por` |
| `gt_observaciones.csv` | La celda de un indicador en un período | `doc_id`, `obs_id`, `indicador`, `etiqueta_original`, `valor_literal`, `valor`, `unidad`, `moneda`, `escala`, `base_monetaria`, `fecha_cierre`, `meses`, `tipo_periodo`, `anualizado`, `pagina`, `periodo_original`, `estado_revision`, `verificado_por`, `notas` |
| `gt_factores.csv` | Un factor o condición de cambio de nota | `doc_id`, `clase`, `categoria`, `polaridad`, `descripcion`, `pagina`, `cita`, `region`, `estado_revision`, `verificado_por` |
| `gt_eventos.csv` | Un evento que se espera ver alertado | `doc_id`, `tipo`, `indicador`, `objeto`, `direccion`, `perspectiva_nueva`, `escalones` |

- Tienen que estar los cinco archivos, aunque alguno tenga solo el encabezado. Las columnas se reconocen por
  nombre: el orden no importa, pero no puede faltar ni sobrar ninguna.
- El `doc_id` de cada fila tiene que existir en `gt_informes.csv`. Dentro de un informe vale el orden de las filas.
- UTF-8, separador coma, fechas ISO. Una celda vacía es `null`; `0` es un número.
- `obs_id` es opcional y no se repite: conserva el identificador de origen de la fila.
- `comparabilidad` admite varias notas separadas por ` | `. `notas` y `anotadores` son texto libre.
- Las columnas `alcance_*` dicen qué anota el ground truth de ese informe (ver §8, «Alcance»):

| Columna | Valores |
|---|---|
| `alcance_metricas` | `*`: la tabla resumen financiero principal en ARS, todas sus columnas, todo el catálogo. O ids de `catalog.py` separados por `;` (`ebitda;margen_ebitda`): solo esos indicadores, en los períodos que tengan filas. Vacío: el informe no se puntúa en métricas |
| `alcance_ratings` | `*`: todas las calificaciones vigentes del informe. O `objeto` u `objeto:ambito_moneda` separados por `;` (`EMISOR_LP`, `EMISOR_LP:local`): solo las notas de ese objeto (y, si se indica, de ese ámbito de moneda). Vacío: no se puntúa en notas |
| `alcance_factores` | `*`: los factores relevantes (FIX) o las fortalezas y debilidades (Moody's) y las condiciones de cambio de nota. Vacío: no se puntúa en factores |

| Columna | Valores |
|---|---|
| `objeto` | `EMISOR_LP`, `EMISOR_CP`, `INSTRUMENTO_DEUDA`, `ACCIONES`, `OTRO` |
| `ambito_moneda` | `local`, `extranjera`, `no_declarado` |
| `accion` | `ASIGNA`, `MANTIENE`, `SUBE`, `BAJA`, `RETIRA`, `INDETERMINADA` |
| `perspectiva`, `rating_watch` | `estable` (solo perspectiva), `positiva`, `negativa`, `en_desarrollo`, vacío |
| `tipo_periodo` | `ANUAL`, `PARCIAL`, `LTM` |
| `unidad` | `monto` (lleva `escala`), `porcentaje`, `veces` |
| `clase` | `factor_calificacion`, `condicion_suba`, `condicion_baja` |
| `polaridad` | `positiva`, `negativa`, `mixta` |
| `estado_revision` | vacío, `automatico`, `pendiente`, `corregido`, `confirmado` |
| `estado_anotacion` | `prefilled_needs_review`, `reviewed`, `adjudicated` |
| `direccion` (eventos) | `suba`, `baja` |

`indicador` y `categoria` salen de `catalog.py`; monedas, escalas y calificadoras, de `schema.py`. `tipo` de
eventos usa los tipos del motor de alertas (`rating_change`, `outlook_change`, `metric_change`, `metric_threshold`).

## 2. Agregar o corregir un dato

1. Abrir el PDF y el CSV lado a lado. Agregar (o editar) **una fila** en la tabla que corresponde.
2. Completar `pagina` y la cita. En ratings, factores e informes va en `cita`, un fragmento literal de esa
   página. En observaciones la cita es `etiqueta_original` y `periodo_original` es el encabezado de la columna.
   Si el encabezado ocupa varias filas, se copian de arriba abajo las líneas que describen el período.
3. Si lo revisó una persona: `estado_revision` (`confirmado`, o `corregido` si cambió algo) y `verificado_por`.
4. Si el dato queda fuera del alcance del informe, ampliar el alcance en `gt_informes.csv` para que la validación
   acepte la fila.
   Un indicador nuevo se suma a `alcance_metricas`. Una nota de otro objeto o de otro ámbito de moneda se suma a
   `alcance_ratings`: por ejemplo, si un informe con `EMISOR_LP:local` suma la nota de emisor en moneda
   extranjera, pasa a `EMISOR_LP:local;EMISOR_LP:extranjera` (o `EMISOR_LP`, si ya están todas sus notas de
   emisor). Si se anotan los factores de un informe, `alcance_factores` pasa a `*`. Ampliar el alcance sin
   anotar los datos hace que lo que extraiga un sistema cuente como error.
5. Validar. No escribe nada; si algo está mal, dice el archivo y la línea:

```powershell
uv run python backend/experimentos/scripts/validar_gt_csv.py
```

Excel puede cambiar codificación, separadores, fechas y decimales: validar siempre después de guardar.
No completar valores, revisores, fechas ni páginas que se desconocen.

## 3. Métricas (`gt_observaciones.csv`)

**Alcance:** la tabla resumen financiero principal **en ARS** (FIX: «Anexo I. Resumen Financiero»; Moody's
Local: «Anexo I: Información contable e indicadores…»), **todas** sus columnas de período y solo los indicadores
del catálogo. Las tablas duplicadas en USD, las cifras del texto y las proyecciones quedan fuera: si un sistema
las extrae, no suman ni restan. Los informes sin esa tabla, incluidos los de UNTREF, no llevan observaciones.
Si la tabla está en un PDF escaneado, se lee en la imagen.

**Qué fila es qué indicador:** los rótulos de cada calificadora están en `catalog.py` (`aliases`). No son
definiciones idénticas entre agencias. «Deuda Total Ajustada / EBITDAR Operativo» (FIX) incluye deuda fuera de
balance: **no** es `deuda_total_ebitda`.

**Cada celda:**
- `valor_literal`: tal como figura, con signo y formato: `(5.904)`, `11,06`, `-1,7x`, `>1000x`, `NA`, `-`.
  Las celdas `NA`, `-` y `--` se anotan como datos ausentes y quedan fuera del puntaje.
- `valor`: el número normalizado, con punto decimal. Se puede dejar vacío y lo calcula Python. Solo hay que
  escribirlo cuando el literal es ambiguo («2.4885») o está mal impreso, y entonces exige `estado_revision`
  `confirmado` o `corregido`.
- `unidad`, `escala` y `moneda`: `escala` (`unidades`, `miles`, `millones`, `miles_de_millones`) solo para
  montos; vacía para `%` y `x`. Los montos llevan `moneda` `ARS`; en los ratios y porcentajes puede quedar vacía.
- `base_monetaria`: «moneda constante <mes año>» (FIX: nota «Datos actualizados a moneda de…») o «moneda
  homogénea al <fecha>» (Moody's). Se informa como atributo; no decide el acierto.
- `fecha_cierre` (`AAAA-MM`), `meses` y `tipo_periodo`, según el encabezado de la columna:

| En el PDF | `tipo_periodo` | `meses` | `anualizado` |
|---|---|---|---|
| Ejercicio anual («Dic-2024», «30/06/2025 12 Meses») | `ANUAL` | 12 | vacío |
| «Año Móvil», «Últ. 12 meses» | `LTM` | 12 | vacío |
| «9 meses», «6M 2025», «3M 2025» | `PARCIAL` | los de la columna | `true` si la tabla o su pie dice que el indicador está anualizado; `false` si no |

- El cierre es el de la columna: hay ejercicios que no cierran en diciembre. Si la columna «Año Móvil» no trae
  fecha, lleva el cierre de la columna parcial que la acompaña.
- Los saldos de balance (caja, deuda, activos, patrimonio) heredan el período de su columna.
- En Moody's, los ratios de la columna parcial vienen anualizados (nota al pie): se registran como figuran, con
  la duración de la columna y `anualizado` en `true`; los montos de esa columna, en `false`.
- Un dato puntual o una columna cuyo período no se puede determinar no se anotan: el contrato no los representa.

## 4. Calificaciones (`gt_ratings.csv`)

Una fila por instrumento calificado vigente en el informe: emisor de largo plazo, emisor de corto plazo, cada
ON, acciones, bono verde o social.

- `rating`: literal (`AA-(arg)`, `AAA.ar`, `ML A-1.ar`, `1` para la categoría de acciones de FIX).
- `ambito_moneda`: `local` o `extranjera` solo si el instrumento lo dice («en moneda local»); si no, `no_declarado`.
  En una ON de Moody's lo dicen el párrafo «Resumen» («calificación de corto plazo en moneda local … a las ON Clase
  1») o la columna «Moneda» del Anexo II (ARS → `local`, USD → `extranjera`).
- `perspectiva`: solo para notas de largo plazo que la tengan (FIX: «Perspectiva» de la portada, vale para emisor
  y ON). Un «Rating Watch» va en `rating_watch` y deja `perspectiva` vacía.
- `accion`: FIX, desde el dictamen («asignó», «confirmó», «subió», «bajó»). Moody's, desde el cuadro
  «Información Complementaria» (anterior «-» → `ASIGNA`; igual → `MANTIENE`) y el párrafo «Resumen» («asigna»,
  «afirma»).
- `rating_anterior` y `perspectiva_anterior`: solo si **este** informe las menciona (FIX: «subió … desde categoría
  A+(arg)»; Moody's: columna «Calificación anterior»). Nunca se completan desde otro informe, ni se deducen de
  que FIX «confirmó».
- Si el informe no califica al emisor (solo a sus ON), no lleva fila de emisor: es un dato faltante, no un error.

## 5. Factores cualitativos (`gt_factores.csv`)

**Alcance:** FIX, cada factor de «Factores relevantes de la calificación» (`factor_calificacion`) y cada
condición de «Sensibilidad de la calificación» (`condicion_suba`, `condicion_baja`). Moody's, cada viñeta de
«Fortalezas» y «Debilidades crediticias» (`factor_calificacion`) y el párrafo de «Factores que pueden generar un
deterioro / una mejora».

- Una fila por factor (FIX: por título en negrita) o por oración o viñeta de sensibilidad.
- `polaridad`: `positiva` (fortaleza o suba), `negativa` (debilidad o baja), `mixta` (el propio factor marca un
  límite: «Mejor entorno operativo, limitado por vencimiento de concesión»). Una `condicion_suba` es siempre
  `positiva` y una `condicion_baja`, `negativa`.
- `categoria`: una de `catalog.FACTOR_CATEGORIES`. Si la condición combina varias, la del umbral cuantitativo si
  lo hay («apalancamiento mayor a 2x» → `endeudamiento_liquidez`); si no, la primera que menciona. Los párrafos
  que describen la acción de calificación («Suba de calificación», «Asignación de calificación») van en `otro`.
- `cita`: la frase inicial literal del factor. `descripcion`: síntesis propia, no se puntúa.
- `region`: el párrafo completo del factor, para el matching. En un informe la llevan todos sus factores o ninguno.

## 6. Eventos (`gt_eventos.csv`)

Un evento es un cambio que un analista tiene que ver alertado en ese informe. La fila va en el informe nuevo.

- **Nota y perspectiva:** se compara cada informe con el anterior del mismo emisor (CUIT del manifiesto) y la
  misma calificadora, por `fecha_informe`, entre los informes del ground truth: la nota de emisor de largo plazo y
  cada `INSTRUMENTO_DEUDA` con el mismo `instrumento` en los dos. Un cambio de nota es `rating_change` con
  `direccion` y `escalones` (`ratings.notch_change`); un cambio de perspectiva, `outlook_change` con
  `perspectiva_nueva`. La `accion` del informe no decide: si dice `MANTIENE` porque el cambio salió en un informe
  intermedio que no está en el corpus, el evento va igual.
- **Perspectiva vacía de un lado:** es un dato faltante, no un cambio: no lleva fila.
- **Pares separados por años:** se comparan igual, contra el último informe conocido.
- Un primer informe sin anterior en el corpus lleva evento solo si declara la nota anterior y el motor lo alerta.
- **Indicadores:** las filas `metric_change` / `metric_threshold` que el motor de alertas, con `AlertConfig()`
  sin cambios, produce sobre el ground truth, salvo las que una persona descarta por ser un artefacto del cálculo
  (por ejemplo, apalancamiento con EBITDA negativo) o un valor sin verificar.
- Toda fila tiene que ser detectable por el motor sobre el ground truth: el recall del oráculo es 1,0.

## 7. Revisión de un informe

1. Revisar en este orden: datos del informe → calificaciones → columnas de la tabla (cierre, duración, tipo) →
   valores → factores → eventos.
2. Corregir las filas, marcar `estado_revision` y validar (sección 2). Los CSV se editan a mano: no se
   regeneran con un script después de la revisión.
3. Al terminar el informe, en `gt_informes.csv`: `anotadores`, `revisado_en` y `estado_anotacion` en `reviewed`.
4. Muestra difícil: al menos 2 informes (uno por agencia) anotados por dos personas de forma independiente. Las
   diferencias se adjudican y se registran en `notas`; el estado final es `adjudicated`.
5. Si se mide tiempo humano, anotar en `review_log.csv` los minutos que llevó revisar cada informe para cada sistema.

## 8. Cómo se puntúa

Lo implementa `evaluation/matching.py`.

**Alcance:** solo se puntúa lo que el ground truth de cada informe anota, según sus columnas `alcance_*`. Lo
que un sistema extrae fuera de ese alcance (un indicador no anotado, una nota de otro objeto o de otro ámbito de
moneda, factores de un informe sin factores anotados) es **no evaluado**: no suma ni resta, y el reporte lo
cuenta aparte. Un período o una nota adicional dentro del alcance se puntúa como error. Los 126 informes tienen
`*` en calificaciones. Los informes de FIX y Moody's tienen `*` en métricas y factores, con una excepción en
métricas. Los seis UNTREF dejan vacíos ambos alcances. El informe de Aluar
`ALUAR-FIX-20221005` es una planilla de calificaciones sin tabla financiera y deja vacío el alcance de
métricas. Tiene `*` en factores y se esperan cero porque carece de las secciones correspondientes.

- **Métrica correcta:** misma celda (indicador + cierre + duración + tipo de período), mismo valor dentro de la
  precisión impresa y misma escala. Una cifra parecida o en otra columna es un error. Se informa además un recall
  relajado, sin tipo de período.
- **Calificación correcta:** instrumento emparejado (objeto + nombre + ámbito de moneda) y misma nota.
  Perspectiva, watch, acción y nota anterior se informan como exactitud sobre los pares.
- **Factor correcto:** misma clase y la cita de la predicción cae dentro de la `region` del factor (al menos 70 %
  de sus palabras; desempata la frase contigua). Si el sistema parte un factor en dos, las dos predicciones
  cuentan para precisión y el factor una vez para recall. Categoría y polaridad se informan como exactitud.
- **Alertas:** el motor determinístico se aplica a las extracciones de cada sistema, en orden cronológico, y se
  compara con lo que produce sobre el ground truth; además se mide el recall de `gt_eventos.csv`. Las alertas
  no aplican el alcance: se comparan todas.

La partición `dev`/`test` no se anota acá: está en la columna `split` de `data/experimentos/corpus/manifest.csv`, junto con
el hash, el emisor, la agencia y la fecha de cada informe.
