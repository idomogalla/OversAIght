# Ground truth editable en CSV

Las siete tablas de `data/ground_truth/` constituyen una sola fuente de anotaciones para evaluar
B1, B1.5, B2 y el agente. `evaluation/dataset.py` las convierte al contrato Python v0.3 en memoria.
Las predicciones de los sistemas conservan su formato JSON; el ground truth no interviene en su extracción.
`data/` queda fuera de Git. Los JSON antiguos en `reports/` son solamente respaldo.

## Archivos y relaciones

| Archivo | Una fila representa | Clave |
|---|---|---|
| `gt_informes.csv` | Informe y metadatos de anotación | `doc_id` |
| `gt_ratings.csv` | Calificación de un instrumento | `doc_id`, `dato_id` |
| `gt_observaciones.csv` | Celda de un indicador y período | `doc_id`, `dato_id` |
| `gt_factores.csv` | Factor o condición de cambio de calificación | `doc_id`, `dato_id` |
| `gt_evidencias.csv` | Página y cita de un informe o dato | `doc_id`, `entidad`, `dato_id`, `orden` |
| `gt_eventos.csv` | Evento esperado de alertas | `doc_id`, `orden` |
| `gt_textos.csv` | Elemento de una lista de textos | `doc_id`, `entidad`, `dato_id`, `campo`, `orden` |

Se requieren los siete archivos, incluso los que solo tienen encabezado. Los encabezados exactos están
centralizados en `TABLAS` de `evaluation/dataset.py`: no se aceptan columnas adicionales ni repetidas.
`doc_id` debe existir en informes. `dato_id` es estable: no cambia al editar un valor ni al agregar datos.
Se conservan los `obs_id` importados de Local en esta columna; los demás se asignan durante la migración.

En evidencias y textos, `entidad` es `informe`, `rating`, `observacion` o `factor`.
Para `informe`, `dato_id` coincide con `doc_id`. Para las demás entidades referencia su tabla.
Puede haber varias evidencias por dato. Cada informe, rating, observación y factor requiere al menos una.
`orden` empieza en 1 y es consecutivo dentro de cada lista. El lector usa esa columna para reconstruir
el orden, aunque se hayan ordenado las filas físicamente por otra columna en una planilla.

## Columnas de los datos

- Informes: `archivo`, `sha256`, `version_contrato`, `emisor`, `calificadora`, `fecha_informe`,
  `tipo_informe`, `estado_anotacion`, `version_guia`, `revisado_en`, `tiene_alcance`,
  `alcance_metricas`, `alcance_ratings`, `alcance_factores`.
- Ratings: `instrumento`, `objeto`, `ambito_moneda`, `rating`, `perspectiva`, `rating_watch`,
  `accion`, `rating_anterior`, `perspectiva_anterior`.
- Observaciones: `indicador`, `etiqueta_original`, `valor_literal`, `valor`, `unidad`, `moneda`,
  `escala`, `base_monetaria`, `fecha_cierre`, `meses`, `tipo_periodo`, `anualizado`, `origen`.
  `fecha_cierre` es el período normalizado `AAAA-MM`; `fecha_cierre_original`, `periodo_original`
  y `notas_locales` conservan el detalle de la fuente Local cuando está disponible.
- Factores: `clase`, `categoria`, `polaridad`, `descripcion`, `origen`.
- Evidencias: `pagina`, `cita`, `tabla`, `fila`, `columna`, `bloque_ref`,
  `bbox_x0`, `bbox_y0`, `bbox_x1`, `bbox_y1`. Las coordenadas se completan todas o ninguna.
- Eventos: `tipo`, `indicador`, `objeto`, `direccion`, `perspectiva_nueva`, `escalones`.
  Las condiciones opcionales vacías no se aplican. Se conserva `escalones` aunque el evaluador actual
  no lo utiliza para decidir el acierto.

Ratings, observaciones y factores incluyen `orden`, `tiene_revision`, `estado_revision`,
`verificado_por`, `revisado_en` y `metodo_extraccion`.
Una revisión presente usa `automatico`, `pendiente`, `corregido` o `confirmado`;
el método es `regla`, `llm`, `humano` o vacío si se desconoce.
Con `tiene_revision=false`, las columnas de revisión deben estar vacías.

