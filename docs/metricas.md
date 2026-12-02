# Métricas de OversAIght

Guía para entender qué mide el sistema, cómo cambian sus números, cómo detectar que algo empieza a fallar sin ground truth en producción y qué parte conviene ajustar (reglas y perfiles, PDF/ingesta o *prompt*/modelo).

> Para quién es: lectura humana (presentación, análisis y revisión de calidad). A diferencia de [`docs/memoria.md`](memoria.md), **no es lectura obligatoria en cada sesión del agente**; solo se actualiza al cerrar una spec que agrega o modifica métricas.

---

## 1. Tres preguntas, tres grupos de métricas

El seguimiento del sistema se divide en tres bloques con objetivos distintos:

| Bloque | Pregunta que responde | Dónde vive hoy | Cuándo se usa |
|---|---|---|---|
| **1. Resultado** | ¿Qué tanto acierta, qué deja afuera y cuánto cuesta? | [`evaluacion/`](../backend/src/oversaight/evaluacion/) (`oversaight evaluar`) y eventos en `runs/` | **Solo en desarrollo**, donde existe ground truth (`dev` / `test`). |
| **2. Confianza** | ¿Qué tan creíble es cada dato individual sin mirar el ground truth? | [`validacion.py`](../backend/src/oversaight/validacion.py), [`confianza.py`](../backend/src/oversaight/confianza.py) y [`confianza.yaml`](../config/sistema/confianza.yaml) | En cada informe (`extraer` y `completar`), tanto en desarrollo como en producción. |
| **3. Alarmas** | ¿Algo empezó a fallar por un cambio en los PDF, en las reglas o en el LLM? | **Alarma A:** `dev` (`evaluar`); **B y C:** [`vigilancia.py`](../backend/src/oversaight/vigilancia.py) (`oversaight autonomia`, `autonomia_baja`; tableros históricos en `10b`) | **A:** antes de integrar cambios; **B y C:** operación continua en producción. |

> [!IMPORTANT]
> **El ground truth sirve solo mientras se desarrolla.** En producción llegan informes nuevos que nadie anotó todavía: ahí no existen *recall* ni F1 automáticos. Por eso la confiabilidad operativa descansa en señales comprobables sobre cada extracción (**bloque 2**) y en alarmas sobre proporciones sin etiquetas más auditoría aleatoria (**bloque 3**). En desarrollo se analiza en detalle únicamente `dev`; de `test` se observa solo el agregado global, y `holdout` permanece cerrado hasta la medición final.

---

## 2. Métricas de resultado (desarrollo)

Miden la calidad punta a punta de la extracción frente a `data/sistema/ground_truth/` mediante:

```powershell
uv run oversaight evaluar --run <run_id> --split dev
```

Salida en `runs/<run_id>/evaluacion/`: `reporte.md` (resumen legible) y `resultado.json` (tablas completas). Con `--split dev` o `--split all`, también escribe `etiquetas.jsonl` (filtrado exclusivamente a `dev`) para analizar las señales de confianza (ver sección 3).

### Qué se calcula y qué responde

