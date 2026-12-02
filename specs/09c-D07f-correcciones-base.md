# D07f · Correcciones de la revisión de D0o, D07 y D07e

- **Archivos:** `base/escribir.py`, `base/leer.py`, `base/README.md`, la migración `0018`, `lotes.py`,
  `completado/informe.py`, `revision/acciones.py`, la ficha, tests y documentos de contrato.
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
- **Completado que paga antes de comprobar.** `completar` compara lo que leen hoy las reglas con lo que guardó
  `extraer` recién al escribir (`escribir._escribir`, desde `informe.cerrar`), cuando el LLM ya respondió y sus
  propuestas están en `propuesta_llm`. Como el deploy ya no reextrae, después de un cambio de reglas cada informe
  extraído antes paga el LLM y falla con «reextraé». Si el cambio mueve el fragmento, la huella cambia y al
  reextraer se paga otra vez.
- **La misma cifra dos veces tras completar.** Las reglas leen «Ventas 100» en dos tablas: B, con el cierre
  2023-12, aprobada; A, sin cierre, a revisión. El LLM completa el cierre de A y A queda igual a B. Las dos
  siguen vigentes: A en la bandeja como dato del LLM, B aprobada. Si una persona confirma A, `leer.hechos_de`
  devuelve la cifra dos veces, y el historial (D11) y las alertas (D12) la cuentan doble.
- **Lo que el LLM dejó de decir sigue vigente.** `escribir.guardar` agrega versiones a lo que ve, pero no retira
  lo que dejó de ver:
  - un dato que agregó el LLM y que un `completar` posterior ya no propone (cambió el fragmento, y con él la
    huella y la respuesta): queda vigente junto al nuevo;
  - una fila `null:<campo>` cuyo pedido pasó a verificado: quedan vigentes «no está» y el valor. En la carga
    inicial puede pasar: aun con el tope alto de 09e, un `llm_agotado` por falla del proveedor se vuelve a
    preguntar en la corrida siguiente;
  - `cargar --run` de una corrida ya cargada con predicciones distintas (lo cierra el punto 2).

Resultado esperado a primera vista:
- subir una corrida de `completar` a otra base falla con un mensaje claro;
- un dato que el LLM completa hasta quedar igual a otro sale de lo vigente solo, sin pasar por la bandeja;
- lo que el LLM ya no propone, o un «no está» que pasó a tener valor, sale de lo vigente solo;

## Revisión previa

Qué consultar:
- `escribir._escribir`, `_abrir`, `_versiones` y `_comprobar_reglas`;
- `completado/informe.preparar` y `cerrar`, y `completado/corrida._recorrer` (dónde se lanza el LLM);
- `lotes._cargar` (el `run_id` lleva el comando).

Puntos de partida:
1. **Corrida que no es de `extraer`.** Se rechaza por su `run_id` (o por `meta.json`) aunque la base no la tenga.
   Subir el trabajo del LLM a otra base es copiar el archivo SQLite entero (09e), no `cargar --run`.
2. **Recargar.**
   - Si la corrida es la extracción vigente y nada cambió, no hace nada.
   - Si ya no es la vigente, da error: la única forma de volver atrás es reextraer.
   - Hay que decidir si, siendo la vigente, se puede recargar con predicciones distintas. Propuesta: no, error.
     Si se permite, lo que la recarga ya no trae se retira como en el punto 3 (`sin_propuesta`).
3. **Retiro automático del repetido** (respondida, 2026-12-02). Si, después de `completar`, dos datos vigentes
   de la extracción tienen igual clave y contenido, la máquina retira uno sin pasar por la bandeja: es exacto, y
   la bandeja es para dudas.
   - Queda, en este orden: el que revisó una persona; la lectura de las reglas que el LLM no tocó; la primera
     posición.
   - El otro recibe una versión `ruteo` con `ruteo` `retirar`, motivo `repetido`, sin autor, y en `confianza`
     `igual_a` con el UUID del que queda. `decision` no se toca: es solo de la persona, que puede agregar una
     versión `revision` encima.
   - Las vistas `v_*_vigente` lo muestran con `estado` `retirado` (distinto de `descartado`, que es `no_esta` de
     una persona): no está en la bandeja ni en `leer.hechos`, y `leer.historia` lo muestra.
   - El que queda no recibe versión nueva.
   - Un `completar` posterior no lo vuelve a la bandeja mientras siga igual.
   - Necesita la migración 18: SQLite no cambia un `CHECK`, así que rehace `metrica`, `calificacion` y `factor`
     copiando sus filas, con sus índices, triggers de solo alta y vistas. Va antes de la carga inicial (09e).
   - **El mismo retiro, con motivo `sin_propuesta`** (2026-12-02), para lo que el LLM dejó de decir. Al
     completar, un dato de la extracción vigente que nació del LLM (ruta `<lista>+…` o `null:<campo>`), sin
     revisión de una persona, que esta escritura ya no trae, recibe la versión `retirar`. En `confianza` lleva
     `reemplazado_por` con el UUID del dato que lo reemplaza, si lo hay (el valor que encontró el LLM para un
     `null`).
   - Un pedido todavía sin respuesta vigente (tope de gasto, falla del proveedor, corrida cortada) no retira lo
     anterior: el retiro necesita que el pedido tenga respuesta con su huella de hoy.
   - Un dato de las reglas (`metrics[i]`) no se retira: si el LLM ya no lo completa, recibe una versión con lo
     que leen las reglas, como hoy.