Los textos del informe usan `campo=anotadores`, `notas`, `comparabilidad` o `region_factor`.
Las regiones siguen el orden de los factores; cuando se anotan, debe haber una por factor.
Los textos de un dato usan `campo=senales` y requieren una revisión presente.
Las listas vacías no tienen filas; no se escriben objetos ni listas JSON en las celdas.

## Valores y convenciones

UTF-8, separador coma, encabezado obligatorio, fechas ISO, punto decimal para `valor` y
booleanos `true/false`. Una celda opcional vacía representa `null`; `0` es un número válido.
El escritor escapa automáticamente comas, comillas y saltos de línea: no modificar el literal para evitar comas.

`valor_literal` transcribe el PDF y permite auditar la extracción. `valor` es el número normalizado
que se compara y persiste. Se calcula automáticamente cuando el formato es seguro; una lectura ambigua
puede quedar vacía. Un número diferente de la lectura automática requiere revisión `confirmado` o `corregido`.
No completar valores, revisores, fechas ni páginas que se desconocen.

| Columna | Valores comunes |
|---|---|
| `objeto` | `EMISOR_LP`, `EMISOR_CP`, `INSTRUMENTO_DEUDA`, `ACCIONES`, `OTRO` |
| `ambito_moneda` | `local`, `extranjera`, `no_declarado` |
| `accion` | `ASIGNA`, `MANTIENE`, `SUBE`, `BAJA`, `RETIRA`, `INDETERMINADA` |
| `perspectiva`, `rating_watch` | `estable` (solo perspectiva), `positiva`, `negativa`, `en_desarrollo`, vacío |
| `tipo_periodo` | `ANUAL`, `PARCIAL`, `LTM` |
| `unidad` | `monto`, `porcentaje`, `veces` |
| `origen` | `extraido`, `derivado`, `inferido` |
| `clase` | `factor_calificacion`, `condicion_suba`, `condicion_baja` |
| `polaridad` | `positiva`, `negativa`, `mixta` |

`indicador`, `categoria`, monedas, escalas y calificadoras usan los catálogos y el contrato comunes.
`tipo` de eventos conserva los tipos del motor de alertas, por ejemplo `rating_change` y `metric_threshold`;
`direccion` usa `suba` o `baja`. `estado_anotacion` conserva `reviewed` o `prefilled_needs_review`.
La traducción del contrato interno es otra tarea: no modifica las fórmulas de evaluación en esta migración.

## Editar y verificar

Editar directamente los CSV, contrastando dato y evidencia con el PDF. Para agregar un dato, crear
su fila y al menos una evidencia con la misma referencia. Mantener los identificadores y órdenes existentes.
Excel puede cambiar codificación, separadores, fechas y decimales; verificar siempre después de guardar:

```powershell
uv run --project backend python backend/scripts/validar_gt_csv.py
```

El comando no escribe. Un archivo ausente, campo inválido, orden incorrecto o referencia inexistente
produce un error. El lector no sustituye tablas faltantes con los JSON antiguos.

## Importación y respaldo

```powershell
uv run --project backend python backend/scripts/migrar_gt_csv.py --local-source ../OversAIght-Local/ground_truth --check
uv run --project backend python backend/scripts/migrar_gt_csv.py --local-source ../OversAIght-Local/ground_truth
```

La migración conserva los originales. La opción `--local-source` exige coincidencia con el respaldo
antes de añadir los identificadores y períodos originales; no cambia las anotaciones verificadas.
Para importar nuevos documentos se usa `convertir_gt_local.py`; para preanotar los nueve informes originales,
`build_ground_truth_prefill.py`. Ambos escriben el mismo formato, aceptan `--check` y preservan otros documentos.
Si un documento existente difiere, se detienen para proteger su revisión; no ofrecen una sobrescritura forzada.
La migración y las importaciones son pasos explícitos: después, el mantenimiento se hace sobre los CSV.
