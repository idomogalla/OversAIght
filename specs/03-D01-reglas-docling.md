# D01 · Reglas sobre Docling: la parte determinística de la extracción

- **Archivos** (paquete `backend/src/oversaight/`; los nombres finales se fijan en la revisión previa):
  - `schema.py`: el contrato v0.3, con los mismos nombres de campo y las mismas reglas que el de experimentos.
    Se escribe de nuevo, ajustado a las reglas del paquete;
  - `catalog.py`, `numbers.py`, `perfiles.py`: solo lo que las reglas usan;
  - `extraccion/reglas.py` (o un paquete `extraccion/reglas/` si los topes de tamaño lo piden), con los tres pasos
    separados;
  - los perfiles del sistema, en su carpeta de configuración propia (la que definió D0b, por ejemplo
    `config/sistema/perfiles/`): variantes de diseño por calificadora, regex de campos fijos y alias de fila.
    `config/perfiles/` y `config/escalas.yaml` los lee experimentos y no se editan;
  - `cli.py`: el subcomando de extracción;
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`.
- **Depende de:** D0b (lectura del documento y registro de corrida).
- **Va después de:** 02-D0b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Extraer de las tablas y de los ítems de Docling todo lo que se pueda resolver con reglas, en tres pasos con su
propio test:
1. **Ubicar:** el perfil de la calificadora dice qué tablas y secciones mirar, por variante de diseño (portada,
   anexo, dictamen).
2. **Leer:** cada tabla como DataFrame. La fila se reconoce por los alias del catálogo y la columna por el patrón
   de período del encabezado de la celda, no por la posición en caracteres. Sale un registro crudo: rótulo,
   encabezado, literal, página, `bloque_ref` y `bbox`.
3. **Construir:** el registro crudo pasa al contrato v0.3. Ahí se convierten número, fecha, unidad y escala, y se
   comprueba la coherencia: un monto exige escala, un año móvil dura 12 meses y el símbolo de la nota pertenece a la
   escala vigente.

Cada valor sale con `metodo_extraccion = "regla"`, `bloque_ref` y `bbox`, y con evidencia literal. Lo que la regla no
encuentra queda `null` y se lista, por informe, como entrada de D01b. Si el paso 3 falla, el dato no se descarta ni
se corrige solo: el registro crudo queda con su error de validación, marcado como pendiente.

Resultado esperado a primera vista:
- métricas y notas en los informes con tabla financiera, incluidas las tablas de 1 o 2 períodos, la fila con título
  y períodos, Moody's con la tabla en la portada (2022–24) o en el Anexo I (2025–26), y las variantes de FIX;
- los informes UNTREF salen sin métricas, porque no tienen tabla financiera, y con sus notas.

## Revisión previa

Sección del diseño: 4.1. Qué consultar en experimentos: `baselines/deterministic.py` (B2 y B2b), `schema.py`,
`catalog.py`, `numbers.py`, `perfiles.py`, `ratings.py`, `config/perfiles/` y `config/escalas.yaml`.

Glosario:
- **Sistemas de los experimentos:**
  - B2: reglas escritas a mano sobre el texto de `pdftotext`;
  - B2b: las mismas reglas sobre un texto dibujado desde Docling;
  - B1: un pedido al LLM con el informe entero;
  - B1.5: lo mismo, con el PDF adjunto;
  - el agente: LLM con herramientas y validación.
- **Registro crudo:** lo que lee la regla antes de pasar por el contrato (rótulo, encabezado, literal, página,
  `bloque_ref` y `bbox`), junto con los hechos de la lectura que D02 usará como señales: qué alias coincidió, cuántos
  números tenía la celda y si se reconoció el período.
- **Registro final:** lo aprobado que se persiste (D07).

Lecciones de B2 y B2b. Las reglas se escribieron sobre 9 informes de 2 emisores y no generalizan: en EXP-003,
96,0–96,2% de precisión y 26,3–26,7% de recall en métricas.
- **Sin métricas:**
  - B2 extrae métricas en 64 de 126 informes y B2b en 65. Quedan 61 sin métricas con los dos: 32 FIX, 23 Moody's y
    los 6 UNTREF;
  - de los 61, 7 no tienen tabla en el ground truth (los 6 UNTREF y `ALUAR-FIX-20221005`);
  - la causa en FIX no está clasificada (ubicación, escala, columnas o encabezados): es lo primero que hay que
    mirar;
  - en Moody's falta el diseño con la tabla en la portada. B2 solo conoce «Anexo I: Información contable». La
    división por año sale de las corridas, no de una ficha: los Moody's sin métricas son 12 de 2022, 9 de 2023 y
    2 de 2024, y los que tienen métricas son de 2024 a 2026. Que la tabla esté en la portada en 2022–24 es una
    observación a confirmar.
- **Columnas:** B2 exige al menos 3 columnas de valores (no lee tablas de 1 o 2 períodos) y asigna las columnas por
  posición.
- **Notas:**
  - las regex exigen instrumento y nota en la misma línea, y Docling puede dejarlos en ítems separados;
  - con Docling, las notas de B2b bajan frente a B2 (EXP-002);
  - propuesta: buscar la nota en el ítem siguiente del mismo bloque.
- **Citas cortas:**
  - cuatro HOLCIM-ML de 2022–23 fallaron en B2 (con `pdftotext`; B2b no) porque el nombre de instrumento leído era
    un solo carácter ilegible, y `Evidence.quote` exige `min_length=3`;
  - hay que decidir qué cita lleva una calificación cuyo nombre de instrumento es corto o ilegible;
  - lo mismo para una celda cuyo rótulo es corto: ¿la fila entera, o el rótulo con el encabezado?
- **Evidencia:** en experimentos, ningún productor llena `metodo_extraccion`, `bloque_ref` ni `bbox`, y la cita de
  una celda es solo el rótulo de la fila.

Decisiones de la persona:
1. **Dos vocabularios de «objeto».** El ground truth usa `EMISOR_LP`, `INSTRUMENTO_DEUDA` y otros; los perfiles y
   las escalas usan `EMISOR_LP_ML`, `BONO_SOCIAL`, `BONO_VERDE`. ¿Cuál usa el sistema y dónde se traduce?
2. **Dónde vive lo que no se pudo construir** mientras no existen staging (D05) ni base (D07). Propuesta: en la
   salida de la corrida (`runs/<run_id>/`), como lista de registros crudos con su error, que D05 leerá.
3. **Alias en el catálogo o en el perfil.** El perfil suma solo los que no estén en el catálogo, y un alias nuevo
   es una decisión humana.
4. **Plantillas Pydantic de Docling.** Verificar en la documentación de la versión fijada si Docling ofrece
   extracción con plantillas Pydantic. Si la ofrece, se evalúa como alternativa dentro de D01, no como otra
   configuración de la ingesta.
5. **Medición opcional (EXP-004).** ¿Se mide D01 sobre el corpus? Si se mide, se ajusta solo con `dev` y se congela
   antes de mirar `test`. La comparación con B2 y B2b es diagnóstico, no objetivo. No se cambian reglas mirando las
   cifras del otro sistema.
6. **Formato de salida.** ¿La salida por informe es un JSON del contrato v0.3 en una carpeta de corrida con el
   formato que lee `oversaight-exp score`? Leer archivos no es importar, así que la medición queda posible sin
   escribir otro evaluador. Si no, medir pide otra spec.
7. **Resumen y anexo.** Cuando un informe tiene las dos tablas, ¿D01 lee las dos? D02 necesita eso para la señal
   `coincide_resumen_y_anexo`. Si no se leen, esa señal queda fuera.

## Cambios

1. Contrato v0.3 en el paquete nuevo, con los mismos nombres y las mismas validaciones que el de experimentos.
   `metodo_extraccion`, `bloque_ref` y `bbox` siguen siendo opcionales en el contrato; las reglas los llenan
   siempre.
2. `catalog.py`, `numbers.py` y `perfiles.py`: lo mínimo que usan las reglas.
3. Perfiles YAML:
   - por calificadora, una lista ordenada de variantes de diseño. Cada variante dice dónde está la tabla (título o
     sección), cómo se leen los períodos, las regex de nota, perspectiva, acción, fecha, emisor e instrumento, y
     los alias de fila que no estén en el catálogo;
   - las variantes se prueban en orden. Se agrega una cuando una corrida muestra un diseño que ninguna cubre, no por
     anticipado.
4. Reglas en tres pasos (ubicar, leer, construir), cada uno en funciones cortas. Las regex viven en el perfil, no en
   el código.
5. Salida de la corrida, por informe:
   - la extracción en contrato v0.3;
   - la lista de campos del catálogo que quedaron `null`, con el fragmento ubicado y su `bloque_ref`;
   - los registros crudos que no pasaron el contrato, con su error.

   Todo queda en el registro de corrida.
6. CLI: un subcomando que extrae sobre los informes ya ingeridos. El nombre se fija en la revisión previa.

## Criterios de aceptación

1. **Ubicar:** con una fixture de cada variante de diseño (Moody's portada, Moody's Anexo I, FIX integral), se
   elige la variante correcta. Si ninguna aplica, el informe sale sin tabla ubicada y lo dice el log.
2. **Leer:**
   - la columna sale del encabezado de período de la celda;
   - una tabla de 1 período y una de 2 se leen;
   - una fila con título y períodos no pierde los períodos;
   - un rótulo partido en una celda de Docling coincide con su alias.
3. **Construir:**
   - un monto sin escala no construye y queda como registro crudo con su error;
   - un año móvil que no dura 12 meses tampoco;
   - una nota fuera de la escala vigente tampoco.
4. Cada valor construido lleva `metodo_extraccion="regla"`, `bloque_ref`, `bbox` y una cita que está literalmente
   en el ítem o en la celda citada.
5. Un campo que la regla no encuentra queda `null` y figura en la lista para D01b con su fragmento. Nunca aparece
   con un valor ni con una cita inventada.
6. Una nota con instrumento y nota en ítems separados del mismo bloque se extrae.
7. Agregar una variante en el YAML de una fixture de perfil cambia la ubicación sin tocar código.
8. Cada registro crudo trae los hechos de su lectura: qué alias coincidió (exacto o parcial), cuántos números
   tenía la celda y si el período se reconoció.
9. Funcionamiento: la extracción de punta a punta sobre las fixtures de D0b deja la salida, los `null` y el log.
   El informe sin tabla financiera sale sin métricas y sin error.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run oversaight <subcomando de extracción> --doc <doc_id>   # sobre artefactos ya ingeridos; lo corre el agente
```
Si se decidió la medición opcional, su ficha va a `reports/experimentos/`, con los comandos y la partición usada.

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna regla de un informe
concreto haya quedado en el código y en que las regex estén en los perfiles.

## Fuera de alcance

- El LLM. Lo que queda `null` lo trata D01b.
- Los factores cualitativos (D04).
- Señales y puntaje (D02).
- Persistir en una base (D07).
- Cambiar el ground truth.
