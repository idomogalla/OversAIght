# D05 · Staging de lo pendiente

- **Archivos:** `backend/src/oversaight/base/escribir.py`, una migración nueva en `backend/src/oversaight/base/migraciones/`,
  `backend/src/oversaight/revision/` (decisiones 5 y 7), `frontend/` (la bandeja y, si se decide, la auditoría a
  ciegas), `backend/src/oversaight/ratios/` o las vistas `v_*_vigente` (decisión 9), tests unitarios y de
  funcionamiento, `ARCHITECTURE.md`, `SPECS.md` y `backend/src/oversaight/base/README.md`.
- **Depende de:** D01b y D04 (marcas de resultado), D02 (señales, `cerrado_candidato` y puntaje), D03 (decisión por
  dato, su motivo, su grupo y su versión), D06 (tabla `decision`,
  `oversaight.revision` y la interfaz de revisión), D10 (derivados, `ratios/`; decisión 9).
- **Va después de:** 08b-D03b. Reordenada el 2026-12-01 (antes era la 10): cierra la revisión humana antes de D07.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D02 (2026-12-01):* `pendiente` ya tiene `confianza` (JSON con las señales de confianza y lo que le
faltó para ser candidato), `cerrado_candidato` y `puntaje` (migración `0010`). La bandeja ya muestra las señales
de confianza en un renglón propio, sin el puntaje, y las suma a `decision.senales_vistas`. Acá queda ordenar la
cola por `puntaje`; el motivo de llegada ya lo guarda D03 en `pendiente` y en `decision` (migración `0011`). Ese
motivo lo necesita también 10b · D13, para separar en la evolución lo auditado al azar de lo dudoso. Al cerrar, esta spec suma a `docs/metricas.md`
(lo crea D02) cómo el motivo separa las etiquetas que miden el error de las que no.

*Aviso de D01b (2026-11-30):* las filas `null` de staging (`null_confirmado` en muestra, `llm_agotado`) se leen de `propuesta_llm` (marca, motivo y lecturas crudas): el contrato no puede representarlas y no están en `pendiente`.

*Aviso de D01b, atributos sin aplicar (2026-11-30):* las propuestas de atributos de nota (acción, perspectiva, nota anterior) y de datos del informe sobre un dato aprobado no están en `pendiente`: viven solo en `propuesta_llm`. La revisión humana tiene que poder mostrarlas junto a la nota aprobada, y `evaluar` las mide aparte, como si se aplicaran (`completado/<doc_id>.json`, `sin_aplicar`).

*Aviso de D07a (2026-11-26):* la tabla de staging ya existe (`pendiente`, en `base/migraciones/0002_staging.sql`). Tiene `doc_id`, `clave` natural, `tipo_dato`, la ruta del dato, el objeto del contrato en JSON, señales, método, página, `bloque_ref` y `run_id`, solo con lo no aprobado. D05 define lo que falta (puntaje, router, motivo de revisión) con una migración nueva, y la decisión 1 queda respondida: tabla en la base.

*Aviso de D06 (2026-11-30):* la revisión humana está cerrada y es la interfaz web (`frontend/`) sobre
`oversaight.revision`. Las decisiones van a la tabla `decision` (migración 0006), solo de alta, con
`senales_vistas`, `snapshot_extraido` y `duracion_seg`, y las vistas `v_*_vigente` las aplican por `(doc_id, clave)`.
La cola de datos lee `v_pendiente_estado`. El CSV de exportar y aplicar quedó diferido (`docs/abierto.md`). Staging no lleva columnas de decisión humana.

