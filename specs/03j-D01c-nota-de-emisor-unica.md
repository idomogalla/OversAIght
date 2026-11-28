# D01c · Nota de emisor única: la tabla gana, «desde» a pendiente, «ME» y unicidad

- **Archivos** (paquete `backend/src/oversaight/`):
  - `extraccion/notas.py`: la tabla gana sobre el texto y se detecta la frase «a X desde Y»;
  - `extraccion/ubicar.py`: no se ubican tablas en el glosario;
  - `seccionado.py` (capa 2, *desvío*: no estaba en la lista): la sección de cada ítem, que sale de
    `base/fragmentos.py` para que la usen los fragmentos y la extracción sin duplicarla;
  - `extraccion/crudos.py` y `extraccion/construir.py`: las señales nuevas de la nota;
  - `base/claves.py`: la clave de una nota de emisor sin el texto del instrumento;
  - `config/sistema/perfiles/MOODYS_LOCAL_AR.yaml`: «ME» como moneda extranjera;
  - tests unitarios (`backend/tests/unitarios/test_reglas.py`, `test_base.py`) y de funcionamiento;
  - `SPECS.md` («Sistema: reglas de extracción») y `ARCHITECTURE.md` si cambia una responsabilidad;
  - avisos en D01b y en 03i.
- **Depende de:** D01 (reglas y perfiles), D07a (base, claves y `clave_repetida`).
- **Va después de:** 03i. Va **fuera de orden**, por decisión de la persona (2026-11-28): puede empezar con 03f y
  03i pendientes y no las bloquea. La pidió el monitoreo (03i), que dio una alerta falsa por una nota mal leída.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que cada informe tenga **una sola nota vigente de emisor por tipo (largo o corto plazo) y alcance de moneda**, o
ninguna vigente si las reglas no pueden saber cuál es: en ese caso, las candidatas van a `pendiente` con su
señal, para que las revise el LLM de D01b o una persona. Una nota de emisor mal leída no puede entrar al registro
final, porque el monitoreo la compara entre informes y dispara alertas con ella.

Resultado esperado a primera vista: en `30646167775-METALFOR-FIX-20250416`, la nota vigente de emisor de largo
plazo es BBB(arg) (página 1). La A(arg) de la página 12 («bajó a Categoría "BBB (arg)" desde "A(arg)"») ya no
entra como vigente. Monitorear `30646167775-METALFOR-FIX-20250611` da `sin_cambio` y no una alerta.

## Revisión previa

El caso que la originó: el monitoreo comparó BBB(arg) del informe nuevo contra la A(arg) que las reglas leyeron
de la frase del dictamen del anterior. Las dos notas del anterior tenían distinto texto de instrumento («Emisor
de Largo Plazo» y «emisor de largo plazo»), así que la clave natural era distinta y `clave_repetida` no las
frenó.

Medición de la sesión del 2026-11-28, solo sobre `dev`:
- 154 de los 1215 informes con nota de emisor de largo plazo vigente tienen dos notas distintas del mismo alcance.
- Contando también lo pendiente, hay 280 informes con conflicto en FIX y 105 en Moody's.
- Elegir la nota de la página 1 resuelve 180 de los de FIX y 45 de los de Moody's. El resto sigue en conflicto en
  la página 1, o no tiene nota ahí.

