# Historial de las specs cerradas

Desvíos, decisiones y cifras de cada spec cerrada, tal como se anotaron al cerrarla. No se lee en «Parate»:
se consulta cuando una spec nombra a otra. El estado vive en [`CHANGELOG.md`](CHANGELOG.md).

## 01 · D00 · Congelar los experimentos y abrir el paquete del sistema

Cerrada el 2026-11-25.

Sources e índices de torch en `backend/experimentos/pyproject.toml`, no en la raíz (uv los rechaza en un proyecto sin esos extras); corregida D0b. La CLI ya era Typer: lista cerrada con `name=` (`cli.py:207`), `make_context` (`:327`) y ayudas `:220`/`:224`; `typer` en las dependencias de experimentos. Tres líneas partidas por E501 (`cli.py` ×2, `e1_ingesta.py`) con el mismo texto. Docstring de `test_ingesta_docling.py` con `--all-packages`. Código comentado: `ERA` de ruff, sin test propio. La imagen del sistema no copia el `pyproject.toml` de experimentos (uv no lo pide). `DISTANCIA.md:81` pasa a `oversaight-exp`. `ARCHITECTURE.md` sin el ejemplo `config/sistema/` (`test_docs.py` lo marcaría como ruta inexistente). Tope del CI (3 min) sin medir en CI: la suite de experimentos tarda ~2 min en local.

## 02 · D0b · Ingesta con Docling en el paquete nuevo

Cerrada el 2026-11-25.

Decisiones de la persona en la spec: carpeta por hash del PDF y de la config (con versión; D0c la pasa a `artifacts/ingesta/<doc_id>/<config_hash>/`), los 126 de experimentos no se reutilizan, furniture con su capa, OCR de zonas con disparo por página (`paginas_ocr`, no un booleano: corregida D02), siete informes falsos en `backend/tests/documentos_falsos.py`, CSV por tabla unida y `--force`. La unión no toca `docling.json`: los grupos van al manifest y `documento.tablas` arma la tabla (una continuación no repite encabezado). Regex de período propia: suma «31/12/23» y no toma «Margen 2023» (no medida contra la de experimentos). Sin test propio de `caracteres_por_pagina` (ningún criterio lo pide): lo cubrió ARCOR-ML-20221104 en Docker sin red (CPU) y con CUDA, las 6 páginas con OCR. Rutas permitidas: también las de `OVERSAIGHT_DATA_DIR`/`OVERSAIGHT_RUNS_DIR`. `documento.leer` solo acepta carpetas de `artifacts/sistema/ingesta/`. Sin `tiktoken`. Índices de torch duplicados en los dos pyproject (experimentos sin cambios); el lock solo cambió marcadores. `test_docs.py` comprueba `oversaight X` contra la CLI nueva. Corregidas D01 (carpeta de perfiles) y D04 (furniture).

## 02b · D0c · Experimentos en su propia carpeta: configuración y artefactos

Cerrada el 2026-11-25.

Excepción al congelamiento que decidió la persona: experimentos cambia solo `rutas.CONFIG`, `rutas.carpeta_artefactos()` y los textos que nombran esas rutas (dos de ellos, partidos por E501 con el mismo texto). Sus tests no cambian, y el `config_hash` sigue siendo `41803b8a…`. Decisiones de la persona: las fichas EXP-002 y EXP-003 pasan a la ruta nueva sin línea de aviso; `test_docs.py` suma un test con las rutas movidas, que también mira las fichas y `backend/experimentos/README.md`; los comentarios de dos YAML pasan a las rutas nuevas (el hash no los lee). ARCOR-ML-20221104 se reconvirtió en CPU para la última línea de la Verificación. Después del cierre, por pedido de la persona, el `doc_id` pasa por una lista blanca: letras, dígitos y `-` o `_` entre ellos, sin nombres reservados de Windows. Antes solo se rechazaban `..` y los separadores, y en Windows `DOC.` caía en la carpeta de `DOC`. El criterio 6 queda probado con los mismos casos en los dos sistemas. Corregidas D01 (`config/experimentos/perfiles/` y `escalas.yaml`) y D01b (`config/sistema/precios.yaml`, copia propia, en lugar de compartir el de experimentos).

## 02c · D0d · Corpus y ground truth de experimentos en su carpeta

Cerrada el 2026-11-25.

Sin archivo de spec: lo decidió la persona en la sesión de D01, para sumar ~1000 informes al catálogo del sistema sin cambiar lo que leen E1 ni `predict --split`. Excepción al congelamiento, como D0c: experimentos cambia solo sus rutas por defecto (`rutas.carpeta_pdf()`, `DEFAULTS["manifest"]`, `rutas_evaluacion`, scripts y tests) a `data/experimentos/corpus/` y `data/experimentos/ground_truth/`, y los textos que las nombran. El sistema conserva `data/corpus/` (hoy, copia de los 126). Sus tests no cambian.

## 03 · D01 · Reglas sobre Docling

Cerrada el 2026-11-26.

Decisiones de la persona durante la spec: solo FIX y Moody's (sale el perfil de UNTREF y sus escalas; las demás calificadoras se ingieren y salen con `extraction: null`); `doc_id` = `CUIT-EMISOR-CAL-AAAAMMDD` (script temporal sobre el manifest y `artifacts/ingesta/`, sin reconvertir); la medición se hizo sobre el catálogo del sistema (2115 informes), ajustando solo con `dev`, y contra el ground truth de los 126 como diagnóstico; **contrato del sistema 0.2, «todo entra»**: `period_raw`, período, escala, instrumento y emisor opcionales, y lo incompleto o incoherente entra con `revision.estado = "pendiente"` y sus `senales` (el criterio 3 cambió: ya no «no construye»); criterio 10 nuevo, `runs/<run_id>/observaciones.csv` como salida final de la corrida (columnas del ground truth más `periodo_original`, `estado_revision` y `senales`; sin `anualizado`, `obs_id`, `verificado_por` ni `notas`), en UTF-8 sin BOM y sin escapar celdas que empiezan con `=`, `+` o `-` (Excel); convención `ejercicio` de Moody's («Jun-2024» = 12 meses, marcada `periodo_por_convencion`, sin volver pendiente el dato); sin convención de «cierre en diciembre»; el año con punto («2.018») se probó y se descartó (una fila de montos pasaba por períodos); CREAURBAN-FIX-20220808: 9 años móviles sin fin desde que «mar-22 meses» no se lee como 22 meses; PAESA cambió el cierre de abril a diciembre y la tabla sigue diciendo abril; la segunda revisión independiente encontró que el cierre del ejercicio se aplicaba a interinos y años móviles sin mes (209 interinos entraban automáticos con un cierre falso): corregido, con su test; un informe sin ningún dato (ni emisor, ni fecha, ni tipo) sigue con `extraction: null` (no pasa en el corpus); el evento de fin de `reglas` cuenta como pendientes solo lo que el contrato no representa, no los datos con `revision` pendiente; la persona decidió staging: la base guarda solo lo aprobado. Avisos en D01b (entrada con los pendientes; informes fuera de alcance), D02 (incidencias y confianza en `revision.senales`), D03, D05 (`observaciones.csv` como partida; decisiones 1 y 4) y D07 (`period_raw`, CUIT en el `doc_id`, decisión 7 respondida, tipo de período sin proyección).

## 03b · D07a · Base SQLite: registro final, staging y texto

Cerrada el 2026-11-26.

Fuera de orden, por decisión de la persona: va antes que D01b y adelanta una parte de D07 (09), que queda pendiente con lo que falta y tiene su aviso. Decisiones: SQLite en un archivo con tres grupos (registro final, staging y texto); va al registro final lo que no está `pendiente`, de un informe aprobado, y lo demás a `pendiente` (con aviso en D01b, D02, D03, D05 y D06); fragmentos por sección con código propio; reproceso que reemplaza la extracción y conserva `decision`; CUIT del catálogo y fecha impresa validada contra el `doc_id`; carga automática dentro de `extraer` y `cargar --run` para recargar (investigación: los JSON de la corrida son la fuente y la base se puede reconstruir). Desvíos: `ruta()` es `rutas.base()`; vista `v_informe_vigente` agregada (un informe pendiente que una persona confirma sobre la clave `informe` pasa a vigente); `buscar` filtra también por informe vigente; criterio 5 con tres tests; test de funcionamiento en `test_cargar.py` (`test_base.py` chocaba con el unitario); `test_extraer.py` filtra los eventos de fin por etapa `reglas`; el error de validación de `cargar` nombra solo los campos, sin el texto del informe. Sumado después de la primera revisión, a pedido de la persona: `cuit_invalido` (dígito verificador), `fecha_invalida` (fecha inexistente), fecha del `doc_id` también como `_AAAA-MM-DD` (9 `doc_id` del catálogo), `buscar` con texto vacío devuelve `[]`, y una decisión sobre una clave repetida no aplica. Corrida completa sin GPU (los 2115 tenían la ingesta vigente): `extraer --all` en ~6,5 min y `cargar --run`, los dos sin errores. En la base quedaron 2115 informes (1471 aprobados), 171 emisores, 83278 hechos, 6596 notas, 65902 pendientes y 56911 fragmentos (2114 informes con texto). La medición encontró un error: dos datos con la misma clave y el mismo valor en tablas distintas contaban como `clave_repetida` (31359 datos); ahora se comparan por lo que dicen (`claves.contenido`), y quedan 11106 datos con conflicto real en 1049 informes. Sin hacer: una `CHECK` numérica sobre `valor_corregido` (no hay quien escriba `decision` todavía).

## 03c · D07b · Secciones normalizadas de los fragmentos

Cerrada el 2026-11-26.

Registrada por la persona después de cerrar D07a. Exploración de los 1922 informes de FIX y Moody's con 26 subagentes, y 16 PDF comparados contra Docling: la ingesta no cambia (Docling no pierde secciones; falta la jerarquía) y, a pedido de la persona, se registra la mini spec 03d (tipografía), que pasa a ir antes de D01b. Decisiones: taxonomía propia de 17 categorías que reusa los nombres de `FACTOR_CATEGORIES` donde coincide el tema (`FACTOR_CATEGORIES` no se toca; aviso en D04); el descargo legal no se guarda; el texto fijo (`metodologia_glosario`, `administrativo`) se guarda y `buscar` lo saltea, sin columna de repetido; títulos falsos corregidos al armar los fragmentos; `otra` ≤ 5 % (quedó 2,1 % FIX y 0,8 % Moody's) con 5 ejemplos por categoría revisados; aviso en D01b (la revisión con LLM revisa también la clasificación del texto). Desvíos: un título es falso si es el **comienzo** de un encabezado o pie del informe (no igual), y la búsqueda de la columna mira solo títulos de la página del texto o de la anterior (hallazgo de la revisión independiente); un título que es solo un prefijo queda entero; el YAML exige `otra`; la migración pone `DEFAULT 'otra'` porque SQLite lo pide para agregar una columna `NOT NULL`. El anexo del dictamen de FIX (17,3 % del texto, `calificaciones`) trae las definiciones de notas y no se saltea en la búsqueda. Fragmentos: 47920 (antes 56911).

## 03d · D07c · Tipografía: jerarquía de títulos y negritas de inicio de párrafo

Cerrada el 2026-11-26.

Registrada en la revisión previa de D07b, a pedido de la persona. La jerarquía propia de Docling (`HeadingHierarchyOptions`) se probó reconvirtiendo un FIX y un Moody's y se descartó (nivel inestable por documento, sin color ni rótulos, ~100 s por informe). Decisiones: PyMuPDF (AGPL-3.0, aceptada) frente a pdfplumber (~2 s por informe) y pypdfium2 (tamaño mal en Moody's); tipografia.json aparte, aplicado en formato Docling (`level`, `InlineGroup` con el rótulo en negrita); dos niveles más el rótulo; `fragmento.rotulo` con el texto intacto; no se promueven párrafos en negrita (los vistos eran todos falsos positivos). Corrige la exploración de D07b: en Moody's «Estabilidad del sector» es azul en negrita, como las demás secciones, y el segundo nivel es negro sin negrita. Desvíos: la regla de nivel es genérica (gris o negro con algún título en color = subsección), sin config por calificadora; un `list_item` no tiene rótulo (en el corpus no hubo ninguno: empieza con la viñeta); al partir un fragmento por `MAXIMO` la continuación no lleva rótulo (hallazgo de la revisión independiente); la medición encontró subsecciones de la barra lateral colgando de la columna principal (y 4 fortalezas de TELECOM-ML-20260428 que pasaban a `administrativo`): la sección padre se busca en la misma franja horizontal. La persona autorizó correr en CPU `ingestar --all` (solo tipografía, 19 min, 0 errores), `extraer --all` (2115, 0 errores, corrida 20261126-162218-extraccion-1fb375) y `cargar --run` sobre esa corrida (2115, 0 errores). Texto en `otra`: FIX 2,15 % → 0,23 %, Moody's 0,85 % → 0,73 %; ninguna categoría con regla cambió. Avisos en D01b y D04.

## 03e · D07d · Jerarquía de títulos: títulos partidos, nivel por tamaño, portada de Moody's y rótulos

Cerrada el 2026-11-26.

