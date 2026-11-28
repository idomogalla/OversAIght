# D0e · Benchmark del extractor del sistema

- **Archivos** (paquete `backend/src/oversaight/`):
  - `evaluacion/__init__.py`, `evaluacion/dataset.py`, `evaluacion/matching.py`, `evaluacion/score.py`;
  - `cli.py` (comando `evaluar`);
  - `backend/tests/test_repo_rules.py` (quién lee el ground truth);
  - tests unitarios y de funcionamiento con fixtures hechas a mano;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `docs/memoria.md` y `AGENTS.md` (comando).
- **Depende de:** D01 (extracción por reglas, `runs/<run_id>/predictions/`), D0b (registro de corrida, `eventos.jsonl`),
  D0d (ground truth y corpus de experimentos en `data/experimentos/`).
- **Va después de:** 03e-D07d.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Medir con números reproducibles si lo que `oversaight extraer` extrae es correcto, para tener una línea de base antes
de D01b y poder decir después cuánto mejora cada spec.

- **Referencia:** los 126 informes anotados a mano (`data/experimentos/ground_truth/`, guía en
  `backend/experimentos/GUIA_GROUND_TRUTH.md`). Los 2115 informes del catálogo no son ground truth: nadie verificó
  sus valores.
- **Entrada:** una corrida de `extraer` (`runs/<run_id>/predictions/<doc_id>.json`, contrato 0.2) y su registro
  (`runs/<run_id>/eventos.jsonl`).
- **Salida:** un reporte por variable y por grupo, con encontrados bien (recall), correctos (precisión) y F1, la lista
  de errores por tipo, los costos y la partición `dev`/`test`.
- Solo se mide dentro del alcance anotado de cada informe (`alcance_*` de `gt_informes.csv`): lo extraído fuera de
  ese alcance no suma ni resta.

Resultado esperado a primera vista: `oversaight evaluar --run <run_id>` deja en `runs/<run_id>/evaluacion/` un
reporte Markdown con una fila por variable y los totales de `dev`, `test` y todos.

## Qué se mide

Solo lo que el sistema extrae hoy.

| Dato | Variables | Acierto si… |
|---|---|---|
| Montos (9) | `ventas`, `ebitda`, `resultado_neto`, `flujo_caja_operativo`, `flujo_fondos_libre`, `caja_inversiones`, `deuda_total`, `total_activos`, `patrimonio` | mismo indicador y período (cierre, meses, tipo), mismo valor y misma escala |
| Ratios en % (2) | `margen_ebitda`, `cfo_deuda` | mismo indicador y período, mismo valor |
| Ratios en veces (3) | `deuda_total_ebitda`, `deuda_neta_ebitda`, `ebitda_intereses` | mismo indicador y período, mismo valor |
| Notas | una por instrumento calificado | mismo instrumento (tipo, nombre, moneda) y misma nota |
| Datos del informe (4) | `issuer_name` (emisor), `agency` (calificadora), `report_date` (fecha), `report_type` (tipo de informe) | el valor coincide con `gt_informes.csv` tras normalizar (emisor sin mayúsculas ni acentos; fecha ISO). Un `null` es faltante |

Una **celda** es un indicador en un período (una casilla de la tabla del informe). El valor se compara dentro de la
precisión impresa, y la escala solo cuenta en los montos.

Cuentan como error:
- **faltante:** el ground truth anota un dato y el sistema no lo extrajo (o lo dejó `null`);
- **valor o escala incorrectos** en una celda que sí extrajo;
- **período incorrecto** (cierre, meses o tipo): el sistema extrajo el valor de un indicador pero lo ubicó en otro
  período. Se detecta cuando el mismo indicador y el mismo valor existen en el ground truth con otro período, y
  cuenta como un error, no como dos (faltante más celda inexistente);
- **celda inexistente:** un valor para una celda que no está anotada;
- **duplicado:** la misma celda extraída dos veces.

Las celdas `NA` o `-` del ground truth no se puntúan. Los datos con `revision.estado = "pendiente"` se evalúan igual
que los demás: lo que importa es si lo extraído es correcto, y se informa cuántos entraron `pendiente`.

Fuera de lo que mide: los factores (D04, el sistema todavía no los extrae) y las alertas (D12).

## Resultado

Por variable (los 14 indicadores, las notas y cada dato del informe) y con un total por grupo (montos, ratios en %,
ratios en veces, notas, datos del informe):
1. **Encontrados bien (recall):** aciertos / datos anotados.
2. **Correctos (precisión):** aciertos / datos que el sistema extrajo.
3. **F1:** 2·P·R / (P+R). Un solo número por variable.
4. Lista de errores por tipo (faltante, valor, escala, período, celda inexistente, duplicado).

**Costos, por informe y por corrida**, leídos de `runs/<run_id>/eventos.jsonl`:
- duración (`duracion_ms`), disponible hoy;
- tokens y costo en USD de las llamadas al LLM: salen `null` mientras no haya LLM, y los llena D01b, que escribe
  tokens, costo y latencia en el registro. Un campo ausente es `null`, nunca cero.