- **Exactitud global y por variable / grupo:** precisión, *recall*, F1 y conteo por tipo de fallo (`faltante`, `valor`, `escala`, `periodo`, `inexistente`, `duplicado`; las celdas en USD quedan aparte como no puntuadas) separados por grupo (`montos`, `ratios_pct`, `ratios_veces`, `atributo_celda`, `notas`, `atributos_nota`, `datos_informe`, `factores`, `atributos_factor`) más el diagnóstico separado de derivados. Responde dónde están las pérdidas principales: si faltan datos (*recall* bajo) o si sobran falsos positivos (precisión baja).
- **Por método y origen (`regla`, `llm` · `null`, `llm` · `incidencia`):** separa lo que resolvieron las reglas deterministas de lo que aportó el LLM al llenar vacíos (`null`) o al completar claves faltantes de métricas con incidencias (`completadas`; las notas no entran ahí porque su acierto no depende del campo completado). Permite saber si el LLM suma valor real o solo duplica lo que las reglas ya hacían.
- **Marcas y completitud de `completar`:** conteos por origen de `llm_propuesta_verificada`, `null_confirmado` (el LLM confirmó que el dato no existe en el fragmento) y `llm_agotado` (ninguna lectura logró pasar la verificación de cita), más los **atributos verificados sin aplicar** (propuestas verificadas que hoy quedan informativas sin sobrescribir reglas).
- **Factores y derivados:** en factores cualitativos (`factor_calificacion`, `condicion_suba`, `condicion_baja`) mide el respaldo por solapamiento literal con el párrafo anotado y la exactitud de `categoria` y `polaridad`. En derivados mide coincidencia con el cálculo sobre valores anotados.
- **Acuerdo entre lecturas y estabilidad:** `evaluar` cruza la señal booleana `lecturas_unanimes` sobre los pedidos del LLM; además, sobre las corridas (`propuesta_llm.lecturas` para métricas/notas y `propuesta_llm.datos` para factores) se midió en desarrollo la unanimidad (`3/3`, `2/3`, `1/3`), los empates (`empate_categoria`, `empate_polaridad`) y la variación entre corridas con el mismo *prompt*.
- **Costo y latencia (`meta.json` y `eventos.jsonl`):** tokens de entrada (y proporción servida desde caché), tokens de salida, gasto en USD por informe, reintentos y duración.

### Cómo se lee: ejemplos reales de `dev` (259 informes de FIX y Moody's)

Los dos casos siguientes provienen de las fichas de desarrollo en `dev` ([exp-004b](../reports/experimentos/exp-004b_completado-llm/README.md) y [exp-005](../reports/experimentos/exp-005_factores/README.md)):

1. **Dónde aporta el LLM en métricas y notas (`exp-004b`, prompt 4):**
   - Las **reglas** extraen 22.540 datos con **16.452 correctos** (**73,0 %** de precisión, **64,4 %** de *recall*).
   - Sobre **`null`**, el LLM aporta 583 aciertos de 1.047 propuestos (**55,7 %** de precisión, apenas **+2,3 puntos** de *recall*).
   - En **métricas con incidencia**, cuando el LLM logra **completar la clave** (`período` o `escala`), acierta **597 de 1.492** (**40,0 %**, otro **+2,3 puntos** de *recall*), llevando lo `pendiente` que acierta de **0 % a ~25 %**; en cambio, las incidencias donde **no** completa la clave aciertan apenas **27 de 2.082 (1,3 %)**.
   - Además, dos corridas con exactamente el mismo texto de *prompt* (prompts 3 y 4) cambiaron **1.430 de 3.883 propuestas sobre métricas con incidencia** (**37 %**) en 62 informes, y en **43 de 134** notas con incidencia verificadas hubo desacuerdo entre regla y LLM. Conclusión operativa: una diferencia chica entre corridas no alcanza para aprobar un *prompt*, y señales como `clave_completa` o `coincide_reglas_llm` separan mucho mejor que mirar solo el origen del método.

2. **Cómo la coincidencia entre lecturas anticipa calidad en factores (`exp-005`, `dev`):**
   - Sobre 1.923 factores anotados, los 2.181 extraídos logran **F1 = 98,2 %** (*recall* **97,6 %**, precisión **98,8 %**), con **93,6 %** de exactitud en `polaridad` y **75,3 %** en `categoria` (**76,7 %** sobre los 2.116 sin empate).
   - Al cruzar con las **3 lecturas del LLM**: cuando las tres coinciden en categoría y polaridad (1.598 factores, **73,3 %**), el **99,5 %** está respaldado y la exactitud sube a **82,8 %** en categoría y **95,3 %** en polaridad (**78,7 %** ambos bien); cuando no hay unanimidad o hubo menos de 3 lecturas (583 factores), la categoría cae a **54,1 %** y ambos bien a **46,3 %**.
   - El **87 %** de los 46 factores faltantes en `dev` (40 factores) vino de apenas **5 informes** donde las reglas y perfiles (`extraccion/ubicar.py`, `perfiles.py`) no reconocieron variante de diseño (`extraction: null`), aunque los fragmentos de texto sí existían en el seccionado. Un síntoma claro de que un problema de *recall* puede venir del ajuste de perfiles/diseño de PDF y no del *prompt*.

