# D03b · Vigilancia de la autonomía en producción

- **Archivos:** el módulo del gate de D03 (o uno nuevo a su lado, si no entra en su tope), `router.py`, una
  migración nueva (tabla de bajas), `config/sistema/autonomia.yaml` (línea de base y bandas), `cli.py` (comando
  `autonomia`), tests unitarios y de funcionamiento, `SPECS.md`, `ARCHITECTURE.md`, `DISTANCIA.md`,
  `base/README.md` y `docs/metricas.md` (alarmas B y C).
- **Depende de:** D03 (router, motivo y gate por grupo y versión), D02 (señales en `runs/<run_id>/confianza/`),
  D06 (tabla `decision`).
- **Va después de:** 08-D03.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

D03 deja que la persona suelte un grupo (calificadora × tipo de dato × origen del pedido) cuando su error medido
es bajo. Esta spec es el **freno automático**: un grupo suelto (`autonomous`) vuelve solo a `calibration`, y sus
candidatos vuelven a la bandeja con `candidato_en_calibracion`, cuando algo indica que dejó de ser confiable. En
producción no hay ground truth, así que hay dos alarmas:

1. **Indicadores sin etiquetas (alarma B, rápida).** Por grupo y por corrida, comparados con la línea de base que
   el grupo tenía al soltarlo:
   - % de pedidos del grupo (datos que las reglas dejaron `null` o con incidencia);
   - % de cerrados candidatos;
   - % de desacuerdo entre reglas y LLM (`difiere_reglas_llm`);
   - % de lecturas no unánimes;
   - % `llm_agotado`.

   Uno **se sale de su banda** si se duplica o cae a la mitad respecto de su línea de base, en una corrida con al
   menos **30 datos del grupo**. Ejemplo: FIX cambia el diseño del «Resumen Financiero» y las reglas pasan de dejar
   `null` el 5 % de las métricas al 25 %: el grupo baja en la primera corrida, sin esperar auditorías.
2. **Auditoría al azar (alarma C, lenta pero con etiquetas).** Las decisiones de la persona sobre datos con motivo
   `auditoria_azar` (el 5 % que D03 sortea de lo que se aprobó solo), del grupo y su versión. Se mira una
   **ventana de las últimas 150**: con la ventana llena, si la cota superior unilateral al 95 % (Clopper-Pearson,
   como el gate de D03) pasa el 2 %, el grupo baja. Con 150, **un solo error baja el grupo** (cota ≈ 3,2 %). Con la
   ventana a medio llenar no se evalúa. Juntar 150 auditorías al 5 % pide ~3.000 datos aprobados solos: por eso
   existe la alarma B.

La bajada **no reescribe `config/`** (en el servidor, el deploy hace `pull`): queda en la base, con grupo, versión,
alarma, motivo legible, fecha y corrida, y manda sobre el yaml hasta que la persona lo revise y vuelva a soltar el
grupo con una fecha posterior en `autonomia.yaml`.

Resultado esperado a primera vista: `oversaight autonomia` muestra por grupo el modo del yaml, el **modo
efectivo** (con la bajada aplicada), cada indicador contra su línea de base, las auditorías de la ventana con sus
errores y, si bajó, por qué y cuándo.

## Revisión previa

Sección del diseño: 5.3 (modo autónomo con auditoría por muestreo) y 5.5. Comprobar:
- que D03 dejó motivo, grupo y versión en `decision`, y la versión en `autonomia.yaml`;
- que los indicadores salen de lo que la corrida ya escribe (`runs/<run_id>/confianza/`, `runs/<run_id>/router/` y
  `propuesta_llm`), sin llamar al LLM;
- que ninguna cuenta lea informes del holdout (`docs/particion.md`).

Decisiones de la persona (respondidas, 2026-12-01):
1. Ventana de auditoría: 150 (estricta). Con 300 toleraría un error pero tardaría el doble.
2. Bandas: doble o mitad de la línea de base, con al menos 30 datos del grupo en la corrida.
3. La bajada vive en la base, no en `config/`. Volver a `autonomous` es siempre de la persona.

Propuestas para confirmar en esta revisión previa:
- **Línea de base:** los indicadores del grupo y su versión sobre las corridas de su período en `calibration`. Al
  soltar el grupo, `oversaight autonomia` los muestra y la persona los copia al yaml junto con el modo.
- **Línea de base chica:** un indicador con línea de base menor a 1 % se compara contra 1 % (salta al llegar a
  2 %), para que una base de 0 % no deje el «doble» sin sentido.
- **Cuándo se evalúa:** la alarma B al terminar cada corrida que rutea; la C al empezar cada corrida, con las
  decisiones registradas hasta ese momento. El router consulta las bajadas antes de decidir.

## Cambios

1. Cálculo de los cinco indicadores por grupo y corrida, desde la salida de la corrida.
2. `autonomia.yaml`: por grupo suelto, su línea de base; en general, el factor de banda (2) y el mínimo (30), el
   tamaño de la ventana (150).
3. Migración nueva: tabla de bajas (grupo, versión, alarma `B` o `C`, motivo legible, fecha, `run_id`).
4. Alarma B: compara cada indicador con su banda y registra la bajada.
5. Alarma C: arma la ventana de las últimas 150 decisiones con motivo `auditoria_azar` del grupo y su versión,
   calcula la cota con la función del gate de D03 y registra la bajada.
6. `router.py`: un grupo con una bajada posterior a la fecha del yaml se trata como `calibration` (fila 6 de D03).
7. `oversaight autonomia` suma el modo efectivo, los indicadores contra su línea de base, la ventana y la bajada.

## Criterios de aceptación

1. **Indicadores:** sobre la fixture, los cinco porcentajes por grupo coinciden con los contados a mano.
2. **Banda:** con 30 datos, un indicador que se duplica o cae a la mitad baja el grupo, con la alarma y el
   indicador en el motivo; con 29 datos o con una variación menor, el grupo sigue en `autonomous`.
3. **Ventana:** con 150 auditorías y 1 error el grupo baja; con 149 auditorías y 1 error no se evalúa y sigue en
   `autonomous`; las decisiones con otro motivo o de otra versión no entran en la ventana.
4. **Efecto:** después de una bajada, un candidato del grupo va a revisión con `candidato_en_calibracion`, y
   `config/sistema/autonomia.yaml` no cambió.
5. **Volver a soltar:** con una fecha en el yaml posterior a la bajada, el grupo vuelve a `autonomous`.
6. **Reporte:** `oversaight autonomia` muestra el modo del yaml, el modo efectivo y el motivo de la bajada.
7. **Funcionamiento:** dos corridas sobre la fixture con un LLM falso y un grupo suelto; en la segunda sube el %
   de `null` del grupo: la corrida registra la bajada en su log y en la base, y la siguiente manda sus candidatos
   a la bandeja.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
uv run oversaight autonomia
```
El último muestra cada grupo con modo del yaml y modo efectivo. Revisión independiente con subagentes (checklist
de `specs/README.md`), con foco en que una bajada nunca se pierda (ni al reprocesar ni al reiniciar el servidor) y
en que nada escriba en `config/`.

## Fuera de alcance

- El router, el gate y el motivo en `decision` (D03).
- Filas `null` en la bandeja y auditoría a ciegas (D05): la muestra de `null_confirmado` no entra en la ventana
  hasta que D05 cree esas filas.
- La página de seguimiento en el tiempo (10b-D13), que muestra estos indicadores.
- Juez LLM, logprobs, ensambles de modelos y un modelo entrenado (`docs/abierto.md`).
