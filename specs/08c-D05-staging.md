# D05 · Staging de lo pendiente

- **Archivos:** `backend/src/oversaight/base/escribir.py`, `backend/src/oversaight/revision/acciones.py` y
  `consultas.py`, `frontend/paginas/bandeja_hitl.py`, tests unitarios y de funcionamiento, `SPECS.md`,
  `ARCHITECTURE.md`, `DISTANCIA.md`, `backend/src/oversaight/base/README.md` y `docs/metricas.md`.
- **Depende de:** D01b (`propuesta_llm`, `completado/aplicar.nulos_llm`), D02 (`puntaje`), D03 (`router.decidir_null`;
  `motivo`, `grupo` y `version` en `pendiente` y `decision`, migración `0011`), D06 (`decision`,
  `oversaight.revision` y la bandeja) y D10 (`ratios/derivados.py`).
- **Va después de:** 08b-D03b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que todo lo que el router manda a revisión llegue a la bandeja y que lo que decida una persona quede bien aplicado.

Lo que ya hay (D03): `escribir.guardar` reparte cada dato con `router.decidir`. Lo aprobado va a `hecho`, `nota` o
`factor`, y lo demás a `pendiente`, con `motivo`, `grupo`, `version`, señales, `confianza`, `cerrado_candidato` y
`puntaje`, una fila por dato (más la del informe pendiente). `registrar_revision` copia motivo, grupo y versión a
`decision`, que sobrevive al reproceso. Las vistas `v_*_vigente` dejan afuera lo pendiente sin decisión. Lo auditado
al azar y lo bloqueado entran a `pendiente`, nunca al registro final.

Lo que falta:
1. **Filas `null`.** Los `null` que `router.decidir_null` manda a revisar (`muestra_null`, el 10 % de los
   `null_confirmado`, y `llm_agotado`, siempre) no dejan fila. Quedan solo en `runs/<run_id>/router/<doc_id>.json` y
   en `propuesta_llm`, y `registrar_revision` da `LookupError` (`escribir._rutear_nulos`).
2. **Orden.** La cola va por `doc_id, clave` (`revision/consultas.py`), no por `puntaje`.
3. **A ciegas.** Un dato `auditoria_azar` ya se ve en la bandeja igual que uno `candidato_en_calibracion` (sin motivo
   ni estado), pero el «Historial» muestra `motivo`, `grupo` y `version` de las decisiones anteriores sobre la clave.
4. **Derivados.** Cuando una persona corrige un operando, el derivado (D10) queda aprobado con el valor viejo, y
   reextraer no lo arregla porque la extracción no lee `decision`. Pasa, por ejemplo, en `dev` con
   PLUSPETROL-FIX-20260220, «Resumen Financiero» de la pág. 13 (`#/tables/5`). Ahí la deuda (2.289) y el FCO (207)
   vienen sin moneda ni escala. El CFO / deuda derivado da 9,04 contra 11,85 del de la pág. 11, y sigue igual
   después de corregir.

Resultado esperado a primera vista:
- después de `extraer`, la bandeja muestra los `null` sorteados y los agotados;
- lo de menor puntaje va primero;
- un dato auditado no se distingue de uno en calibración;
- al corregir un operando, el derivado vigente cambia.

## Revisión previa

Respondidas:
1. **Dónde vive staging, minutos, bloqueado, motivo y señales de lo auditado.** Las resolvieron D07a, D06 y D03:
   tabla `pendiente`, `decision.duracion_seg`, motivo `bloqueado`, motivo en `decision` y lo auditado en `pendiente`.
2. **Filas `null`** (2026-12-02). Solo para pedidos de un dato entero: métricas, notas y factores. Los `null` de
   atributos de una nota aprobada y de datos del informe siguen solo en `propuesta_llm`, porque su clave es la del dato
   aprobado (`docs/abierto.md`, atributos sin aplicar).
3. **A ciegas** (2026-12-02). Acá se cierra la primera revisión. La segunda revisión a ciegas de lo ya decidido va a
   `08c2-D05b`.
4. **Derivados** (2026-12-02). Se recalculan al decidir, con las funciones de `ratios/` (cambio 5).
5. **Lectura por corrida** (2026-12-02). No se agrega. `pendiente` se reemplaza por informe y su `run_id` es la última
   corrida, así que la cola lee por informe.

Para revisar al planear:
- **La base local está atrasada en los datos, no en la migración.** Está en `user_version` 12, pero el 2026-12-02
  tenía 79.072 filas de `pendiente` con `motivo` NULL, de corridas anteriores a D03. No se sacan conclusiones de ella
  sin reextraer (Verificación).
- **La forma de la fila `null`.**
  - `ruta` y `dato` son `NOT NULL`, y `tipo_dato` es `metrica`, `nota` o `factor`.
  - `dato` lleva lo que nombra `router.EntradaNull` (`clave`, `tipo`, `campo`) con valor `null`.
  - La `ruta` no puede confundirse con una del contrato.
  - Sin migración, si entra en las columnas de hoy. Si no entra, se pregunta.