---

## 3. Métricas de confianza (desarrollo y producción)

Se calculan para cada informe en `oversaight extraer` y `oversaight completar`, escribiendo `runs/<run_id>/confianza/<doc_id>.json`, y se cargan (o recalculan hacia SQLite con `oversaight cargar --run <run_id>`) en la tabla `pendiente` (`confianza`, `cerrado_candidato`, `puntaje`), **sin mirar ningún ground truth ni usar confianza auto-declarada por el LLM**.

### Qué componentes la forman

1. **Validación dura (`validacion.py`):** reglas de consistencia sobre página, cita, valor y rango que producen incidencias tipadas con dos severidades (que el router de D03 consumirá para decidir bloqueo o envío a revisión):
   - **`bloquea`:** `page_out_of_range`, `quote_not_found`, `value_not_on_page`, `rating_not_in_evidence`.
   - **`revision`:** `quote_wrong_page`, `evidence_unverifiable`, `value_wrong_column`, `kind_mismatch`, `interim_12m`, `short_fiscal_year`, `value_missing`, `value_ambiguous`, `nota_fuera_de_escala`.
2. **Señales deterministas (`confianza.py`):** cada ítem principal (`informe`, `metrica`, `nota`, `factor`) recibe la lista exacta de señales booleanas comprobadas en el código:
   - *Reglas y tabla:* `alias_exacto`, `alias_parcial`, `celda_con_un_solo_numero`, `periodo_reconocido`, `literal_ambiguo`, `tabla_sospechosa`, `celdas_descartadas`, `tabla_partida_entre_paginas` (desde D01d, solo el dato cuyo período sale de un encabezado de otra página), `ocr_aplicado`.
   - *Coherencia intra-informe (D10):* `coincide_en_otra_tabla`, `difiere_en_otra_tabla`, `margen_consistente`, `margen_inconsistente`, `deuda_neta_menor_que_bruta`, `deuda_neta_mayor_que_bruta`.
   - *Evidencia, verificación y LLM:* `bloque_existe`, `cita_literal_encontrada`, `numero_en_cita`, `periodo_en_encabezado`, `escala_en_encabezado`, `fila_con_alias`, `clave_completa`, `coincide_reglas_llm`, `difiere_reglas_llm`, `lecturas_unanimes`.
   - *Método:* `metodo_regla`, `metodo_llm`, `metodo_humano`.
