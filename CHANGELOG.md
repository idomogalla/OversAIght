# Changelog

Qué cambió en el ground truth, en el código (`.py`) y en la configuración, y en qué archivo. Va por tema y
describe el estado vigente: un cambio sobre un tema ya anotado edita su entrada, y el formato anterior se nombra
entre paréntesis solo si puede quedar en disco. Sin ids de spec ni cifras de corridas: el orden de los cambios, las
cifras y los desvíos están en `specs/CHANGELOG.md` y en la historia de git; las cifras de cada experimento, en su
ficha de `reports/experimentos/`.

## Ground truth y corpus

- **Referencia del sistema:** se prepararon los CSV del piloto con los informes, calificaciones y métricas
  cotejados. El manifiesto se fijó con los IDs del comando del piloto y los SHA-256 de sus PDF. El cruce por
  hash recuperó el origen de las anotaciones históricas. El registro reúne las decisiones de cotejo, la
  selección y resultado de auditoría y la cobertura de factores. Un script temporal le sumó, cruzando por
  `sha256` y con el `doc_id` del catálogo, los informes de FIX y Moody's de la referencia de experimentos que no
  estaban (los de `test` y los de `dev` fuera del piloto): sus informes, notas y métricas, con la cohorte
  `ground_truth_126` en el manifiesto y en el registro. Otro script temporal copió a `gt_factores.csv` los
  factores ya revisados de la referencia de experimentos de los informes que están en la del sistema, cruzando por
  `sha256` y con el `doc_id` del catálogo, sin tocar las demás columnas; los factores copiados se cotejaron contra
  los PDF, se anotaron a mano los del piloto nuevo con la guía `0.4-sistema` (`alcance_factores = *` completo) y se
  auditó la muestra sorteada contra los PDF.
  Los CSV no van a git (traen texto de los informes): se comparten desde el Drive del grupo, y `evaluar` dice
  cuál falta.

- **`source` del catálogo:** las URLs de las presentaciones de cada PDF, separadas por espacio. Un script temporal
  las copió de `calificaciones.csv` del scraper de TT1 (por nombre de archivo y, para los PDF fuera del catálogo,
  por `sha256`); las filas que ya tenían texto lo conservan delante de las URLs.
