# D06 · Revisión humana y persistencia

- **Archivos:** `backend/src/oversaight/base/migraciones/0006_revision.sql`, `backend/src/oversaight/revision/`
  (`particion.py`, `modelos.py`, `acciones.py`, `consultas.py`, `lecturas_ficha.py`), `frontend/`, tests
  unitarios y de funcionamiento (`test_base.py`, `test_revision.py`, `test_hitl_flujo.py`, `test_ui_smoke.py`),
  `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `AGENTS.md`, `backend/src/oversaight/base/README.md`.
- **Depende de:** D05 (staging), D07a (base SQLite), D01 (contrato para validar cada dato).
- **Va después de:** 10-D05.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Resolver los informes y datos pendientes, conflictos de reproceso y claves repetidas mediante la capa
`oversaight.revision` y una interfaz web multipágina en Streamlit (`frontend/app.py`), persistiendo todas las
decisiones humanas en la tabla única `decision` de SQLite (migración v6) para que `v_informe_vigente`,
`v_hecho_vigente`, `v_nota_vigente` y `v_factor_vigente` las apliquen por clave natural `(doc_id, clave)` y
sobrevivan a `oversaight extraer --all` y `oversaight cargar`.

Por qué UI web sobre `revision/` en vez de CSV directo: revisar ~65.000 pendientes y miles de duplicados exige
ver la evidencia literal, buscar en vivo en el informe con FTS5, resolver por candidato único y registrar
correcciones tipadas por campo sin manipular archivos CSV intermedios ni romper el contrato en disco.

## Revisión previa

Decisiones sobre las incongruencias y puntos abiertos de partida:
1. **Interfaz:** la interfaz web (`frontend/`) sobre `oversaight.revision` es la forma principal de revisión.
   La CLI por CSV (`revisar` exportar/aplicar) queda diferida en «Abierto» de `docs/memoria.md` para usar la
   misma función `registrar_revision` cuando haga falta.
2. **Tabla única (`decision`):** se extiende `decision` mediante la migración `0006_revision.sql` en
   `base/migraciones/` (`campos_corregidos` JSON, `snapshot_extraido`, `senales_vistas`, `duracion_seg` y acción
   `resolver_duplicado`), recreando la tabla con los triggers solo-alta y unificando las vistas `v_*_vigente`.
3. **Correcciones y ground truth:** se especifica un CSV de propuestas que la persona revisa y aplica a mano al
   ground truth (respeta la edición manual del GT y que solo `evaluacion/` lo lea); su exportador queda para un
   PR posterior (`docs/memoria.md`, «Abierto»).
4. **Minutos de revisión:** se registra `duracion_seg` por cada decisión en `decision` y se reporta la suma por
   `doc_id` (`duracion_total_seg` en `v_informe_estado` y resumen del corpus) junto a la carga de revisión.
5. **Modo `calibration`:** queda diferido en «Abierto» de `docs/memoria.md` hasta que D02 defina un umbral que
   calibrar.
6. **Evidencia de valor corregido:** se conservan `pagina` y `cita` originales del dato; al corregir se permite
   indicar `pagina` y `cita` nuevas opcionales. Si aplican a texto narrativo (`factor` y notas provenientes de
   texto), la cita se valida literal contra `fragmento`; las correcciones numéricas de tablas no se bloquean
   porque `fragmento` excluye tablas y `artifacts/ingesta/` es opcional. Decisión del grupo (2026-11-29): la cita
   nueva de un dato de tabla, o de un informe sin fragmentos, se guarda sin validar y queda bajo responsabilidad
   del revisor.
7. **Revisar bloqueados o ya aprobados:** permitido en cualquier estado (salvo `holdout`), guardando
   `snapshot_extraido` para detectar conflictos cuando un reproceso cambie lo extraído.
8. **Recálculo de alertas:** guardar una decisión no recalcula alertas en vivo; `oversaight monitorear` lee las
   vistas vigentes en la siguiente corrida.
9. **Revisor:** texto libre obligatorio en barra lateral y validado sin espacios a los costados.
10. **Doble aplicación y precedencia:** `decision` es solo de alta (`UPDATE`/`DELETE` abortados por trigger) y
    vale la última decisión por `(doc_id, clave)`. Al confirmar (`confirmar`) un dato previamente corregido, se
    arrastran `campos_corregidos` y `valor_corregido` vigentes para no perder la corrección previa.

## Cambios

1. Migración `0006_revision.sql` (`PRAGMA user_version = 6`): recrear `decision` con las nuevas columnas y
   `CHECK`, y reemplazar `v_informe_vigente`, `v_hecho_vigente`, `v_nota_vigente`, creando `v_factor_vigente`,
   `v_informe_estado` y `v_pendiente_estado`.
2. Capa `oversaight.revision` (capa 6): modelos Pydantic con convención argentina (`numbers.parse_value`) y
   evidencia opcional (`pagina`/`cita`), escritura atómica bajo `BEGIN IMMEDIATE`, exclusión estricta del split
   `holdout` en todas las consultas y rechazo de escritura sobre `holdout`.
3. Interfaz Streamlit (`frontend/`, extra opcional `ui`): 4 vistas sobre `oversaight.revision` (resumen, bandeja
   HITL con envío diff-only y previsualización AR, ficha de emisor y alertas), inicializando migración si falta.

## Criterios de aceptación

1. Migración v5 → v6 conserva intactas decisiones previas y aplica correcciones parciales (`escala`, período,
   `cuit`, `tipo_informe`, `categoria`, `polaridad`, `cita`) en `v_*_vigente`, `base.leer` y `revision/`.
2. `confirmar` posterior a `corregir` mantiene `campos_corregidos` vigentes tras reprocesar.
3. Convención argentina en métricas (`1.234` → `1234`, `1.234,5` → `1234.5`), envío diff-only en formularios y
   validación narrativa de citas opcionales contra `fragmento` sin bloquear métricas de tablas.
4. Todo `doc_id` con `split = holdout` en `data/corpus/manifest.csv` queda invisible en las lecturas de
   `revision/` y rechazado por `registrar_revision`.
5. `decision` rechaza `UPDATE`/`DELETE` y `registrar_revision` ejecuta lecturas previas y escritura bajo
   `BEGIN IMMEDIATE`.

## Verificación

```powershell
uv lock --check
uv run --no-sync ruff check
uv run --no-sync ruff check frontend
uv run --no-sync pytest -q
uv run --no-sync pytest -q backend/experimentos/tests
```

## Fuera de alcance

Exportador de `gt_propuestas.csv`, subcomando batch CSV `revisar`, modo `calibration` y recálculo automático de
alertas al guardar una decisión.
