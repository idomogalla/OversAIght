# D07g · Calculadora, interfaz y trazabilidad de las corridas

- **Archivos:** `backend/src/oversaight/base/__init__.py`, `cli.py`, `registro.py`, `ratios/derivados.py`,
  `revision/acciones.py`, `deploy/preparar_catalogo.py`, las páginas y componentes de la interfaz,
  `Dockerfile`, `compose.yaml`, `deploy/desplegar.sh`, `config/sistema/secciones.yaml`, tests, `deploy/README.md`,
  `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `docs/metricas.md` y `docs/router.md`.
- **Depende de:** D0o, D07, D07e y D07f.
- **Va después de:** 09c-D07f.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Antes de la carga inicial (09e), corregir estos hallazgos de la revisión de D0o, D07 y D07e.
- **Trazabilidad.** Si `extraer` o `descargar` se cortan, `ejecucion.fin` queda `NULL` (`cli.py:94,163`), y
  `commit_git` es `NULL` en Docker porque la imagen no trae `.git`. En `monitorear` se registra el inicio
  al guardar el resultado, después de la detección y el análisis. Una falla anterior deja la corrida sin fila.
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
- toda ejecución tiene `fin` y `commit_git`, también en el servidor;
- corregir el cierre de cualquier operando recalcula el derivado;
- desde la ficha se puede revisar de nuevo un dato.

## Revisión previa

Qué consultar:
- `cli.py` y `registro.commit`.
- `ratios.derivados._construir_derivado` y `deriva_de`, y `acciones._recalcular`;
- `base.migrar` y `_respaldar`;
- `frontend/app.py` (`_barra_lateral`, `_despliegue`).

Puntos de partida:
1. **Commit en la imagen.** Variable `OVERSAIGHT_COMMIT`, que `desplegar.sh` pasa como *build arg*.
   `registro.commit()` la lee antes que `git`.
2. **Período de los derivados** (respondida, 2026-12-02: no se calcula, pero se avisa). Si los operandos tienen
   distinto `fecha_cierre`, `meses` o `tipo_periodo`, el derivado no se calcula: un ratio que mezcla, por ejemplo,
   EBITDA de 12 meses a dic-2023 con ventas de 6 meses a jun-2023 es un número inventado.
   - La ficha del emisor y cada operando en la bandeja muestran un aviso: «margen_ebitda sin calcular: ebitda (12
     meses a dic-2023) y ventas (6 meses a jun-2023) tienen períodos distintos».
   - El aviso se calcula al leer, comparando los operandos vigentes de cada fórmula: sin motivo nuevo ni migración.
   - Si el derivado ya existía, recibe una versión `calculo` con `valor` `NULL`, y el aviso explica por qué.
   - Cuando una corrección deja iguales los períodos, el derivado se calcula (versión `calculo`) y el aviso
     desaparece.

## Cambios

1. `cli.py`: registrar el inicio de `monitorear` antes de la detección y el fin al salir. Registrar el
   `fin` en un `finally` en `extraer` y `descargar`. `registro.commit()` lee
   `OVERSAIGHT_COMMIT`, que llega por `Dockerfile`, `compose.yaml` (build arg) y `desplegar.sh`.
2. `ratios/derivados.py`: período único entre operandos, sin el `_primero` del período; con períodos distintos no
   hay derivado (o recibe una versión `calculo` sin valor, si ya existía). Una consulta de `revision/` lista los
   derivados sin calcular por período, y la ficha y la bandeja muestran el aviso de la revisión previa (punto 2).
3. `frontend/paginas/ficha_emisor.py`: un botón «Revisar de nuevo» que usa `guardar_revision` (otra versión
   `revision`) y la historia de los factores.
4. `frontend/app.py` y `componentes/estado.py`: `MigracionError`, `sqlite3.OperationalError` y un JSON inválido
   se muestran como mensaje.
5. `base.migrar`:
   - el temporal se borra ante cualquier error de `_respaldar`;
   - en una llamada con varias pendientes, la copia es la de antes de la primera;
   - `preparar_catalogo.py` migra en una sola llamada cuando el catálogo ya existe.
6. `secciones.yaml`: las reglas de rótulo del glosario de FIX (`rating watch` y la de categorías) solo dentro del
   anexo del dictamen.
7. Documentos al día:
   - `ARCHITECTURE.md:154`: sin la re-auditoría;
   - `docs/metricas.md` y `docs/router.md`: sin `pendiente`, `decision`, `muestra_null` ni el acuerdo entre
     revisores;
   - `DISTANCIA.md:65`.

## Criterios de aceptación

1. Una ejecución de `extraer` o `monitorear` cortada con una excepción queda con inicio y fin.
   Con `OVERSAIGHT_COMMIT` definida y sin `.git`, `commit_git` es ese valor.
2. Con operandos de períodos distintos no hay derivado con valor, y la ficha y la bandeja muestran el aviso con
   los dos períodos. Corregir el `fecha_cierre` de cualquier operando hasta que coincidan inserta la versión
   `calculo` y el aviso desaparece.
3. Funcionamiento: desde la ficha, un dato revisado se revisa de nuevo (otra versión `revision`) y la historia de
   un factor se ve.
4. La barra lateral muestra un mensaje, sin traceback, con una migración que aborta, una base bloqueada y un
   `despliegue.json` inválido.
5. Con un error inyectado después de la copia no queda ningún `*.copia-*`. Con las migraciones 16 y 17 pendientes,
   queda `antes-v15`.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con el checklist de `specs/README.md`, incluida la trazabilidad de las corridas y las copias.

## Fuera de alcance

- Reactivar la autonomía, el gate o la vigilancia.
- Las dos bases, el respaldo diario y el deploy fallido (09d), y la carga inicial (09e).