- **Operandos de un derivado.** Se identifican por la misma tabla (`bloque_ref` de su evidencia), la misma columna o
  período y `Formula.operandos` (`ratios/derivados.py`). Si no alcanza para ligarlos sin ambigüedad, se pregunta.

## Cambios

1. `escribir.guardar`: cada `null` que `router.decidir_null` manda a `revisar` deja una fila en `pendiente`, con su
   motivo, grupo y versión, en la misma transacción que el resto del informe.
2. `registrar_revision` sobre una fila `null`:
   - acepta `corregir` (con página y cita) y `no_esta`;
   - rechaza `confirmar`, porque no hay valor que confirmar.
3. `revision/consultas.py`: la cola va por `puntaje` ascendente, con lo que no tiene puntaje (filas `null`,
   duplicados) primero. La página sigue sin mostrar el puntaje (D02).
4. Bandeja: el historial no muestra `motivo`, `grupo` ni `version`.
5. Cuando una decisión toca un operando de un derivado del mismo informe, `registrar_revision` hace esto en la misma
   transacción:
   - recalcula el derivado con `ratios/derivados.py` sobre los operandos vigentes (`Decimal`, sin `float`);
   - le agrega una decisión `corregir` con revisor `calculadora`, `motivo` NULL y `senales_vistas` `[]`, para que no
     cuente como etiqueta humana en el gate de D03 ni en D13;
   - si un operando queda `no_esta` o sin valor, el derivado queda `no_esta`;
   - si cambian la moneda, el período o la escala, van en `campos_corregidos` y la clave del derivado no cambia.
6. Documentación:
   - `SPECS.md`, la fila de `DISTANCIA.md`, `ARCHITECTURE.md` (`revision.acciones` y `revision.consultas`) y
     `base/README.md` (la fila `null` y el orden);
   - `docs/metricas.md`, con lo que dejó pendiente D02: cómo el motivo separa las etiquetas que miden el error
     (`candidato_en_calibracion` y `auditoria_azar`) de las que no.

## Criterios de aceptación

1. **Filas `null`.** Una extracción con un `null_confirmado` sorteado, uno no sorteado y un `llm_agotado` deja
   exactamente dos filas `null` en `pendiente`, con motivo `muestra_null` y `llm_agotado`.
2. **Decisión sobre una fila `null`.**
   - `corregir` con página y cita la hace aparecer en `v_hecho_vigente` con ese valor;
   - `no_esta` la deja afuera, y `confirmar` falla;
   - sin decisión no aparece en ninguna `v_*_vigente`;
   - después de reprocesar, la decisión sigue aplicando.
3. **Orden.** `listar_pendientes` devuelve de menor a mayor puntaje, con lo que no tiene puntaje primero, y la bandeja
   no muestra el puntaje.
4. **A ciegas.** Un dato `auditoria_azar` y uno `candidato_en_calibracion` con las mismas señales se ven igual en la
   bandeja, y el historial no muestra motivo, grupo ni versión.
5. **Derivado corregido.** Después de corregir un operando con `registrar_revision`:
   - el derivado de `v_hecho_vigente` está recalculado;
   - con el operando en `no_esta`, el derivado no aparece;
   - nunca queda el valor viejo como aprobado.
6. **La calculadora no es una etiqueta.** La decisión de la `calculadora` no cuenta en el gate de D03 ni en la
   vigilancia de D03b.
7. **Funcionamiento.** `extraer` sobre la fixture con un LLM falso deja `pendiente` consistente con
   `router/<doc_id>.json`: una fila por cada dato o `null` en revisión, con el mismo motivo. Una decisión registrada
   con `registrar_revision` sobre una de esas filas queda en `decision` con su motivo.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```

Después, `oversaight extraer --all --force` sobre una **copia** de la base local (`OVERSAIGHT_BASE` apuntando a la
copia). Tiene que ser una copia y no una base vacía, porque los `null` salen de `propuesta_llm`. Es CPU, unas 2,7 h,
y lo corre el agente. Lo esperado:
- `pendiente` sin `motivo` NULL;
- `muestra_null` cerca del 10 % de los `null_confirmado` (D03 dio 102 de 1.087);
- una fila por cada `llm_agotado` de un dato entero.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en:
- que no haya un camino de lo pendiente a lo vigente sin decisión;
- que la decisión de la `calculadora` no se cuente como etiqueta humana.

## Fuera de alcance

- La segunda revisión a ciegas y el acuerdo entre revisores (`08c2-D05b`).
- Los atributos de nota y los datos del informe sin aplicar (`docs/abierto.md`).
- El CSV de exportar y aplicar (`docs/abierto.md`).
- La clave que cambia al completar con el LLM (`docs/abierto.md`).
- La lectura por corrida.