3. **`cerrado_candidato` (booleano estricto):** marca si un dato **podría** cerrarse solo sin intervención humana una vez habilitado el router (`D03`). Por política conservadora de inicio:
   - **Nunca es candidato:** el registro del informe (`informe`: `no_aplica_informe`), un dato `regla` puro sin respaldo LLM o un `derivado` (`metodo_no_llm`), cualquier ítem con incidencia `bloquea` o de revisión crítica (`value_wrong_column`, `kind_mismatch`, `interim_12m`, `short_fiscal_year`, `nota_fuera_de_escala`, `quote_wrong_page`), cualquier señal de inconsistencia intra-informe (`difiere_en_otra_tabla`, `margen_inconsistente`, `deuda_neta_mayor_que_bruta`), o señales de revisión de regla no resueltas (solo `periodo_sin_encabezado`, `periodo_sin_cierre`, `periodo_sin_meses`, `periodo_sin_tipo`, `monto_sin_escala` y `nota_sin_instrumento` se dan por cerradas cuando `origen == "incidencia"` con `clave_completa` y `coincide_reglas_llm`; señales como `clave_repetida` al guardar en SQLite, `nota_fuera_de_escala`, `nota_con_desde`, `ltm_no_dura_12`, `operando_pendiente` o `instrumento_sin_escala` siempre bloquean).
   - **Cuándo sí es candidato:**
     - **Métrica `llm`** (o sobre incidencia con clave completada): requiere `cita_literal_encontrada`, `numero_en_cita`, `clave_completa`, `periodo_en_encabezado`, `fila_con_alias`, más `escala_en_encabezado` si `kind == "currency"`, y segunda lectura (`coincide_reglas_llm` si `origen == "incidencia"` o `lecturas_unanimes` si `origen == "null"`).
     - **Nota `llm`** (o sobre incidencia con clave completada): requiere `cita_literal_encontrada`, `numero_en_cita`, `clave_completa` y segunda lectura (`coincide_reglas_llm` si `origen == "incidencia"` o `lecturas_unanimes` si `origen == "null"`).
     - **Factor:** requiere `cita_literal_encontrada`, `clave_completa` (`category` y `polarity` decididas, sin empate) y `lecturas_unanimes`.
   - Cuando no califica, `pendiente.confianza.faltantes` guarda explícitamente **qué condición faltó**, y la bandeja humana lo muestra en español claro (*«No se cierra solo: …»*).
4. **`puntaje` (solo orden en bandeja):** combinación lineal definida en [`config/sistema/confianza.yaml`](../config/sistema/confianza.yaml) (`base` + suma de pesos por señal, acotada a `[0, 1]`). **Sirve únicamente para priorizar el orden de revisión** (lo de menor puntaje primero o según filtro) cuando haya volumen en la bandeja HITL. **Nunca se muestra en la UI** (`bandeja_hitl.py`) para no inducir sesgo de anclaje ni falsa certeza numérica, y **no** reemplaza las reglas booleanas de `cerrado_candidato`.

### Qué mueve la confianza

La confianza de un dato **solo cambia** si cambia alguna de las entradas comprobables:
- el **PDF o su estructura de tablas/texto** (cambian `periodo_en_encabezado`, `escala_en_encabezado`, `literal_ambiguo` o las citas literales);
- las **reglas o perfiles** (`coincide_reglas_llm`, `clave_completa`, `alias_exacto`, `coincide_en_otra_tabla` y la ausencia de incidencias de regla);
- lo que propone el **LLM** al cambiar *prompt*, temperatura o modelo (`lecturas_unanimes`, `empate_*`, `cita_literal_encontrada`, `numero_en_cita`).

### Cómo verificamos que las señales sirven (`dev` únicamente)

En `dev`, `oversaight evaluar` cruza `confianza/<doc_id>.json` con cada veredicto contra el ground truth:
- **`evaluacion/etiquetas.jsonl`:** una línea por ítem principal extraído de `dev` con `doc_id`, `clave`, `variable`, `tipo_dato`, `veredicto`, `calificadora`, `metodo`, `origen`, `senales` y `cerrado_candidato`. Sirve para calibrar pesos de `confianza.yaml` o proponer nuevas reglas de cierre en specs futuras sin contaminar `test`.
- **Sección «¿Las señales sirven?» en `reporte.md`:** muestra para cada señal su tasa de acierto **con señal** frente a **sin señal** (si la diferencia es mínima o negativa, esa señal no discrimina y conviene quitarle peso o revisarla), más el rendimiento de `cerrado_candidato` agrupado por `calificadora · tipo_dato · origen` (cuántos candidatos propone cada grupo, cuántos aciertan de verdad, su cota superior unilateral Clopper-Pearson al 95 % y si habilitaría el gate).

### Qué decisiones son etiquetas

Una decisión en `decision` mide el error del sistema solo si el dato llegó a la persona sin que el sistema sospechara
de él: su `motivo` (copiado de `pendiente`) lo dice.

