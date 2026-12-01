# D03 · Router y autonomía ganada por grupo

- **Archivos:** `backend/src/oversaight/router.py` (nuevo), `base/escribir.py`, `revision/acciones.py`, una
  migración nueva (`0011`), `config/sistema/autonomia.yaml` (nuevo), `cli.py` (comando `autonomia`),
  `evaluacion/` (cota en la tabla por grupo), tests unitarios y de funcionamiento, `SPECS.md`, `ARCHITECTURE.md`,
  `DISTANCIA.md`, `base/README.md` y `docs/metricas.md`.
- **Depende de:** D01b y D04 (marcas del LLM y `propuesta_llm`), D02 (incidencias, señales y `cerrado_candidato`),
  D06 (bandeja y tabla `decision`).
- **Va después de:** 07-D02.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Pasar de «una persona revisa todo lo del LLM» a **revisión por excepción** (diseño 3.1 y 5.3). El router es
código: para cada dato decide **aprobar** (registro final), **revisar** o **bloquear** (los dos, a `pendiente` y a
la bandeja web, que lee `v_pendiente_estado` y no cambia), siempre con un **motivo**. El LLM nunca decide.

Está pensado para **producción, donde no hay ground truth**: lo construye la persona con cada decisión en la
bandeja. El circuito:
1. El router reparte cada dato con su motivo.
2. La persona confirma o corrige lo que llegó a la bandeja.
3. La decisión guarda el motivo, el grupo y la versión del dato: es una etiqueta.
4. `oversaight autonomia` cuenta las etiquetas por grupo y versión y dice si el grupo está habilitado.
5. La persona pasa el grupo a `autonomous` en `config/sistema/autonomia.yaml`. Desde ahí sus candidatos se aprueban
   solos, salvo un 5 % sorteado que sigue yendo a la bandeja.

Las planillas de `data/sistema/ground_truth` sirven solo en desarrollo (tests y `evaluar` sobre `dev`).

**Cómo decide.** Usa tres de las técnicas de «autonomía por excepción»: reglas determinísticas (las incidencias
de `validacion.py` y `cerrado_candidato` de D02), *loops* (3 lecturas del mismo modelo: `lecturas_unanimes`) y un
ensamble de dos (reglas y LLM coinciden: `coincide_reglas_llm`). Las dos últimas ya están dentro de
`cerrado_candidato`. Se evalúa en este orden, y gana la primera que aplica:

| # | Condición | Decisión | Motivo |
|---|---|---|---|
| 1 | El informe está pendiente (sin CUIT, fecha o extracción válidos) | revisar | `informe_pendiente` |
| 2 | Una incidencia de severidad `bloquea` (`validacion.py`) | bloquear | `bloqueado` |
| 3 | Clave repetida en el informe | revisar | `duplicado` |
| 4 | Dato de regla o derivado sin señales de revisión | aprobar | — |
| 5 | De regla con señales que el LLM no completó, o del LLM sin `cerrado_candidato` | revisar | `duda_router` |
| 6 | Candidato con grupo en `calibration`, sin yaml o de otra versión | revisar | `candidato_en_calibracion` |
| 7 | Candidato con grupo en `autonomous` y su versión, sorteado (5 %) | revisar | `auditoria_azar` |
| 8 | Candidato con grupo en `autonomous` y su versión, no sorteado | aprobar | — |

Los `null` del LLM, sin fila: `llm_agotado` va siempre a revisión y de los `null_confirmado` se sortea el 10 %
(`muestra_null`); quedan en la salida de la corrida y sus filas las crea D05. Bloquear no es un estado nuevo del
contrato: el dato queda en `pendiente` con motivo `bloqueado` y nunca se aprueba solo.

