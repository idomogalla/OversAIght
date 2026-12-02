# D07f · Correcciones de la revisión de D0o, D07 y D07e

- **Archivos:**
  - `backend/src/oversaight/base/` (`__init__.py`, `escribir.py`, `README.md`), `lotes.py`, `cli.py`,
    `registro.py` y `deploy/preparar_catalogo.py`;
  - `backend/src/oversaight/ratios/derivados.py` y `revision/acciones.py` (período de los derivados);
  - `frontend/app.py`, `frontend/componentes/estado.py` y `frontend/paginas/ficha_emisor.py`;
  - `Dockerfile`, `compose.yaml` y `deploy/desplegar.sh` (el commit en la imagen);
  - `config/sistema/secciones.yaml` (regla del glosario de FIX);
  - tests unitarios y de funcionamiento;
  - `deploy/README.md`, `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `docs/metricas.md` y `docs/router.md`.
- **Depende de:** D0o, D07 y D07e (el código ya está en `main`, PR #40).
- **Va después de:** 09b-D07e.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

La revisión de código del 2026-12-02 sobre lo mergeado de D0o, D07 y D07e encontró huecos. Esta spec los cierra
antes de la carga inicial (09e), para que la base que se arma una sola vez salga con el código corregido:
- **Recarga de corridas (rompe).** `cargar --run` de una corrida de `completar` sobre una base que no la tiene (la
  del servidor) la carga como si fuera de `extraer`. El único control es buscar el `run_id` en `ejecucion`
  (`escribir.py:448-453`). Así se pierden las versiones `llm`, los `null_confirmado`, el `propuesta_id` y el motivo
  `llm`. Además, recargar una corrida ya superada vuelve atrás `catalogo.extraccion_id` y deshace lo completado y
  la resolución del informe (`escribir.py:371-394,433-438`).
- **Trazabilidad.** Si `extraer` o `descargar` se cortan, `ejecucion.fin` queda `NULL` (`cli.py:94,163`), y
  `commit_git` es `NULL` en Docker porque la imagen no trae `.git`.
- **Calculadora.** El derivado toma el período del primer operando con valor (`derivados.py:221-224`). Si se
  corrige solo el período de otro operando, no se agrega la versión `calculo` y el derivado queda con el cierre
  viejo.
- **Interfaz.**
  - Desde la web no se puede cambiar de opinión sobre un dato revisado: sale de la bandeja y la ficha es de solo
    lectura.
  - La ficha no muestra la historia de los factores.
  - `MigracionError`, una base bloqueada o un `despliegue.json` corrupto rompen la barra lateral con un traceback.
- **Copia antes de migrar.**
  - Si falla algo después de copiar, queda `oversaight.sqlite.copia-*`.
  - Con dos migraciones pendientes en dos llamadas (`preparar_catalogo.py`), se conserva la copia intermedia y se
    pierde la de antes de la primera.

Resultado esperado a primera vista:
- subir una corrida de `completar` a otra base falla con un mensaje claro;
- toda ejecución tiene `fin` y `commit_git`, también en el servidor;
- corregir el cierre de cualquier operando recalcula el derivado;
- desde la ficha se puede revisar de nuevo un dato.

## Revisión previa

Qué consultar:
- `escribir._escribir`, `_abrir`, `_versiones` y `_comprobar_reglas`;
- `lotes._cargar` y `registro.commit` (el `run_id` lleva el comando: `registro.py:125`);
- `ratios.derivados._construir_derivado` y `deriva_de`, y `acciones._recalcular`;
- `base.migrar` y `_respaldar`;
- `frontend/app.py` (`_barra_lateral`, `_despliegue`).

Puntos de partida:
1. **Corrida que no es de `extraer`.** Se rechaza por su `run_id` (o por `meta.json`) aunque la base no la tenga.
   Subir el trabajo del LLM a otra base es copiar el archivo SQLite entero (09e), no `cargar --run`.
2. **Recargar.**
   - Si la corrida es la extracción vigente y nada cambió, no hace nada.
   - Si ya no es la vigente, da error: la única forma de volver atrás es reextraer.
   - Hay que decidir si, siendo la vigente, se puede recargar con predicciones distintas. Propuesta: no, error.
3. **Commit en la imagen.** Variable `OVERSAIGHT_COMMIT`, que `desplegar.sh` pasa como *build arg*.
   `registro.commit()` la lee antes que `git`.
4. **Período de los derivados** (respondida, 2026-12-02: no se calcula, pero se avisa). Si los operandos tienen
   distinto `fecha_cierre`, `meses` o `tipo_periodo`, el derivado no se calcula: un ratio que mezcla, por ejemplo,
   EBITDA de 12 meses a dic-2023 con ventas de 6 meses a jun-2023 es un número inventado.
   - La ficha del emisor y cada operando en la bandeja muestran un aviso: «margen_ebitda sin calcular: ebitda (12
     meses a dic-2023) y ventas (6 meses a jun-2023) tienen períodos distintos».
   - El aviso se calcula al leer, comparando los operandos vigentes de cada fórmula: sin motivo nuevo ni migración.
   - Si el derivado ya existía, recibe una versión `calculo` con `valor` `NULL`, y el aviso explica por qué.
   - Cuando una corrección deja iguales los períodos, el derivado se calcula (versión `calculo`) y el aviso
     desaparece.
5. **Lo que queda abierto** (`docs/abierto.md`): un dato del LLM que ya no se propone no se retira; `leer.hechos`
   no filtra el holdout; el gate y la vigilancia consultan tablas borradas (autonomía desactivada).

## Cambios

1. `escribir.py` y `lotes.py`: rechazar una corrida que no es de `extraer` y la recarga de una extracción que ya
   no es la vigente; una recarga idéntica de la vigente no escribe nada. Corregir `base/README.md:136-155`.
2. `cli.py`: `fin` de la ejecución en un `finally` en `extraer` y `descargar`. `registro.commit()` lee
   `OVERSAIGHT_COMMIT`, que llega por `Dockerfile`, `compose.yaml` (build arg) y `desplegar.sh`.
3. `ratios/derivados.py`: período único entre operandos, sin el `_primero` del período; con períodos distintos no
   hay derivado (o recibe una versión `calculo` sin valor, si ya existía). Una consulta de `revision/` lista los
   derivados sin calcular por período, y la ficha y la bandeja muestran el aviso de la revisión previa (punto 4).
4. `frontend/paginas/ficha_emisor.py`: un botón «Revisar de nuevo» que usa `guardar_revision` (otra versión
   `revision`) y la historia de los factores.
5. `frontend/app.py` y `componentes/estado.py`: `MigracionError`, `sqlite3.OperationalError` y un JSON inválido
   se muestran como mensaje.
6. `base.migrar`:
   - el temporal se borra ante cualquier error de `_respaldar`;
   - en una llamada con varias pendientes, la copia es la de antes de la primera;
   - `preparar_catalogo.py` migra en una sola llamada cuando el catálogo ya existe.
7. Un test de `completar` con dos lecturas iguales de las reglas, en el que el LLM cambia la clave de una sola. Si
   falla con «reextraé», se corrige `_comprobar_reglas`.
8. `secciones.yaml`: las reglas de rótulo del glosario de FIX (`rating watch` y la de categorías) solo dentro del
   anexo del dictamen.
9. Documentos al día:
   - `deploy/README.md` §5: reextraer crea UUID nuevos y las revisiones se hacen de nuevo;
   - `ARCHITECTURE.md:154`: sin la re-auditoría;
   - `docs/metricas.md` y `docs/router.md`: sin `pendiente`, `decision`, `muestra_null` ni el acuerdo entre
     revisores;
   - `DISTANCIA.md:65`.

## Criterios de aceptación

1. `cargar --run` de una corrida de `completar` en una base vacía de corridas falla y no escribe nada.
2. Recargar la extracción vigente sin cambios no agrega versiones. Recargar una extracción superada falla y deja
   intactos `catalogo.extraccion_id`, las versiones `llm` y la resolución del informe.
3. Una ejecución de `extraer` cortada con una excepción queda con `fin`. Con `OVERSAIGHT_COMMIT` definida y sin
   `.git`, `commit_git` es ese valor.
4. Con operandos de períodos distintos no hay derivado con valor, y la ficha y la bandeja muestran el aviso con
   los dos períodos. Corregir el `fecha_cierre` de cualquier operando hasta que coincidan inserta la versión
   `calculo` y el aviso desaparece.
5. Funcionamiento: desde la ficha, un dato revisado se revisa de nuevo (otra versión `revision`) y la historia de
   un factor se ve.
6. La barra lateral muestra un mensaje, sin traceback, con una migración que aborta, una base bloqueada y un
   `despliegue.json` inválido.
7. Con un error inyectado después de la copia no queda ningún `*.copia-*`. Con las migraciones 16 y 17 pendientes,
   queda `antes-v15`.
8. `completar` sobre dos lecturas iguales de las reglas en las que el LLM cambia una sola termina sin pedir
   reextraer.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna recarga haga
retroceder lo vigente y en que ninguna escritura de la base sea un `UPDATE` sobre las tablas versionadas.

## Fuera de alcance

- Retirar datos del LLM que un `completar` posterior ya no propone (`docs/abierto.md`).
- Reactivar la autonomía, el gate o la vigilancia.
- Las dos bases, el respaldo diario y el deploy fallido (09d), y la carga inicial (09e).
