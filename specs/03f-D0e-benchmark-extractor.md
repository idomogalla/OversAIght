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
- **Lo pedido es estándar:** la misma lista de «Qué se mide» para todos los informes. Un informe difiere solo en lo
  que publica, nunca en lo que se le pide (ver «Lo pedido es estándar», abajo).

Resultado esperado a primera vista: `oversaight evaluar --run <run_id>` deja en `runs/<run_id>/evaluacion/` un
reporte Markdown con una fila por variable y los totales de `dev`, `test` y todos.

## Qué se mide

Todo lo que anota el ground truth (`backend/experimentos/GUIA_GROUND_TRUTH.md`, §1 a §5), salvo los eventos (§6, son
de las alertas). Esa guía es la definición de qué tiene que extraer el sistema: el benchmark no se recorta a lo que
el sistema extrae hoy. Lo que todavía no extrae se mide igual y sale con recall 0 (y precisión `null`, sin datos
extraídos), así la línea de base muestra la distancia al objetivo y D01b y D04 se miden con el mismo comando, sin
tocar el evaluador.

| Dato | Variables | Acierto si… |
|---|---|---|
| Montos (9) | `ventas`, `ebitda`, `resultado_neto`, `flujo_caja_operativo`, `flujo_fondos_libre`, `caja_inversiones`, `deuda_total`, `total_activos`, `patrimonio` | mismo indicador y período (cierre, meses, tipo), mismo valor y misma escala |
| Ratios en % (2) | `margen_ebitda`, `cfo_deuda` | mismo indicador y período, mismo valor |
| Ratios en veces (3) | `deuda_total_ebitda`, `deuda_neta_ebitda`, `ebitda_intereses` | mismo indicador y período, mismo valor |
| Atributo de celda (1) | `anualizado`, solo en períodos `PARCIAL` | sobre una celda acertada, el mismo valor que `gt_observaciones.csv` |
| Notas | una por instrumento calificado | mismo instrumento (tipo, nombre, moneda) y misma nota |
| Atributos de nota (5) | `perspectiva`, `rating_watch`, `accion`, `rating_anterior`, `perspectiva_anterior` | sobre una nota emparejada, el mismo valor que `gt_ratings.csv` tras el mapeo de valores |
| Datos del informe (4) | `issuer_name` (emisor), `agency` (calificadora), `report_date` (fecha), `report_type` (tipo de informe) | el valor coincide con `gt_informes.csv` tras normalizar (emisor sin mayúsculas ni acentos; fecha ISO). Un `null` es faltante |
| Factores (3 clases) | `factor_calificacion`, `condicion_suba`, `condicion_baja` (`gt_factores.csv`) | misma clase y la cita del sistema dentro de la `region` del factor anotado |
| Atributos de factor (2) | `categoria`, `polaridad` | sobre un factor emparejado, el mismo valor que `gt_factores.csv` tras el mapeo de valores |

Una **celda** es un indicador en un período (una casilla de la tabla del informe). El valor se compara dentro de la
precisión impresa, y la escala solo cuenta en los montos.

Un **atributo** (de celda, de nota o de factor) se puntúa solo sobre lo que ya se emparejó: un faltante de la nota
no cuenta otra vez como faltante de su perspectiva. Con valor en el ground truth, el sistema acierta, falla (error de
valor) o lo deja `null` (faltante); vacío en el ground truth y con valor en el sistema, es un valor inexistente (la
guía dice cuándo un atributo va vacío: perspectiva solo en notas de largo plazo, nota anterior solo si este informe
la menciona). El reporte da cada atributo aparte de su dato, para que un acierto de nota con perspectiva errada se
vea.

### Lo pedido es estándar

A cada informe se le pide lo mismo: la tabla de arriba. Lo que cambia entre informes es lo que el informe publica, y
eso lo dice el ground truth con filas, no con un recorte de lo pedido.
- **Lo que el informe no publica** no tiene fila en el ground truth, y lo que el sistema extraiga ahí es un error
  (celda o valor inexistente). Las reglas de cuándo va vacío un atributo son por tipo de dato, iguales para todos
  (perspectiva solo en notas de largo plazo; nota anterior solo si el informe la menciona), no por informe.
- **El alcance (`alcance_*` de `gt_informes.csv`)** se lee solo como `*` (anotado entero) o vacío (el informe no
  publica ese dato: hoy, `ALUAR-FIX-20221005` sin tabla financiera). Vacío no excluye: lo extraído ahí cuenta como
  inexistente. Una lista de ids o de objetos (un recorte por informe, que la guía permite) hace fallar a `evaluar`
  con un error que nombra el informe; hoy no hay ninguna en los 126.