**Grupo:** calificadora × tipo de dato × origen del pedido (`null` o `incidencia`), p. ej. «FIX · métrica ·
`null`». **Versión de un dato del LLM:** `propuesta_llm.version` (modelo, destino,
esfuerzo, semilla, lecturas y prompt), el `perfil_hash` de la calificadora y el modelo que respondió
(`modelo_respondio`). Si no es la que `autonomia.yaml` registra para el grupo, el grupo se trata como `calibration`
(fila 6) y se recalibra con las decisiones nuevas.

**Gate.** Un grupo queda **habilitado** cuando, con al menos **150** etiquetas de su versión, la cota superior
unilateral al 95 % de su error (Clopper-Pearson) es **≤ 2 %**. Con 150 sin error la cota es 2 %; con 300 y 1
error, ≈ 1,6 %; con 300 y 5, ≈ 3,5 % (no habilita aunque la tasa observada sea 1,7 %). Solo cuentan las etiquetas
con motivo `candidato_en_calibracion` o `auditoria_azar`: lo que llega por duda tiene más errores y no mide lo que
se aprobaría solo. `confirmar` es acierto; `corregir` y `no_esta`, error; `resolver_duplicado` no cuenta.
Habilitado no es suelto: el pase a `autonomous` lo escribe la persona.

A primera vista: un candidato de «FIX · métrica · incidencia» en `calibration` llega con
`candidato_en_calibracion` y en `autonomous` se aprueba (salvo el 5 %); una cita ausente del documento bloquea.

## Revisión previa

Sección del diseño: 3.1, 5.3 y 5.5. Comprobar:
- que la base local esté en `PRAGMA user_version = 10` antes de crear la `0011`;
- que ninguna cuenta del gate lea decisiones de informes del holdout (`docs/particion.md`);
- en `docs/abierto.md`, dos dudas de D02 que limitan la cobertura pero no bloquean: `fila_con_alias` impide que una
  métrica `null` del LLM sea candidata, y `etiquetas.jsonl` puntúa las dos copias de un duplicado (afecta solo la
  vista de `dev`). Esos grupos quedan en `calibration`.

Decisiones de la persona (respondidas, 2026-11-30 y 2026-12-01):
1. Sin umbral de puntaje: deciden `cerrado_candidato` y el modo; el puntaje solo ordena la cola (D05). Lo que
   bloquea es la severidad `bloquea` de `validacion.py` (sin config) y bloquea en cualquier modo.
2. Gate: cota ≤ 2 % con n ≥ 150, por grupo y por versión; el pase a `autonomous` lo confirma la persona.
3. Auditoría: 5 % de lo aprobado solo y 10 % de los `null_confirmado`. El sorteo es un hash de la semilla de
   `autonomia.yaml`, el `doc_id` y la clave: reproducible, y el mismo dato sale sorteado al reextraer.
4. Motivo, grupo y versión viven en `pendiente` y se copian a `decision` en esta spec. Las filas `null` y la
   auditoría a ciegas son de D05.
5. La vigilancia en producción (indicadores sin etiquetas, vuelta automática a `calibration` por auditoría) es de
   08b-D03b. Acá la única vuelta automática es por cambio de versión, que no necesita guardar estado.
6. Juez LLM, logprobs, ensamble de modelos y modelo entrenado: mejoras en `docs/abierto.md`; cada una pasaría
   este mismo gate. Los atributos verificados sin aplicar siguen en `propuesta_llm`, fuera de esta spec.

