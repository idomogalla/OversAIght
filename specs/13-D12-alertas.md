# D12 · Motor de alertas

- **Archivos:** `backend/src/oversaight/alertas.py`, `backend/src/oversaight/narrativa.py`, umbrales en `config/`,
  tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D11 (historial), D10 (ratios), D07 (base), D01b (`llm.py`, para la redacción), D0m (12b:
  `evaluar-monitoreo` y su ground truth).
- **Va después de:** 12b-D0m.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`). La tabla de alertas, si hace falta, es una migración que no borra filas.

*Aviso de D07a (2026-11-26):* la base SQLite ya existe, sin tabla de alertas: la suma esta spec o D07, con una migración nueva. Los datos aprobados se leen de `v_hecho_vigente` y `v_nota_vigente`.

*Aviso de D0h (2026-11-28):* el monitoreo (`oversaight monitorear`) ya cubre el cambio de nota de emisor de largo plazo, solo para un downgrade y con datos vigentes, y escribe un JSON (sin tabla en la base). Además infiere las causas con un LLM, cuyas citas controla el código. Esta spec suma los demás tipos y la persistencia, y puede reusar `monitoreo.deteccion` y `monitoreo.control`.

*Aviso de D0j (2026-11-29):* la spec 03l guarda cada ejecución del monitoreo en la base (tablas `monitoreo` y `monitoreo_causa`, vistas `v_ultimo_monitoreo` y `v_alerta`), solo de alta y sin clave foránea a `informe`. Esta spec decide si los demás tipos van ahí o a una tabla propia, y cómo los lee `listar_alertas`.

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