| `motivo` | ¿Mide el error? | Por qué |
|---|---|---|
| `candidato_en_calibracion` | Sí: gate de D03 | El sistema lo habría aprobado; la persona lo revisa a ciegas mientras el grupo calibra. |
| `auditoria_azar` | Sí: gate de D03 y alarma C | Sorteo del 5 % de lo que se aprobaría solo en un grupo `autonomous`. |
| `duda_router`, `bloqueado`, `duplicado`, `informe_pendiente` | No | El dato ya iba a revisión por una señal o incidencia: medirlo sobrestima el error. |
| `muestra_null`, `llm_agotado` | No (todavía) | Miden los `null`, no los datos aprobados; sin uso en el gate. |
| NULL (revisor `calculadora`) | No | Recálculo de un derivado al decidir un operando: no hay juicio humano. |
| `ronda = 2` (re-auditoría) | No (mide ruido humano) | Segunda revisión a ciegas; no entra al gate ni a `v_*_vigente`. |

La bandeja no muestra el motivo ni el puntaje, así una auditoría al azar no se distingue de un dato en calibración.

### Ruido humano: re-auditoría a ciegas y acuerdo entre revisores (D05b)

Para comprobar que las cotas del gate de D03 ($\le 2\%$) no esconden desacuerdo entre revisores, la pestaña **Re-auditoría a ciegas** sortea de forma reproducible el **20 %** (`tasa_reauditoria`, semilla `semilla_reauditoria` en `config/sistema/autonomia.yaml`) de las decisiones humanas de ronda 1 con `motivo IN ('auditoria_azar', 'candidato_en_calibracion')`, sin precarga de la corrección anterior, sin nombre del revisor previo y sin historial. Las dos rondas deciden sobre lo mismo: la segunda ve la sugerencia de la `calculadora` que vio la primera (confirmarla se guarda como `corregir` en ambas), y no entran los datos cuya ronda 1 vio precargada otra decisión humana. Cada dato admite una sola ronda 2, y su tiempo no suma a la duración de revisión. Si quien revisa usa el mismo nombre que en primera ronda, ve un aviso y puede guardar igual (mide consistencia intra-revisor).

`oversaight autonomia` y `revision.acuerdo_revisores` reportan dos medidas por **total**, **tipo de dato** y **motivo** (sin `holdout`, excluyendo `calculadora`):
- **Acuerdo en acción y kappa de Cohen ($\kappa$):** proporción de pares donde ronda 1 y ronda 2 eligen la misma acción (`confirmar`, `corregir`, `no_esta`, `resolver_duplicado`) y $\kappa = (p_o - p_e) / (1 - p_e)$ sobre esa distribución de acciones (`—` si $1 - p_e \approx 0$). Mide el acuerdo sobre si el sistema acertó o erró (lo que mueve el gate de D03).
- **Acuerdo exacto en valor/campos:** además de coincidir la acción, coinciden todos los campos de dato corregidos (normalizando `valor` como `Decimal`, sin exigir misma `pagina`, `cita`, `valor_literal` ni `estado_revision`). Mide el ruido al corregir.

*Estado en la base local:* al cerrar D05b, la base local (`artifacts/base/oversaight.sqlite`) tiene `0` decisiones registradas, por lo que todavía no hay una cifra empírica medida sobre corpus real; la evolución temporal del acuerdo queda para `10b · D13`.

---

## 4. Alarmas y protocolo de diagnóstico

