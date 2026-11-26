# D06 · Revisión humana y persistencia

- **Archivos:** `backend/src/oversaight/revision/` (exportar y aplicar), `cli.py` (subcomando `revisar`), tests
  unitarios y de funcionamiento, `ARCHITECTURE.md`, `SPECS.md` y `AGENTS.md` (comando).
- **Depende de:** D05 (staging), D07 (registro final), D01 (contrato para validar cada fila).
- **Va después de:** 10-D05.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07a (2026-11-26):* en la base, las decisiones van a la tabla `decision` (existe el esquema; todavía ningún código escribe en ella) (solo de alta, sin clave foránea, ligada por `doc_id` y `clave` natural): `confirmar`, `corregir` o `no_esta`, con el valor corregido, el valor que vio el revisor, revisor y fecha. «Pasar al registro final» no mueve filas: las vistas `v_hecho_vigente` y `v_nota_vigente` toman lo corregido, sacan `no_esta`, sobreviven al reproceso y marcan `conflicto` si el valor reextraído cambió. Revisar el «aplicar» con este modelo; la doble aplicación sigue abierta.

## Objetivo

Revisar lo pendiente sin interfaz, con un CSV:
1. **Exportar:** `oversaight revisar --exportar --doc <doc_id>` (o `--corrida <id>`) escribe el CSV de staging en
   `artifacts/`.
2. **Completar:** la persona completa `decision` (`confirmar`, `corregir` o `no_esta`) y, si corrige,
   `valor_corregido`.
3. **Aplicar:** `oversaight revisar --aplicar <csv>` valida cada fila con el contrato y persiste.
   - Lo confirmado o corregido pasa al registro final con `revision.estado`, quién y cuándo.
   - `no_esta` deja el dato en `null`.
   - Una fila inválida se rechaza con su motivo y no frena las demás.
   - Un valor corregido lleva `metodo_extraccion = "humano"`.

El tiempo de revisión por documento se registra como métrica de costo humano.

Resultado esperado a primera vista: se exporta lo pendiente de un informe, se marca una fila de cada tipo y, al
aplicar, el registro final queda con dos datos nuevos y uno en `null`, y el rechazo de una fila mal escrita queda
explicado.

## Revisión previa

Incongruencias de partida:
1. **«Cada corrección actualiza el ground truth»** (documento de diseño) choca con dos cosas:
   - la regla del repo: dentro del paquete de experimentos, solo `evaluation/` lee el ground truth;
   - la guía del ground truth, que dice que se edita a mano y no se regenera con un script.

   Opciones:
   - un archivo de casos de regresión propio del sistema;
   - un CSV de propuestas que la persona aplica a mano al ground truth;
   - otra que se proponga.

   Decide la persona.
2. **Minutos de revisión.** `review_log.csv` existe vacío. ¿Quién registra los minutos: la persona en el CSV, o el
   comando, por diferencia entre exportar y aplicar?
3. **Decisiones en modo `calibration`:** ajustan el umbral, así que no cuentan también como test (documento de
   diseño, sección 5.5). Hay que definir dónde se marca.

4. **Evidencia de un valor corregido.** El contrato exige evidencia, y nunca se inventa una página ni una cita.
   ¿El CSV trae página y cita nuevas, o conserva las del dato?
5. **Bloqueados y ya aprobados:** ¿la persona puede revisar lo bloqueado y corregir un dato ya aprobado?
6. **Recálculo.** Aplicar el CSV, ¿recalcula las alertas del informe? Sin recálculo, los valores del respaldo LLM
   (que siempre empiezan pendientes) nunca generan alertas. Lo aplica D12.

Decisiones de la persona:
- quién es el revisor (usuario del sistema o un nombre en el CSV);
- qué pasa si se aplica dos veces el mismo CSV. Propuesta: idempotente.

Sección del diseño: 5.4 y 5.5. La carga (% de datos y de documentos derivados a revisión) sale de staging y del log,
y se reporta junto con los minutos.

## Cambios

1. Exportar lo pendiente de un informe o de una corrida a CSV en `artifacts/`.
2. Aplicar fila por fila:
   - validar con el contrato;
   - persistir en el registro final en una transacción por fila;
   - informar las filas rechazadas con su motivo.
3. Registrar quién y cuándo, y los minutos según lo decidido.
4. El mecanismo de regresión decidido en la revisión previa.

## Criterios de aceptación

1. `confirmar` pasa el dato al registro final con `revision.estado="confirmado"`, revisor y fecha.
2. `corregir` con un valor válido lo persiste con `revision.estado="corregido"` y `metodo_extraccion="humano"`.
   Con un valor inválido, la fila se rechaza con su motivo.
3. `no_esta` deja el dato en `null` en el registro final.
4. Una fila inválida no impide aplicar las demás. El resumen lista aplicadas y rechazadas.
5. Aplicar dos veces el mismo CSV no duplica datos.
6. Los minutos de revisión quedan registrados por documento según lo decidido, y el mecanismo de regresión deja
   cada corrección en su destino.
7. Un valor corregido lleva la evidencia decidida, nunca una página ni una cita inventadas.
8. Funcionamiento: exportar, completar y aplicar sobre la fixture, con eventos en el log de la corrida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run oversaight revisar --exportar --doc <doc_id>
uv run oversaight revisar --aplicar <csv completado a mano>
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que una fila del CSV es entrada no
confiable y en que nada se persiste sin pasar el contrato.

## Fuera de alcance

La pantalla con la página del PDF y el `bbox` resaltado (etapa 2). Lee y escribe el mismo CSV, así que nada cambia
aguas arriba. Se especifica cuando haga falta.
