# Ground truth editable en CSV

Cinco tablas en `data/ground_truth/` (fuera de git) son la única fuente de anotaciones para evaluar B1, B1.5,
B2 y el agente. **Una fila es un dato**, con su página y su cita en la misma fila. Se editan a mano;
`evaluation/dataset.py` las lee y arma el contrato v0.3 en memoria. Los encabezados exactos están en `TABLAS`
de ese módulo.

| Archivo | Una fila es | Columnas |
|---|---|---|
| `gt_informes.csv` | Un informe | `doc_id`, `archivo`, `sha256`, `emisor`, `calificadora`, `fecha_informe`, `tipo_informe`, `pagina`, `cita`, `estado_anotacion`, `anotadores`, `version_guia`, `revisado_en`, `alcance_metricas`, `alcance_ratings`, `alcance_factores`, `comparabilidad`, `notas` |
| `gt_ratings.csv` | La calificación de un instrumento | `doc_id`, `instrumento`, `objeto`, `ambito_moneda`, `rating`, `perspectiva`, `rating_watch`, `accion`, `rating_anterior`, `perspectiva_anterior`, `pagina`, `cita`, `estado_revision`, `verificado_por` |
| `gt_observaciones.csv` | La celda de un indicador en un período | `doc_id`, `obs_id`, `indicador`, `etiqueta_original`, `valor_literal`, `valor`, `unidad`, `moneda`, `escala`, `base_monetaria`, `fecha_cierre`, `meses`, `tipo_periodo`, `anualizado`, `pagina`, `periodo_original`, `estado_revision`, `verificado_por`, `notas` |
| `gt_factores.csv` | Un factor o condición de cambio de nota | `doc_id`, `clase`, `categoria`, `polaridad`, `descripcion`, `pagina`, `cita`, `region`, `estado_revision`, `verificado_por` |
| `gt_eventos.csv` | Un evento que se espera ver alertado | `doc_id`, `tipo`, `indicador`, `objeto`, `direccion`, `perspectiva_nueva`, `escalones` |

Tienen que estar los cinco archivos, aunque alguno tenga solo el encabezado. No se aceptan columnas de más ni
de menos. El `doc_id` de cada fila tiene que existir en `gt_informes.csv`. Dentro de un informe vale el orden
de las filas del archivo.

## Agregar o corregir un dato

1. Agregar (o editar) **una fila** en la tabla que corresponde, con el `doc_id` del informe.
2. Completar `pagina` y la cita: en ratings, factores e informes va en `cita` (fragmento literal de esa
   página); en observaciones la cita es `etiqueta_original` y `periodo_original` es el encabezado de la columna.
3. Si lo revisó una persona: `estado_revision` (`confirmado` o `corregido`) y `verificado_por`.
4. Validar:

```powershell
uv run --project backend python backend/scripts/validar_gt_csv.py
```

No escribe nada. Si algo está mal, dice el archivo y la línea.

## Convenciones

- UTF-8, separador coma, fechas ISO. Una celda vacía es `null`; `0` es un número.
- Excel puede cambiar codificación, separadores, fechas y decimales: validar siempre después de guardar.
- `valor_literal` se transcribe tal como figura en el PDF («(5.904)», «11,06»). `valor` es el número
  normalizado, con punto decimal: se puede dejar vacío y lo calcula Python. Solo hay que escribirlo cuando el
  literal es ambiguo («2.4885») o está mal impreso, y entonces exige `estado_revision` `confirmado` o `corregido`.
- `fecha_cierre` es `AAAA-MM`. `meses` va de 1 a 12; `LTM` siempre 12. `anualizado` es `true`, `false` o vacío.
- `obs_id` es opcional y no se repite: conserva el identificador de las filas que vinieron de Local.
- `region` es el párrafo completo del factor, para el matching. En un informe la llevan todos sus factores o ninguno.
- `comparabilidad` admite varias notas separadas por ` | `. `notas` y `anotadores` son texto libre.
- No completar valores, revisores, fechas ni páginas que se desconocen.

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

`indicador`, `categoria`, monedas, escalas y calificadoras usan los catálogos y el contrato comunes
(`catalog.py`, `schema.py`). `tipo` de eventos usa los tipos del motor de alertas (`rating_change`,
`outlook_change`, `metric_change`, `metric_threshold`).