- **Catálogo del sistema** (tablas SQLite `catalogo` y `cnv_salteada`, con respaldo en los dos CSV de `data/corpus/`): 2672 informes de 2022 a 2026 de 190 emisores (1630 FIX,
  874 Moody's, 82 UNTREF, 58 S&P, 11 Professional Rating Services, 9 Evaluadora Latinoamericana y 8 sin detectar).
  Los primeros 2115 salieron de un script temporal sobre 2141 PDF: los 126 de experimentos conservan su fila, y los
  nuevos van con `lote=LOTE_3` y `report_date` y `cuit` del nombre del archivo. El resto, de `oversaight descargar`
  (sin `lote`).
  - `doc_id` = `CUIT-EMISOR-CAL-AAAAMMDD`, con el CUIT de la columna `cuit` (el primer campo del nombre del PDF).
    Otro script temporal lo pasó desde `EMISOR-CAL-AAAAMMDD` (calificadora detectada con poppler) y renombró las
    carpetas de `artifacts/ingesta/` y el `doc_id` de su `manifest.json`, sin reconvertir.
  - Un script temporal reclasificó 375 filas del respaldo local. Quedaron 2102 `dev`, 156 `test`, 39
    `holdout` y 375 `produccion`. La base del servidor contiene los cuatro grupos. En desarrollo se ocultan
    los 39 de `docs/particion.md`. `cargar --catalogo` restaura el catálogo vacío y `exportar --catalogo`
    regenera los dos CSV.
  - Holdout a anotar: 39 informes sorteados con semilla fija entre los de FIX y Moody's desde el corte, solo con
    metadatos del catálogo; la lista y las reglas, en `docs/particion.md`.
  - Informes bajados de la CNV con `oversaight descargar`: desde mayo de 2026 y el histórico que el scraper de TT1
    no vio (le faltaban dos páginas de sociedades). Dos scripts temporales corrigieron lo que dejó una versión
    anterior del comando: el `doc_id` de Mercado Pago (tomaba el EMISOR de un `doc_id` `_AAAA-MM-DD`) y un
    `doc_id` repetido de Profertil (se borró el segundo PDF y su URL pasó al `source` del primero); otro pasó los
    informes `holdout` de emisores que ya tenían partición a la de su emisor, y otro sacó de `source` las
    presentaciones salteadas por un nombre de otra calificadora del mismo día, para bajarlas con el sufijo.
  - Fuera quedan 26: 2 `.docx` con extensión `.pdf` (Plaza Logística 2023-05-29 y Meranol 2024-04-25) y 24
    repetidos por `sha256`, de los que queda el más viejo (resubidas, informes de grupo y archivos de Oiltanking
    Ebytem rotulados con otro emisor).
- **Corpus de experimentos** (`data/experimentos/corpus/`, movido a mano desde `data/corpus/`): 126 informes (81
  FIX, 39 Moody's Local, 6 UNTREF) con hash, `lote`, `paginas`, `capa_texto` y partición temporal en `split`:
  `dev` hasta 2025 (107) y `test` en 2026 (19). `agency` usa solo códigos (`FIX_SCR`, `MOODYS_LOCAL_AR`,
  `UNTREF_ACR_UP`).
- **Formato del ground truth** (`data/experimentos/ground_truth/`, antes `data/ground_truth/`): cinco CSV
  editables (`gt_informes.csv`, `gt_observaciones.csv`, `gt_ratings.csv`, `gt_factores.csv`, `gt_eventos.csv`), una
  fila por dato; las notas y los factores llevan página y cita, y las observaciones, página. Son la única fuente
  del evaluador. Los JSON por informe y `review_log.csv` salieron del repo con `data/`: la auditoría de los 9 JSON
  piloto (estado `reviewed`, cita completa del factor de baja en los cuatro Mercado Pago, minutos de revisión)
  queda en el historial de `main` y en esos archivos locales. Se borraron las siete tablas intermedias y
  `filas_no_convertidas.csv` (sus siete filas se resolvieron contra el PDF).
- **Alcance** (`gt_informes.csv`): `alcance_metricas`, `alcance_ratings` (`objeto` u `objeto:ambito_moneda`) y
  `alcance_factores` dicen qué anota cada informe. Todos tienen `*` en `alcance_ratings`; en `alcance_metricas`,
  todos salvo los 6 UNTREF y `ALUAR-FIX-20221005` (sin tabla financiera); en `alcance_factores`, todos salvo UNTREF.
- **Contenido:** 126 informes (124 `reviewed`, 2 `adjudicated`), 8.373 observaciones, 619 notas, 896 factores y 84
  eventos clave, transcritos y cotejados contra los PDF.
  - Escala, período, valor y nota corregidos donde el PDF lo permitía; cada decisión queda en `comparabilidad` o
    `notas` del informe.
  - `NA`, `-` y `--` se anotan como ausentes. Sin anotar: el EBITDA semestral de `ARCOR-FIX-20221005`
    (inconsistente en el anexo).
  - `periodo_original` de Camuzzi y Mercado Pago es el encabezado impreso; las ON de Mercado Pago toman el ámbito
    de moneda del «Resumen» y del Anexo II.
  - `gt_eventos.csv` (de 5 a 84): notas, perspectivas, saltos de ratios y caídas de EBITDA entre informes
    consecutivos del mismo emisor y calificadora.

## Código: sistema (`backend/src/oversaight/`)

- **Reglas del repo** (`backend/tests/test_repo_rules.py`, `backend/tests/test_docs.py`): cubren los dos paquetes
  como funciones sobre una carpeta, probadas con archivos malos y buenos. Capas, imports (cruzados prohibidos en los
  dos sentidos), ground truth, archivos versionados y dependencias con versión; para el sistema, además, 250
  líneas por archivo, 40 por función, docstrings y nada de `except: pass`, `TODO`, `type: ignore` sin motivo ni
  cita fija. `test_docs.py`: rutas y subcomandos (`oversaight X`, `oversaight-exp X`) que nombran los `.md`,
  rutas movidas también en las fichas, y tope de la memoria. `ruff.toml` propio: complejidad, bandit, nombres, sin
  `print` ni código comentado.
- **Rutas y corridas** (`rutas.py`, `registro.py`): carpetas, catálogo, `rutas.base()`, `rutas.cuit(doc_id)` y
  verificación de rutas de entrada (también las de `OVERSAIGHT_DATA_DIR`/`OVERSAIGHT_RUNS_DIR`). Un `doc_id` pasa
  por una lista blanca: letras, dígitos y `-` o `_` entre ellos, sin nombres reservados de Windows (la misma carpeta
  en Windows y en Linux, sin salirse de ella). Cada corrida deja `runs/<run_id>/eventos.jsonl` y `resumen.json`;
  `Corrida.documento` registra la etapa `documento` con `posicion` y `total` («(i/N)» en el log) y `Corrida.etapa`
  deja que la etapa sume datos al evento de fin.
- **Descarga de la CNV** (`descarga.py`, `oversaight descargar [--desde AAAA-MM-DD]`): portada del scraper de TT1,
  sin Playwright ni recorrer la tabla de cada emisor. Lee la búsqueda global de calificaciones (Empresas) de la más
  nueva a la más vieja; de cada presentación que no está en `source`, el CUIT, la razón social y el GUID del XML;
  baja el PDF con la clave pública del blob (`GetPublicValetKey` y POST a `DownloadBlob`). El PDF conserva el
  nombre del scraper (con la razón social del XML, y `_{CAL}` al final si el nombre es de otra calificadora del
  mismo día); la fila nueva lleva `doc_id` `CUIT-EMISOR-CAL-AAAAMMDD`, el grupo previo del emisor si es anterior al corte y se conoce, o
  `produccion`, y la URL de la presentación en `fuentes`. Un `doc_id`, un nombre o un `sha256` ya presentes se
  saltean con aviso y suman la URL al `source` de esa fila; una presentación sin CUIT (fideicomisos), con el
  adjunto vacío o con el nombre de otro PDF fuera del catálogo (otro `sha256`) se saltea con aviso y su URL va a
  `cnv_salteada`. Dos descargas simultáneas del mismo informe conservan ambas fuentes.
  Al terminar se exportan ambos CSV.
- **Ingesta** (`ingesta/`, `oversaight ingestar --doc <doc_id> | --all [--force]`): Docling en CPU, CUDA o MPS, con
  OCR de zonas si una página queda sin texto, y unión de tablas partidas (los grupos van al manifest, no a
  `docling.json`). Artefacto en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/` (antes
  `artifacts/sistema/ingesta/<sha256>-<config_hash>/`; no se mudaron, se reconvierten) con `docling.json`,
  `imagenes/`, `documento.md`, `tablas/*.csv` y `manifest.json`. Si el PDF de un `doc_id` cambia, se reconvierte en
  la misma carpeta (`ingesta.carpeta(doc_id, config_hash)`).
- **Tipografía** (`ingesta/tipografia.py`, `ingesta/artefactos.py`): etapa `tipografia` de `ingestar`, que lee el PDF
  con PyMuPDF y deja tipografia.json (versión 2) al lado de `docling.json`, también en artefactos ya convertidos,
  sin reconvertir ni cambiar el `config_hash`; `documento.md` se regenera con ella.
  - Nivel: un `section_header` gris o negro es subsección si el informe tiene algún título en color (FIX rojo,
    Moody's azul), salvo que su tamaño iguale o supere al del título en color más grande (queda en 1: «RESUMEN» de
    Moody's); sin capa de texto, queda en 1.
  - Rótulo: el tramo inicial en negrita de un párrafo que termina en «:», contado en NFKC (ligaduras «ﬁ»/«ﬂ»).
  - `continuaciones`: un título que Docling partió en dos líneas (misma letra, mismo bloque de PyMuPDF, a no más de
    un renglón, la segunda no más ancha y la primera de al menos `LARGO_PARTIDO` = 20 tamaños de letra).
  - Si PyMuPDF no abre el PDF (`tipografia.NoAbre` = `pymupdf.FileDataError`), se registra el evento `tipografia`
    con el error y la ingesta sigue sin tipografia.json.
- **Documento** (`documento.py`): ítems y tablas con página, `bloque_ref`, `bbox`, capa y orden de lectura, y el
  `bbox` de cada celda; solo acepta carpetas de artefacto. `documento.leer` aplica la tipografía en formato Docling
  (`level`; `InlineGroup` con el rótulo en negrita, sin mover ningún `self_ref`; `aplicar_tipografia` une un título
  partido en su primera línea y saca la segunda) y da `Item.nivel` e `Item.rotulo`; el párrafo se lee completo, con
  su `bloque_ref` original.
- **Contrato y catálogo** (`schema.py`, `catalog.py`, `numbers.py`, `perfiles.py`, `escalas.py`): contrato 0.2,
  «todo entra» (antes 0.1, los campos y reglas de v0.3): `MetricObservation` suma `period_raw` y deja opcionales
  `period_end`, `period_months` y `period_type`, sin rechazar un monto sin escala ni un año móvil que no dura 12
  meses; `RatingObservation` deja opcionales `instrument` e `instrument_type`; `QualitativeFactor` deja opcionales
  `category` y `polarity` para abstenerse ante empates entre lecturas; `ReportInfo`, `issuer_name`, y suma
  `revision`. Métricas con nombre estándar y alias comunes (clave canónica, exacta o parcial) y categorías de
  factores; números, meses, números por celda (también «−») y normalización de texto (`plano` y `esta`); perfiles y
  escalas validados con Pydantic al cargar.
- **Reglas de extracción** (`extraccion/`, `oversaight extraer --doc <doc_id> | --all [--force]`): salida en
  `runs/<run_id>/predictions/`, `reglas/`, `meta.json` y `observaciones.csv` (`salida.py`: una fila por valor, con
  las columnas del ground truth de experimentos más `periodo_original`, `estado_revision` y `senales`).
  - Saltea los informes que ya están en la base (evento `saltado`; `meta.json` cuenta solo los extraídos), salvo
    `--force`, que hace falta para que lo ya escrito tome un cambio de reglas, perfiles o escalas.
  - Ubican la variante y las tablas, y leen cada celda por el período de su columna, no por posición: tablas de 1
    o 2 períodos, filas de período que se juntan, mes de cierre del contexto o de las filas de la tabla, escala a
    mitad de tabla. «nT AAAA» son 3n meses; más de 12 meses no cuenta como duración.
  - Mes de cierre del ejercicio: completa solo un período de 12 meses que no es año móvil. El fin de un año móvil
    sin fin sale de la columna interina más cercana (a igual distancia, la más reciente). Convención `ejercicio`
    del perfil: un encabezado con mes que por convención es un ejercicio de 12 meses (`periodo_por_convencion`;
    «Proy. 2025» no entra); `periodo_reconocido` describe la lectura antes de la convención.
  - Notas en celdas y en ítems del mismo bloque (perspectiva pegada, tabla de anteriores, acción solo junto a su
    nota); emisor, fecha y tipo en la primera página. Los patrones de fecha se prueban en el orden del perfil
    sobre toda la página; el primero de FIX es el pie de la portada («Informe de Calificación | 7 diciembre
    2022»), así una fecha de los fundamentos no pasa por la de publicación. En Moody's, la sociedad de la nota
    de la portada que nombra a la calificadora («… S.A., Registro No.3 …») no se toma como emisor.
  - Una sola nota de emisor vigente por tipo y alcance (`notas.py`): la de una tabla gana sobre la del texto; en
    «a X desde Y», Y no se lee como otra nota y la de emisor queda pendiente con `nota_con_desde`; no se leen las
    definiciones de la escala («Categoría A(arg): …», «→ BBB.ar: …»).
  - El glosario (`metodologia_glosario`) no es fuente de ninguna variable: ni notas ni tablas de métricas
    (`notas.py`, `ubicar.py`), con la sección de cada ítem de `seccionado.py`.
  - Una tabla que sigue en la página siguiente con las mismas columnas, después de una ubicada que no es de
    portada, sin un título en el medio ni un texto que anuncie otra tabla («Anexo…» o el contexto de una zona;
    un encabezado o pie de página, fuera del cuerpo o repetido en otra página a la misma altura, no cuenta), se
    une a la anterior como une la ingesta una tabla partida (`documento.unir`): sigue con sus períodos, escala,
    moneda y cierre (salvo lo que declare el contexto de la parte nueva, como «(millones de USD, …)»), y el
    completado y los ratios la ven como una sola tabla (`Resultado.unidas`, `ubicar.py`, `pedidos.py`). Una
    zona del perfil puede mirar solo el encabezado de la tabla (`Zona.encabezado`), fuera de la portada:
    Moody's ubica así, sin título, la tabla con «Últ. 12 meses» aunque Docling deje el título del anexo
    después. Perfiles: «Anexo I: Principales indicadores» (Moody's) y «Anexo I. Datos Financieros» (FIX); alias «Flujo de fondos libres», «Deuda financiera total» y, en Moody's, «CFO / Deuda ajustada».
  - `construir.py` arma siempre el dato y calcula sus señales (`revision.estado = "pendiente"`, `revision.senales`);
    lo que el contrato no representa queda pendiente con su error, y lo no encontrado, `null` con su fragmento.
- **Base SQLite** (`base/`, `oversaight cargar --run <run_id>`; `extraer` suma la etapa `base`): la extracción
  y la recarga de predicciones admiten `--procesos` y `OVERSAIGHT_PROCESOS`: los procesos preparan cada informe
  (`escribir.preparar`) y el principal escribe (`escribir.guardar_filas`) en un archivo,
  migraciones `migraciones/0001_registro.sql` a `0018_retiros.sql` aplicadas por `PRAGMA user_version`; la
  versión se relee con el lock tomado, así que si otro proceso aplica la misma migración a la vez (la web y
  `extraer` en un deploy), no se repite. Si hay migraciones pendientes y la base no está vacía, `migrar` la copia
  antes a `<base>.antes-v<N>` y borra la copia anterior; si la copia falla, no migra.
  - Datos versionados (`0017_metricas_versionadas.sql`): `metrica`, `calificacion` y `factor`, de solo alta, con
    una fila por etapa de cada dato (`reglas`, `llm`, `ruteo`, `revision`, `reauditoria`, `calculo`) y PK
    `(<dato>_id, version)`: el UUID se asigna al insertar y `version` suma uno por etapa. `ejecucion` registra
    las corridas de descarga, extracción y completado, y el monitoreo desde antes de la detección. `catalogo` suma
    `fecha_impresa` y `extraccion_id` (la extracción vigente). Vistas `v_metrica_vigente`,
    `v_calificacion_vigente`, `v_factor_vigente` (la última versión sin `reauditoria`, de la extracción vigente,
    con `estado`) y `v_bandeja`. La migración borra el registro final, el staging y los fragmentos anteriores sin
    convertirlos (todo se regenera con `extraer`) y se niega a correr si hay decisiones humanas o propuestas del
    LLM (`MigracionError`). Texto: `fragmento` (ligado al catálogo, lo reemplaza cada `extraer`) y
    `fragmento_fts` con FTS5 `unicode61 remove_diacritics 2`.
  - La base conserva los nombres corregidos por CUIT. El completado comprueba las reglas antes de consultar
    al LLM y retira copias y propuestas sustituidas con su historia. Si dos revisiones
    de la misma cifra se contradicen, queda la más reciente y la otra se retira (`conflicto_resuelto`).
  - La carga de predicciones importa la primera extracción de cada informe y saltea una copia idéntica de
    la vigente. Si la predicción cambió o el informe tiene otra extracción, da error. La comparación usa
    la huella original y conserva las versiones del LLM y las revisiones posteriores.
  - `escribir.guardar` escribe un informe en una transacción y reconoce cada dato por su `ruta` (la posición en la
    lista de las reglas, que no cambia si el LLM le completa el período; un derivado, por su clave; uno del LLM,
    por lista, clave y orden; un `null` del LLM, por su campo). `extraer` crea una extracción nueva con UUID
    nuevos (reextraer no se vincula con la anterior, que queda en la base); `completar` escribe sobre la vigente
    solo las versiones que cambian. Si las reglas releen otro valor o evidencia, pide reextraer incluso cuando
    el LLM completó un campo de ese dato. Repetir el completado con las mismas lecturas conserva la historia.
  - Emisor, calificadora y fecha salen del catálogo. Si falta la extracción, el CUIT o una fecha válida, o si lo
    impreso no coincide (`sin_cuit`, `cuit_invalido` con dígito verificador, `sin_fecha`, `fecha_invalida`,
    `fecha_no_coincide` compara `catalogo.fecha` con la impresa), todos los datos
    del informe van a revisión con `informe_pendiente`. Sin emisor leído en el PDF (`informe_sin_emisor`), no:
    el emisor sale del catálogo.
  - `claves` da la clave natural y `claves.contenido`, lo que dice: dos lecturas de la misma ejecución con la
    misma clave y el mismo contenido son un dato; con otro, las dos van a revisión con `duplicado` y la señal
    `clave_repetida`. La clave de una nota de emisor es tipo y alcance, sin el texto del instrumento.
  - `hechos`, `hechos_de` y `notas` devuelven las métricas y notas aprobadas o revisadas de la extracción
    vigente. `buscar` consulta los fragmentos por emisor y fecha de corte y omite el texto fijo salvo que se
    pida su categoría. `leer.historia(conexion, tipo, dato_id)` devuelve todas las versiones de un dato.
  - Monitoreo (`0007_monitoreo.sql`, `ejecuciones.py`): `monitoreo`, una fila por ejecución con o sin alerta
    (motivo, notas comparadas en `comparaciones`, resumen, rondas, costo como `Decimal` en texto, tokens y
    milisegundos), y `monitoreo_causa`, sus causas aceptadas y descartadas con página, cita, error, ronda y
    posición. Las dos son de solo alta, se ligan al informe por `doc_id` sin clave foránea (sobreviven a
    `extraer --force`) y no se reemplazan: `UNIQUE (run_id, doc_id)`. `alerta` y `notches_max` los calculan
    `v_ultimo_monitoreo` (la última ejecución de cada informe) y `v_alerta`; `leer.alertas` y `leer.causas` las
    leen (sin CUIT en la ejecución, el del catálogo). La detección compara por el código de calificadora del
    catálogo y su nombre en los perfiles. `cargar --run` rearma las filas desde una corrida de
    `monitorear` (el `run_id` es el nombre de su carpeta, se escriba como se escriba la ruta), saltea lo que ya
    está y no carga el formato del JSON anterior a las notas por informe.
- **Secciones y fragmentos** (`secciones.py`, `seccionado.py`, `base/fragmentos.py`; columnas `fragmento.categoria` (con índice),
  `seccion_padre` y `rotulo`): `fragmentos.armar` arma un fragmento por sección.
  - Categoría de una lista cerrada de 17 (temáticas con los nombres de `catalog.FACTOR_CATEGORIES`, bloques del
    informe y texto fijo), por regex sobre el título normalizado, primero las de la calificadora; sin regla, `otra`.
  - Un título falso (encabezado de página, oración, gráfico, celda, fecha, correo; el comienzo de un encabezado o
    pie del informe; o repetido en 3 páginas o más) no abre sección. El descargo legal no se guarda.
  - La sección de cada ítem (título real, columna y subsección) la da `seccionado.py`, que comparten los fragmentos y
    la extracción. Cada texto va bajo el último título de su página o de la anterior cuya franja horizontal se
    superpone con la suya; `seccion_padre` es la última sección de la misma franja (la barra lateral no es padre de la columna
    principal).
  - Una subsección sin regla, o de un título de texto fijo, toma la categoría de su sección. El texto anterior al
    primer título toma el `sin_titulo` de la calificadora de la extracción, o `otra`. El `rotulo` abre fragmento y
    sigue en el texto; una regla puede reconocer rótulos (`rotulos`): las definiciones de las notas del dictamen
    de FIX («Categoría A(arg):») van a `metodologia_glosario`.
- **Revisión humana** (`revision/`): capa HITL en Capa 6 (`particion.py`, `modelos.py`, `acciones.py`,
  `consultas.py`, `lecturas_ficha.py`) sobre los datos versionados: cada revisión es una versión nueva del dato,
  nunca un `UPDATE`. La web comprueba el dato o cabecera que vio la persona antes de guardar. La ficha incluye
  la historia de las notas y métricas descartadas. Los cambios de página y cita se pueden auditar por versión.
  Al editar un dato, «Guardar corrección» registra el valor nuevo. «Confirmar» exige los campos originales.
  El comprobante identifica la versión guardada antes de pasar a otro dato. Los literales negativos largos
  conservan todos sus dígitos al normalizarlos.
  - La revisión usa el catálogo de la base seleccionada. En producción accede a todos los informes y en
    desarrollo excluye el holdout de las consultas y de las revisiones.
  - `registrar_revision` nombra el dato por su UUID y, en una transacción `BEGIN IMMEDIATE`, le agrega una versión
    `revision` con la decisión (`confirmar`, `corregir`, `no_esta`), el autor, la duración y las notas; cambiar de
    opinión es otra versión. Valida con Pydantic (`cuit` módulo 11, fechas ISO, `valor_literal` en convención
    argentina mediante `numbers.parse_value`, escalas, períodos, categoría y polaridad obligatorias para un factor
    con empate, y la cita de un dato de texto contra `fragmento`).
  - Los `null` de un dato entero son filas `null:<campo>` en la bandeja: se corrigen con el valor, página y cita, o
    se marcan `no_esta`, nunca se confirman.
  - Corregir o descartar un operando recalcula los derivados del informe que salen de él (`ratios.recalcular`) y
    les agrega una versión `calculo` con autor `calculadora` (no es una revisión humana) solo si cambian; no toca
    un derivado descartado o revisado por una persona, y el derivado conserva su ruteo. `completar` no toca un
    dato revisado ni uno recalculado, aunque el LLM traiga otra cosa.
  - Un informe pendiente se resuelve corrigiendo el catálogo (CUIT, fecha) y `emisor` (razón social) o
    confirmándolo: sus datos reciben una versión `ruteo` con lo que el router decidió sin el problema del informe
    (`confianza.ruteo_sin_informe`), y los limpios se aprueban sin revisarlos uno por uno.
  - `consultas.py` y `lecturas_ficha.py` exponen la bandeja (`v_bandeja`, por `puntaje`, lo que no tiene
    primero, filtrable por tipo, motivo, señal y calificadora), los informes con su estado y sus señales, el
    resumen del corpus (lo vigente, la bandeja por motivo, revisiones y su duración), la historia de un dato,
    búsqueda FTS5 acotada a `doc_id` o emisor, ficha de emisor (sin comparar montos ARS entre informes), lectura
    opcional de tablas CSV locales y `listar_alertas`. La re-auditoría a ciegas (segunda ronda y acuerdo entre
    revisores) se desactivó para el MVP.
- **Completado con LLM** (`completado/`, `base/propuestas.py`, `oversaight completar --doc <doc_id> | --all`):
  después de `extraer`, le pide a GPT-6 Luna por OpenRouter (proveedor de destino fijo, sin *fallbacks*, semilla
  por lectura, sin temperatura, salida estructurada estricta) solo lo que las reglas dejaron `null`, a ciegas los
  datos con incidencia y los factores cualitativos sobre `fundamentos` y `sensibilidad`, cada uno con su fragmento.
  - Python verifica la cita literal en el fragmento y el valor dentro de ella; lo que no verifica vuelve una vez con
    el error. Cada pedido sale con una marca (`llm_propuesta_verificada`, `null_confirmado`, `llm_agotado`) y todo
    lo del LLM queda `pendiente`: nada se aprueba solo. Una incidencia conserva el valor y el método de las
    reglas y solo se completa si el LLM coincide con lo que ellas leyeron; los atributos de nota y los datos del
    informe se aplican solo sobre un dato que ya estaba pendiente.
  - Factores cualitativos (`completado/factores.py`, `completado/prompt_factores.md`): un pedido por informe con
    extracción y texto en `fundamentos` o `sensibilidad` (ítems con página, sin tablas, furniture ni glosario),
    leído tres veces con prompt y versión propios. Python verifica cada cita literal en la entrada y toma página,
    `bloque_ref` y `bbox` del único ítem que la contiene o que empieza con ella (una cita en varios párrafos vuelve
    al LLM para que la alargue); la corrección reemplaza lo que no verificó, y si vuelve vacía eso queda en las
    lecturas crudas con su motivo. Dentro de una lectura, dos factores con la misma cita cuentan una vez; las
    lecturas se emparejan por solapamiento en el texto plano y categoría y polaridad se deciden
    por mayoría sin empate; ante empate sin mayoría deja el campo en `null` y agrega `empate_categoria` y/o
    `empate_polaridad` en `revision.senales`, guardando las lecturas emparejadas en `propuesta_llm.datos`.
  - Emparejamiento: un valor responde al pedido de su mismo período antes que al que lo contiene; una nota, al de
    su tipo y alcance y, si las reglas leyeron el instrumento, al del mismo nombre; si ninguna lo nombra igual (las
    reglas lo leen recortado), a la de su tipo y alcance con la misma nota que leyeron las reglas, y si dos
    completarían distinto, no se completa. Una nota con incidencia no se pide por lo que las reglas no
    determinaron (tipo, alcance).
  - Fragmento de una nota con incidencia: el texto de `calificaciones` más el bloque de cada cita de las reglas que
    está fuera de esa sección (en Moody's, la tabla de la portada o un párrafo de los fundamentos).
  - Los atributos de una nota van con una a tres citas, una por parte del dictamen (acción, renglón del
    instrumento, perspectiva), y la nota anterior no se deduce de «confirmó» ni del «(*)» de FIX.
  - Concurrencia (`concurrencia` en `completado.yaml`, fuera de la versión): las lecturas corren en hilos, con
    varios informes a la vez; la base, el registro y los archivos quedan en el hilo principal.
  - Las propuestas van a la tabla `propuesta_llm` (de solo alta, sin clave foránea al catálogo; incluye el tipo
    `factores`); `completar` aplica las guardadas sin llamar al LLM (también después de reextraer: `extraer` y
    `cargar` ya no las aplican) y pregunta solo lo que no tiene respuesta con la misma huella y versión de su tipo. Tope de gasto por corrida; lo que falta sigue en la corrida
    siguiente.
  - Registro: un evento `llm` por llamada (`tipo`, modelo pedido y el que respondió, prompt usado, tokens, costo,
    duración y reintentos por límite y por conexión, sin texto), `completado/<doc_id>.json` con ambas versiones
    (`version`, `version_factores`, `prompt`, `prompt_factores`), pedidos, marcas, lecturas, origen, las métricas
    con incidencia cuya clave completó, los atributos verificados que no se aplicaron y lo respondido que no
    corresponde a ningún pedido, y `meta.json` con ambas versiones y el hash de cada perfil. `--doc` se puede
    repetir en todos los comandos que lo aceptan.
- **Evaluación** (`evaluacion/`, `oversaight evaluar --run <run_id> [--split dev|test|all]`): mide una corrida de
  `extraer` o de `completar` contra el ground truth del sistema (`data/sistema/ground_truth/`, antes el de
  experimentos), cruzado por `sha256` con el catálogo, y deja
  `runs/<run_id>/evaluacion/reporte.md` y `resultado.json`.
  - Mide todo lo que anota el ground truth salvo los eventos, con la misma lista para todos los informes:
    indicadores, `anualizado`, notas y sus cinco atributos, datos del informe y factores (regla de experimentos,
    con categoría y polaridad, donde `null` cuenta como faltante y el factor encontrado toma la procedencia de la
    primera predicción que lo respalda), aunque el sistema todavía no los extraiga. Al cargar `gt_factores.csv`,
    valida cada fila (salvo las de `holdout`, que no se leen) y falla con `gt_factores.csv:<línea>: <motivo>`
    indicando la línea inicial real de la fila. Una acción `not_stated` cuenta como faltante, y una anotada
    `INDETERMINADA` (el informe no la dice) es `null`.
  - Da encontrados bien, correctos y F1 por variable y por grupo, los errores por tipo (faltante, valor, escala,
    período, inexistente, duplicado), los correctos por estado de revisión, el desglose por método (regla o LLM)
    y, de lo del LLM, por origen del pedido y calificadora con las marcas; lo que suma el LLM sobre las métricas
    con incidencia (las que tienen la clave completada, aparte), y los atributos de nota que verificó y no se
    aplican, medidos como si se aplicaran (recall de hoy, recall aplicándolos y precisión); y los costos de `eventos.jsonl` de los
    informes evaluados (la duración, solo de las etapas: una llamada al LLM ya está dentro de la suya).
  - Totales de `dev`, `test` y todos, con el `split` del catálogo. `--split` elige todo lo demás (tabla por
    variable, estados, costos); la lista de errores es siempre solo de `dev`, y el reporte lo aclara. El
    `holdout` y las calificadoras sin perfil quedan afuera; estas se cuentan en la partición elegida. Sin red ni
    LLM.
  - Es el único módulo del sistema que lee el ground truth (`test_quien_lee_el_ground_truth`).
  - Los derivados (`origin = "derived"`) quedan fuera del emparejamiento y de todas las cifras; la sección
    «Derivados» (`evaluacion/derivados.py`) los contrasta con las fórmulas de `ratios/` sobre las celdas anotadas
    de su columna (tolerancia 0,01).
- **Ratios derivados y comparaciones** (`ratios/`, `numbers.py`; llamado desde `extraccion/salida.py` y
  `completado/aplicar.py`): al armar la extracción (`extraer`, `completar`) se calculan en
  `Decimal`, sin `float` ni redondeo, `margen_ebitda` (cualquier columna) y `deuda_total_ebitda`,
  `deuda_neta_ebitda` y `cfo_deuda` (solo 12 meses) con operandos de la misma tabla y columna, solo donde el
  informe no publica esa clave natural. Entran con `origin = "derived"`, método `regla`, la evidencia de los
  operandos y estado heredado (`pendiente` con `operando_pendiente` si un operando está pendiente o repite su
  clave con otro contenido). Ventas, EBITDA o deuda ≤ 0, otro período, otra moneda o base (también una desconocida
  junto a una conocida), un monto sin escala junto a uno con escala, un operando nulo, con cota o repetido con
  otro valor: no se calcula, con su razón. Un operando `corregido` o `confirmado` cuenta como aprobado. Tres comparaciones puras (margen publicado contra
  fórmula, 1 pp; deuda neta contra bruta, +0,05x; mismo dato en dos tablas, una unidad del último dígito) dicen
  `consistente`, `inconsistente` o `no_calculable`, para las señales de confianza. `observaciones.csv` suma la
  columna `origen`. La bandeja y la ficha muestran los operandos con períodos incompatibles. Una corrección
  que iguala los períodos permite calcular la fórmula conservando las revisiones humanas. Al importar una corrida anterior, `cargar` conserva la predicción original para comprobar la recarga y omite los ratios que mezclaban períodos.
- **Monitoreo y alertas** (`monitoreo/`, `llm.py`, `oversaight monitorear --doc <doc_id>`): corre después de
  `extraer` y acepta solo informes de `dev`: el benchmark (`test`) queda para cuando se mida el monitoreo.
  - Detección en código (`deteccion.py`): la nota de emisor de largo plazo vigente del informe nuevo contra la del
    anterior del mismo CUIT y calificadora (por `fecha_publicacion`), en notches de la escala vigente. Sin
    downgrade, el JSON trae `alerta: false` y un motivo fijo (`upgrade`, `sin_cambio`; también `sin_cuit`,
    `sin_calificadora` y `sin_nota_de_emisor`, aparte de la nota pendiente), y no se llama al LLM. Solo se
    monitorean notas vigentes.
  - Con downgrade, un grafo de LangGraph (`grafo.py`): un analista ReAct con tools (`herramientas.py`: leer solo
    el nuevo y sus 2 previos, el historial vigente por consultas fijas, cargar una skill y entregar) y skills en
    `monitoreo/skills/<nombre>/SKILL.md` con un prompt versionado.
  - Control determinístico (`control.py`): la cita literal en su página del documento.md (sin distinguir
    mayúsculas ni marcas de Markdown) y cada cifra del resumen, entera, en una cita o en los datos aprobados. Los
    errores vuelven al analista una vez, y la comparación ignora los escapes de Docling (`&amp;`, `\_`); lo que sigue fallando queda descartado en el JSON. Una cita corta
    descarta solo su causa, una causa aceptada en el reintento sale de las descartadas, cada rechazo queda con un
    `id` «ronda-posición», y `causas_propuestas` cuenta una vez lo que vuelve en el reintento,
    y una tool call inválida sin id recibe el error como mensaje. Las skills piden citas de al menos 4 palabras y,
    en el resumen, solo el año de cada fecha y ningún número de página. `monitorear` sin base pide correr
    `extraer` sin crear la corrida.
  - Salida en `runs/<run_id>/alertas/<doc_id>.json`: cada informe (nuevo y previos) con sus notas vigentes de
    emisor (las del nuevo con sus notches), la configuración entera del agente con su endpoint y el modelo que
    respondió, la duración de la ejecución y, con downgrade, las causas, el resumen como objeto y el uso con
    tokens de caché y tiempo del LLM; sin detalle del motivo ni lista de comparaciones. Eventos (cada llamada al
    LLM con su duración, el modelo que respondió y `tokens_entrada`, `tokens_salida` y `costo_usd` numéricos,
    `null` si el proveedor no informa el uso) y un run de
    MLflow local con la traza (`trazas.py`). `llm.py` es el único módulo que conoce al proveedor (`ChatOpenAI` de
    LangChain); la clave sale solo del entorno. El JSON trae también el inicio de la ejecución (en UTC), el id del run de
    MLflow y el CUIT del informe nuevo.
  - El inicio queda en `ejecucion` antes de detectar. Después del JSON, `recorrido.guardar` persiste el resultado del monitoreo. Si la base falla, no quedan filas a
    medias, `monitorear` sale con 1 y avisa que se recupera con `cargar --run <run_id>`, sin llamar al LLM.
- **Tests** (`backend/tests/unitarios/`, `backend/tests/funcionamiento/`): `LLMFalso` vive en `llm.py`, con
  respuestas fijas o excepciones, y `backend/tests/completado_falso.py` arma las respuestas del completado. Informes
  falsos en
  `backend/tests/documentos_falsos.py`, con calificadora, emisor y fecha, `fix_con_tabla` y `moodys_con_tabla` (tablas
  a medida) y `pdf_vacio` (PDF real sin texto, porque la tipografía abre el PDF).
- **Interfaz web HITL** (`frontend/`): aplicación en Streamlit sobre `oversaight.revision`. Al entrar se pide
  quién revisa (sin contraseña) y en qué base: Producción, Testing (`OVERSAIGHT_BASE_PRUEBAS`, por defecto si
  existe) o, fuera del servidor, un archivo local; para cambiarla, se sale. Cinco páginas: En vivo (el flujo en vivo),
  Bandeja, Emisores, Alertas y Estado. Tema «Índigo» (`.streamlit/config.toml`), un CSS de espacios y tarjetas
  (`frontend/estilo.css`) y tarjetas en HTML propio (`frontend/componentes/tarjetas.py`). La bandeja es una
  lista de tareas: una fila por dato con sus motivos en badges, filtrable por emisor o informe y por motivo
  (barras con cuántos esperan); desplegada, los campos con convención argentina y envíos diff-only, ✓
  (confirmar o corregir) y ✗ (no está), los avisos de período del operando y el recorte del PDF con la cita
  resaltada (`revision/recorte.py`); una cifra leída más de una vez es una fila con sus lecturas como opciones;
  un dato de un informe con el catálogo pendiente lleva un candado y «Resolver catálogo» abre el informe, que
  muestra su PDF página por página. Cada revisión exige la versión (y la cabecera) que vio la persona.
  Emisores: los últimos informes, la ficha (sin comparar montos en ARS entre informes) y la historia de un
  dato (métrica, nota o factor), desde donde se puede revisar de nuevo; las alertas de la ficha son las mismas
  tarjetas de Alertas. Alertas: las del monitoreo (`v_alerta`, con causas, página y cita) y los últimos cambios
  de nota; el informe del monitoreo (y el final de En vivo) suma un desplegable de trazabilidad técnica (modelo,
  tokens, costo, tiempos y causas descartadas por el control de citas, `revision.ultimo_monitoreo`). Estado: el entorno, la base, el último
  deploy (`rutas.despliegue()`, `revision/despliegue.py`) con su reintento si falló, un botón que baja el
  `.sqlite` entero nombrado con el commit (holdout incluido, con el aviso fuera de Producción del servidor;
  `base.copiar`, API de backup de SQLite) y, en Testing, «Regenerar Testing» desde Producción. La barra lateral
  tiene el perfil del revisor, su entorno, las novedades (cómo terminaron las corridas) y su actividad. Aplica
  sola las migraciones que falten.
- **Flujo en vivo** (`oversaight flujo --url <url> | --doc <doc_id>`, `cli.py`, `descarga.py`, `registro.py`,
  `frontend/paginas/en_vivo.py`): encadena para un informe la descarga, la ingesta, la extracción, el completado
  con el LLM y el monitoreo, con un evento de inicio y fin por paso; un paso que falla frena los siguientes. Un
  flujo a la vez (candado del sistema operativo sobre `runs/flujo.lock`). La página «En vivo» lista las
  presentaciones de la CNV de los últimos 30 días que el catálogo no tiene (o un informe ya descargado), lo
  lanza en segundo plano, muestra los pasos con su duración y, al terminar, los datos para revisar y el
  monitoreo. Lo que entró por el flujo en las últimas 24 horas se marca como nuevo hasta abrirlo. En el
  servidor, la web escribe en `data/` y recibe la clave del LLM (`compose.yaml`). Las bases comparten la carpeta
  de PDF: un PDF que bajó otra base se reusa si es el mismo archivo.

- **Validación y señales de confianza** (`validacion.py`, `confianza.py`, `config/sistema/confianza.yaml`, migración `0010_confianza.sql`, `base/escribir.py`, `extraccion/salida.py`, `completado/`, `cli.py`, `evaluacion/`, `revision/`, `frontend/paginas/bandeja_hitl.py`):
  - Validación determinística por ítem (`bloquea` / `revision`, incluyendo tablas partidas y `nota_fuera_de_escala`), señales comprobables de tabla, coherencia intra-informe, evidencia y segunda lectura LLM (sin confianza declarada por el LLM), booleano `cerrado_candidato` (también para incidencias completadas) y `puntaje` 0–1 reproducible para ordenar cola.
  - Guardado en `runs/<run_id>/confianza/<doc_id>.json` (`extraer` y `completar`) y en la versión `ruteo` de cada dato en la base (`confianza`, `cerrado_candidato`, `puntaje`, también con `cargar`); deduplicación al escribir SQLite de métricas consistentes entre tablas dejando la de mayor precisión sin perder `predictions/` ni `coincide_en_otra_tabla`, y bloqueo de `cerrado_candidato` ante `clave_repetida`.
  - Bandeja HITL muestra «Señales de confianza» (✔/✘) y «No se cierra solo» sin exponer `puntaje`, y conserva la versión vista en el historial del dato; `evaluar` genera `evaluacion/etiquetas.jsonl` y la tabla «¿Las señales sirven?» exclusivamente sobre `dev` (sin `test` ni `holdout`).
- **Router, vigilancia y autonomía por grupo** (`router.py`, `vigilancia.py`, `config/sistema/autonomia.yaml`, migraciones `0011_router.sql` y `0012_vigilancia.sql`, `base/escribir.py`, `base/propuestas.py`, `completado/`, `revision/`, `evaluacion/score.py`, `cli.py`, `oversaight autonomia`):
  - Cada dato se aprueba, se revisa o se bloquea en código, con su motivo: `informe_pendiente`, `bloqueado`, `duplicado`, `llm` (todo lo que tocó el LLM, también un `null` confirmado), `llm_agotado` y `duda_router` (un dato de regla con duda, o una métrica no derivada sin cierre de período). Solo se aprueba la lectura limpia de las reglas.
  - La versión `ruteo` de cada dato guarda `ruteo` y `motivo`, y `propuesta_llm` el modelo que respondió; las lecturas no ven sin revisión lo bloqueado ni lo que está en revisión, y la bandeja (`v_bandeja`) lo muestra. Cada corrida deja `runs/<run_id>/router/<doc_id>.json` (con sus conteos y la decisión de cada dato) y cuenta en su log por decisión y motivo.
  - La autonomía por grupo está desactivada (`activa: false` en `autonomia.yaml`): el router no consulta grupos, la CLI no llama a la vigilancia y `oversaight autonomia` lo avisa. Lo que sigue queda en el código, sin uso hasta adaptarlo al esquema de datos versionados.
  - Vigilancia automática (`vigilancia.py`): la alarma B (al cierre de cada corrida que rutea, con al menos 30 datos del grupo) baja el grupo a `calibration` si alguno de los cinco indicadores sin etiquetas (pedidos del grupo, cerrados candidatos, `difiere_reglas_llm`, lecturas no unánimes o `llm_agotado`) se duplica o cae a la mitad respecto de su línea de base (con piso 1 %); la alarma C (al inicio de cada corrida que rutea) baja el grupo si en la ventana llena de las últimas 150 decisiones `auditoria_azar` (sin `holdout`) la cota Clopper-Pearson al 95 % supera el 2 %. La bajada queda en `autonomia_baja` (solo de alta) y en `eventos.jsonl` sin modificar `config/`, y rige hasta una fecha posterior en `autonomia.yaml`.
  - `oversaight autonomia` muestra por grupo y versión las etiquetas (`ronda = 1`), la cobertura, la cota de error (Clopper-Pearson al 95 %), el modo del yaml, el modo efectivo, los cinco indicadores contra su línea de base, la ventana de auditoría y las bajadas activas, sin `holdout`; `evaluar` suma la cota a la tabla por grupo (solo `dev`). El pase a `autonomous` lo escribe una persona en el yaml.

## Código: experimentos (`backend/experimentos/`, congelado)

- **Congelamiento:** el paquete que produjo EXP-001 a EXP-003 pasó sin cambiar la lógica a `oversaight_experimentos`
  (CLI `oversaight-exp`), con sus tests y scripts. Cambió solo lo que nombra el paquete, la CLI o las rutas:
  imports, logger, profundidad de `RAIZ`/`ROOT` y la línea de `eval-ingesta` que cita sus definiciones. Después,
  solo rutas por defecto: `rutas.CONFIG` → `config/experimentos/`, `rutas.carpeta_artefactos()` →
  `artifacts/experimentos/ingesta/`, y `rutas.carpeta_pdf()`, `DEFAULTS["manifest"]`, `rutas_evaluacion`, los
  scripts y el `conftest` → `data/experimentos/`.
- Lo que hacía cada módulo al congelarse:
  - `schema.py`: contrato v0.3 (`rating_watch` aparte de `outlook`; `bloque_ref` y `bbox` en la evidencia;
    `anualizado` y `value` normalizado en Decimal junto a `value_raw`; `revision` y `metodo_extraccion` opcionales;
    agencia `UNTREF ACR UP`); las entradas v0.2 se normalizan al cargar.
  - `rutas.py` (`RAIZ`, `CONFIG`, `carpeta_pdf()`, `carpeta_corridas()`, `carpeta_artefactos()`) y `runlog.py`
    (`runs/runs.jsonl` y un log por corrida).
  - `ratings.py`: escalas con vigencia (UNTREF y corto plazo de FIX y Moody's); `notch_change` recibe las dos fechas
    y anota por qué no pudo comparar. `perfiles.py`: detecta la calificadora y carga su perfil.
  - `catalog.py`: 14 métricas con `sentido` y alias por agencia. `numbers.py`: `parse_value` deja en `null` los
    literales fuera de la convención argentina; `valores_posibles` da sus lecturas.
  - `validation.py`: `evidence_unverifiable` manda a revisión, también en modo autónomo. `agent.py`, `alerts.py`,
    `store.py`: `rating_watch` y `value` normalizado (se agrega al abrir una base anterior); la fecha del informe
    llega a la validación de notas.
  - `prompts.py`: versiones `agent-0.2.1`, `zeroshot-0.2.1` y `zeroshot-pdf-0.1.1` (`rating_watch` aparte, sin
    completar `value`). `llm.py`: costo por etapa (`usage.cost` de OpenRouter o `config/experimentos/precios.yaml`),
    `reasoning_tokens` y `cache_write_tokens`.
  - `ingesta.py`: Docling a `artifacts/experimentos/ingesta/<doc_id>/`, OCR por umbral, reutilización por `sha256`,
    `config_hash` y `VERSION_INGESTA` (4), estados `OK`, `ERROR`, `INTERRUMPIDO` y `UNION_FALLIDA`, tablas unidas
    (`tables/`, `tables_index.json`).
  - `parsing.py`: solo el `pdftotext` de poppler (sin él, `pdfplumber` o `pypdf` con WARNING; `backend="pdftotext"`
    falla); backend `docling` por `sha256`, con tablas, ítems con `bbox` y `config_hash`.
    `baselines/deterministic.py`: perfiles y B2b sobre texto con layout dibujado desde la ingesta.
  - `pipeline.py` e `evaluation/run.py`: parser y `config_hash` en `meta.json` y en cada predicción; `--resume`
    con otro parser falla (`ParserDistinto`); un informe que falla en `deterministic` no corta la corrida.
  - `evaluation/`: `dataset.py` lee los cinco CSV y el alcance (errores con archivo y línea); `matching.py` y
    `score.py` puntúan dentro del alcance (`no_evaluadas`) y verifican citas con el parser de cada corrida (el
    reporte suma «Parser», «No evaluados» e «Informes con factores anotados»);
    `e1_ingesta.py`, evaluación E1 de la ingesta.
  - `cli.py` (Typer): `ingest`, `parsear`, `predict`, `score`, `eval-ingesta`; `--parser pdftotext|docling`;
    carpeta `<sistema>[_<modelo>][_<parser>][_s<n>]`; `predict` deja un log por corrida; `parsear` devuelve 1 si algún documento quedó en `ERROR`.
  - `scripts/`: `validar_gt_csv.py` valida los CSV sin escribir y `compare_manual_annotation.py` los lee; se
    borraron los importadores de un solo uso. `tests/`: uno por módulo; los de Docling real son `slow`.

## Configuración y entorno

- **Workspace de uv** (`pyproject.toml`, `backend/experimentos/pyproject.toml`, `uv.lock`): la raíz es el proyecto
  `oversaight` (0.1.0) y el workspace, con las dependencias del sistema (`docling-core`, `pyyaml`, `typer`,
  `requests`,
  `pydantic>=2.12,<3` y `pymupdf>=2.2,<3`, AGPL-3.0 o comercial de Artifex, con nota en `README.md`), los extras
  `cpu`/`cuda` con Docling, el extra `ui` (`streamlit>=1.52,<2`, por el `download_button` con callable; `pandas>=3.1,<4`, `altair>=5,<7`) para `frontend/`,
  el script `oversaight`, los índices de torch y cuatro conflictos entre los extras de los
  dos paquetes (`cpu` y `cuda` se excluyen entre sí). `oversaight-experimentos` (0.3.0, a la par del contrato) declara sus dependencias, extras e índices.
  Python 3.13, `ruff` con `line-length = 110` y `src` de los dos paquetes, dependencias con cota. Todo `uv sync`
  lleva `--all-packages`. El monitoreo suma `langgraph`, `langchain-openai` y `mlflow` (el lock baja
  `python-dateutil` a 2.9); el completado, `openai` con cota explícita, porque `llm.py` atrapa sus errores de límite
  y de conexión.
- **Configuración del sistema** (`config/sistema/`):
  - `docling.yaml`: umbral de caracteres por página para el OCR, imágenes de figuras, `device: auto`.
  - `perfiles/`: solo FIX y Moody's Local (sin UNTREF: otra calificadora sale con `extraction: null`), con las
    variantes de diseño y las regex de las reglas. Ajustes con `dev`: la fecha de FIX también sin «de» («7
    diciembre 2022»), y «meses 9»; Moody's declara `ejercicio` («Jun-2024» sí, «Dic-2024 Irregular» no) y lee
    «2T 2022», y «emisor en ME» es moneda extranjera.
  - `escalas.yaml`: copia de la de experimentos sin el campo `objeto` ni las escalas de UNTREF.
  - `secciones.yaml`: categorías con su descripción y, por calificadora y en común, regex de títulos falsos,
    prefijos que se quitan, comienzo del descargo legal y cada categoría; `sin_titulo` por calificadora
    (`fundamentos` en FIX SCR, `administrativo` en Moody's Local AR).
  - `agentes/monitoreo.yaml`: parámetros fijos del agente de monitoreo (`openai/gpt-6-luna` por OpenRouter,
    temperatura 0, seed, previos, tope de llamadas y reintentos), para que dos corridas sean comparables.
  - `precios.yaml`: copia de la de experimentos, para el costo de cada llamada al LLM.
  - `agentes/completado.yaml`: parámetros fijos del completado con LLM (`openai/gpt-6-luna` por OpenRouter con
    destino `openai`, esfuerzo de razonamiento, semilla, lecturas, reintentos, tiempo de espera, tope por corrida y
    concurrencia).
  - `confianza.yaml`: puntaje `base` y pesos configurables por señal determinística para ordenar la cola HITL.
  - `autonomia.yaml`: `activa` (la autonomía por grupo, hoy desactivada), semilla del sorteo, tasa de auditoría, tope de error, mínimo de
    etiquetas, bandas y ventana de vigilancia (`factor_banda`, `minimo_datos_corrida`, `ventana_auditoria`) y,
    por grupo, el modo (`calibration` o `autonomous`), versión, fecha y línea de base.
- **Configuración de experimentos** (`config/experimentos/`, antes en `config/`, sin cambios: el `config_hash` de
  Docling sigue siendo `41803b8a…`): `docling.yaml`, `escalas.yaml` (con vigencia y fuente), `precios.yaml` (antes
  `pricing.json`) y `perfiles/` (FIX, Moody's Local, UNTREF y genérico). Sus 126 artefactos, en
  `artifacts/experimentos/ingesta/`.
- **Artefactos del sistema:** tipografia.json escrito, y reescrito en la versión 2, en los 2115 artefactos con
  `oversaight ingestar --all` (solo la etapa `tipografia`, sin reconvertir), y la base recargada.
- **Entorno:** `OVERSAIGHT_DATA_DIR`, `OVERSAIGHT_RUNS_DIR` y `OVERSAIGHT_BASE` (por defecto
  `artifacts/base/oversaight.sqlite`). `.gitignore` deja fuera `data/`, PDF, `runs/`, `artifacts/`, bases SQLite,
  `.env` y `reports/` salvo el `README.md` de cada ficha. Se eliminó el `Makefile`.
- **Docker y CI** (uv 0.13.9): el `Dockerfile` de la raíz tiene `prod` (solo `oversaight`, Docling en CPU con sus
  modelos: layout, TableFormer y RapidOCR en español; corre sin red y comprueba que el paquete se importa; `CMD oversaight --help`) y `dev` (suma el grupo
  dev). `backend/experimentos/Dockerfile` (con `Dockerfile.dockerignore`) reproduce las fichas:
  `python:3.13-slim-trixie`, poppler 25.03 y Docling con modelos en el build, sin tests, Git ni `data/`, con `CMD oversaight-exp --help`. El CI, en
  Ubuntu y sin secretos ni modelos, comprueba el lock, sincroniza `--all-packages` y corre lint, reglas y tests de
  experimentos en pasos separados.
- **Servidor:** target `ui` del `Dockerfile` (prod más Streamlit y `frontend/`), `compose.yaml` con la interfaz, el
  túnel de Cloudflare y el servicio `tareas` (descargar, ingestar, extraer y completar, con
  `OPENROUTER_API_KEY` del `.env`), y `deploy/` con el script y las
  unidades de systemd: deploy de `main` cada 5 minutos si su CI pasó, e informes nuevos a diario (instalado sin
  activar). Los datos quedan fuera del clon; pasos en `deploy/README.md`. El deploy actualiza el código y no los
  datos. La carga inicial procesa el corpus una vez. Cada despliegue reutiliza la base y respalda su versión
  anterior al lote si debe migrarla. La imagen guarda el SHA del checkout incluso al construirla con el
  script anterior. La CLI conserva la hora de cierre de descarga, extracción y monitoreo durante un bloqueo
  de SQLite y la registra al volver a escribir. La reextracción manual de un informe se prueba sobre una copia. El deploy queda en
  `runs/despliegue.json` (con `jq`; en un merge, el título es el del PR; el formato anterior traía `commit_base` y
  `reextraccion`; el fallido suma el paso: `imagen`, `migracion` o `web`). Deploy, tareas y respaldo comparten
  un bloqueo. Un deploy fallido espera un reintento para ese SHA, a mano o con el botón de la web, que deja un
  pedido en `runs/` para el timer. Las pestañas de la web muestran el entorno y la ubicación del archivo que se
  consulta, revisa o descarga; solo Producción del servidor muestra el holdout. El respaldo diario copia sin
  bloquear producción, completa en la copia los fines de corrida que llegaron durante la copia y conserva siete
  copias además de la inicial. Testing se regenera desde producción con un botón de la web o con
  `respaldar --pruebas`, aunque esté rota o falte, sin reproducir un WAL viejo ni dejar marcas de cierre
  apartadas.

## Repositorio

- Se retiraron el MVP de `workflow/`, una app web previa y su API; el pipeline que quedó (`oversaight-agent`) es
  hoy experimentos.
- Documentación: `AGENTS.md` (índice con tope de tamaño), un `AGENTS.md` por paquete con sus reglas
  (`backend/experimentos/`, `backend/src/oversaight/`; cada uno con su `CLAUDE.md` que lo importa), `CLAUDE.md`,
  `SPECS.md` (qué hace el programa), `ARCHITECTURE.md` (capas por paquete y reglas del sistema), `DISTANCIA.md`,
  `docs/memoria.md` (solo «No repetir», con tope en líneas y en bytes), `docs/abierto.md` (dudas abiertas, que se consultan y no se leen en cada sesión), `docs/metricas.md` (guía humana de métricas, confianza y alarmas, no obligatoria en cada sesión), `specs/README.md`, `specs/CHANGELOG.md` (estado, una línea por spec) y
  `specs/historial.md` (desvíos y cifras de las cerradas), `README.md` (instalación, proveedores OpenAI, OpenRouter,
  Gemini y Ollama, clave, Docker) y los README de `base/` e `ingesta/`.
- Arnés del agente: `docs/impacto.txt` asocia cada parte del código con el documento que la describe, y un test
  comprueba que cubra todo el sistema. `AGENTS.md` dice cómo se escribe código (lo más simple, reusar antes de
  crear, borrar lo que queda sin uso, sin supuestos en silencio), y `specs/README.md` lo ata al plan («qué se
  reusa, qué se crea, qué se borra») y a la revisión final («qué sobra», con `/simplify`); las specs nuevas tienen
  tope de 150 líneas y 8 criterios. Docstrings, `TODO`, `except: pass` e imports de experimentos en el sistema
  pasaron de `test_repo_rules.py` a ruff; se quitaron el tope de líneas por archivo (queda el de función) y los
  tests que probaban las propias reglas. `.claude/settings.json` pide confirmación antes de los
  comandos pagos, largos o con red (`completar`, `monitorear`, `descargar`, `ingestar --all`, `predict`, `ingest`,
  `parsear --all` y Docker).
- Proceso de specs: la revisión previa comprueba que la base local esté en la versión de la última migración,
  porque la conexión de lectura no migra.
- La arquitectura de `assets/` iteración 1 volvió al documento original del 29 de octubre de 2026.