**Partición `dev`/`test`:** está en la columna `split` del manifiesto del sistema (`data/corpus/manifest.csv`;
temporal: `dev` hasta 2025, `test` 2026). El reporte da los números de `dev`, de `test` y del total. `dev` es lo
que se mira para ajustar reglas; `test` se mira al final y no se usa para ajustar. No se calculan intervalos de
confianza.

## Revisión previa

Sección del diseño: 10.1. Qué consultar en experimentos: `evaluation/dataset.py` y `evaluation/matching.py`
(`match_metrics`, `match_ratings`, `prf`), que se reescriben en el sistema sin importarlos.

Incongruencias y dudas de partida:
1. **Mapeo de notas.** El sistema guarda `instrument_type` y `currency_scope`; el ground truth, `objeto` y
   `ambito_moneda`, con otros valores (`local`/`foreign` frente a `local`/`extranjera`). Hay que fijar el mapeo.
2. **Los 126 alcanzan para D01b?** Contar cuántos `null` y cuántos datos pendientes caen dentro de esos 126 antes de
   confiar en la medición del respaldo LLM.
3. **Dónde está el manifiesto del sistema.** El sistema conserva `data/corpus/` (copia de los 126) y su catálogo
   tiene 2115 informes; confirmar que la columna `split` está en los 126 anotados.
4. **Quién lee el ground truth.** `test_quien_lee_el_ground_truth` hoy no permite ninguna carpeta del sistema:
   hay que permitir `evaluacion/` y nada más.
5. **Conflicto de partición (sin resolver, ver «Abierto» en `docs/memoria.md`).** «Partición `dev`/`test`» manda
   usar el `split` del catálogo del sistema y lo describe como temporal, pero ese `split` es por emisor; el temporal
   es el del catálogo de experimentos. En los 126 anotados no coinciden (solo 4 son `test` en los dos). Hay que
   decidir con cuál se mide antes de empezar.

Decisiones de la persona (ya tomadas):
1. Va como 03f, antes de D01b.
2. Solo extracción; las alertas se miden con D12.
3. Sin umbrales de aprobación: se mide la línea de base y los umbrales se fijan después sobre `dev`.
4. Métricas simples: recall, precisión y F1, costos y partición `dev`/`test`. Sin bootstrap.

## Cambios

1. `backend/src/oversaight/evaluacion/` (módulos propios; ningún import de `oversaight_experimentos`):
   - `dataset.py`: lee los cinco CSV del ground truth, el alcance de cada informe y el manifiesto con su `split`;
   - `matching.py`: empareja predicciones con anotaciones dentro del alcance y cuenta aciertos y errores por tipo;
   - `score.py`: porcentajes, F1, costos y reporte Markdown.
2. CLI: `oversaight evaluar --run <run_id> [--split dev|test|all]` (por defecto `all`; el reporte trae igual los
   tres). Escribe `runs/<run_id>/evaluacion/`. Sin red ni LLM.
3. Permitir `evaluacion/` en `test_quien_lee_el_ground_truth` (`backend/tests/test_repo_rules.py`).
4. Documentación: `ARCHITECTURE.md` (módulos), `SPECS.md` (comando y reglas de puntaje), `DISTANCIA.md` (fila de
   evaluación), `docs/memoria.md` (cerrar la duda «evaluador propio del sistema») y `AGENTS.md` (comando; el archivo
   no pasa de 100 líneas).
5. Línea de base: la persona corre `extraer` y `evaluar` con las reglas actuales y el resultado queda en la fila de
   `specs/CHANGELOG.md`.

## Criterios de aceptación

1. Una predicción idéntica al ground truth da 100 % de encontrados bien y de correctos en montos, ratios, notas y
   datos del informe.
2. Un valor correcto con otra escala es un error de escala; un valor distinto es un error de valor; el mismo valor en
   otro período (cierre, meses o tipo) es un error de período, uno solo.
3. Un dato fuera del alcance del informe no suma ni resta.
4. Las celdas `NA` y `-` del ground truth no se puntúan.
5. Una celda duplicada o inexistente cuenta como error.
6. Un dato anotado que el sistema no extrajo es un error `faltante` y baja «encontrados bien».
7. Ningún módulo del sistema importa `oversaight_experimentos`, y solo `evaluacion/` menciona `ground_truth`.
8. F1 = 2·P·R / (P+R), comprobado a mano en una fixture (P = 0,5 y R = 1 da 0,667); sin datos, `null`.
9. Costos: con un `eventos.jsonl` de fixture que trae tokens y costo, el reporte los suma por informe y por corrida;
   sin esos campos salen `null`, no cero.
10. Partición: con un manifiesto de fixture con informes `dev` y `test`, el reporte da cada número por separado y
    `--split dev` no cuenta los informes de `test`.
11. Funcionamiento: `extraer` sobre la fixture y `evaluar` generan el reporte sin red.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
La persona corre, sobre el corpus:
```powershell
uv run oversaight extraer --all
uv run oversaight evaluar --run <run_id>
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ningún test pase sin
ejercitar el comportamiento y en que el evaluador no use la salida del sistema como referencia.

## Fuera de alcance

- Intervalos de confianza (bootstrap).
- Los factores (D04) y las alertas (D12).
- Umbrales de aprobación (D02, D03).
- Ampliar el ground truth con más informes.
- Tocar `oversaight-exp score`.