Decisiones de la persona en la revisión previa: rótulos opción A (se guardan todos; el criterio 8 se borró), `sin_titulo` por calificadora en `secciones.yaml` (`fundamentos` FIX, `administrativo` Moody's), clave `continuaciones` en tipografia.json y `NoAbre` = `pymupdf.FileDataError`. Desvíos: la regla de títulos partidos de la spec unía títulos apilados (35 de 41 en una muestra de 250) y suma, por decisión de la persona, el mismo bloque de PyMuPDF, la segunda línea no más ancha y la primera de al menos 20 tamaños de letra (`LARGO_PARTIDO`); `sin_titulo` usa la calificadora de la extracción, así que 17 Moody's sin extracción quedan en `otra` («Abierto») y 3 `-SD-` ilegibles que la extracción tomó como Moody's pasan a `administrativo`; las cifras de antes difieren de la spec (`otra` de Moody's 1,07 %, no 0,73 %; 506 rótulos de Moody's). La persona corrió en CPU `ingestar --all` (`20261126-212124-ingesta-3f358e`, solo tipografía, 0 errores), `extraer --all` (`20261126-213645-extraccion-110002`, 2115, 0 errores) y `cargar --run` (`20261126-215547-carga-d270a4`, 0 errores). Medición: `otra` FIX 0,23 % → 0,16 %, Moody's 1,07 % → 0,57 % (el resto son sobre todo fideicomisos); portada de Moody's en `administrativo`; 16 títulos unidos, uno falso sin efecto (ALUAR-FIX-20221005, sin fragmentos); 12 rótulos nuevos en Moody's; 9 secciones de SPAZIOS-UNT pasan de `otra` a `instrumentos` porque heredan de un título que la regla de tamaño hace sección; ninguna sección con regla cambió sin explicación, así que la regla de tamaño queda. Oraciones-título: 14 fragmentos, nada sumado a `falsos`. Revisión a mano: NEWSAN-ML-20240125 (portada de transición) deja «CALIFICACIONES ANTERIORES (*)» en `calificaciones`, anotado en `SPECS.md`. Documentación del texto narrativo en `SPECS.md`, «Texto narrativo», corregida con tres lecturas en frío. Avisos en D01b y D04.

## 03f · D0e · Benchmark del extractor del sistema

Cerrada el 2026-11-29.

Registrada por la persona después de cerrar 03e: va antes de D01b, para tener una línea de base de las reglas y medir después el aporte del respaldo LLM. Decisiones: solo extracción (alertas con D12), sin umbrales, métricas simples (recall, precisión y F1, costos y partición `dev`/`test`) sobre los 126 informes anotados. Ampliada el 2026-11-28, antes de empezar: mide todo lo que anota el ground truth salvo los eventos (atributos de nota, `anualizado` y factores, aunque el sistema no los extraiga), con la misma lista para todos los informes (el alcance no recorta). Aviso en D01b: «Va después de» pasa a 03f. **Primera versión** (PR #13, de Hugo, sobre la spec anterior a la ampliación), **decisiones de la revisión previa** (en la spec, 5 a 9): notas por tipo y ámbito compatible (`unspecified` con cualquiera) y parecido del nombre; partición del catálogo del sistema (por emisor: 80 `dev`, 46 `test`, no temporal como decía la spec); USD sin puntuar; informe sin predicción, todo faltante; precisión por `revision.estado` (pedido de la persona). **Desvíos:** el ground truth y el catálogo se cruzan por `sha256` (los `doc_id` del sistema llevan el CUIT); `evaluar` no abre registro de corrida propio (escribe en la que evalúa); la clave exacta va primero (una columna corrida da `valor`, no `periodo`; se mantiene al cerrar y se revisa con la validación por columna); con datos y ningún acierto F1 = 0. La revisión independiente encontró dos fallos, corregidos con su test (un `null` contaba como `valor` y no como faltante; F1 `null` con datos) y el alcance de notas con `unspecified`. Campos de costo fijados en D01b: `tokens_entrada`, `tokens_salida`, `costo_usd`. **Adaptación a la spec ampliada** (en el PR #13, antes del merge): decimales siempre del `valor_literal` (`2,0x` con `valor` 2 aceptaba ±0,5); se miden `anualizado`, los cinco atributos de nota y los factores con `match_factors`; un alcance con lista hace fallar a `evaluar`; UNTREF (sin perfil) y el `holdout` quedan afuera; los costos suman solo los informes evaluados. Contra una versión propia del evaluador escrita desde la misma spec, montos, ratios, datos del informe, factores y costos dieron igual variable por variable. **Decisiones del cierre** (la persona, 2026-11-29): `not_stated` es `null` (faltante), no `INDETERMINADA`: en `dev`, 384 de 387 notas anotan la acción, así que es una acción que la regla no encontró; en la revisión del PR #16, la acción anotada `INDETERMINADA` también pasa a `null` (con `not_stated` no cuenta, con una acción es `inexistente`), para no contar como faltante una acción que el informe no dice (reevaluada con esta regla `20261128-175906-extraccion-8cad1b`, la misma extracción que la línea de base final: todas las cifras iguales, porque ninguna de las 558 notas emparejadas anota `INDETERMINADA`); se mantiene el emparejamiento de notas por ámbito compatible (contra el de experimentos, F1 de notas en `dev` 76,8 contra 77,0 % en la corrida anterior); la lista de errores de `resultado.json` es solo de `dev`. **Revisión del PR #16** (decisiones de la persona, 2026-11-29): las 3 notas de `dev` que anotan `INDETERMINADA` son todas de ALUAR-FIX-20221005 (planilla sin acción declarada). Además, se quitó una aserción que no podía fallar en el test de la partición y se suman tests de `--split test`; `--split` está documentado como lo que es (todo salvo los totales por grupo); `reporte.md` aclara bajo «Por variable» que la lista de errores es solo de `dev`; se actualizó la fila de evaluación de `DISTANCIA.md` (2672 informes, lista de errores de `dev`) y se borró de «Abierto» la duda 2115/2672, ya resuelta. A «Abierto» va si `--split test` (tabla por variable del benchmark) es más que «el número». Segunda revisión (después del merge, sobre `main`): el conteo de calificadoras sin perfil sigue a `--split` y deja afuera el `holdout` (antes contaba toda fila del ground truth: con `--split test` decía 6, los UNTREF de `dev`), con su test; las filas del `holdout` ya no se leen (un alcance con lista ahí hacía fallar a `evaluar`) y cualquier fila sin su `sha256` en el catálogo, con perfil o sin él, hace fallar a `evaluar`; el `--help` de `--split` dice que la lista de errores es siempre de `dev`; una pasada de documentación sumó eso último a `SPECS.md`, `ARCHITECTURE.md` y los docstrings; `DISTANCIA.md` nombra de dónde son las cifras de `SPECS.md` (`dev` y `test`). Se descartó, por criterio de la persona (experimentos es la base conceptual del sistema, no la verdad), el hallazgo de que `evaluar` no acierta `not_stated` contra `INDETERMINADA` como experimentos. A «Abierto» va que las calificadoras distintas de FIX y Moody's no quedan nulas (156 informes de `dev` + `test`, medido en solo lectura en la base real: 153 `pendiente`, 4538 fragmentos, 147 hechos y 7 notas). Revisión final (`/code-review high`): se descartaron por criterio de la persona que `--split test` muestre la tabla del benchmark (ya en «Abierto»), las cifras del texto narrativo sobre `dev` + `test` (pedido suyo) y que `accion` no se compare con experimentos. Revisión de los tests contra buenas prácticas: se quitaron dos aserciones repetidas en el test de la partición. Corrida de control `20261129-124648-extraccion-98058a` (2672 informes, 0 errores, base descartable): reproduce la línea de base final variable por variable y el cambio de `INDETERMINADA` no mueve ningún número, porque ALUAR sigue sin notas extraídas (3 faltantes). A pedido de la persona, las cifras del texto narrativo (`SPECS.md` y `ingesta/README.md`, que eran de los 2115 informes del 26/11, con informes que hoy son `holdout`) se rehicieron con el método de «Cómo medir un cambio» sobre los 2258 de `dev` y `test`: 56871 fragmentos, `otra` FIX 0,17 % y Moody's 0,53 %, portada vieja en 336 informes (319 `administrativo`, 17 `otra`), 657 fragmentos de portada nueva, 17 títulos unidos (7 `dev`, 10 `test`), rótulos 9265 FIX y 506 Moody's, ningún informe sin `tipografia.json`; la base real da lo mismo. Los ~19 min de la tipografía no se volvieron a medir (es `ingestar`). **Primera línea de base** (`20261128-154526-extraccion-158d4e`, 2672 informes extraídos en 227 s, 126 puntuados, 0 sin predicción, 485 métricas en USD sin puntuar), F1 todos / `dev` / `test`: montos 62,1 / 60,0 / 65,6 % (recall 61,6 %, precisión 62,7 %); ratios en % 62,4 / 62,1 / 62,8 %; ratios en veces 72,3 / 70,7 / 75,0 %; notas 73,7 / 76,2 / 69,7 % (recall 87,4 %, 291 inexistentes; ámbito exacto en 440 de 558 pares); datos del informe 62,4 / 62,6 / 62,1 % (calificadora 97,1 %, fecha 81,6 %, tipo 65,3 %, emisor 4,2 %). Precisión por estado: `automatico` 77,8 % en montos, 75,0 % y 76,7 % en ratios, 80,4 % en notas, 63,3 % en datos del informe; `pendiente` 0 % en métricas y notas (1913 puntuados) y 18 de 18 en datos del informe. **Línea de base final** (`20261128-204930-extraccion-cf7a74`, `main` con 03j; 2672 informes en 9 min 40 s, 0 errores; 120 puntuados, 6 de UNTREF afuera, 0 sin predicción, 485 métricas en USD sin puntuar), F1 todos / `dev` / `test`: montos 62,1 / 60,0 / 65,6 % (recall 61,6 %, precisión 62,7 %); ratios en % 62,4 / 62,1 / 62,8 %; ratios en veces 72,3 / 70,7 / 75,0 %; notas 84,2 / 87,7 / 78,7 % (recall 88,6 %, precisión 80,3 %, 117 inexistentes; ámbito exacto en 440 de 558 pares); atributos de nota 51,7 / 58,9 / 35,8 % (acción: recall 6,5 %, precisión 85,7 %; perspectiva 63,9 %, nota anterior 73,5 %, perspectiva anterior 84,8 %); datos del informe 64,0 / 65,2 / 62,1 % (calificadora 99,6 %, fecha 83,7 %, tipo 66,9 %, emisor 4,3 %); `anualizado` (729 celdas) y factores (896) con recall 0, porque el sistema no los extrae. Precisión por estado: `automatico` 77,8 % en montos, 75,0 % y 76,7 % en ratios, 89,7 % en notas, 98,1 % en atributos de nota y 63,3 % en datos del informe; `pendiente` 0 % en métricas, 1 de 72 en notas y 18 de 18 en datos del informe (1844 puntuados). Contra la corrida anterior a 03j con el mismo evaluador, solo cambian las notas (F1 74,1 → 84,2 %) y sus atributos. **Hallazgos sobre `resultado.json` de la primera línea de base:** (1) 2244 métricas duplicadas: 1233 con el mismo valor y escala que la emparejada y 1011 con otro (167 otra escala, 844 otro número). En FIX son de la misma tabla «Resumen Financiero» repetida en otra página (763 iguales, 381 distintas); en Moody's hay 470 iguales, 462 de ellos entre «Principales Indicadores» (portada) e «Información contable e indicadores» (anexo), y 630 son otro número, de la misma tabla (392) o de la otra (238). (2) Ningún `pendiente` acierta por construcción: la señal marca justo la clave incompleta que el evaluador exige. En contexto, los 1931 son 997 `duplicado`, 608 `periodo`, 236 `inexistente` (162 notas), 42 `escala`, 30 `valor` y 18 aciertos (datos del informe). Puntuado cada uno solo contra su informe, 1618 de 1913 tienen el valor de una celda anotada pero sin cierre, meses o tipo (`periodo_sin_cierre`: 1455 entre las dos combinaciones más comunes); 68 son montos sin escala (52 `escala`, 16 `valor`); de las notas, 102 `nota_sin_instrumento` y 24 `instrumento_sin_escala` sin tipo no emparejan, y 26 `nota_fuera_de_escala` de corto plazo tienen otra nota. (3) Emisor: el `emisor` del ground truth no es el nombre impreso sino el de un padrón («Cia General De Combustibles Sa» contra «Compañía General de Combustibles S.A.», 5 con letras perdidas: «Asociacin», «Ro», «Energas»). De los 108 errores, 53 contienen lo anotado con la razón social completa; 38 de Moody's toman el nombre de la calificadora («Moody's Local AR Agente de Calificación de Riesgo S.A.»); hay cortes reales («Plata S.A.» por Molinos Río de la Plata) y otra entidad («Tarjetas del Mar S.A.»). Tipo de informe: los 39 errores son Moody's, que lee «INFORME DE CALIFICACIÓN» donde está anotado «Informe de revisión resumido/completo» o «Informe inicial»; FIX acierta los 80.

## 03g · D0f · Descarga de informes de la CNV

Cerrada el 2026-11-28.

Sin archivo de spec: lo pidió la persona fuera del orden, portando el scraper de TT1 (`TT1/project/scraper_cnv`), y no bloquea a 03f. Decisiones de la persona: sin Playwright (el PDF sale de `GetPublicValetKey` y un POST a `DownloadBlob`; la descarga directa por GUID del código viejo daba 400); el nombre del PDF igual al de TT1 y el `doc_id` igual al del catálogo; solo descarga (no encadena `ingestar`); búsqueda global (`ResultadosBusquedaGlobal`) en lugar de la tabla de cada emisor (~700 pedidos por corrida contra ~13 más las relecturas); razón social del XML en lugar de la lista de sociedades (9 de 10 nombres iguales en la muestra); «visto» = URL en `source`, completado una vez desde `calificaciones.csv` de TT1 (2598 URLs en 2108 filas); `split` del emisor y `holdout` para emisores nuevos; sufijo `_{CAL}` si el nombre es de otra calificadora del mismo día; saltear con aviso los fideicomisos sin CUIT, el adjunto vacío y la misma calificadora del mismo día con otro PDF, y anotar las salteadas sin fila en `data/corpus/cnv_salteadas.csv` para no releerlas. Corridas: backfill desde 2026-05-04 (346 presentaciones, 278 guardadas), histórico (463, 259 guardadas) y la del sufijo (112, 21 guardadas), sin errores en la última. Desvíos corregidos sobre la marcha, con su test: el EMISOR de Mercado Pago salía de un `doc_id` `_AAAA-MM-DD` (4 filas rehechas), un `doc_id` repetido de Profertil (se borró el segundo PDF), y 35 presentaciones (21 informes) de otra calificadora del mismo día perdidas por choque de nombre (bajadas con el sufijo). `beautifulsoup4` se agregó y se sacó. Las 2 fallas de `test_agent_pipeline.py` en experimentos ya estaban antes.

## 03h · D0g · Partición desarrollo, benchmark y holdout

Cerrada el 2026-11-28.

Sin archivo de spec: lo decidió la persona antes de 03f, para resolver el conflicto de partición (va antes de 03f y la desbloquea). Decisiones: partición híbrida; desarrollo y benchmark por emisor dentro del ground truth y holdout por fecha (desde el 2026-05-01) y emisores nuevos; se conservan los valores `dev`/`test`/`holdout` de `split`; el holdout no se usa y `evaluar` no lo mide (regla en `AGENTS.md`). Benchmark: 10 emisores elegidos para quedar en ~38 % de informes, calificadoras, celdas, notas, factores, eventos y años, con 4 de los 5 emisores anotados que ya eran `test` (Mercado Pago, piloto muy mirado, va a desarrollo). El script temporal cambió solo `split` en 607 filas: 2102 `dev` (161 emisores), 156 `test` (10) y 414 `holdout` (130); de los 126 anotados, 80 `dev` y 46 `test`; ningún informe desde el corte quedó fuera de `holdout`. `descarga.py` suma `HOLDOUT_DESDE` (las particiones por emisor se leen solo de filas anteriores al corte), con su test. Muestra del holdout a anotar: 39 informes (pedido: ~40), uno por emisor, 23 FIX y 16 Moody's: 7 de emisores del benchmark, 6 de desarrollo con ground truth, 16 de otros conocidos y 10 de nuevos (había 6 emisores nuevos de FIX disponibles y se usaron 5, el sexto ya estaba elegido en Moody's); fuera Mercado Pago, Profertil y VMOS, mirados al depurar 03g. En 03f: «Partición» reescrita, incongruencia 5 borrada y criterio 10 con `holdout`. Entrada de «Abierto» borrada.

## 03i · D0h · Agente de monitoreo y alertas (MVP: downgrade)

Cerrada el 2026-11-28.

Registrada por la persona el 2026-11-28, fuera de orden: puede empezar con 03f pendiente y no la bloquea. Adelanta una parte de D11 y D12 (siguen pendientes) y crea `llm.py` antes que D01b. Decisiones en «Revisión previa» de la spec: LangGraph híbrido, skills por agente, control de citas en código, MLflow local y `openai/gpt-6-luna` fijo. Corridas: la primera sobre METALFOR-FIX-20250611 dio una alerta falsa por dos notas de emisor en el informe anterior, que llevó a D01c (cerrada antes). Con la base reprocesada, la persona corrió `monitorear` sobre METALFOR-FIX-20250416 (A(arg) → BBB(arg), 3 notches; 6 causas propuestas, 3 aceptadas, 1 descartada por «la» contra «La»; 5 llamadas, USD 0,0091) y REFI-ML-20250717 (A-.ar → BB.ar, 5 notches; 3 causas aceptadas al primer intento; 2 llamadas, USD 0,0052). Después, a pedido de la persona, el control dejó de distinguir mayúsculas (los acentos sí cuentan), y la cita descartada pasa. Desvíos: `monitoreo/recorrido.py` y `rutas.py` (configuración del agente, precios, MLflow y partición); sin `anterior_vigente` (el anterior es el último informe, y si su nota no está vigente el motivo es `anterior_sin_nota_aprobada`); criterio 12 sumado en la revisión independiente. En experimentos, las 2 fallas de `test_agent_pipeline.py` son del `pdftotext` que falta en la Mac. Después de la revisión del PR (2026-11-28): la cita deja el mínimo de 20 caracteres (decide `MIN_PALABRAS`, por causa), las skills pasan a la versión 2 (fechas solo con el año, sin páginas en el resumen; citas de 4 palabras), `causas_propuestas` cuenta causas distintas, una causa aceptada corregida sale de `causas_descartadas`, una tool call inválida sin id recibe el error como `HumanMessage` y `monitorear` sin base no crea la corrida. Arreglos de esa revisión (2026-11-29, a pedido de la persona): cada rechazo con `id` «ronda-posición» y `causas_propuestas` que no recuenta lo ya descartado; tokens y costo `null` sin datos de uso y el evento `llm` con `tokens_entrada`, `tokens_salida` y `costo_usd` numéricos; `monitorear` solo con `dev` (el benchmark `test` queda para medir el monitoreo con ground truth); motivos `sin_cuit`, `sin_calificadora` y `sin_nota_de_emisor`. Se descartó comparar notches en una sola versión de escala (las escalas no cambian con el tiempo), y la baja escrita «a X desde Y» quedó como aviso en D01b: solo se monitorean notas vigentes. El control ignora los escapes de Docling: en los 2102 informes `dev` hay `&amp;` (4572), `\_` (604), `&#124;` (40), `&lt;` (12) y `&gt;` (6), en 1051 informes. No se probó contra el proveedor la respuesta a una tool call inválida sin id; la persona lo dio por cerrado.

## 03j · D01c · Nota de emisor única

Cerrada el 2026-11-28.

Registrada por la persona el 2026-11-28, fuera de orden: puede empezar con 03f y 03i pendientes. La pidió la alerta falsa del monitoreo en METALFOR (dos notas de emisor de largo plazo en el informe anterior). Decisiones en la spec: la tabla gana, «desde» va a pendiente para el LLM de D01b, «ME» es moneda extranjera en Moody's y hay unicidad por tipo y alcance (las dos a pendiente). La persona corrió `extraer --all --force` (`20261128-175906-extraccion-8cad1b`: 2672 informes, 0 errores) y el agente, `monitorear` de METALFOR-FIX-20250611: `sin_cambio`. Sobre la base reprocesada, 0 informe-tipo-alcance de `dev` con dos notas de emisor vigentes. Desvíos: `seccionado.py` (capa 2) con la sección de cada ítem, que sale de `base/fragmentos.py` sin cambiarla; las 80 métricas de «páginas de glosario» eran reales y se conservan. Medición en `dev` sobre una copia de la base: 164 → 0 informe-tipo-alcance con dos notas de emisor vigentes, `clave_repetida` 1952 → 533, 39 `nota_con_desde`, 1550 definiciones que ya no se leen, 0 métricas cambian y 65 → 41 candidatos a downgrade.

## 03k · D0i · Salida del monitoreo: notas por informe, configuración y tiempos

Cerrada el 2026-11-29.

Sin archivo de spec: la pidió la persona el 2026-11-29 después de revisar el JSON del monitoreo, fuera de orden (no la bloquea 03f). Decisiones: `suba` pasa a `upgrade`; las notas vigentes de emisor van en `nuevo` y en cada previo (tipo, alcance, instrumento, nota y perspectiva; las del nuevo con sus notches) y sale `comparaciones`; sin clave, página ni cita en las notas (están en la base; el prompt del analista no cambia); salen `detalle` y `motivo_sin_causas`; `resumen` pasa a objeto; `modelo` con la configuración entera, el endpoint y el modelo que respondió; `duracion_s` de la ejecución en el JSON (y `latencia_s` de MLflow), `duracion_llm_s` y tokens de caché en `uso`, y el detalle de cada llamada (duración y modelo que respondió) solo en `eventos.jsonl`. Escala y versión no se registran (no va a haber otra versión). La revisión independiente no encontró bugs y pidió tests para dos alcances con uno sin par, nota fuera de escala, resumen de plantilla, endpoint `null` de OpenAI y tokens de caché distintos de cero (sumados). Corrida de la persona sobre REFI-ML-20250717 (`20261129-144911-monitoreo-82299b`): downgrade A-.ar → BB.ar, 5 notches; 3 causas aceptadas en 1 ronda, resumen del LLM; 4 llamadas, 17,0 s de ejecución y 15,7 s de LLM, USD 0,0056; OpenRouter informa `model_name` (`respondio` = el modelo pedido) y los tokens de caché (3380 leídos, 35745 escritos).

## 03l · D0j · Las ejecuciones del monitoreo en la base

Cerrada el 2026-11-29.

Registrada por la persona el 2026-11-29, fuera de orden. Decisiones de la revisión previa en la spec: `comparaciones` se arma cruzando `nuevo.notas` con `previos[0].notas`; CHECK extra (`comparaciones` es lista, `aceptada IN (0, 1)`, `resumen` y `resumen_origen` juntos); `ejecutado_en` es el inicio de la ejecución en hora local; la clave natural de una causa suma `aceptada`. Desvíos: la escritura va en `base/ejecuciones.py` (no en `base/escribir.py`) y la de `monitorear` en `recorrido.guardar`, por el tope de 250 líneas (`cli.py` queda en 250); `salida.armar` recibe un dict `ejecucion` (tope de argumentos); `cargar` usa un solo bucle y un solo mensaje para las dos corridas («N documento(s), N ya en la base, N con error»). La revisión independiente encontró que la web migraba solo hasta la v6 (`VERSION_ESQUEMA` fijo): ahora toma la última migración. Hay cinco corridas de monitoreo en `runs/`, no tres; las cuatro del 2026-11-28 (METALFOR `…-155603-…`, `…-180341-…` y `…-180603-…`, y REFI `…-180631-…`) tienen el formato anterior a D0i y no se cargan. Verificación de la persona: `cargar` de `…-144911-…` cargó 1 ejecución (`ejecutado_en`, `mlflow_run_id` y `cuit` en `NULL`); `…-180603-…` y `…-180631-…` fallaron por formato; `monitorear` de REFI dejó la segunda fila, vigente, con A-.ar → BB.ar (5 notches), 3 causas aceptadas, 4 llamadas, USD 0,005165 y 14 s. `docs/memoria.md`, sin entradas nuevas. Revisión del PR #21 (después de mergear `main`, con el que tenía conflictos): `cargar --run` guardaba como `run_id` el texto pasado, así que la misma corrida escrita con ruta absoluta o barra final se duplicaba (ahora, el nombre de la carpeta resuelta); la página de alertas fallaba con una base sin `v_alerta` (ahora avisa y muestra los eventos); las ejecuciones sin `cuit` (la de `…-144911-…`) salían sin emisor y fuera del filtro (`leer.alertas` toma el CUIT del informe); `ejecutado_en` pasa a UTC (reemplaza la decisión de hora local: el servidor corre en UTC); el inicio de la web ya no dice «SQLite v6»; y `base.migrar` relee la versión con el lock tomado, así que no repite una migración que otro proceso aplicó a la vez (la web y `extraer --force` en el primer deploy con la 0007); la revisión independiente vio que reintentar solo ante un error no alcanzaba: la 0006 repetida no falla y pierde columnas de `decision`. Al mergear `main` por segunda vez, dos entradas en «Abierto» de `docs/memoria.md`: la web no migra si otro proceso escribe más de 5 s, y crear la misma base nueva en paralelo puede dar «database is locked».

## 03m · D0k · Deploy que reextrae, estado del deploy y descarga de la base

Cerrada el 2026-11-29.

Registrada por la persona el 2026-11-29, fuera de orden (con 03l pendiente). Decisiones de la revisión previa: el test de las listas exime `rutas`, `registro` y `oversaight/__init__` (no cambian lo que se extrae ni lo que se ingiere); `rutas-extraccion.txt` suma `base/__init__.py` y `base/migraciones/`, y `rutas-ingesta.txt`, `documento.py`; el diff sale de `commit_base` (última base al día) y no de `HEAD`, así `fallida`, `en_curso` y `falta_ingestar` no se pierden y un build fallido se reintenta; `flock` en fila entre el timer y `reextraer`; descarga con `download_button(data=callable)`, `streamlit>=1.52`. Desvíos: sin registro, el deploy corre igual (el merge de la spec lo desplegó el script viejo y la pasada siguiente escribió el registro); en un merge, el título del registro es la primera línea del cuerpo (título del PR), pedido por la persona tras ver «Merge pull request #22…»; `uv.lock` editado a mano en la cota de Streamlit (`uv lock` lo reescribía a la revisión 5; `uv lock --check` con 0.13.9 pasa); la revisión independiente pidió no perder `commit_base` cuando no está en git, `width="stretch"` y el registro en 644. Servidor (la persona): el `.sqlite` bajado (377 MB) da `integrity_check` = `ok`; la memoria de `ui` pasó de 176 a 692 MB y queda retenida hasta que Streamlit poda el archivo (dos pasadas tras cerrar la sesión): se acepta. Merges de prueba: `frontend/` → `no_hace_falta`; `perfiles/` → `en_curso` y `ok` (2672 informes, 0 errores, ~5 min) y el timer siguiente no reextrajo; `docling.yaml` → `falta_ingestar` sin `extraer`, y `desplegar.sh reextraer` → `ok`. No se probó guardar una revisión durante la reextracción (decisión 9): queda en «Abierto».

## 04 · D01b · Respaldo LLM acotado

Cerrada el 2026-11-30.

Decisiones de la persona en la revisión previa (en la spec, 1 a 12): una sola política para la cita que no verifica (un reintento con el error, después `llm_agotado`); entran los `null` de tablas ubicadas, «-» y «n.a.», emisor, fecha, notas y atributos de nota, y los datos con incidencia a ciegas; tope de USD 5 por corrida; `openai/gpt-6-luna` por OpenRouter con destino `openai` fijo, sin *fallbacks*, sin temperatura y semilla `seed + i` por lectura; propuestas en la tabla `propuesta_llm` de solo alta, reaplicadas por `extraer` y `cargar` sin llamar al LLM; comando aparte `completar`, que el servidor corre en `tareas` después de `extraer`; ScaleDown y la clasificación de `otra` siguen en «Abierto». Desvíos: `completado/` y no `extraccion/respaldo_llm.py` (chocaba con `base/respaldo.py`); `ConfigCompletado` propio; `null_confirmado` y `llm_agotado` viven en `revision.senales` y en `propuesta_llm`, fuera del contrato; la duración de `evaluar` suma solo las etapas. La revisión independiente decidió (decisión 12) que los atributos y los datos del informe se aplican solo sobre un dato ya `pendiente` y que una incidencia confirmada sigue siendo `regla`. Pedidos de la persona durante el piloto: concurrencia (punto 9); ground truth del sistema en `data/sistema/ground_truth/` (los 250 del piloto más los 55 de FIX y Moody's de los 126 que no estaban, con un script de un solo uso), reintentos por límite y conexión en el evento `llm`, período igual antes que contenido, notas sin pedir lo que las reglas no determinaron y atributos con 1 a 3 citas (punto 10, prompt 3); fragmento de nota con el bloque de la cita de las reglas fuera de `calificaciones`, respaldo por tipo y alcance con la misma nota que leyeron las reglas, prompt 4 con el mismo texto y en `evaluar` las métricas con incidencia con clave completada y los atributos verificados que no se aplican (punto 11). Una segunda revisión independiente sobre el punto 11 y sus hallazgos, corregidos. Corridas (EXP-004b, `reports/experimentos/exp-004b_completado-llm/README.md`): prompt 2, `20261130-160418-completado-05d45c` (en serie, 115 informes, 2 h 11 min) y `20261130-183417-completado-b7acff` (concurrencia 10, 128 informes, 12 min 35 s), USD 1,30 juntas (0,0052 por informe); prompt 3, `20261130-192741-completado-cc663d` (305, USD 1,1578, 21 min 47 s, concurrencia 10); prompt 4, la medida, `20261130-202846-completado-96c2c6` (305: 259 `dev` y 46 `test`; USD 1,1940, 0,0039 por informe, FIX 0,0039 y Moody's 0,0040; 14 min 25 s con concurrencia 15; 3273 llamadas, 0 errores, 0 reintentos por límite o conexión). Medición en `dev` (prompt 4): reglas, precisión 73,0 % y recall 64,4 %; LLM sobre `null`, 583 de 1047 correctos (55,7 %), +2,3 puntos de recall (FIX 65,1 %, Moody's 54,1 %); métricas con incidencia con clave completada, 597 de 1492 (40,0 %), +2,3 puntos, y sin completar 27 de 2082; F1 de notas 86,5 → 87,6 → 88,2 % (prompts 2, 3, 4); notas `pendiente` correctas 28 → 36 de 162; marcas: `null` 895 verificadas, 1442 `null_confirmado`, 0 agotadas; incidencia 3902 verificadas y 143 agotadas. `llm_agotado` en los 242 informes comunes, 706 (prompt 2) → 251 (prompt 3); en los 259, 253 → 143: notas de Moody's 67 → 15 y de FIX 40 → 11, métricas 144 → 115; atributos de FIX 271 → 0 desde el prompt 3. Las 52 notas resueltas por el respaldo de tipo y alcance tienen la nota de las reglas; `aplicar` usó 13 y no puso datos de otro instrumento salvo donde las reglas ya habían emparejado mal (CGC-FIX-20221228). Atributos que no se aplican, como si se aplicaran: acción 4,1 → 58,3 % de recall con 99,9 % de precisión (666 de 667), perspectiva 53,5 → 98,3 % (92,7 %), nota anterior 65,0 → 75,5 % (100 %); son ~25 % del costo. `test` (solo el número): LLM sobre `null` 83 de 184 (45,1 %); reglas, precisión 68,0 % y recall 61,5 % (prompt 3: 69,3 % y 62,7 %). Hallazgo: con el mismo texto, entre los prompts 3 y 4 cambia el 37 % de las propuestas sobre métricas con incidencia de `dev` (1430 de 3883, en 62 informes, casi todos de Moody's: el LLM pone o no el cierre y los meses en todo un informe); explica la baja de `test` (montos −42 aciertos, notas +8) y hace que una corrida por prompt no alcance para comparar prompts. El prompt 3 se reevaluó con el `evaluar` actual para comparar. Recomendación (decisión 7): completar por API los 2504 informes de FIX y Moody's que faltan (≈ USD 10, ~2 h, al menos dos corridas por el tope). A «Abierto»: convención de período de las reglas sobre lo del LLM (83 % de sus errores y la variación), «2.018» y moneda de los ratios en las reglas (D01), notas sin marca tras reextraer en el servidor hasta que corra `completar`, y la cifra de los atributos sin aplicar. Avisos en D02 (`07`), D03 (`08`) y D05 (`10`). Corregida 03o: entre las menciones de `evaluar` va la ficha EXP-004b en lugar de esta spec, ya borrada. **Revisión del PR #28** (`/code-review high`, arreglos a pedido de la persona, 2026-11-30): el ground truth del sistema no va a git (se comparte desde el Drive; `evaluar` dice qué CSV falta), las lecturas votan por dato (indicador y período tal como figura, o instrumento y nota) y no duplican lo que completa el LLM, un agotado por falla del proveedor no reemplaza la propuesta vigente, una lectura que lanza un error no pierde lo que costaron las otras del grupo, una incidencia en un ratio no toma la moneda del LLM y `cargar` con un `reglas/` de un esquema anterior carga la predicción guardada. Decisión propia: las notas votan por instrumento y nota (no por tipo y alcance, que completa el LLM). Sin llamar al LLM: un script temporal rehízo el cierre de `20261130-202846-completado-96c2c6` (305 informes) con las propuestas guardadas, sobre una copia de la base, con el código anterior y con el nuevo; el anterior reproduce la corrida en los 305, y el nuevo no cambia ninguna predicción ni el reporte de `evaluar --split dev`. La reextracción `20261130-213931-extraccion-aa61e0` (base descartable) no sirve para medir el completado: las `predictions/` de `extraer` son solo de las reglas.

## 05 · D04 · LLM solo para texto (factores)

Cerrada el 2026-12-01.

**Fuera de orden**, por decisión de la persona (2026-11-30): empezó con 03n y 03o `pendiente`, porque D04 no usa nada de ellas. Decisiones de la revisión previa (1 a 16 de la spec): un pedido por informe leído 3 veces sobre `fundamentos` y `sensibilidad` dentro de `completado/` con prompt y versión propios (`completado/prompt_factores.md`, versión 1); las 8 `FACTOR_CATEGORIES` sin cambios (contrato 0.2 vuelve opcionales `category` y `polarity` en `QualitativeFactor` para abstenerse ante empate sin mayoría con `empate_categoria`/`empate_polaridad`); `0009_propuesta_factores.sql` suma `'factores'` al `CHECK` de `propuesta_llm`; `evaluar` valida `gt_factores.csv` fila por fila (salteando `holdout`) y asigna al `Dato` `encontrado` la procedencia de la primera predicción que lo respalda; evento `llm` suma `tipo` y `prompt`, y `meta.json` / `completado/<doc_id>.json` suman `version_factores` y `prompt_factores`. Decisiones de la revisión del código (17 a 20): lo no verificado que la corrección omite queda en lecturas crudas con su motivo y la lectura cuenta como agotada; `revision.registrar_revision` exige completar categoría y polaridad en un factor con empate; un ítem sin página no entra a la entrada (en `dev` y `test` de FIX y Moody's, 0 de 21.971 ítems); `plano` y `esta` pasan a `numbers.py`, y `evaluar` informa la línea inicial real de cada fila de `gt_factores.csv`. Ground truth de factores: copia inicial de 896 filas de los 120 informes comunes (cruzados por `sha256` con script temporal), cotejo contra PDF, anotación manual de los 185 del piloto nuevo con guía `0.4-sistema` (`alcance_factores = *` en los 305, dos informes sin factores verificados) y auditoría de la muestra sorteada de 30 contra los PDF (41 correcciones confirmadas y 5 dudas de criterio resueltas → 2282 filas: 1923 `dev`, 359 `test`; `hecha_por_agentes`). Validación con `evaluar` sin error (`20261130-213931-extraccion-aa61e0`). **Medición EXP-005** (`reports/experimentos/exp-005_factores/README.md`, corrida `20261201-012618-completado-ad3f45` con `prompt_factores` 2, que reemplaza a la primera, `20261201-003320-completado-d5cb8f` con la versión 1; 305 informes: 259 `dev` y 46 `test`, 0 errores, `sin_preguntar_por_tope: []`; lo de D01b se salteó entero: 1024 llamadas `tipo = "factores"` sobre 298 informes, 7 de `dev` sin extracción no llamaron, 0 reintentos por límite o conexión): costo USD 0,5867 (USD 0,0019/informe; FIX 0,0022, Moody's 0,0015; 2,27 M entrada con 1,47 M en caché, 0,95 M salida), reloj 7 min 33 s con concurrencia 15 (1,48 s/informe; media 6,38 s/llamada; 130 reintentos de corrección sobre 894 lecturas iniciales). En `dev`: **F1 de factores 98,2 %** (recall 97,6 %, precisión 98,8 %; FIX 98,6 %, Moody's 97,4 %; `factor_calificacion` 98,8 %, `condicion_suba` 96,7 %, `condicion_baja` 97,3 %; 40 de los 46 faltantes vienen de 5 informes sin extracción, recall 99,7 % en los 252 llamados; todos `llm_propuesta_verificada`, 0 `llm_agotado`), exactitud de **polaridad 93,6 %** (2017/2154; 0 cruces `positiva`↔`negativa`, los 137 errores con `mixta`; FIX 90,9 %, Moody's 98,5 %) y de **categoría 75,3 %** recall / **76,7 %** precisión / **76,0 %** F1 (1622/2154, 38 faltantes por empate y 494 errores de valor; FIX 78,2 %, Moody's 70,2 %). En `propuesta_llm.datos` de `dev` (2181 factores): 2035 (93,3 %) en 3/3 lecturas, **1598 (73,3 %) con 3/3 coincidentes en categoría y polaridad** (FIX 68,5 %, Moody's 81,9 %; en ese subconjunto: 99,5 % respaldados, 95,3 % polaridad y 82,8 % categoría), **38 `empate_categoria`** (29 de 3 lecturas y 9 de 2) y **0 `empate_polaridad`**. En `test` (solo el número): **F1 de factores 98,8 %**. Con la versión 1: F1 `dev` 97,9 % (precisión 98,3 %, 38 inexistentes), `test` 98,7 %, USD 0,5556. **Desvíos de la revisión del código (2026-12-01), con `prompt_factores` 2 y medición repetida:** una cita que está en más de un ítem va al único que empieza con ella, y si no hay uno solo no verifica y vuelve al LLM (la spec decía «el primer ítem»; en la corrida con la versión 1, 7 de 6328 citas verificadas de `dev` estaban en dos párrafos); dentro de una lectura, un factor que cita lo mismo que uno anterior (mismo `bloque_ref`, citas solapadas, sea cual sea el tipo) se descarta (había 18 casos aproximados en `dev`); la corrección reemplaza lo que no verificó (si viene vacía, queda con su motivo) y lo verificado se conserva solo si ningún verificado de la corrección cita lo mismo, sin exigir el mismo tipo; un factor sin categoría o polaridad va siempre a `pendiente` en `escribir`; `evaluar` da la línea correcta de `gt_factores.csv` aunque haya líneas en blanco. Aviso en D02 (`07`); entrada del ground truth de factores borrada de «Abierto» de `docs/memoria.md`.

## 06 · D10 · Calculadora de ratios

Cerrada el 2026-12-01.

Empezó fuera de orden (03n y 03o `pendiente`), por decisión de la persona. Decisiones de la persona sobre las dudas del plan (en la spec): un derivado no entra si el ratio está publicado en su columna o con la misma clave natural en otra tabla; entre dos tablas, uno solo (no `pendiente`, escala más fina, orden); escalas distintas a unidades; diagnóstico de `evaluar` con tolerancia 0,01; sin ficha EXP. **Desvíos:** subpaquete `ratios/` (`derivados.py`, `comparar.py`) en lugar de `ratios.py` (avisos de D02 y D12 corregidos en `07` y `13`); `numbers.ESCALAS` repite el mapa de `revision/lecturas_ficha.py` (sin unificar). **Code review** (la revisión independiente había quedado truncada): un derivado entraba `automatico` con un operando que la base manda a `pendiente` por `clave_repetida` (ahora `pendiente` con `operando_pendiente`, con su test); el test del criterio 3 no comprobaba la razón; `comparar_dos_tablas` agrupaba por literal y no por contenido; se quitó un salto de derivados en `completado/pedidos.py` que nunca se ejecutaba. Corrida de control `20261201-030655-extraccion-18ae9b` (2672 informes, 0 errores, base descartable): `evaluar --split dev` da las mismas cifras que `20261130-213931-extraccion-aa61e0` reevaluada con el mismo código, salvo «Derivados»: 733 en `dev` (margen 8, deuda total / EBITDA 13, deuda neta / EBITDA 79, CFO / deuda 633), 600 coinciden con el cálculo sobre lo anotado, 1 difiere y 132 sin referencia. El que difiere (PLUSPETROL-FIX-20260220, CFO / deuda, sep-2025 año móvil: 9,04 contra 11,85) no es del cálculo: sale del «Resumen Financiero» de la pág. 13, cuyas cifras (deuda 2.289, FCO 207) están en otra moneda y escala que las reglas no leyeron (operandos `pendiente` con `monto_sin_escala`, sin moneda), mientras el ground truth mide solo celdas en ARS (deuda 3.157.429 y FCO 374.028 millones, pág. 11, de donde el mismo derivado da 11,85 y coincide). Queda `pendiente` con `operando_pendiente` y no choca con el de ARS porque la moneda es parte de la clave natural. El recálculo de un derivado cuando una persona corrige un operando pasó de «Abierto» de `docs/memoria.md` a D05 (`10`: aviso, decisión 9, cambio 6 y criterio 9), con este caso. En la base, ningún derivado `dev` tiene `clave_repetida`; 3404 quedan aprobados y 2507 en `pendiente` (937 con `operando_pendiente`, 1570 porque su informe entero está pendiente). **Revisión del PR #31** (`/code-review high`, arreglos a pedido de la persona, 2026-12-01): un monto sin escala junto a uno con escala ya no se divide tal cual (`escala_distinta`, también en el diagnóstico de `evaluar`), y una moneda o base desconocida junto a una conocida, o dos bases distintas, no calcula (`moneda_distinta`); un operando `corregido` o `confirmado` cuenta como aprobado, así que se alinearon `SPECS.md` y el test con el código. En la tabla Moody's de prueba, el EBITDA sin moneda deja el margen publicado `no_calculable`. Sobre las predicciones de `20261201-030655-extraccion-18ae9b` (2062 informes de `dev` y `test`), la regla nueva da los mismos 6298 derivados que la vieja: ninguna columna mezcla moneda, base ni escala.

## 06b · D01d · Reglas: tablas que no se ubican y rótulos sin alias

Cerrada el 2026-12-01.

Registrada por la persona el 2026-12-01, fuera de orden (03n y 03o `pendiente`), después de revisar a mano 10 informes de `dev` (54 de 78 métricas faltantes estaban en el informe). Decisiones del agente a pedido de la persona (en la spec, revisión previa 1 a 6): continuación en las reglas y no en la ingesta (evita reingerir), zona solo de encabezado (`Zona.encabezado`), alias comunes y de Moody's; «Flujo generado por las operaciones» de Moody's sin alias. La revisión independiente encontró tres fallas (zona del año móvil sobre párrafos, continuación con título en el medio y tras tablas de portada), corregidas con test; al corregirlas, el encabezado de página «Finanzas Corporativas» que Docling deja como título cortaba continuaciones reales: un título repetido en otra página no cuenta. Medición de las reglas sobre los 2102 informes de `dev`, celda por celda contra `main`: 15.661 celdas nuevas en 993 informes, ninguna anterior perdida ni cambiada; grupos con la misma clave y otro valor, de 1.274 a 1.420. `evaluar --split dev` (259 informes; `20261201-135849-extraccion-94dba6` en `main` contra `20261201-141026-extraccion-c4f757`): aciertos en métricas de 12.683 a 14.481 con 2.258 extraídos más (80 % de lo nuevo acierta); F1 sube en las 14 métricas (flujo de fondos libre 58,1 → 83,8 %, resultado neto 69,2 → 82,9 %, FCO 68,5 → 79,9 %, ventas 55,8 → 63,6 %); los duplicados suben (flujo de fondos libre 27 → 71, `cfo_deuda` 155 → 219). Desvío: `pytest -q backend/experimentos/tests` da 2 fallas en `test_agent_pipeline`, igual que en `main` antes del cambio. Arreglos de la revisión del PR #32 (2026-12-01, a pedido de la persona): la continuación se une a la anterior como una sola tabla (`documento.unir`, `Resultado.unidas`), así el completado y los ratios no la ven como dos, y donde empieza cada parte rige lo que declara su contexto (sin eso, LUZTRES mezclaba ARS y USD); cortan la continuación los títulos y los textos que anuncian otra tabla («Anexo…», el contexto de una zona), no cualquier texto («Flujo de Caja» cortaba continuaciones reales); un encabezado de página es el mismo texto en otra página a la misma altura (el criterio «repetido en otra página» ignoraba títulos reales; «en la mitad de las páginas» cortaba continuaciones de AESA); la zona `&ltm` no mira la portada (como respaldo del anexo perdía la tabla de indicadores de 4 Moody's) y su tabla queda sin título. Medición de las reglas sobre los 2102 informes de `dev`, celda por celda: contra `main`, 14.317 celdas nuevas en 982 informes, ninguna perdida ni con otra escala o moneda, y 228 métricas automáticas pasan a `pendiente` por `clave_repetida` (241 con el PR); contra el PR, 1.409 celdas menos (582 del resumen de portada de Moody's, 505 con el mismo valor que el anexo; 827 de la segunda tabla de FIX en USD o «Cifras Consolidadas», tras un título), `clave_repetida` 9.903 → 9.760, derivados 6.028 → 6.945 y llamadas pagas de métricas 5.709 → 5.254. `evaluar --split dev` (solo reglas; `main` `20261201-184949-extraccion-9f4c05`, PR `…-8982bf`, arreglos `…-ac2a26`): los mismos aciertos que el PR en las 14 métricas (`deuda_total` 938 → 940) con menos extraídos, y F1 igual o mayor en todas (montos 74,1 → 74,2 %, ratios en % 70,4 → 70,8 %, en veces 75,1 → 75,3 %; `cfo_deuda` duplicados 219 → 209).

## 07 · D02 · Validación y señales de confianza

Cerrada el 2026-12-01.

Decisiones acordadas con la persona antes de implementar (con revisión independiente posterior del código y de `docs/metricas.md`):
- **Duplicados consistentes intra-informe (D10, opción A):** cuando la clave natural de métrica está una vez en cada tabla y todos los pares son el mismo valor en escala base (`ratios.derivados.claves_resueltas`, la regla de «mismo dato en dos tablas»), `base.escribir` (`_resolver_consistentes`) conserva en SQLite únicamente la observación de mayor precisión (`_precision_base`, desempate no `pendiente`, luego orden), después de evaluar `confianza` (conserva `coincide_en_otra_tabla` y evita `clave_repetida`). La extracción cruda completa se mantiene en `runs/<run_id>/predictions/<doc_id>.json` como respaldo auditable y reproducible mediante `oversaight cargar --run`.
- **`validacion.py` (capa 4):** severidades `"bloquea"` (`page_out_of_range`, `quote_not_found`, `value_not_on_page`, `rating_not_in_evidence`) y `"revision"` (`quote_wrong_page`, `evidence_unverifiable`, `value_wrong_column`, `kind_mismatch`, `interim_12m`, `short_fiscal_year`, `value_missing`, `value_ambiguous`, `nota_fuera_de_escala`, incluyendo notas del LLM). Soporta tablas partidas (`paginas_por_fila` + `procedencia`) y derivados exentos de `value_not_on_page`; la columna se valida con el encabezado y el cierre que rigen en la fila del valor (`tablas.vigentes`).
- **`confianza.py` (capa 4) y `config/sistema/confianza.yaml`:** 28 señales determinísticas (`ETIQUETAS`), `cerrado_candidato` booleano estricto (incluye incidencias completadas por el LLM con `clave_completa` y `coincide_reglas_llm` evaluando `evidence[-1]`, nunca datos de regla pura sin respaldo ni derivados ni duplicados reales `clave_repetida`), y `puntaje` 0–1 reproducible solo para ordenar cola (nunca mostrado en UI ni auto-declarado por el LLM). `literal_ambiguo` captura `parse_value().ambiguo`, separador único seguido de 4 dígitos y literales con separador sin perfil; `periodo_en_encabezado`, `escala_en_encabezado` y `fila_con_alias` miran la fila de la cita en la tabla citada, con lo que rige en esa fila al recorrerla como `leer` (`tablas.vigentes`, contexto desde la tabla anterior: `ubicar.contexto_de`).
- **Base, UI y flujos (`0010_confianza.sql`):** columnas `confianza`, `cerrado_candidato` y `puntaje` en `pendiente` y vista `v_pendiente_estado` (`PRAGMA user_version = 10`; `escribir.guardar` exige la base migrada). `extraer`, `completar` (`aplicar`/`reaplicar` devuelven además el contexto de cada dato del LLM, con `propuestas.vigentes()` y sus `lecturas`) y `cargar` escriben/cargan `confianza/<doc_id>.json`; la bandeja HITL muestra «Señales de confianza» (✔/✘) y «No se cierra solo» sin mostrar `puntaje`, y `revision.acciones` copia las señales de `pendiente.confianza` a `decision.senales_vistas`.
- **Evaluación (`evaluacion/`) y `docs/metricas.md`:** `evaluar` genera `evaluacion/etiquetas.jsonl` y la sección «¿Las señales sirven?» en `reporte.md` estrictamente sobre `dev` (incluso con `--split all` o `test`), contando una vez cada ítem principal (incluidos factores y excluyendo atributos y USD). `docs/metricas.md` documenta resultado, confianza, alarmas A/B/C, ejemplos reales de `dev` (`exp-004b` y `exp-005`) y guía de ajuste, enlazado desde `AGENTS.md` (dentro del tope de 4.500 bytes).
- **Hallazgos corregidos tras la revisión independiente:** `_campos_confianza` en `base.escribir` fuerza `cerrado_candidato = 0` y agrega `clave_repetida` a `faltantes` cuando la escritura en staging marca duplicado; encabezados multi-fila con año suelto (`2023`/`2022`); `escala_en_encabezado` contempla celdas vacías tras el rótulo; se retiró `informe_sin_emisor` inalcanzable de `_FALTA_REGLA` y se agregó `short_fiscal_year` a `_REVISION_CRITICA`; `docs/metricas.md` y `base/README.md` se alinearon con los campos exactos de `etiquetas.jsonl`, `ERRORES`, `GRUPOS` y DDL `0010`.
- **Segunda revisión (2026-12-01), verificada contra `dev` y con `extraer --all --force` sobre una copia de la base (`reglas/` idéntico):** la columna, el período y la escala se leen con el encabezado del bloque de la fila (`tablas.vigentes`), no con el primero de la tabla ni con la escala de la tabla anterior; la cita de una nota del LLM se busca en el fragmento de la sección; `lecturas_unanimes` compara por valor numérico igual (no con la tolerancia del literal menos preciso), toma la respuesta del período pedido aunque el LLM lo abrevie y en notas empareja por instrumento y nota; un derivado queda `automatico` si sus operandos repetidos se resuelven en la base, salvo que alguna copia esté `pendiente` (529 derivados en la corrida completa); `comparar_dos_tablas` y `claves_resueltas` comparten `en_escala_base`. Dudas que quedaron para la persona, en `docs/abierto.md`: `fila_con_alias` en métricas `null` del LLM y `evaluar` puntuando las dos copias de un duplicado resuelto.
- **Al traer D01d de `main` (2026-12-01), por decisión de la persona:** la validación y la confianza ven la tabla que las reglas unieron con su continuación como la leyeron (`ubicar.de_ref` con `Resultado.unidas`: una sola tabla, con el contexto de cada parte), así que un dato de la continuación ya no pierde `cita_literal_encontrada`, `fila_con_alias`, `periodo_en_encabezado` ni `escala_en_encabezado`. `tabla_partida_entre_paginas` cambia de sentido (opción C de tres): ya no marca todo dato de una tabla con filas en dos páginas, sino el dato cuyo período sale de un encabezado de otra página, la una la ingesta o las reglas; solo en métricas y con variante (hace falta recorrer los encabezados). `completado/pedidos._tabla` usa la misma función. Lo que el LLM cita de una tabla lleva la página de la fila donde termina la cita, ubicada por posición en el fragmento (`Pedido.pagina_de`; una segunda revisión independiente encontró que buscar filas contenidas en la cita tomaba filas vacías o cortas de la continuación), no la de la primera parte; `aplicar` la corrige también en las propuestas ya guardadas (la huella no cambia, no hay que volver a pagar `completar`), y una cita de una métrica se busca en la tabla unida aunque abarque las dos páginas. Lo encontró la revisión independiente del merge; ya pasaba con las tablas que une la ingesta.

## 08 · D03 · Router

Cerrada el 2026-12-01.

Decisiones de la persona (en la spec, revisión previa 1 a 10): sin umbral de puntaje; gate con cota Clopper-Pearson ≤ 2 % y n ≥ 150 por grupo y versión, con el pase a `autonomous` escrito por la persona; auditoría del 5 % y muestra del 10 % de los `null_confirmado` por hash de la semilla, el `doc_id` y la clave; motivo, grupo y versión en `pendiente` y copiados a `decision`; incidencias `revision` sobre datos de regla van a `duda_router`; `modelo_respondio` como columna de `propuesta_llm` (las propuestas anteriores quedan con versión incompleta, `respondio -`, y nunca aprueban solas); la `0011` también rehace `v_*_vigente` y la bandeja para que nada bloqueado o en revisión pase a vigente solo. **Desvíos:** no se corrieron los tests de experimentos (la spec no toca experimentos, por decisión de la persona); la revisión independiente fue un code review de un agente que no la implementó, que dejó `_cargar_prediccion` sin el `corrida` opcional, `docs/metricas.md` en su orden y la duda de paralelizar `extraer` (~3,7 s por informe, casi todo en la etapa `base`) en `docs/abierto.md`. `evaluar` sobre una corrida de `extraer` mide solo las reglas (`predictions/` y `confianza/` se escriben antes de reaplicar lo del LLM), así que la tabla de los grupos del LLM salió de una corrida de `completar`. **Verificación:** `20261201-221900-completado-cf7c1b` (259 informes de `dev` con planilla, 0 errores, USD 0,11; 498 propuestas nuevas, todas con `modelo_respondio`). El router decidió 13.700 aprobados, 11.940 a revisión (`informe_pendiente` 6.604, `duda_router` 3.579, `candidato_en_calibracion` 1.349, `duplicado` 408) y 26 bloqueados; de 1.087 `null_confirmado`, 102 en `muestra_null` (9,4 %). Cruzado dato por dato con la base: lo aprobado está en el registro final y no en `pendiente`, lo demás con el mismo motivo, grupo y versión; ningún dato del LLM se aprobó solo; `bloqueado` sí y solo sí hay `bloquea`; todo `candidato_en_calibracion` es `cerrado_candidato`; nada en revisión sin decisión está en `v_*_vigente`. La tabla por grupo de `evaluar` se reprodujo desde `etiquetas.jsonl` con la cota de `scipy` (diferencia ≤ 1e-15 con `router.cota_error`). Con las planillas habilitarían los factores (FIX: 964 candidatos, 8 errores, cota 1,5 %; Moody's: 638, 0, cota 0,5 %); FIX · métrica · incidencia da 339 candidatos y 11 bien (184 `duplicado` y 144 `valor`: las dos copias del mismo dato en dos tablas, duda abierta de D02), y las notas con incidencia no llegan (FIX 7, Moody's 13, errores `inexistente`). Ningún grupo puede pasar a `autonomous` todavía: el gate cuenta decisiones de la bandeja, no planillas, y casi todas las propuestas tienen versión incompleta. Specs revisadas: D05, D07 y D13 corregidas (motivo en `decision` y lo bloqueado en la cola, de D03); D03b, D0l, D12, D0m, D08 y D09 sin cambios.

## 08b · D03b · Vigilancia de la autonomía

Cerrada el 2026-12-01.

Decisiones y confirmaciones de revisión previa: ventana de 150 auditorías al azar (`auditoria_azar`), bandas de doble o mitad con mínimo 30 datos en la corrida y piso del 1 % para líneas de base menores al 1 % (dispara al llegar al 2 %), línea de base calculada sobre las corridas del período en `calibration` y mostrada por `oversaight autonomia` para copiarla a `config/sistema/autonomia.yaml`, bajada persistida en la tabla solo-alta `autonomia_baja` (`0012_vigilancia.sql`, sin escribir `config/`), alarma C evaluada al iniciar cada corrida que rutea y alarma B al cerrarla, y consulta de bajadas en `router.decidir` (`baja_vigente`: vuelve a `autonomous` solo con una `fecha` estrictamente posterior en el yaml, reiniciando la ventana de auditoría desde esa fecha). **Desvíos:** módulo nuevo `vigilancia.py` en Capa 4 (junto a `router.py`, para respetar los topes de tamaño); `runs/<run_id>/router/<doc_id>.json` suma cuatro booleanos (`cerrado_candidato`, `difiere_reglas_llm`, `lecturas_unanimes`, `llm_agotado`) porque `confianza/<doc_id>.json` en `extraer` se escribe solo con reglas y `cargar` no lo escribe (con fallback a `confianza/` para corridas anteriores como `20261201-221900-completado-cf7c1b`); `router.fechas_baja` devuelve `{}` si `user_version < 12` para no romper el test legado `test_migrar_de_v5_a_v6`; no se corrieron `backend/experimentos/tests` (por pedido de la persona) ni `test_ui_smoke.py` (queda bloqueado en el entorno headless de Streamlit; `frontend/` no se tocó). **Revisión independiente (`research`):** sin hallazgos bloqueantes; sumó combinar `|respondio -` en `evaluar_alarma_b` para detectar fallas del proveedor en `llm_agotado`, limpieza de código muerto en `test_criterio_4`, y documentación de `evento = baja` en `ARCHITECTURE.md`. **Verificación:** `ruff check` verde; 510 tests del sistema en verde (excluyendo `test_ui_smoke.py`); base local migrada a v12 salteando `30500179151-BOLDT-FIX-20230809` sin reextraer el corpus; `oversaight autonomia` muestra los 12 grupos y versiones con `yaml=calibration`, `efectivo=calibration`, ventana `0/150` y los cinco indicadores sobre los 259 informes `dev` de `20261201-221900-completado-cf7c1b`. Specs pendientes revisadas (`08c-D05` y `10b-D13`): sin cambios.

**Segunda revisión (2026-12-02):** la línea de base que muestra `autonomia` (en `calibration` y en `autonomous`) suma la variante `|respondio -` igual que la alarma B (antes la alarma la sumaba y la base no: los `llm_agotado` sin respuesta del proveedor sacaban de banda al grupo apenas soltado); un grupo `autonomous` sin los cinco indicadores de `linea_base` sigue en `calibration` y el reporte dice cuáles faltan (antes quedaba suelto sin alarma B); las fechas con zona se comparan en hora local y el `desde` de la ventana se normaliza al formato de `revisado_en`; el reporte muestra la fecha que hay que superar para volver a soltar; la alarma B corre aunque la corrida se corte; `fechas_baja` pasa a `router.py`, así `base.escribir` no importa `vigilancia` y `vigilancia.py` sale de `deploy/rutas-extraccion.txt` (cambiar el reporte o las alarmas ya no reextrae el corpus); con base < 1 % solo cuenta la subida (documentado). El criterio 7 prueba el efecto en la corrida siguiente con `escribir.guardar` y un candidato armado: el LLM falso de la fixture solo confirma `null`, así que por la CLI no hay candidatos del grupo. Verificación: `ruff check` y `pytest -q` en verde; `extraer --force` sobre 15 informes `dev` de FIX con una copia de la base y `oversaight autonomia` sobre esa copia.

## 08c · D05 · Staging de lo pendiente

Cerrada el 2026-12-02.

Decisiones de revisión previa (la spec, puntos 6 a 11):
- **Fila `null`:** sin migración. Clave del pedido, `ruta` `null:<campo>`, y `dato` con `clave`, `tipo`, `campo` y
  `value` `null`; las métricas suman `metric` y `kind` del catálogo. Corregirla exige el valor (nota o enunciado),
  página y cita, y `confirmar` falla.
- **Derivados:** se recalculan solo los aprobados o decididos por una persona, y se respeta un `no_esta` humano.
  Los operandos se ligan por `DefinicionDerivado.operandos` (la spec decía `Formula`), `bloque_ref` y columna.
- **Calculadora:** su decisión no tapa una etiqueta humana del derivado, porque el gate y la vigilancia toman la
  última decisión por clave y versión.

Desvíos:
- **Migración `0013_calculadora.sql`, que la spec no preveía.** La revisión independiente encontró que la decisión
  de la `calculadora` sobrevivía al reproceso y aprobaba un derivado que había vuelto a `pendiente` (por ejemplo,
  `duda_router` o `auditoria_azar`). La persona eligió la migración: en `v_hecho_vigente` (rama de `pendiente`), en
  la cola y en sus conteos, un dato en `pendiente` cuenta como decidido solo con una decisión humana.
- **El historial sale a ciegas desde la consulta** (`historial_decisiones` sin motivo, grupo ni versión), no solo en
  la página. Vino de `/simplify`.
- **Refactor para reutilizar:**
  - `CAMPOS_HECHO` y `RUTA_NULL` en `base/escribir.py`;
  - `_derivar`, `recalcular` y `deriva_de` en `ratios/derivados.py`;
  - `_SNAPSHOT_METRICA` en `revision/acciones.py`.
- **Test de D02:** `test_ui_smoke.py::test_criterio_9` ahora filtra por métrica, porque la nota sin puntaje va
  primero en la cola.
- **Tests de versión:** los de `test_base.py` esperan la versión 13.
- **Verificación cortada:** `extraer --all --force` sobre una copia de la base, cortada a los 15 minutos (decisión de
  la persona; paralelizarla está en `docs/abierto.md`). En los 249 informes reescritos:
  - 11.048 filas en `pendiente` y ninguna con `motivo` NULL;
  - 17 `muestra_null` de 146 `null_confirmado` de datos enteros (11,6 %);
  - ningún `llm_agotado` de dato entero (la base no tiene);
  - `pendiente` idéntico a `router/<doc_id>.json` en los 249.
  La corrida usó el código anterior a `/simplify` y a la `0013`, que no cambian cómo se escriben las filas.
- **Queda en `docs/abierto.md`:** un operando con cota corregido solo en `valor` sigue sin servir.
- **No hay tests de corrección de filas `null` de notas y factores:** las prueba la misma ruta que las métricas.

**Segunda revisión (2026-12-02):** `/code-review` encontró diez fallas, antes del commit. Decisiones de la persona:
- **Manda el informe.** El derivado se recalcula con los operandos como figuran en el informe, aunque uno siga en
  `pendiente` sin revisar, y queda aprobado. Para que se vea que le falta revisión humana, `v_hecho_vigente` le pone
  el estado `operando_sin_revisar`. Cuando una persona decide ese operando, el derivado se recalcula y pierde la
  marca. El cálculo hace de verificación y de alerta: no reemplaza lo que dice el informe.
- **Derivado pendiente:** también recibe la decisión de la `calculadora`, que no lo aprueba (`0013`). La bandeja le
  muestra a la persona el valor recalculado, y confirmarlo se guarda como `corregir`, así no tapa en el gate un
  `corregir` anterior ni cuenta como acierto lo que estaba mal.
- **Fila `null` corregida:** se reescribe en cada reproceso mientras el pedido siga `null`, aunque el router ya no lo
  mande a revisar, con el motivo, grupo y versión de la decisión. Sale de `docs/abierto.md`; con decisiones de
  `null` corregidos, `pendiente` tiene esas filas además de las de `router/<doc_id>.json` (criterio 7).

Arreglos: se recalcula todo derivado salvo un `no_esta` humano (antes quedaba con el valor viejo uno vigente por
su informe aprobado); la vista no presenta la decisión de la `calculadora` como humana (método extraído, estado
propio; sale de `docs/abierto.md`); la `calculadora` conserva la página y la cita que una persona corrigió en el
derivado; corregir un `null` a 0 funciona; nadie firma como `calculadora`; `registrar_revision` migra a la última
versión, no solo hasta la 11. La migración `0013` se editó en el lugar: no estaba commiteada y la base local
seguía en la 12.

Queda en `docs/abierto.md`: marcar `operando_sin_revisar` también al escribir el informe, para el derivado aprobado
cuyo operando el router manda después a `pendiente`.

Specs pendientes:
- **Con aviso:** 08c2-D05b, 08d-D0l, 09-D07 y 10b-D13.
- **Revisadas, sin cambios:** 12-D11, 12b-D0m, 13-D12 y 14-D08.

## 08c2 · D05b · Re-auditoría a ciegas y acuerdo entre revisores

Cerrada el 2026-12-02.

Decisiones de revisión previa:
1. **Muestra a re-auditar:** sorteo reproducible del 20 % (`tasa_reauditoria: 0.20`) solo sobre decisiones humanas de
   primera ronda con `motivo IN ('auditoria_azar', 'candidato_en_calibracion')`, usando `router.sorteado` con semilla
   propia (`semilla_reauditoria: "oversaight-reauditoria-v1"`, distinta de `semilla` para no sortear el 100 % de
   `auditoria_azar`).
2. **Revisor:** se permite que quien revisa en ronda 2 coincida con ronda 1, mostrando un aviso sin revelar el nombre
   previo ni la decisión anterior.
3. **Medida y publicación:** acuerdo simple + kappa de Cohen por total, tipo de dato y motivo; documentado en
   `docs/metricas.md` y reportado en `oversaight autonomia` (evolución temporal en `10b · D13`).
4. **Criterio de acuerdo:** se reportan ambos: acuerdo en acción (con kappa de Cohen, el relevante para el gate) y
   acuerdo exacto en acción + valor/campos de dato (normalizando `valor` como `Decimal` y sin exigir misma `pagina`,
   `cita`, `valor_literal` ni `estado_revision`).

Desvíos y hallazgos:
- **Consultas directas fuera de `v_ultima_decision`:** además de `v_ultima_decision`, `v_hecho_vigente` y
  `v_pendiente_estado` (`0014_reauditoria.sql`), también filtran `ronda = 1` `_SQL_GATE` (`router.py`), `_SQL_VENTANA`
  (`vigilancia.py`), `_NULOS_CORREGIDOS` (`base/escribir.py`), `_DECISIONES_METRICAS` (`revision/acciones.py`) y
  `_SENALES_DATOS` / `_INFORME_FILTRO` / `_HISTORIAL` (`revision/consultas.py`). En `ronda = 2`, `registrar_revision`
  no arrastra `campos_corregidos`, no recalcula derivados ni actualiza `emisor`, y reconstruye el contexto desde ronda 1
  si la fila desapareció de `pendiente` y de las tablas finales.
- **`duracion_total_seg` y `duracion_revision_seg`:** siguen sumando el tiempo humano total en `decision` (ambas
  rondas), explicitado en `backend/src/oversaight/base/README.md`.
- **Base local:** `artifacts/base/oversaight.sqlite` estaba en `user_version = 12` con 0 decisiones; no hay cifra
  empírica sobre corpus real en `docs/metricas.md`.
- **UI y tests:** `test_base.py` actualizado a versión 14; `test_ui_smoke.py` se bloquea dentro del sandbox de Windows
  y corre con `BypassSandbox: true`.

Verificación: `uv run ruff check` en verde; `530 passed` en la suite principal + `12 passed` en `test_ui_smoke.py`
(incluido `test_criterio_4_bandeja_reauditoria_es_a_ciegas`); revisión independiente (`research`) sin hallazgos
bloqueantes.

Specs pendientes:
- **Con aviso:** `08d-D0l`, `09-D07` y `10b-D13`.
- **Revisadas, sin cambios:** `12-D11`, `12b-D0m`, `13-D12`, `14-D08` y `15-D09`.

## 08d · D0l · El catálogo de informes en la base

Cerrada el 2026-12-02 por pedido de la persona tras la verificación independiente del código.

- **Catálogo y respaldo.** La migración 15 crea las tablas. La carga de ambos CSV y la migración 16 que
  enlaza los informes al catálogo se confirman juntas. El respaldo local quedó con 2102 informes de desarrollo,
  156 de benchmark, 39 del holdout y 375 de producción. Se restauraron también las 77 presentaciones salteadas.
- **Entorno.** En producción la revisión, la vigilancia, el router y el monitoreo ven los cuatro grupos.
  En desarrollo se ocultan los 39, también al buscar texto y elegir el informe previo. La ingesta y la
  extracción recorren el catálogo entero. La evaluación usa desarrollo y benchmark.
- **Verificación independiente.** En una copia real migrada de v14 a v16 se compararon las 12 tablas
  y las 10 vistas preexistentes. Se conservaron los conteos y el contenido; `foreign_key_check` quedó
  vacío. El ensayo de `desplegar.sh` usó un informe sintético y dobles de Git, GitHub y Docker.
  La carga, la ingesta y la extracción ejecutaron la CLI y el registro terminó en `ok`.
- **Correcciones de la revisión.** Dos descargas simultáneas conservan ambas URL. Un duplicado por hash
  respeta el nombre del emisor registrado en la base. Revisión comprueba el catálogo seleccionado antes
  de abrir un artefacto local y `autonomia` muestra cómo cargar el catálogo si falta.
- **Simplificación.** Un revisor dedicado verificó la selección por identificador, la serialización común
  de los informes ocultos y la limpieza de un PDF parcial al revertir la transacción. Tras los cambios
  repitió 38 pruebas focalizadas y confirmó el resultado. Ruff pasó. En la suite final pasaron 547
  pruebas del sistema y las 12 de interfaz en una corrida aislada. En experimentos pasaron 244;
  las cuatro pruebas lentas quedaron fuera por el filtro del repositorio.
- **Alcance del cierre.** La persona aceptó la verificación de código y los ensayos locales para el cierre.
  La descarga contra la CNV real y el primer despliegue en producción quedan como comprobaciones operativas.
  Cada CSV se publica por reemplazo atómico. Si dos exportaciones se solapan con nuevas altas, la última
  en escribir puede publicar una instantánea anterior. Una exportación posterior regenera ambos respaldos.
- **Specs pendientes revisadas.** D07, D13 y D0m actualizadas por el requisito de carga inicial y las
  diferencias entre operación y evaluación. D11, D12, D08 y D09 revisadas sin cambios.
- **Desvío del criterio 13.** La carga inicial no quedó en `desplegar.sh`, sino en el servicio `catalogo` de
  Compose (`deploy/preparar_catalogo.py`), del que depende `ui`. Así funciona aunque el primer deploy corra el
  script del commit anterior. El test ejecuta `preparar_catalogo.py`; `desplegar.sh` se ensayó con dobles.
- **Revisión posterior al cierre (2026-12-02).** En desarrollo, `monitorear` vuelve a rechazar el benchmark
  (`test`); en producción corre sobre todo. Las lecturas del catálogo pasan a `base/catalogo.py`, que reemplaza
  a `base/leer.py` en `deploy/rutas-extraccion.txt`: un cambio en las consultas de la interfaz no reextrae.
  Una salteada repetida por dos descargas simultáneas ya no falla. El error de la migración 16 nombra los
  informes sin su fila y mira solo `informe`. La reclasificación del servidor quedó como comando en
  `deploy/README.md`. Se quitaron `leer.particiones`, los alias de `revision.particion` y las conexiones
  opcionales.

## 08e · D0n · Comandos en paralelo con un solo escritor en la base

Cerrada el 2026-12-02. La persona descartó correr la verificación en Linux y macOS: se reemplazó por una
revisión contra la documentación de cada sistema y por el CI en `ubuntu-latest`, que corre los tests de
D0n con procesos `spawn` reales.

- **Alcance acordado.** `extraer` y la carga de predicciones con `cargar --run` reparten la preparación por
  informe. `completar` conserva las lecturas en hilos, el tope de gasto y su recorrido de CPU. El nombre de
  cada emisor conserva el orden lógico de entrada. En la muestra había 17 CUIT con nombres impresos distintos.
- **Perfil previo.** Veinte `dev` del mismo lote. La etapa reglas sumó 31,929 s y la etapa base 36,284 s.
  Dentro de base, la reaplicación sumó 2,685 s, los nulos del LLM 1,918 s, la confianza 31,199 s, el ruteo
  y armado de filas de datos/nulos 0,051 s, los fragmentos 0,436 s y las transacciones 0,213 s (0,59 %).
  El resto corresponde a configuración, armado adicional y salida. El pico del proceso fue 226,4 MiB.
  Las alarmas C y B tardaron 0,008 s y 0,001 s con la configuración y el historial de esta copia.
- **Decisiones de rendimiento.** Se conserva `synchronous=FULL` y la espera de 5 s. Las reglas ya habían
  calculado la confianza sobre la extracción con derivados (29,663 s de los 20 informes). Se reutiliza ese
  resultado cuando reaplicar las propuestas deja una extracción igual y no aporta contexto LLM.
- **Medición de 200 dev.** Los 200 ya estaban extraídos en la base inicial. El CLI tardó 643,73 s en la versión
  previa, 410,71 s con el cambio y un proceso, 82,17 s con seis y 72,98 / 70,14 s con once. Con once se pasó
  de 18,64 a 164,43–171,08 informes/min (8,82–9,18×). Se conservaron las tablas, las 800 salidas JSON por
  informe y las filas del CSV. Detalle y selección reproducible en la
  [ficha de rendimiento](../reports/experimentos/rendimiento-extraccion-paralela/README.md).
- **Recarga.** `cargar --run` con once procesos escribió las mismas 200 predicciones en 68,67 s, sin
  errores. Se verificó el identificador de corrida de origen y la igualdad de las tablas con la extracción.
- **Documentación de referencia.** En WAL se permite un solo escritor a la vez y un lector activo puede
  impedir completar un checkpoint. El pool usa explícitamente `spawn` para los tres sistemas y limita
  a 61 el valor automático en Windows. [SQLite WAL](https://sqlite.org/wal.html),
  [pragmas de SQLite](https://sqlite.org/pragma.html) y
  [ProcessPoolExecutor en Python 3.13](https://docs.python.org/3.13/library/concurrent.futures.html#processpoolexecutor).
- **Revisión independiente.** Un corte durante la entrega podía dejar predicciones sin su escritura.
  Se difiere Ctrl+C hasta terminar la entrega y se drenan los trabajos iniciados. Se comprueba la revisión
  humana desde otra conexión durante la espera y el caso de corregir un dato nulo que ya había sido preparado.
  El inicializador quita las variables de clave del proveedor del entorno heredado por los trabajos.
- **Verificación en Windows.** `uv run ruff check` pasó. `uv run pytest -q` dio 577 aprobados y un aviso de
  deprecación de SQLAlchemy en MLflow. La CLI de uv con dos informes dev y `--procesos 2` terminó con cero
  errores. La pasada de simplificación fue manual porque la sesión no disponía del comando `/simplify`.
  Tres revisores independientes comprobaron código, pruebas y documentación.
- **Documentación y continuidad.** Se actualizó el punto de escritura del reproceso en D07. D0m, D08 y D09
  se revisaron sin cambios. Sigue abierta la pregunta sobre el reloj de `completar`. En Compose, `tareas`
  recibe la variable de procesos del entorno, con dos procesos por defecto para su límite de tres CPU.
- **Linux y macOS, según la documentación.** `spawn` explícito: no cambia con `forkserver`, el valor por defecto
  de Linux desde 3.14. El proceso de trabajo relee el ejecutable de uv como `__mp_main__`, protegido por su
  `if __name__`. Ctrl+C llega a todo el grupo de procesos: los de trabajo lo ignoran y el principal lo difiere.
  `os.process_cpu_count()` respeta la afinidad en Linux, pero no el `cpus:` de Compose (por eso `tareas` fija
  `OVERSAIGHT_PROCESOS`), y en macOS cuenta los núcleos de eficiencia: los dos casos quedaron en `README.md`.
  El tope de 61 procesos es solo de Windows.
- **Proceso de trabajo caído (revisión de cierre).** Si el sistema mata un proceso de trabajo (OOM), el pool
  queda roto: los informes en curso registran su error y la corrida se corta con `BrokenProcessPool`, sin
  procesar el resto. No es una regresión (antes el OOM mataba el comando) y `extraer --all` sin `--force`
  retoma. Por pedido de la persona, toda corrida deja al salir un evento `cierre` (`completa` o `cortada`, con
  el motivo) y la barra lateral de la web muestra las últimas cinco: estado, informes procesados sobre el total
  y errores. Una corrida matada a la fuerza (OOM del principal, `docker stop`) queda `sin cerrar`, con la hora
  de su último evento. Lo comprueban `test_d0n_fallo_del_proceso`, `test_d0n_interrupcion_…` y
  `test_d0n_barra_lateral_muestra_como_termino_la_corrida`. Specs pendientes revisadas sin cambios: D07, D08.

## 08f · D0o · Deploy sin reextracción y con respaldo de la base

Cerrada el 2026-12-02. El código y los tests entraron en `main` en el PR #40 junto con D07 y D07e.
El deploy conserva las extracciones. Ante una migración pendiente, `base.migrar` guarda la base de versión
mayor que cero en `<base>.antes-v<N>` y propaga un fallo del respaldo antes de aplicar el SQL. La barra lateral
lee la versión en SQLite y admite ambos formatos del registro de deploy.

- La persona confirmó la carga inicial del corpus entero una vez. La verificación en el servidor queda en 09e,
  que trae el script nuevo antes del primer despliegue. La base local estaba en v16 (rama en v17). En esta
  revisión se consultó solo su versión. Las pruebas usaron bases temporales.
- La revisión previa encontró en la guía de arranque una orden para reextraer todo en producción. Se retiró
  y se documentó la prueba de un informe sobre una copia. Reextraer genera UUID nuevos y las revisiones quedan
  en los anteriores. `completar` reutiliza una propuesta del informe si la huella coincide.
- Verificación con el entorno instalado (`uv run --no-sync`): Ruff pasó. Suite rápida: 563 aprobadas, 16
  omitidas y un aviso de deprecación de MLflow/SQLAlchemy. Pasaron las siete pruebas específicas de respaldo,
  deploy y barra lateral. La revisión independiente del cierre corrigió los permisos y el orden de parada y
  reactivación en la restauración. Se comprobó la sintaxis Bash del bloque.
- Specs pendientes revisadas: D07 recoge el orden real del despliegue, D07f da por resuelta la corrección de
  la guía sobre UUID y D0p amplía el procedimiento de restauración con el respaldo diario. D07e y D0q siguen
  sin cambios. Los hallazgos de la revisión original del PR sobre temporales, migraciones sucesivas, exclusión
  de tareas y reintentos del deploy siguen en D07f y D0p.

## 09 · D07 · Base de datos: métricas versionadas con identidad propia

Cerrada el 2026-12-02. El PR #40 incorporó el esquema v17 con el deploy de D0o y la revisión humana de D07e.
Cada métrica, calificación y factor tiene UUID e historia por etapa. El catálogo identifica la extracción
vigente. Reextraer asigna UUID nuevos y las revisiones previas se pueden consultar por su UUID original.

- El router escribe al extraer, para que la bandeja esté disponible antes del completado. Al completar, agrega
  versiones cuando cambian los datos o el ruteo. Lo que toca el LLM pasa por revisión. Para duplicados
  consistentes entre tablas se conserva la regla de precisión de D10. Las definiciones de notas de FIX
  entran al glosario. La autonomía por grupo quedó desactivada y los embeddings pasaron a D09.
- La revisión independiente reprodujo una falla en la que las reglas releían ventas por 200 después de
  haber guardado 100. Si el LLM completaba el período, el sistema atribuía los 200 al mismo UUID.
  Ahora compara datos y evidencia de las reglas con la primera versión de la extracción, usando la misma
  deduplicación. La prueba falló antes del cambio y luego verificó el rechazo y la historia intacta.
- La base local estaba en v16. Se consultó solo su versión. En bases temporales se probó la migración
  desde v16 con datos extraídos y el rechazo ante decisiones humanas o propuestas del LLM. Para volver
  atrás tras esa migración se restaura `<base>.antes-v16` con el procedimiento de `deploy/README.md`, §8.
  La preparación de producción y los controles en el servidor corresponden a 09e.
- Verificación con el entorno instalado (`uv run --no-sync`). Ruff pasó. La suite rápida dio 564 aprobadas,
  16 omitidas y un aviso de deprecación en MLflow/SQLAlchemy. Pasaron los ocho criterios, incluido el
  recorrido por CLI desde la extracción hasta la lectura de la historia con un LLM falso. Se revisó la
  simplificación del diff manualmente y un revisor independiente comprobó el arreglo.
- Se ajustaron D07e (orden real del merge), D13 (atribución de cierres y revisiones), D11, D0m, D12,
  D08 y D09 (lecturas, vigencia y bandeja). D07f conserva la recarga de corridas, la trazabilidad de
  ejecuciones y el caso de duplicados al completar. También recoge el inicio tardío de `monitorear` si
  falla antes de guardar el resultado. D0p y D0q se revisaron sin cambios adicionales.

## 09b · D07e · Revisión humana sobre las métricas versionadas

Cerrada el 2026-12-02. Las decisiones sobre métricas, calificaciones y factores agregan una versión
`revision` con autor, duración, notas y señales. Corregir un campo opcional permite dejarlo en `NULL`.
Los duplicados se resuelven por UUID. La re-auditoría a ciegas y la autonomía por grupo siguen desactivadas.

- La persona resuelve primero el CUIT o la fecha del informe. La bandeja recupera el ruteo de cada dato y
  conserva las dudas que todavía requieren revisión. Un derivado pendiente que cambia por una corrección
  sigue en la bandeja con la última etapa `calculo`. La API comprueba la versión y la cabecera vistas.
- La prueba manual detectó que editar el valor y confirmar podía guardar el original y pasar al siguiente
  informe. El formulario ahora envía la acción con sus campos y exige «Guardar corrección» si hubo cambios.
  El comprobante identifica el dato guardado y permanece hasta que la persona elige continuar.
- En la prueba final sobre una copia v17 de desarrollo, la persona corrigió `cfo_deuda` del período 2019
  del informe `30500179151-BOLDT-FIX-20230809`. La versión 3 del UUID `a514d239-2676-4a4f-953f-cea6ccea9d7c`
  conservó el literal `33333,319547289432625869882860`, la decisión `corregir`, el autor `ignacio` y la
  nota `codex`. Se cotejó el comprobante con SQLite, la ficha y la salida del UUID de la bandeja.
- Verificación independiente con pruebas de regresión y Chrome sobre bases de prueba. Ruff pasó. La suite
  rápida dio 573 aprobadas, 16 omitidas y un aviso de deprecación de MLflow/SQLAlchemy.
- Se dividió 09c por tema con aprobación de la persona. D07f incorpora la procedencia del nombre del emisor
  en la próxima migración. En v17, completar ya conserva el nombre. D07g cubre períodos incompatibles,
  volver a revisar desde la ficha y la historia de factores. D0p y D0q actualizan sus referencias.
  La comprobación en el servidor corresponde a D0q. D13 y D0m se revisaron sin cambios.

## 09c · D07f · Correcciones de la revisión de D0o, D07 y D07e

Cerrada el 2026-12-02. Se verificaron los ocho criterios y la adjudicación de discrepancias incorporada
durante la revisión con la persona.

- Una primera carga de predicciones exige una corrida de extracción. Para recargar la vigente se compara
  la predicción original bajo el bloqueo de escritura. Desde v18 se conserva su huella completa. En filas
  heredadas de v17 se compara lo recuperable. Otra extracción vigente o una predicción alterada da error.
- Las reglas se verifican antes de armar los pedidos y de nuevo al escribir. El caso de las dos lecturas
  inicialmente iguales ya pasaba con la comparación original. Se verificó por separado que un cambio real
  de las reglas deja cero llamadas y cero propuestas del informe.
- Dos datos iguales cuentan una vez. Se prioriza al revisado, a la regla limpia y a la primera posición.
  Ante dos decisiones humanas incompatibles se suspenden ambos UUID. La tercera persona ve las alternativas,
  sus autores y citas. Al elegir conserva toda la historia y al corregir debe resolver la diferencia.
  El control de identidad usa el nombre de revisor de la aplicación. La versión vista se exige para todo el grupo.
- Un pedido sin respuesta para su huella actual conserva lo anterior. La revisión independiente detectó que
  dos tablas podían generar pedidos distintos con la misma ruta de ausencia. Ahora se emparejan por pedido y
  UUID. Cuando el reemplazo de un `null` es único, el enlace señala al UUID que sobrevive a la deduplicación.
  Los casos de cabecera ya resuelta y de adjudicar un antiguo `null` corregido también se probaron.
- La migración conservó nueve versiones de tres tipos en testing, los seis triggers y los nombres de emisor.
  Se restauró el respaldo `<base>.antes-v17` en testing y se repitió la migración con `foreign_key_check` vacío.
  La base local habitual estaba en v16 y solo se consultó su versión. Se probó la bandeja y la ficha en
  Streamlit con datos sintéticos y se verificó la adjudicación en la base.
- Se simplificó el diff manualmente y se hizo la revisión independiente. `uv run ruff check` pasó.
  `uv run pytest -q` dio 589 aprobadas, 16 omitidas y un aviso de deprecación en MLflow/SQLAlchemy.
  Se actualizaron D07g (la ficha ya muestra factores), D13 (cierres vigentes) y D08 (qué puede importar).
  D0p, D0q, D11, D0m, D12 y D09 se revisaron sin cambios.

## 09c2 · D07g · Calculadora, interfaz y trazabilidad de las corridas

Cerrada el 2026-12-02. Se verificaron los cinco criterios con bases temporales y datos sintéticos.

- Para calcular un ratio deben coincidir el cierre, la cantidad de meses y el tipo de período de los
  operandos. Si difieren, la ficha y la bandeja explican la discrepancia. Un derivado automático existente
  conserva su UUID con una versión sin valor. Prevalece la decisión humana sobre un derivado revisado.
  Si al corregir los períodos la fórmula resulta calculable por primera vez, se crea el UUID con evidencia
  y ruteo cuando los operandos son inequívocos y el ratio no está publicado.
- La revisión independiente detectó cálculos que usaban el valor original después de una corrección humana,
  un margen que desaparecía al repetir el completado con lecturas unificadas y predicciones históricas que
  podían publicar un ratio de períodos distintos al cargarse por primera vez. Se corrigieron y se probaron
  por las entradas de revisión, completado y carga, incluida la recarga de la predicción original.
- En Streamlit se volvió a revisar una venta descartada desde su ficha. El historial quedó en el mismo UUID
  después de guardar. Se comprobó la historia de calificaciones, métricas y factores. La interfaz presenta
  los errores de migración, de bloqueo y del JSON de despliegue. También se reprodujo el bloqueo al cambiar
  un filtro con la caché ya cargada y la consulta volvió a funcionar al liberarlo.
- Descarga, extracción y monitoreo registran el inicio antes del trabajo y conservan la hora real del cierre
  aunque SQLite esté bloqueada. La próxima apertura de escritura recupera la marca de esa base. Se probó
  un bloqueo real en Windows y en Linux, con dos escritores, un cambio de zona horaria y un reintento.
  `cargar --run` recuperó el cierre y un único resultado de monitoreo del JSON.
- Docker y Compose construyeron la etapa `revision` sin pasarle el SHA, como hace el script anterior en
  el primer deploy. Dentro del contenedor, `registro.commit()` devolvió el mismo SHA que `git rev-parse HEAD`.
  BuildKit comprobó los archivos incluidos y excluidos del contexto y validó el target `ui`. Se probaron
  además una rama empaquetada, HEAD desacoplado y un archivo de fuentes con SHA explícito.
- Dos escritores migraron de v15 a v18 conservando una sola copia v15, que pudo abrirse.
  El preparador conservó el catálogo existente sin CSV. Se comprobaron las claves foráneas y la limpieza
  del temporal ante un error posterior a la copia. La base local habitual siguió en v16.
- En el índice de búsqueda, los rótulos del glosario de FIX se excluyen dentro del anexo del dictamen
  y se conservan en fundamentos. Se ajustaron 09d (respaldo previo y cierres pendientes por base) y 10b
  (revisiones sucesivas del mismo UUID). Se revisaron 09e, 12, 12b, 13, 14 y 15 sin cambios por 09c2.
- Se simplificó manualmente el diff al no estar disponible `/simplify`. Dos revisores independientes
  contrastaron la implementación con los criterios y repitieron los casos que habían fallado.
  `uv run ruff check` pasó. `uv run pytest -q` dio 626 aprobadas y 16 omitidas, con un aviso de deprecación de MLflow/SQLAlchemy.

## 09d · D0p · Base de producción, base de testing y respaldo diario

Cerrada el 2026-12-02.

- Con dos bases configuradas, la web en la VM ofrece las pestañas Producción y Testing. En la PC suma Local,
  con una ruta explícita. Cada cabecera identifica el entorno por nombre, color e icono y muestra su archivo.
  El cambio conserva al revisor y descarta borradores, filtros y documentos de la base anterior.
- La persona generó Testing con la CLI sobre la v18 sintética y comprobó dos informes en Producción y uno en
  Testing. La base local habitual estaba en v16. Solo se consultó su versión. Chrome verificó las descargas
  por HTTP, el aislamiento de formularios con el mismo UUID y los cambios de pestaña y de página. Se corrigió
  un clic perdido que AppTest no reproducía cuando cambiaba el valor inicial de las pestañas.
- Cada regeneración crea un respaldo UTC con microsegundos y cuenta entre las siete copias. La inicial se
  conserva al repetir el comando. Una base activa queda separada de los respaldos y de los archivos auxiliares
  SQLite de la otra. Se probaron enlaces duros, cierres pendientes y fallos de escritura.
- Un reemplazo físico de una Testing abierta falló en Windows. La restauración mediante la API de backup de
  SQLite pasó en Windows y en Linux con una transacción lectora activa. En WSL2 con Ubuntu 22.04, dos procesos
  comprobaron la vista anterior, la nueva y la integridad. Doce invocaciones concurrentes conservaron una
  inicial, siete diarios y Testing. El control en la VM Debian corresponde a la carga inicial.
- El ensayo Linux ejecutó el script y las órdenes de las unidades con Git, jq y flock reales y Compose y
  GitHub simulados. Una migración fallida conserva la web anterior. Un fallo de arranque registra el SHA. Las
  tareas esperan un deploy exitoso, el respaldo sigue disponible y el mismo SHA admite el reintento explícito.
- La prueba de v18 siembra doce tablas y comprueba sus identidades en cada migración posterior, incluida una
  versión de revisión humana. Una migración temporal que borró un fragmento hizo fallar la prueba en esa tabla.
- Se actualizaron el procedimiento de 09e y la visibilidad de 10b. Revisadas sin cambios por 09d las specs
  12, 12b, 13, 14 y 15. Se simplificó el diff manualmente y tres revisiones independientes cubrieron SQLite,
  la interfaz y la operación en Linux.
- `uv run ruff check` pasó. `uv run pytest -q` dio 641 aprobadas, 16 omitidas por autonomía desactivada y
  un aviso de deprecación de MLflow/SQLAlchemy. La verificación local de la persona y los ensayos independientes
  completaron los siete criterios.
- **Correcciones tras la revisión de código (2026-12-02).** La revisión encontró nueve problemas. La persona
  decidió:
  - el holdout se ve solo en Producción del servidor, sin mencionarlo. En la PC, la pestaña Producción lo oculta;
  - Testing se regenera desde Producción con un botón de la web con confirmación, aunque falte o esté rota;
  - un deploy fallido se reintenta con un botón que deja un pedido en `runs/` para el timer (la web no accede a
    Docker), y el registro guarda el paso que falló.
  Además: `respaldar` ya no toma el bloqueo de escritura de producción, y completa en la copia los fines de
  corrida que llegan durante la copia. `OVERSAIGHT_BASE_PRUEBAS` se valida solo con `--pruebas`. Testing se
  recrea sin reproducir un WAL viejo. Las marcas apartadas se borran. La descarga lleva el commit del código
  que corre. La spec 09e aparta también `oversaight.sqlite.antes-v<N>` en el paso 7. Cada prueba nueva falló
  sin su corrección. El ensayo Linux de deploy cubre el paso registrado y el pedido de la web.

## 09f · D06b · La web de la demo: bandeja como lista de tareas, recorte del PDF y buscador

Cerrada el 2026-12-02.

- **Revisión previa.** Recorte con PyMuPDF (`pypdfium2` solo viene con los extras de Docling); la caja de la
  tabla sale del artefacto de la ingesta (`documento.leer`, vía `ingesta.carpeta`); el PDF entero se baja en vez
  de abrirse en otra pestaña; el buscador es un campo con sugerencias (el filtro del desplegable no ignora tildes
  ni guiones).
- **Iteración con la persona (decisiones 10 a 12).** Ingreso del revisor sin contraseña, barra lateral con perfil,
  novedades y su actividad, páginas Emisores, Alertas y Estado; tema «Índigo» con un CSS chico y tarjetas en HTML
  propio (`componentes/tarjetas.py`), elegidas sobre prototipos; un duplicado es una fila con las lecturas como
  opciones y un recorte por lectura; la bandeja cuenta y filtra por motivo en barras, con hasta tres badges por
  fila; el informe pendiente muestra su PDF página por página. Sin reexpresiones en la ficha (ruido).
- **Desvíos.** «Sin CSS a mano» (decisión 1) quedó en un CSS de espacios, tamaños y tarjetas; `Dockerfile` copia
  `.streamlit/`. Se borraron lecturas que la web dejó sin uso (`buscar_en_informe`, `tablas_ingesta_locales`,
  `opciones_filtros`, las páginas de resumen y alertas viejas) y la señal «No se cierra solo».
- **Lentitud.** Guardar vaciaba todas las cachés (unos 6 s, 3,3 de los totales del corpus) y las cachés vencían
  cada 2 minutos: ahora guardar vacía solo lo que cambia, las cachés duran 10 minutos y la fila abierta es un
  fragmento. Después de guardar, la bandeja tarda unos 2 s.
- **Revisión independiente.** Un cambio ilegible dejaba «✓ Confirmar» habilitado y confirmaba el valor viejo:
  corregido con un test. Lo que quedó afuera (nota vigente de la ficha, caja de la tabla desde la base, búsqueda
  de `doc_id` por dígitos, montos con texto en el literal) está en `docs/abierto.md`.
- **Verificación de la persona.** Revisó la web sobre la copia del servidor en cada iteración.
- Specs pendientes revisadas: 09g-D08a (aviso sobre la página «En vivo» y las tarjetas); 10b-D13, sin cambios.
- **Integración con `main` (v19, 2026-12-03).** La rama se adaptó a la base v19 de Ignacio (D07f, D07g, D0p, D0q)
  con decisiones de la persona sobre prototipos: la base (Producción, Testing o un archivo local) se elige al
  entrar y se ve como pastilla en la barra lateral; despliegue, reintento, descarga y «Regenerar Testing» van a
  la página Estado; un dato de un informe con el catálogo pendiente lleva un candado en su fila y «Resolver
  catálogo» abre el informe; los avisos de período van sobre los campos del operando; la ficha permite «Revisar
  de nuevo» un dato revisado con el formulario de la bandeja. La spec 09c-D06b pasó a 09f y 09d-D08a a 09g (los
  números los usaban D07f y D0p).
- **Desvío: sin tercera persona (decisión de la persona).** Una revisión humana alcanza: si dos revisiones de
  la misma cifra discrepan, queda la más reciente y la otra se retira con `conflicto_resuelto`
  (`base.retiros`). Se borraron `revision.conflictos`, `conflicto_visto` y la interfaz de adjudicación de
  D07f; las filas `conflicto_humano` de una base anterior se resuelven al conciliar.


## 09g · D08a · Flujo en vivo de un informe desde la web

Cerrada el 2026-12-03.

- **Implementación.** `oversaight flujo --url|--doc` encadena descarga, ingesta, extracción, completado y
  monitoreo, con un evento por paso y un candado del sistema operativo (`runs/flujo.lock`). La página «En
  vivo» lo lanza como subproceso. En el mismo cambio: ejemplos para la demo (`config/sistema/demo.yaml`) y lo
  nuevo de las últimas 24 horas marcado como sin leer.
- **Verificación de la persona** (local, CPU, base `oversaight.sqlite` sobre una copia de la inicial), con un
  informe nuevo de la CNV:

  | Paso | Duración |
  |---|---|
  | Descarga | 8 s |
  | Ingesta (Docling) | 1 min 33 s |
  | Extracción (reglas) | 17 s |
  | LLM | 31 s |
  | Monitoreo | 6 s |
  | **Total** | **2 min 35 s** |

  La ingesta en CPU es más de la mitad. Supera el «uno o dos minutos» del Objetivo; con GPU debería bajar.
- **Fallas encontradas en la corrida y corregidas:**
  - **Bandeja rota mientras se ingesta.** El informe ya contaba como nuevo pero no tenía filas en la bandeja,
    y `datos_nuevos` pedía una página de tamaño 0, que el filtro rechaza. Ahora devuelve una lista vacía (con
    test).
  - **PDF de otra base.** Las bases comparten la carpeta de PDF. Una presentación cuyo PDF bajó otra base se
    salteaba como «PDF fuera del catálogo». Ahora la descarga lo baja, compara el `sha256` y, si es el mismo,
    reusa el archivo y suma la fila; si es otro, saltea como antes (con test; `SPECS.md` al día).
  - La primera corrida se cortó en el paso del LLM por falta de `OPENROUTER_API_KEY` en el entorno. El error
    quedó en el evento del paso, como pide el criterio 1.
- **Revisión independiente** (un subagente, con foco en huérfanos, candado y clave). Sin bloqueantes. La clave
  solo llega por el entorno. Se corrigió:
  - `init: true` en el servicio `ui`, para que recoja los procesos de un flujo cortado a la fuerza;
  - un `threading.Lock` alrededor de comprobar y lanzar, para que dos sesiones no pisen `flujo-salida.log`;
  - el candado se suelta explícitamente en Windows (`LK_UNLCK`, y `LOCK_UN` en Linux).

  Quedó en `docs/abierto.md` habilitar informes nuevos en Testing: el motivo de la decisión 6 ya no corre.
- **Desvíos.** El caption de Testing en «En vivo» ya no da ese motivo.
- Specs pendientes revisadas: solo 09e-D0q nombra a 09g o a sus archivos (como paso de la demo). Sin
  cambios: la tarea diaria se retoma según su §6.

## 11 · D06 · Revisión humana y persistencia

Cerrada el 2026-11-29.

Decisiones de revisión previa: UI web Streamlit (`frontend/`) sobre `oversaight.revision` como interfaz principal (batch CSV diferido); tabla única `decision` extendida por `0006_revision.sql` (v6, con `campos_corregidos` JSON, `snapshot_extraido`, `senales_vistas`, `duracion_seg` y `resolver_duplicado`); vistas `v_informe_vigente`, `v_hecho_vigente`, `v_nota_vigente`, `v_factor_vigente`, `v_informe_estado` y `v_pendiente_estado` unificadas; CSV de propuestas para actualización manual del GT diferido a PR posterior; `duracion_seg` sumado por `doc_id`; modo `calibration` diferido hasta D02; página y cita nuevas opcionales validadas en texto narrativo (`fragmento`) sin bloquear tablas; revisión permitida sobre bloqueados/aprobados con recálculo diferido a `monitorear`; revisor libre recortado; `confirmar` arrastra `campos_corregidos` vigentes bajo `BEGIN IMMEDIATE`; exclusión estricta del split `holdout` en lecturas y escrituras.