Fuentes: predicción selectiva, con cobertura y riesgo (Geifman y El-Yaniv, 2017, https://arxiv.org/abs/1705.08500);
con `n` casos sin error la cota es ≈ `3 / n` (regla del tres). La calibración caduca al cambiar modelo, prompt o
fuentes (https://devblogs.microsoft.com/foundry/content-understanding-confidence-grounding-hitl/): por eso es por
grupo y versión. Si solo se revisa lo dudoso, no se ven los errores de lo aprobado: por eso la auditoría al azar.

## Cambios

1. `router.py`: `decidir` recibe el dato (incidencias, señales, `cerrado_candidato`, método, origen, versión), el
   estado del informe y la configuración, y devuelve decisión y motivo según la tabla; también decide los `null`.
2. `config/sistema/autonomia.yaml`: semilla, 5 y 10 %, tope (2 %) y mínimo (150); por grupo, modo, versión, fecha,
   n, errores y cota con que la persona lo pasó a `autonomous`. Un grupo ausente está en `calibration`.
3. `base/escribir.py` reparte con la decisión del router en lugar del criterio de hoy (`_filas`): lo aprobado al
   registro final; lo demás a `pendiente`.
4. Migración `0011`: `motivo`, `grupo` y `version` en `pendiente` y en `decision`; `v_pendiente_estado` los
   expone. `registrar_revision` los copia de la fila a la decisión, como ya copia las señales.
5. El gate, desde las decisiones de la base (sin holdout), por grupo y versión: n, errores, cobertura (parte del
   grupo que sería candidata) y cota. El comando `oversaight autonomia` lo muestra con el modo de cada grupo.
6. `evaluar` (`dev`): la tabla por grupo de «¿Las señales sirven?» suma la cota y si habilitaría, con las
   etiquetas de `etiquetas.jsonl`. Es solo vista de desarrollo.
7. La corrida deja `runs/<run_id>/router/<doc_id>.json` (cada dato y cada `null` del LLM con decisión y motivo) y
   cuenta en su log cuántos hubo por decisión y por motivo.

## Criterios de aceptación

1. **Orden de la tabla:** con la fixture, cada fila de la tabla del Objetivo da su decisión y su motivo; un dato
   con incidencia `bloquea` queda bloqueado aunque su grupo esté en `autonomous`.
2. **Datos de regla:** sin señales se aprueban; con señales que el LLM no completó van con `duda_router`; un
   duplicado va con `duplicado`.
3. **`calibration`:** ningún dato del LLM se aprueba; un candidato llega con `candidato_en_calibracion`, y uno que
   no es candidato, con `duda_router`.
4. **`autonomous` y versión:** un candidato se aprueba solo si su grupo está en `autonomous` y su versión es la del
   yaml; con otro prompt, otro modelo que respondió u otro `perfil_hash`, va con `candidato_en_calibracion`.
5. **Sorteo:** sobre una muestra grande, cerca del 5 % de los candidatos aprobables va con `auditoria_azar` y del
   10 % de los `null_confirmado` con `muestra_null`; correrlo dos veces da los mismos datos; `llm_agotado` va
   siempre a revisión.
6. **Gate:** con etiquetas fabricadas, 150 sin error habilitan; 149 sin error no (mínimo); 300 con 5 errores no;
   las de motivo `duda_router` no cuentan; un grupo habilitado sigue en `calibration` hasta que el yaml diga
   `autonomous`.
7. **Etiqueta completa:** una decisión registrada en la bandeja sobre una fila del router guarda su motivo, su
   grupo y su versión, y el gate la cuenta.
8. **Funcionamiento:** extracción, señales y router sobre la fixture con un LLM falso: lo que va a revisión o se
   bloquea queda en `pendiente` y en `v_pendiente_estado`, lo aprobado en el registro final y no en `pendiente`,
   y el log y `runs/<run_id>/router/` traen los conteos por motivo.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
uv run oversaight autonomia
```
El último muestra todos los grupos en `calibration`, con n y cota. La persona corre (tiene costo) el respaldo LLM
sobre `dev` y `uv run oversaight evaluar --run <run_id> --split dev` para ver la cota por grupo con las planillas.
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna rama apruebe por
defecto y en que una versión distinta o un grupo ausente del yaml nunca aprueben solos.

## Fuera de alcance

- Indicadores sin etiquetas y vuelta automática a `calibration` por auditoría (08b-D03b).
- Filas `null` en la bandeja, auditoría a ciegas y cola ordenada por puntaje (D05).
- Juez LLM, logprobs, ensambles de modelos y un modelo entrenado (`docs/abierto.md`).
- El acuerdo entre revisores (`docs/abierto.md`).
