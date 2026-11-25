# D02 · Validación y señales de confianza

- **Archivos** (paquete `backend/src/oversaight/`): `validacion.py` y `confianza.py` (nombres finales en la revisión
  previa), los pesos y el umbral en `config/`, tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D01 (registro crudo y hechos de la regla), D01b y D04 (evidencia del LLM), D10 (comparaciones).
- **Va después de:** 06-D10.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Validar cada dato y devolver la lista de sus **señales determinísticas** y un **puntaje 0–1 derivado de ellas**.
- **Validación:** esquema, cita en la página o en el bloque citado, valor en la columna del período declarado y
  coherencia.
- **Señales de partida:**
  - de tabla:
    - `alias_exacto` o `alias_parcial`;
    - `celda_con_un_solo_numero`;
    - `periodo_reconocido`;
    - `literal_ambiguo`;
    - `tabla_sospechosa`: dos números en una celda, fila corrida o encabezado vacío;
    - `celdas_descartadas`;
    - `tabla_partida_entre_paginas`;
    - `ocr_aplicado`: el dato está en una página de `Documento.paginas_ocr` (D0b dice qué páginas dispararon el OCR);
  - de coherencia, desde D10:
    - `coincide_resumen_y_anexo`;
    - `margen_consistente`;
    - `deuda_neta_menor_que_bruta`;
  - de evidencia (D01b y D04): `cita_literal_encontrada` en el bloque citado y `bloque_existe`;
  - de método: `metodo_extraccion`.
- **Sin confianza del LLM:** no se usa una confianza declarada por el LLM.
- **Revisión:** el puntaje no reemplaza a las señales. La revisión muestra las dos cosas.

Resultado esperado a primera vista: un dato de regla con alias exacto, un solo número y período reconocido tiene más
puntaje que uno del respaldo LLM con cita parcial. Cada dato trae la lista de señales que explica su puntaje.

## Revisión previa

Sección del diseño: 5.1 y 5.2. Qué consultar en experimentos: `validation.py` (códigos y severidades de
`check_evidence`, `validate_ratings` y `validate_metrics`) y `router.py` (`BLOCKING_CODES`, `LOW_RISK_WARNINGS`).

La spec se aparta del diseño (5.2) a propósito: el diseño calibra los pesos con `dev`, y acá se posterga porque
mientras se construye no se mide contra el ground truth.

Incongruencias de partida:
1. **El puntaje no tiene campo en el contrato.** El v0.3 tiene `revision.senales: list[str]`, pero no tiene dónde
   guardar el puntaje. ¿Se agrega un campo (v0.4) o el puntaje vive fuera del contrato, en la salida de la corrida y
   en la base?
2. **Las señales de tabla salen de lo que D01 expone en el registro crudo** (alias, números por celda, período) y
   de lo que D0b expone del documento (OCR, página de cada fila de una tabla unida). No se recalculan leyendo de
   nuevo la tabla.
3. **«Resumen contra anexo»** no existe en experimentos. Depende de lo que decidió D01 (leer o no las dos tablas):
   si no se leen, la señal queda fuera.

Decisiones de la persona:
1. **Pesos y umbral.** Mientras se construye no se mide contra el ground truth. Propuesta:
   - pesos de partida explícitos, en `config/`, con el motivo de cada uno;
   - recalibrar después con las decisiones de revisión (D06), y quitar una señal que no separe aciertos de errores;
   - si alguna vez se calibra con el ground truth, solo con `dev`, y el umbral se fija antes de mirar `test`.
2. Qué códigos de validación se conservan de experimentos y cuáles son señales nuevas.
3. **La condición exacta de cada señal ambigua:**
   - `literal_ambiguo`: el literal admite dos lecturas, como «2.4885»;
   - `tabla_sospechosa`: cuántas celdas raras hacen falta;
   - `celdas_descartadas`: qué cuenta como descartada.

   Se escribe en la spec antes de programar.

## Cambios

1. Validación por dato, que produce incidencias con código y severidad. Los nombres de código se mantienen donde ya
   existen en experimentos.
2. Señales: una función por familia (tabla, coherencia, evidencia, método). Cada señal tiene un nombre que se explica
   solo.
3. Puntaje derivado de las señales con los pesos de configuración, acotado a 0–1.
4. Guardar señales y puntaje según lo decidido sobre el contrato.

## Criterios de aceptación

1. Cada señal aparece cuando su condición se da y no aparece cuando no se da. Hay una fixture mínima por señal.
2. **Citas:**
   - una cita que no aparece en el documento produce `quote_not_found`, con la severidad que bloquea;
   - una cita en otra página produce `quote_wrong_page`, con la severidad que manda a revisión.

   Qué hace cada severidad se prueba en D03.
3. El puntaje es reproducible: los mismos datos y los mismos pesos dan el mismo número, y cambiar un peso en la
   configuración lo cambia sin tocar código.
4. Ningún campo que venga del LLM entra al cálculo del puntaje como confianza.
5. Funcionamiento: extracción, señales y puntaje sobre la fixture, con las señales visibles por dato en la salida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna señal dependa de un
informe concreto.

## Fuera de alcance

- Decidir aprobar, revisar o bloquear: es de D03.
- Calibrar con el ground truth: queda abierto.