*Aviso de la revisión de confianza (2026-11-30):* D03 fija los motivos de llegada: `duda_router`,
`candidato_en_calibracion`, `auditoria_azar` (5 % de lo aprobado solo por un grupo en `autonomous`), `muestra_null`
(10 % de los `null_confirmado`) y `llm_agotado` (siempre), más `informe_pendiente`. D01b deja en
`revision.senales` una marca de resultado (`llm_propuesta_verificada`, `null_confirmado` o `llm_agotado`). El gate de
D03 cuenta solo `candidato_en_calibracion` y `auditoria_azar`, así que el motivo tiene que sobrevivir a un
reproceso (decisión 5) y la auditoría tiene que ser a ciegas (decisión 8). Para que D03 pueda contar por grupo y por
versión, cada fila guarda además `cerrado_candidato`, el **grupo** (calificadora × tipo de dato × origen del pedido)
y la **versión** (modelo pedido, modelo que respondió, prompt y perfil). El puntaje solo ordena la cola: la bandeja
no lo muestra (D02; dar la respuesta de un LLM más que duplicó la sobreconfianza de las personas en Sun et al.,
2025, https://arxiv.org/abs/2505.02151).

*Aviso de D10 (2026-12-01):* los ratios derivados (`origin = "derived"`: `margen_ebitda`, `deuda_total_ebitda`,
`deuda_neta_ebitda` y `cfo_deuda`) se calculan con `ratios.agregar_derivados` al armar la extracción (`extraer`,
`completar`, `cargar`), con la evidencia de sus operandos, y heredan su estado (`pendiente` con `operando_pendiente`
si un operando está pendiente o repite su clave con otro contenido). Si después una persona corrige un operando en
la revisión (`decision`), el derivado no se recalcula hasta reextraer: queda con el valor viejo y, si la corrección
cambia moneda, período o base, con la clave natural vieja. Caso real en `dev`: PLUSPETROL-FIX-20260220, «Resumen
Financiero» de la pág. 13 (`#/tables/5`), con deuda 2.289 y FCO 207 sin moneda ni escala (`monto_sin_escala`); el
CFO / deuda derivado de esa tabla da 9,04 contra 11,85 del de la pág. 11 en ARS, y al corregir los operandos sigue
igual. Ver decisión 9.

## Objetivo

Que cada corrida deje en staging **una fila por dato que tiene que mirar una persona** (lo no aprobado y, según la
decisión 6, lo auditado), con el motivo por el que
llegó, y que la cola de D06 la lea. Columnas de partida, sobre las que ya tiene `pendiente`:
- `doc_id`, `clave` y la ruta del dato: dónde está dentro de la extracción, por ejemplo `metrics[3]` o
  `ratings[0].outlook`;
- valor, `origin`, `metodo_extraccion`, señales, `cerrado_candidato` y puntaje (este, solo para ordenar);
- el grupo y la versión con que se decidió (D03);
- el estado del router;
- el **motivo de revisión**: `duda_router`, `candidato_en_calibracion`, `auditoria_azar`, `muestra_null`,
  `llm_agotado` o `informe_pendiente` (la fila del informe y los datos de un informe pendiente).
  Las decisiones de una persona son el ground truth de producción, y solo sirven para medir el error si en las
  cuentas no se mezcla lo que llegó por duda con lo que llegó por auditoría;
- página, cita, `bloque_ref` y `bbox`.

Lo pendiente vive en staging, no en el registro final. Las alertas, las series y la consulta leen solo lo aprobado
(`v_*_vigente`). Se revisa por dato, no por documento.

Resultado esperado a primera vista: después de una corrida, cada dato que va a revisión está en staging con su
estado y su motivo, se lee por informe o por corrida, y aparece en la bandeja de la interfaz de D06.

*Aviso de D01 (2026-11-26):* cada corrida de `oversaight extraer` ya deja `runs/<run_id>/observaciones.csv`, una
fila por valor con `doc_id, indicador, etiqueta_original, valor_literal, valor, unidad, moneda, escala,
base_monetaria, fecha_cierre, meses, tipo_periodo, periodo_original, pagina, estado_revision, senales`. Es el punto
de partida de staging; le faltan la ruta del dato, `origin`, `metodo_extraccion`, cita, `bloque_ref`, `bbox`, el
puntaje, la decisión del router y el motivo de revisión.

## Revisión previa

Decisiones de la persona:
1. **Dónde vive staging.** *Respondida (2026-11-26):* tabla `pendiente` en la base. Lo que se exporte contiene texto
   de los informes y va a `artifacts/`, fuera de git.
2. **Minutos de revisión.** *Respondida por D06:* `duracion_seg` en cada fila de `decision`, sumada por `doc_id` en
   `v_informe_estado`. `review_log.csv` de experimentos no se usa.
3. **Lo bloqueado:** ¿entra a staging para que la persona lo vea, o solo queda en el log? *Respondida en parte por
   D06 y D03:* una persona puede revisar un dato en cualquier estado, y D03 manda lo bloqueado a `pendiente` con
   motivo `bloqueado`: llega a la cola y nunca pasa a `v_*_vigente` sin una decisión.
4. **Registros crudos de D01:** qué columnas tienen los registros que no pasaron el contrato y que hoy quedan en la
   salida de la corrida. *Aviso de D01:* con el contrato 0.2 casi todo entra a la extracción, marcado; en
   `reglas/<doc_id>.json` solo queda pendiente lo que el contrato no puede representar (una cita de menos de 3
   caracteres), con `crudo`, `estado` y `error`.
5. **Dónde vive el motivo de revisión:** una columna de `pendiente` que `registrar_revision` copia a `decision` al
   decidir, como hace con `senales_vistas`, o solo en `pendiente`. Si queda solo en staging, se pierde cuando un
   reproceso reemplaza la fila. *Respondida (2026-12-01): lo hace D03 (motivo, grupo y versión en `pendiente` y en
   `decision`, migración `0011`).*
6. **Señales de lo aprobado:** `hecho`, `nota` y `factor` no guardan señales, así que una decisión sobre un dato
   aprobado (la auditoría al azar) queda con `senales_vistas = []` (`revision/acciones.py`). ¿Una columna de señales
   en el registro final, o el dato auditado entra a `pendiente` con las suyas? Si entra a `pendiente`, queda en las
   dos tablas: hay que ajustar el aviso de D07a («solo lo no aprobado»), el criterio 2 y las vistas `v_*_vigente`.
   *Respondida por D03 (2026-12-01): el router manda lo auditado a revisión, así que entra a `pendiente` con sus
   señales y no al registro final.*
7. **Los `null` muestreados:** hoy viven solo en `runs/<run_id>/reglas/<doc_id>.json`, y `registrar_revision` falla
   sin fila (`LookupError`). Para que la muestra de D03 y lo `llm_agotado` de D01b lleguen a la cola, cada uno
   necesita una fila en `pendiente` con dato `null`, que la persona complete con `corregir` (página y cita nuevas) o
   cierre con `no_esta`.
8. **Auditoría a ciegas:** quien revisa no debería saber que el dato fue aprobado solo. Hoy la bandeja muestra las
   señales de cada dato, y uno auditado saldría con «Ninguna» (`frontend/paginas/bandeja_hitl.py`); el historial
   muestra quién decidió, y la ficha del emisor muestra `estado_revision`. ¿La cola oculta el
   estado y el motivo para los datos de auditoría? Toca `frontend/`.
9. **Derivados tras una corrección humana** (aviso de D10): cuando una persona corrige un operando, ¿el derivado se
   recalcula en las vistas vigentes (con las mismas funciones de `ratios/`, sin `float`), se marca desactualizado
   y vuelve a la cola, o se acepta que quede así hasta reextraer? Si cambia la clave natural del derivado, una
   decisión humana anterior sobre la clave vieja deja de aplicar.

## Cambios

1. Migración nueva: lo decidido en 7 (el motivo, el grupo y la versión ya los agrega D03).
2. Escribir staging desde la salida de la corrida y las decisiones del router (`base/escribir.py`).
3. Garantizar que lo pendiente no se escriba en el registro final de D07.
4. Lectura de lo pendiente por informe y por corrida, y la bandeja de D06 sobre esas filas.
5. Lo decidido sobre la auditoría a ciegas (8).
6. Lo decidido sobre los derivados cuyo operando corrigió una persona (9).

## Criterios de aceptación

1. Cada dato que el router manda a revisión aparece en staging exactamente una vez, con las columnas de partida.
2. Un dato pendiente no cuenta como aprobado en el registro final, según lo que decidió D07: no aparece, o aparece
   con estado pendiente y queda fuera de toda lectura de aprobados. Uno aprobado sí aparece, con su estado.
3. Cada fila de staging tiene un motivo de revisión (lo pone D03, que también lo copia a `decision`).
4. La lectura de lo pendiente de un informe y la de una corrida devuelven exactamente sus datos pendientes.
5. **Auditoría a ciegas** (según la decisión 8): un dato con motivo `auditoria_azar` se ve en la bandeja igual que
   uno pendiente, sin estado de aprobado ni motivo a la vista.
6. **Filas `null`:** un `null_confirmado` que salió en la muestra y un `llm_agotado` tienen fila con dato `null`, y
   aceptan `corregir` (con página y cita) o `no_esta`.
7. **Puntaje:** la cola se ordena por puntaje y el puntaje no aparece en la página.
8. **Derivados** (si la decisión 9 no es dejarlo hasta reextraer): después de corregir con `registrar_revision` un operando de un derivado, el
   derivado vigente refleja la corrección (recalculado, o marcado y en la cola), nunca el valor viejo como
   aprobado.
9. Funcionamiento: una corrida sobre la fixture deja staging consistente con las decisiones del router y con el log,
   y una decisión registrada con `registrar_revision` sobre una de sus filas queda en `decision`.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que no haya un camino de lo
pendiente al registro final y en que el motivo de revisión no se pierda en un reproceso.

## Fuera de alcance

- La interfaz de revisión (D06, cerrada), salvo la bandeja sobre las filas nuevas (cambio 4) y lo decidido en 8.
- El CSV de exportar y aplicar (diferido en `docs/abierto.md`).
- El acuerdo entre revisores (en `docs/abierto.md`).