| Alarma | Ámbito | Qué la dispara | Qué hacer antes de seguir |
|---|---|---|---|
| **A · Regresión medida** | Desarrollo (`dev`) | `evaluar` muestra caída de precisión/*recall*/F1, caída en la separación «con vs sin señal», o error > **2 %** en `cerrado_candidato` de un grupo. | No hacer *merge*. Inspeccionar los errores en `dev`, ubicar el módulo responsable y corregir antes de re-medir. |
| **B · Deriva sin etiquetas** | Producción (al cierre de `extraer`, `completar` y `cargar`) | En un grupo `autonomous` con `n ≥ 30` datos en la corrida, alguno de sus cinco indicadores (% pedidos del grupo, % `cerrado_candidato`, % `difiere_reglas_llm`, % lecturas no unánimes, % `llm_agotado`) se duplica o cae a la mitad respecto de su `linea_base` en `autonomia.yaml` (piso 1 % si la base es < 1 %, y entonces solo cuenta la subida). | Baja automática en `autonomia_baja` y `eventos.jsonl`. Muestrear ~10–20 informes recientes para inspección humana del PDF y revisar perfiles/prompt antes de volver a soltar con `fecha` posterior. |
| **C · Auditoría aleatoria** | Producción (al inicio de `extraer`, `completar` y `cargar`) | Sobre la ventana llena de las últimas **150** decisiones `auditoria_azar` del grupo y versión (sin `holdout`; desde la nueva `fecha` si ya se volvió a soltar tras una bajada), la cota superior Clopper-Pearson al 95 % supera **2 %** (1 error en 150 ya dispara). | Baja automática en `autonomia_baja` y `eventos.jsonl`; revisar casos fallidos, recalibrar señales o reglas en `dev` y volver a soltar con `fecha` posterior en `autonomia.yaml`. |

### Guía rápida: qué falla → qué revisar

| Síntoma observado | Causa probable | Ajuste recomendado |
|---|---|---|
| Suben los informes sin variante reconocida (`extraction: null`) o caen `factores` / tablas enteras | Cambio de plantilla o títulos en los PDF nuevos | Revisar [`perfiles.py`](../backend/src/oversaight/perfiles.py), `extraccion/ubicar.py`, [`config/sistema/secciones.yaml`](../config/sistema/secciones.yaml) y [`seccionado.py`](../backend/src/oversaight/seccionado.py) con esos PDF. |
| Sube `literal_ambiguo` o errores `quote_not_found` / `value_not_on_page` | Cambió la extracción de texto del PDF, formato decimal o cortes de línea en tablas | Revisar extracción de Docling/tablas y [`numbers.py`](../backend/src/oversaight/numbers.py) (separadores argentinos `.`/`,`). Si es un error de tipeo en el PDF origen, se resuelve en bandeja HITL, no en reglas. |
| Sube `clave_repetida` o faltan `periodo_en_encabezado` / `escala_en_encabezado` | Nuevas tablas resumen o encabezados no contemplados | Revisar reglas de encabezado/tablas en [`extraccion/tablas.py`](../backend/src/oversaight/extraccion/tablas.py) y claves naturales. |
| Sube `llm_agotado` o baja `lecturas_unanimes` en `completar` | Cambio silencioso en el proveedor del modelo o *prompt* poco claro ante casos nuevos | Revisar eventos LLM (`eventos.jsonl`), muestras fallidas de verificación y ajustar [`completado/prompt.md`](../backend/src/oversaight/completado/prompt.md) o `prompt_factores.md`. |
| Sube el error real de `cerrado_candidato` en `dev` o auditoría | Una condición de `es_cerrado_candidato` resultó demasiado laxa | Restringir las señales exigidas en [`confianza.py`](../backend/src/oversaight/confianza.py) y comprobar en `dev` que la cota vuelva por debajo del 2 %. |

---

## 5. Qué está hoy vs. qué falta en otras specs