4. **Lo que queda abierto** (`docs/abierto.md`): `leer.hechos` no filtra el holdout; el gate y la vigilancia
   consultan tablas borradas (autonomía desactivada).
5. La procedencia del nombre del emisor se guarda desde v18. Una corrección humana prevalece en futuras
   extracciones del mismo CUIT. La v17 no permite identificar retrospectivamente todos los nombres corregidos.

## Cambios

1. `escribir.py` y `lotes.py`: rechazar una corrida que no es de `extraer` y la recarga de una extracción que ya
   no es la vigente; una recarga idéntica de la vigente no escribe nada. Corregir `base/README.md:136-155`.
2. Un test de `completar` con dos lecturas iguales de las reglas, en el que el LLM cambia la clave de una sola. Si
   falla con «reextraé», se corrige `_comprobar_reglas`.
3. `completado/informe.preparar`: antes de armar los pedidos, la misma comparación de `_comprobar_reglas`
   contra la extracción vigente (lectura, sin abrir transacción). Si difiere, el informe falla con «reextraé»
   sin lanzar ninguna lectura. La comprobación dentro de la transacción de `escribir` se queda como red.
4. Retiro del repetido (punto 3 de la revisión previa):
   - migración `0018`: `ruteo` suma `retirar` y `motivo` suma `repetido` y `sin_propuesta` en las tres tablas
     versionadas; las vistas `v_*_vigente` dan `estado` `retirado`, y `v_bandeja` no lo lista;
   - `escribir.py`: al completar, entre los datos de igual clave y contenido elige cuál queda (orden del punto 3)
     y escribe la versión `retirar` del otro; y retira con `sin_propuesta` lo que nació del LLM y ya no viene,
     salvo que su pedido siga sin respuesta. Todo en la misma transacción;
   - `leer.historia` y la ficha muestran el retiro con el dato que quedó.
5. En la migración 18 conservar los nombres existentes y sumar la marca de corrección humana. Al corregir un
   nombre se actualiza la marca. Los escritores automáticos la respetan también con informes distintos del CUIT.
6. Actualizar `base/README.md` y `SPECS.md` para la migración, los retiros y la procedencia del nombre.

## Criterios de aceptación

1. `cargar --run` de una corrida de `completar` en una base vacía de corridas falla y no escribe nada.
2. Recargar la extracción vigente sin cambios no agrega versiones. Recargar una extracción superada falla y deja
   intactos `catalogo.extraccion_id`, las versiones `llm` y la resolución del informe.
3. `completar` sobre dos lecturas iguales de las reglas en las que el LLM cambia una sola termina sin pedir
   reextraer.
4. Con una extracción guardada y reglas que hoy leen otro valor, `completar` falla con «reextraé» sin llamar al
   LLM: ninguna lectura lanzada y ninguna fila nueva en `propuesta_llm`.
5. Las reglas leen la misma cifra en dos tablas, una sin cierre, y el LLM completa el cierre hasta dejarlas
    iguales: la lectura limpia sigue aprobada sin versión nueva, la otra queda `retirado` con `igual_a` del UUID
    de la primera, la bandeja no la lista y `leer.hechos_de` devuelve la cifra una vez. Un segundo `completar`
    igual no agrega versiones.
6. La migración 18 sobre una base en v17 con datos conserva todas las filas y sus versiones, y los triggers de
    solo alta siguen rechazando `UPDATE` y `DELETE`. La migración conserva los nombres de emisor; después de
    corregir uno, extraer otro informe del CUIT mantiene el nombre humano.
7. Un `completar` deja una fila `null:metrics.ebitda` (`llm_agotado`) y el siguiente encuentra el valor: la fila
    `null` queda `retirado` con `sin_propuesta` y `reemplazado_por` del dato nuevo, y `leer.hechos_de` devuelve
    solo el valor. Un dato que agregó el LLM y que el siguiente `completar` ya no propone queda `retirado`.
8. Un pedido sin respuesta en la corrida (cortada por el tope) no retira el dato anterior de ese pedido, y un dato
    del LLM que revisó una persona no se retira.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna recarga haga
retroceder lo vigente y en que ninguna escritura de la base sea un `UPDATE` sobre las tablas versionadas.
Ensayar la migración en testing. Para volver de v18 a v17 se restaura `<base>.antes-v17` siguiendo
el procedimiento de `deploy/README.md`, §8.

## Fuera de alcance

- Reactivar la autonomía, el gate o la vigilancia.
- Las dos bases, el respaldo diario y el deploy fallido (09d), y la carga inicial (09e).