- **Calificadora sin perfil:** un informe de una calificadora que el sistema no cubre (los 6 UNTREF) no entra al
  benchmark, por regla de calificadora y no por informe, y el reporte dice cuántos quedaron afuera.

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

Fuera de lo que mide: los eventos y las alertas (D12).

## Resultado

Por variable (los 14 indicadores, `anualizado`, las notas y cada atributo de nota, cada dato del informe, cada clase
de factor y cada atributo de factor) y con un total por grupo (montos, ratios en %, ratios en veces, notas,
atributos de nota, datos del informe, factores, atributos de factor):
1. **Encontrados bien (recall):** aciertos / datos anotados.
2. **Correctos (precisión):** aciertos / datos que el sistema extrajo.
3. **F1:** 2·P·R / (P+R). Un solo número por variable.
4. Lista de errores por tipo (faltante, valor, escala, período, celda inexistente, duplicado).

**Costos, por informe y por corrida**, leídos de `runs/<run_id>/eventos.jsonl`:
- duración (`duracion_ms`), disponible hoy;
- tokens y costo en USD de las llamadas al LLM: salen `null` mientras no haya LLM, y los llena D01b, que escribe
  tokens, costo y latencia en el registro. Un campo ausente es `null`, nunca cero.

**Partición:** la columna `split` del catálogo del sistema (`data/corpus/manifest.csv`), con la regla de
`docs/particion.md`. Cada informe anotado se encuentra en el catálogo por su `sha256`.
- `dev` = desarrollo (16 emisores, 80 informes anotados con los UNTREF) y `test` = benchmark (10 emisores, 46
  informes). El reporte da los números de `dev`, de `test` y de los dos juntos. `dev` es lo que se mira para ajustar;
  de `test` se mira solo el número, y no se usa para ajustar.
- **`holdout` no se mide:** `evaluar` no cuenta ningún informe `holdout`, aunque esté en la corrida o tenga ground
  truth, y no tiene opción para contarlos. La medición final tendrá su propia spec al cerrar el proyecto.
- No se calculan intervalos de confianza.

## Revisión previa

Sección del diseño: 10.1. Qué consultar en experimentos: `evaluation/dataset.py` y `evaluation/matching.py`
(`match_metrics`, `match_ratings`, `prf`), que se reescriben en el sistema sin importarlos.

Incongruencias y dudas de partida:
1. **Mapeo de valores.** El contrato del sistema y el ground truth nombran distinto lo mismo, y hay que fijar cada
   mapeo:
   - notas: `instrument_type` y `currency_scope` frente a `objeto` y `ambito_moneda` (`local`/`foreign` frente a
     `local`/`extranjera`);
   - acción: `assigned`, `affirmed`, `upgraded`, `downgraded`, `withdrawn`, `not_stated` frente a `ASIGNA`,
     `MANTIENE`, `SUBE`, `BAJA`, `INDETERMINADA`. ¿`not_stated` es `null` (faltante) o un valor? ¿Qué es
     `INDETERMINADA`?
   - factores: `kind` (`rating_driver`, `upgrade_trigger`, `downgrade_trigger`) frente a `clase`, y `polarity`
     (`positive`, `negative`, `mixed`) frente a `polaridad`.
2. **Los 126 alcanzan para D01b?** Contar cuántos `null` y cuántos datos pendientes caen dentro de esos 126 antes de
   confiar en la medición del respaldo LLM.
3. **Dónde está el manifiesto del sistema.** El sistema conserva `data/corpus/` (copia de los 126) y su catálogo
   tiene 2115 informes; confirmar que la columna `split` está en los 126 anotados.
4. **Quién lee el ground truth.** `test_quien_lee_el_ground_truth` hoy no permite ninguna carpeta del sistema:
   hay que permitir `evaluacion/` y nada más.
5. **Emparejar factores.** La regla de experimentos (`match_factors`: misma familia de clase y la cita contenida en
   la `region` con un umbral de 0,7 de palabras) se reescribe; hay que decidir si se conserva tal cual, para que el
   número de D04 sea comparable con EXP-003. Un informe con factores y todas sus `region` vacías hace fallar a la
   de experimentos («Abierto» en `docs/memoria.md`): el sistema lo rechaza con un error que nombra el informe.
6. **Categorías de factor.** D04 puede cambiar la taxonomía de factores por la de secciones. Si pasa, el mapeo de
   `categoria` cambia en D04, no acá.

