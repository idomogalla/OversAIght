# D12 · Motor de alertas

- **Archivos:** `backend/src/oversaight/alertas.py`, `backend/src/oversaight/narrativa.py`, umbrales en `config/`,
  tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D11 (historial), D10 (ratios), D07 (base), D01b (`llm.py`, para la redacción), D0m (12b:
  `evaluar-monitoreo` y su ground truth).
- **Va después de:** 12b-D0m.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*D07.* `leer.hechos_de` y `leer.notas` devuelven métricas y calificaciones aprobadas o revisadas de la extracción vigente. El catálogo identifica al emisor, la calificadora y la fecha de publicación.

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`). La tabla de alertas, si hace falta, es una migración que no borra filas.

*D0h.* El monitoreo ya detecta la baja de la nota de emisor de largo plazo y escribe un JSON por informe. Infiere las causas con un LLM y comprueba las citas en código. Esta spec puede reusar `monitoreo.deteccion` y `monitoreo.control` para los demás tipos de alerta.

*D0j.* `monitoreo` y `monitoreo_causa` conservan cada ejecución por `doc_id`. Las vistas `v_ultimo_monitoreo` y `v_alerta` exponen los resultados. Esta spec decide dónde guardar los demás tipos y cómo los lee `listar_alertas`.

*Aviso de D10 (2026-12-01):* `ratios/` tiene los derivados y las comparaciones dentro de un informe, no las
variaciones entre períodos (caída del margen, suba del apalancamiento, caída de EBITDA o ventas): esta spec las suma
a `ratios/`, para no repetir fórmulas. Además:
- la base tiene hechos con `origen = 'derived'` (margen en cualquier columna; deuda / EBITDA, deuda neta / EBITDA y
  CFO / deuda solo en columnas de 12 meses), solo donde el informe no publica ese ratio: decidir si alertan o si
  las alertas usan solo lo publicado;
- D10 no calcula ratios de deuda con EBITDA ≤ 0 (`ebitda_no_positivo`); un apalancamiento **publicado** negativo
  sigue siendo la decisión 1 de esta spec.

## Objetivo

Comparar los datos aprobados del informe nuevo con el informe anterior del mismo emisor y calificadora, según el
historial de D11, y emitir alertas trazables:
cambio, magnitud, cita y página.

Tipos:
- cambio de nota, con notches;
- cambio de perspectiva;
- retiro;
- umbral de un ratio;
- variación de un indicador entre períodos comparables;
- reexpresión del mismo período.

Reglas:
- la detección es determinística;
- los montos en pesos no se comparan entre informes, porque cada publicación usa otra moneda constante: se comparan
  ratios;
- el LLM solo redacta la explicación con los datos y las citas que recibe, y la redacción se controla: cada cifra y
  cada página tienen que estar en la alerta. Si no pasa el control, queda la plantilla determinística.

Resultado esperado a primera vista: entre dos informes del mismo emisor con una baja de nota y un cambio de
perspectiva, salen dos alertas con sus citas, y ninguna alerta sale de un dato pendiente.

## Revisión previa

Sección del diseño: 8. Qué consultar en experimentos: `alerts.py` y `narrative.py` (plantilla y control
`grounded`).

Incongruencias que no se repiten:
1. **Las alertas de experimentos usan también lo pendiente** (`usable_status` incluye `pending_review`). En el
   sistema, solo lo aprobado.
2. **Con la fecha vacía, el «anterior» puede ser un informe posterior o el mismo.** En el sistema, sin fecha no hay
   comparación (ver D11).

Decisiones de la persona:
1. **Apalancamiento negativo** (duda abierta en `docs/abierto.md`): caja neta no es lo mismo que EBITDA negativo.
   Hoy pasar de −1,7x a 2,5x dispara un cruce de umbral, y de 3x a −2x no dispara nada. ¿Se marca «no interpretable»
   (como dice el catálogo), se crea una alerta propia o se excluye?
2. **Recálculo:** se aplica lo que decidió D11 (carga en orden inverso). D06 decidió que guardar una decisión no
   recalcula alertas en vivo: `oversaight monitorear` lee las vistas vigentes en la corrida siguiente. ¿El motor
   mantiene eso o recalcula al aprobar una revisión? Sin recálculo, un valor del respaldo LLM (que empieza
   pendiente, salvo que D03 lo apruebe porque su grupo está en `autonomous`) recién cuenta para una alerta cuando se vuelve a correr el monitoreo de ese
   informe.
3. **Rating Watch:** ¿hay alerta de entrada y salida?
4. **Umbrales y severidades.** Se parte de experimentos (`alerts.py`). Hay que confirmarlos o cambiarlos, y decidir
   si se conserva la holgura por decimales publicados:

   | Regla | Valor |
   |---|---|
   | Umbrales de apalancamiento | 2, 3 y 4x |
   | Umbrales de cobertura | 3 y 1,5x |
   | Caída del margen | −5 pp |
   | Suba del apalancamiento | +1,0x |
   | Caída de EBITDA o ventas dentro del mismo informe | 20% |
   | Severidad de una baja de nota | alta, cualquiera sea su tamaño |

## Cambios

1. Detección por tipo, en funciones cortas, sobre lo aprobado y el historial de D11.
2. Cálculos con D10, sin repetir fórmulas.
3. Redacción con plantilla siempre y LLM opcional, con el control de cifras y páginas.
4. Persistir las alertas con su evidencia.
5. Extender `evaluar-monitoreo` y `gt_alertas.csv` (12b-D0m) a los tipos nuevos. Las alertas de nota y de
   perspectiva se calculan del ground truth de notas si tiene esos datos, en lugar de anotarse a mano.

## Criterios de aceptación

1. Una baja de nota de dos notches da una alerta con los notches correctos y la severidad decidida. Un cambio de
   perspectiva, un retiro y, si se decidió, una entrada en Rating Watch dan su alerta propia.
2. Ningún dato pendiente ni bloqueado genera una alerta.
3. Los montos de dos informes distintos no generan una alerta de variación. Los ratios sí.
4. El mismo período con dos valores en dos publicaciones genera una alerta de reexpresión, no de variación.
5. El caso de apalancamiento negativo da el resultado decidido.
6. Una redacción del LLM con una cifra que no está en la alerta se descarta y queda la plantilla.
7. Funcionamiento: dos informes de la fixture, con alertas persistidas y su evidencia.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`).

## Fuera de alcance

- Inferir la causa de una discrepancia (corrección, reexpresión o cambio de metodología).
- La «evolución de la definición» (diseño 8.1: cuándo cambió el cálculo de un indicador). Queda para una spec
  propia si hace falta.
- Predecir calificaciones.