Patrones de una muestra de 10 conflictos en la página 1:
1. **«a X desde Y»:** la nota anterior se lee como otra vigente (CENTRAL y CEL de FIX, CENTRALTERMICA y PROFERTIL
   de Moody's). En CEL, además, la acción salió `affirmed` en una baja.
2. **«ME» leído como local** (Moody's: CGC y METROGAS). Hoy el alcance sale del patrón de instrumento del perfil.
   En Moody's, «emisor … moneda extranjera» da `foreign` y cualquier otro rótulo con «emisor» da `local`. En FIX,
   el patrón no fija alcance y todas las notas quedan `unspecified`.
3. **Notas que no son del emisor:** accionistas calificados (OLEODUCTOS), la calificación stand-alone (FUHRMANN)
   o un párrafo sobre otra empresa del grupo (SPECIAL).
4. **La nota de otro instrumento asignada al emisor** (REDSURCOS 2023-07-12, página 1). La frase dice «confirmó la
   calificación de Emisor de Largo Plazo… en A-(arg)… y asignó en la misma categoría, A(arg)… a las ONs Serie
   XI», y las reglas le asignaron la A(arg) al emisor. No es un error de la regex: el PDF se contradice, y su tabla
   da A-(arg). En el mismo informe, la nota A(arg) de emisor de corto plazo (página 15, `nota_fuera_de_escala`)
   tampoco es un error de la regex, que lee bien «A2(arg)». Sale de la línea siguiente, el glosario «Categoría
   A(arg): "A" nacional implica…», que quedó asignada al instrumento del ítem anterior («Emisor de Corto Plazo»).
   Es el patrón 5. La tabla de la página 1 da A2(arg), así que con la decisión 1 se resuelve.
5. **Definiciones de la escala leídas como nota** (AESARGENTINA 2025-09-22, página 12: «Categoría AA(arg): "AA"
   nacional implica…», del glosario).

En FIX, las cinco de la muestra ya estaban en `pendiente`, porque el texto del instrumento era igual. En Moody's,
las cinco estaban en el registro final.

Decisiones de la persona (2026-11-28, ya respondidas):
1. **La tabla gana:** si una tabla de calificaciones da una nota de emisor de un tipo y alcance, las notas del
   texto de ese mismo tipo y alcance no entran como vigentes.
2. **«desde» no lo resuelven las reglas:** una nota de emisor leída de una frase «a X desde Y» (o «desde Y» cerca
   de la nota) va a `pendiente` con la señal `nota_con_desde` y su cita. Qué nota es la vigente, cuál la anterior
   y qué acción hubo lo propone el LLM de D01b, y queda pendiente hasta que lo apruebe el router o una persona.
3. **«ME» es moneda extranjera** en el perfil de Moody's, igual que «moneda extranjera».
4. **Unicidad:** una nota de emisor por informe, tipo y alcance. La clave natural de una nota de emisor es
   `nota|tipo|alcance`, sin el texto del instrumento. Si quedan dos con contenido distinto, **las dos** van a
   `pendiente` con `clave_repetida` (el mecanismo de D07a). Las notas de instrumentos (obligaciones negociables,
   acciones) siguen con su clave de hoy: cada serie tiene la suya.
5. **Solo notas del emisor, y lo semántico lo decide el LLM:** las notas de otro (accionistas, stand-alone, otra
   empresa del grupo, otro instrumento en la misma frase) no son variables del informe. Reconocerlas en el texto
   pide entender la frase, así que **las reglas no lo intentan**. Si hay tabla, la decisión 1 las descarta; si
   no, quedan en conflicto con la nota del emisor y, por la decisión 4, van las dos a `pendiente`, donde las
   revisa el LLM de D01b.
6. **FIX queda `unspecified`:** su escala `(arg)` es nacional y el informe no dice moneda, así que el alcance
   que no figura no se inventa.
7. **Las definiciones de la escala no dan notas.** Es una regla estructural, no semántica: una definición nunca
   trae la nota del emisor, y dejarla al LLM mandaría a `pendiente` notas buenas por conflictos con las
   definiciones. Las definiciones están en dos lugares (medido en `dev` el 2026-11-28, contando lo pendiente):
   - **FIX:** dentro del dictamen («Anexo IV. Dictamen de Calificación», categoría `calificaciones`, **no**
     `metodologia_glosario`), como párrafos con rótulo en negrita «Categoría A(arg): "A" nacional implica…». Dan
     1054 de las 7150 notas de FIX. No se puede saltear el dictamen entero, porque trae la acción real («confirmó
     en la Categoría A-(arg)…»).
   - **Moody's:** en la sección «Definición de las calificaciones asignadas», que ya es `metodologia_glosario`, con
     párrafos como «→ BBB.ar: Emisores o emisiones calificados en BBB.ar…». Dan 1187 de las 4096 notas de Moody's,
     casi todas de instrumentos (10 de emisor).

   La regla tiene dos partes: no se leen notas en ítems de una sección `metodologia_glosario`, y no se lee una nota
   en un párrafo que **empieza** con la nota seguida de dos puntos, con o sin «Categoría» o «→» antes («Categoría
   A(arg):», «→ BBB.ar:»), que es la forma de una definición.
8. **El glosario no es fuente de ninguna variable** (pedido de la persona, 2026-11-28): ni notas, ni métricas, ni
   factores. Solo `metodologia_glosario`, **no** `administrativo`: en Moody's, la caja de la portada con la tabla de
   notas es `administrativo` (D07d) y es la fuente principal de la nota. En métricas el impacto es chico: 80 de
   131490 datos de `dev` están en páginas cuyo texto es solo glosario (por ejemplo, CTBARRAGAN-FIX-20220510,
   página 8, «Flujo de Caja Operativo (FCO)»). Hay que revisarlos en la revisión previa: puede ser una tabla real
   al lado del glosario o una tabla de definiciones. Para factores lo aplica D04 (aviso).

Resuelto en la implementación: la extracción corre antes de armar los fragmentos, y `extraccion` (capa 3) no
puede importar `base` (capa 5). La asignación de sección de cada ítem pasa de `base/fragmentos.py` a
`seccionado.py` (capa 2), que usan los dos. Los tests de los fragmentos pasan sin cambios. Una tabla toma la
sección del último ítem anterior en orden de lectura. Con eso, las 80 métricas de las «páginas de glosario» se
conservan: en CTBARRAGAN-FIX-20220510, página 8, la tabla es la continuación del resumen financiero y está antes
del título «Anexo II. Glosario».

Respondidas:
- El glosario no da notas (decisión 7).
- La tabla `decision` tiene 0 filas (2026-11-28), así que cambiar la clave de las notas de emisor no deja
  ninguna decisión huérfana. Se vuelve a consultar antes de reprocesar.
- `unspecified` lo usa solo FIX, en el 100% de sus notas de emisor (1419 en `dev`). Moody's siempre dice `local`
  o `foreign`, y ningún informe mezcla `unspecified` y `local`. Queda `unspecified` (decisión 6).
- «A2(arg)» no se lee mal: la A(arg) de la página 15 de REDSURCOS sale del glosario (patrón 4).

## Cambios

1. **La tabla gana** (`extraccion/notas.py`, `leer`): después de leer tablas y texto, una nota de emisor del texto
   se descarta si una tabla dio una de su mismo tipo y alcance. Las de instrumentos no cambian.
2. **«desde»** (`extraccion/notas.py` y `construir.py`): si la nota de emisor sale de un texto con «desde» seguido
   de otra nota de la escala, queda con `revision.estado = pendiente` y la señal `nota_con_desde`. La nota que
   sigue a «desde» no se lee como otra nota vigente.
3. **«ME»** (`MOODYS_LOCAL_AR.yaml`): el patrón de emisor en moneda extranjera acepta también «ME» como palabra
   entera.
4. **Clave de emisor** (`base/claves.py`, `nota`): para `issuer_long_term` e `issuer_short_term`, la clave es
   tipo y alcance. Con eso, dos notas distintas del mismo tipo y alcance caen en `clave_repetida` y van las dos a
   `pendiente`.
5. **Definiciones y glosario** (`extraccion/notas.py`, `extraccion/ubicar.py`): no se leen notas en ítems cuya
   sección es `metodologia_glosario`, ni en tablas ni en texto, ni en un párrafo que empieza con «[Categoría | →]
   <nota>:». Tampoco se ubican tablas de métricas en una sección `metodologia_glosario`, según lo que muestre la
   revisión de los 80 casos.
6. **Medición antes y después**, solo sobre `dev`, con una consulta de solo lectura corrida desde una carpeta
   temporal: informes con más de una nota de emisor vigente por tipo y alcance (tiene que dar 0), cuántas notas
   pasaron a pendiente por `nota_con_desde` y por `clave_repetida`, y el cambio en la lista de candidatos a
   downgrade del monitoreo.
7. **Documentación:**
   - `SPECS.md`: la nota de emisor y sus señales;
   - avisos en D01b (las notas con `nota_con_desde` son entrada del LLM), en 03i (con esto desaparecen las
     alertas falsas por notas dobles) y en D04 (los factores no se extraen del glosario);
   - si queda algo sin resolver, a «Abierto» de `docs/memoria.md`. Se borra la entrada de «dos notas de emisor
     con el mismo alcance».

## Criterios de aceptación

1. Un informe con la nota de emisor en una tabla y otra distinta del mismo tipo y alcance en el texto deja
   vigente solo la de la tabla.
2. «bajó la calificación … a BBB(arg) desde A(arg)», en un informe sin tabla de calificaciones, deja la nota con
   `revision.estado = pendiente` y la señal `nota_con_desde`. A(arg) no aparece como otra nota vigente.
3. En Moody's, «Calificación de emisor en ME» da `currency_scope = foreign`, y «Calificación de emisor en moneda
   local (ML)» sigue dando `local`.
4. Dos notas de emisor del mismo tipo y alcance con distinto texto de instrumento («Emisor de Largo Plazo» y
   «emisor de largo plazo») y distinta nota van **las dos** a `pendiente` con `clave_repetida`. Con la misma nota
   queda una sola en el registro final.
5. Las notas de dos series de obligaciones negociables con distinta nota siguen entrando las dos.
6. En un informe sin tabla de calificaciones, la nota del emisor y la de un accionista («YPF (calificada por FIX
   en 'AAA(arg)')»), leídas los dos como del emisor de largo plazo, van **las dos** a `pendiente` con
   `clave_repetida`. Ninguna entra al registro final.
7. Una tabla de métricas o una nota dentro de una sección `metodologia_glosario` no da métricas ni notas.
8. «Categoría A(arg): "A" nacional implica…», dentro del dictamen de FIX, y «→ BBB.ar: Emisores o emisiones
   calificados en BBB.ar…», en la sección de definiciones de Moody's, no dan ninguna nota. En el mismo dictamen,
   «confirmó en la Categoría A-(arg) a la calificación de Emisor de Largo Plazo» sí la da, y la A2(arg) de la
   tabla de la página 1 sigue siendo la nota de emisor de corto plazo.
9. Funcionamiento: sobre la fixture, `extraer` y `cargar` dejan a lo sumo una nota de emisor vigente por informe,
   tipo y alcance.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna nota de emisor
dudosa entre al registro final y en que las notas de instrumentos no cambien.

La persona corre (reprocesa la base):
```powershell
uv run oversaight extraer --all --force
uv run oversaight monitorear --doc 30646167775-METALFOR-FIX-20250611
```
El agente corre la medición del cambio 5 y muestra su salida. El monitoreo de METALFOR tiene que dar `sin_cambio`.

## Fuera de alcance

- Que un LLM resuelva las notas con `nota_con_desde` o las de terceros (D01b).
- Las tablas de historia leídas como vigentes en notas de instrumentos (BOLDT, página 17: está en «Abierto»).
- Cambiar el monitoreo.