Decisiones de la persona (ya tomadas):
1. Va como 03f, antes de D01b.
2. Solo extracción; las alertas se miden con D12.
3. Sin umbrales de aprobación: se mide la línea de base y los umbrales se fijan después sobre `dev`.
4. Métricas simples: recall, precisión y F1, costos y partición `dev`/`test`. Sin bootstrap.
5. Se mide todo lo que anota el ground truth salvo los eventos, también lo que el sistema todavía no extrae
   (atributos de nota, `anualizado`, factores), con la misma lista para todos los informes: el alcance no recorta
   (2026-11-28).
6. Partición híbrida (`docs/particion.md`, 2026-11-28): desarrollo y benchmark por emisor dentro del ground truth, y
   holdout por fecha (desde el 2026-05-01) y emisores nuevos, que `evaluar` nunca mide.

## Cambios

1. `backend/src/oversaight/evaluacion/` (módulos propios; ningún import de `oversaight_experimentos`):
   - `dataset.py`: lee los cinco CSV del ground truth, el alcance de cada informe (solo `*` o vacío) y el manifiesto
     con su `split`;
   - `matching.py`: empareja predicciones con anotaciones con la misma lista para todos los informes y cuenta
     aciertos y errores por tipo;
   - `score.py`: porcentajes, F1, costos y reporte Markdown.
2. CLI: `oversaight evaluar --run <run_id> [--split dev|test|all]` (`all` = `dev` + `test`, por defecto; el
   reporte trae igual los tres; `holdout` no es un valor válido). Escribe `runs/<run_id>/evaluacion/`. Sin red ni LLM.
3. Permitir `evaluacion/` en `test_quien_lee_el_ground_truth` (`backend/tests/test_repo_rules.py`).
4. Documentación: `ARCHITECTURE.md` (módulos), `SPECS.md` (comando y reglas de puntaje), `DISTANCIA.md` (fila de
   evaluación), `docs/memoria.md` (cerrar la duda «evaluador propio del sistema») y `AGENTS.md` (comando; el archivo
   no pasa de 100 líneas).
5. Línea de base: la persona corre `extraer` y `evaluar` con las reglas actuales y el resultado queda en la fila de
   `specs/CHANGELOG.md`.

## Criterios de aceptación

1. Una predicción idéntica al ground truth da 100 % de encontrados bien y de correctos en montos, ratios,
   `anualizado`, notas y sus atributos, datos del informe, factores y sus atributos.
2. Un valor correcto con otra escala es un error de escala; un valor distinto es un error de valor; el mismo valor en
   otro período (cierre, meses o tipo) es un error de período, uno solo.
3. Lo pedido es estándar: en un informe con alcance vacío, un dato extraído cuenta como inexistente; un alcance con
   lista de ids hace fallar a `evaluar` con el `doc_id`; un informe de una calificadora sin perfil no entra y se
   cuenta aparte.
4. Las celdas `NA` y `-` del ground truth no se puntúan.
5. Una celda duplicada o inexistente cuenta como error.
6. Un dato anotado que el sistema no extrajo es un error `faltante` y baja «encontrados bien».
7. Ningún módulo del sistema importa `oversaight_experimentos`, y solo `evaluacion/` menciona `ground_truth`.
8. F1 = 2·P·R / (P+R), comprobado a mano en una fixture (P = 0,5 y R = 1 da 0,667); sin datos, `null`.
9. Costos: con un `eventos.jsonl` de fixture que trae tokens y costo, el reporte los suma por informe y por corrida;
   sin esos campos salen `null`, no cero.
10. Partición: con un manifiesto de fixture con informes `dev`, `test` y `holdout` (todos con ground truth y en la
    corrida), el reporte da `dev` y `test` por separado, `--split dev` no cuenta los de `test`, y ningún número
    cuenta los de `holdout`.
11. Funcionamiento: `extraer` sobre la fixture y `evaluar` generan el reporte sin red.
12. Atributos: una nota acertada con otra perspectiva cuenta como acierto de nota y error de valor de `perspectiva`;
    una nota faltante no suma faltantes a sus atributos; un atributo vacío en el ground truth y con valor en el
    sistema es un valor inexistente.
13. Factores: una predicción sin factores da recall 0 y precisión `null` en factores, sin error; un factor con la
    cita dentro de la `region` y la misma clase es un acierto, y con otra clase, no.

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
- Los eventos y las alertas (D12).
- Extraer factores o atributos que el sistema no extrae: se miden, no se construyen.
- Umbrales de aprobación (D02, D03).
- Ampliar el ground truth con más informes.
- Tocar `oversaight-exp score`.