- **Hoy (D05 y D05b):** la cola de la bandeja va por `puntaje` y a ciegas (sin motivo en bandeja ni historial); las filas `null` en revisión están en `pendiente`; los derivados se recalculan al decidir un operando con una decisión de la `calculadora` que no es etiqueta (confirmar un derivado recalculado se guarda como `corregir`). La pestaña «Re-auditoría a ciegas» sortea el 20 % reproducible de `auditoria_azar` y `candidato_en_calibracion` en `ronda = 2` (`0014_reauditoria.sql`) sin cambiar lo vigente ni el gate, y `oversaight autonomia` reporta el acuerdo en acción (con kappa de Cohen) y el acuerdo exacto en valor/campos por total, tipo de dato y motivo.
- **Hoy (D03b):** `validacion.py`, `confianza.py`, `router.py`, `vigilancia.py`, `config/sistema/confianza.yaml`, `config/sistema/autonomia.yaml`, `runs/<run_id>/confianza/<doc_id>.json`, `runs/<run_id>/router/<doc_id>.json`, migraciones `0011` (`motivo`, `grupo`, `version` en `pendiente` y `decision`; `modelo_respondio` en `propuesta_llm`) y `0012` (`autonomia_baja` solo-alta para bajadas automáticas por alarmas B y C), `oversaight autonomia` (gate Clopper-Pearson ≤ 2 % con `n ≥ 150` por grupo y versión, modo del yaml y efectivo, los cinco indicadores contra línea de base, ventana de 150 `auditoria_azar` y bajadas, sin `holdout`), vista de señales y faltantes (sin puntaje) en `frontend/paginas/bandeja_hitl.py`, y salida `evaluacion/etiquetas.jsonl` + «¿Las señales sirven?» (con cota al 95 %) en `evaluar` (solo `dev`).
- **Pendiente en specs siguientes:**
  - **`12b · D0m` (Ground truth y evaluación del monitoreo):** medirá el monitoreo aparte y renombrará `evaluar` a `evaluar-extractor` conservando `etiquetas.jsonl` y «¿Las señales sirven?».
  - **`09 · D07` (Base de datos: hechos y texto):** consolida consultas sobre hechos y texto validado sobre SQLite.
  - **`10b · D13` (Seguimiento de la calidad en el tiempo):** implementará tableros de evolución de calidad, alarma B, alarma C y acuerdo de re-auditoría.
  - **`13 · D12` (Motor de alertas):** alertas crediticias completas entre informes del mismo emisor.

---

## Cambios

> Toda spec que agregue, renombre o modifique métricas de resultado, señales de confianza, condiciones de `cerrado_candidato` o alarmas debe añadir una línea acá al cerrarse.

- **2026-12-01 (D02):** creación inicial del documento con los tres bloques (resultado, confianza y alarmas), señales deterministas, `cerrado_candidato`, `etiquetas.jsonl` y «¿Las señales sirven?» en `dev`.
- **2026-12-01 (D03):** suma `router.py`, `config/sistema/autonomia.yaml`, `oversaight autonomia` (gate Clopper-Pearson unilateral al 95 % ≤ 2 % con `n ≥ 150` por grupo y versión), copia de `motivo`, `grupo` y `version` a `decision`, y columna `Cota 95 %` / `Habilitaría` en `evaluar` (`dev`).
- **2026-12-01 (D03b):** suma `vigilancia.py` y `0012_vigilancia.sql` (`autonomia_baja`): alarmas B (bandas doble/mitad con mínimo 30 datos y piso 1 % sobre cinco indicadores sin etiquetas) y C (ventana de 150 `auditoria_azar` con cota > 2 %), integradas en `extraer`, `completar`, `cargar`, `router.decidir` y `oversaight autonomia`.
- **2026-12-02 (D05):** suma «Qué decisiones son etiquetas» (el motivo separa lo que mide el error), la cola por `puntaje`, las filas `null` en `pendiente` y la decisión de la `calculadora`, que no cuenta como etiqueta.
- **2026-12-02 (D05b):** suma la re-auditoría a ciegas en segunda ronda (20 % reproducible de `auditoria_azar` y `candidato_en_calibracion`, `ronda = 2`) y `acuerdo_revisores` en `oversaight autonomia` (acuerdo en acción con kappa de Cohen y acuerdo exacto en valor/campos por total, tipo de dato y motivo).
