# D05 · Staging de lo pendiente

- **Archivos:** `backend/src/oversaight/revision/staging.py`, la migración de la tabla de staging si se decide en la
  base, tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D02 (señales y puntaje), D03 (decisión por dato), D07 (base).
- **Va después de:** 09-D07.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07a (2026-11-26):* la tabla de staging ya existe (`pendiente`, en `base/migraciones/0002_staging.sql`). Tiene `doc_id`, `clave` natural, `tipo_dato`, la ruta del dato, el objeto del contrato en JSON, señales, método, página, `bloque_ref` y `run_id`, solo con lo no aprobado. Las decisiones van a `decision`, solo de alta. D05 define lo que falta (puntaje, router, los aprobados en la exportación) con una migración nueva, y la decisión 1 queda respondida: tabla en la base.

## Objetivo

Que cada corrida deje **una fila por dato**, aprobados y pendientes, lista para revisar. Columnas de partida:
- `doc_id`;
- la ruta del dato: dónde está dentro de la extracción, por ejemplo `metrics[3]` o `ratings[0].outlook`;
- valor, `origin`, `metodo_extraccion`, señales y puntaje;
- el estado del router;
- página, cita, `bloque_ref` y `bbox`;
- las columnas vacías `decision` y `valor_corregido`.

Lo pendiente vive en staging, no en el registro final. Las alertas, las series y la consulta leen solo lo aprobado.
Se revisa por dato, no por documento.

Resultado esperado a primera vista: después de una corrida, cada dato de cada informe está en staging con su estado,
y lo pendiente se puede leer por informe o por corrida. Exportarlo a CSV es de D06.

*Aviso de D01 (2026-11-26):* cada corrida de `oversaight extraer` ya deja `runs/<run_id>/observaciones.csv`, una
fila por valor con `doc_id, indicador, etiqueta_original, valor_literal, valor, unidad, moneda, escala,
base_monetaria, fecha_cierre, meses, tipo_periodo, periodo_original, pagina, estado_revision, senales`. Es el punto
de partida de staging; le faltan la ruta del dato, `origin`, `metodo_extraccion`, cita, `bloque_ref`, `bbox`, el
puntaje, la decisión del router y las columnas `decision` y `valor_corregido`.

## Revisión previa

Decisiones de la persona:
1. **Dónde vive staging.** Opciones: una tabla en la base (D07) que se exporta a CSV, o un CSV por corrida en
   `artifacts/` como fuente. Lo exportado contiene texto de los informes: va a `artifacts/`, fuera de git.
   *Respondida en parte (2026-11-26):* hay staging y la base guarda solo lo aprobado; falta elegir entre tabla y
   CSV.
2. **Relación con `review_log.csv`.** Hoy existe en `data/experimentos/ground_truth/` con `doc_id, system, reviewer, minutes,
   corrections, notes` y ninguna fila. ¿Lo usa el sistema para los minutos de revisión de D06?
3. **Lo bloqueado:** ¿entra a staging para que la persona lo vea, o solo queda en el log?
4. **Registros crudos de D01:** qué columnas tienen los registros que no pasaron el contrato y que hoy quedan en la
   salida de la corrida. *Aviso de D01:* con el contrato 0.2 casi todo entra a la extracción, marcado; en
   `reglas/<doc_id>.json` solo queda pendiente lo que el contrato no puede representar (una cita de menos de 3
   caracteres), con `crudo`, `estado` y `error`.

## Cambios

1. Escribir staging desde la salida de la corrida y las decisiones del router.
2. Garantizar que lo pendiente no se escriba en el registro final de D07.
3. Lectura de lo pendiente por informe y por corrida.

## Criterios de aceptación

1. Cada dato de la corrida aparece en staging exactamente una vez, con las columnas de partida.
2. Un dato pendiente no cuenta como aprobado en el registro final, según lo que decidió D07: no aparece, o aparece
   con estado pendiente y queda fuera de toda lectura de aprobados. Uno aprobado sí aparece, con su estado.
3. Las columnas `decision` y `valor_corregido` salen vacías.
4. La lectura de lo pendiente de un informe y la de una corrida devuelven exactamente sus datos pendientes.
5. Funcionamiento: una corrida sobre la fixture deja staging consistente con las decisiones del router y con el log.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que no haya un camino de lo
pendiente al registro final.

## Fuera de alcance

- Exportar y aplicar la revisión (D06).
- La pantalla de revisión.
