# Changelog

## Changed

- Queda un solo pipeline: `agent/`, con el contrato v0.2.
- Se retiraron el MVP de `workflow/` (EBITDA y cambio de nota), la app de Replit y la API que no usaba ese pipeline.
- La sección 6.2 de la arquitectura describe el contrato de `agent/oversaight_agent/schema.py`.
- `make clean-runs` borra `runs/` y deja en su lugar las fichas de `reports/experimentos/`.
- `AGENTS.md` pasa a ser un mapa del repo: estado, cómo se trabaja, comandos con `uv`, reglas, dónde está cada cosa y gotchas. Ya no prohíbe una UI ni una API; suma no recuperar nada de Replit y que PDF y resultados viven fuera de git. Nombra archivos y comandos que todavía no existen (`ARCHITECTURE.md`, `specs/`, `docs/`, los tests de reglas, `ruff`, `slow`, `OVERSAIGHT_DATA_DIR`) y lo avisa en «Estado».
- `.gitignore` pasa a ser de Python: sale el bloque de Node/Nx y quedan ignorados el entorno y las cachés, `.env`, `.claude/settings.local.json`, `*.sqlite`, `data/` entera y cualquier `*.pdf`, `runs/`, `artifacts/`, `reports/tablas/`, `reports/figs/`, los restos de Replit y, en cada ficha de `reports/experimentos/`, todo salvo su `README.md`. Los datos viven fuera de git: `data/corpus/manifest.csv` y `data/ground_truth/` dejan de ser archivos que se versionan, y `AGENTS.md` y `README.md` lo dicen. Siguen en git, hasta que se quiten, `.conversation/`, `.agents/`, lo que ya estaba en `data/` y los `anotacion_manual.md` y `evaluacion.md` de EXP-001.
- El repo se ordena por lenguaje: todo lo de Python pasa a `backend/` y la raíz queda sin `pyproject.toml`, para que lo web entre después como `frontend/`. `agent/oversaight_agent/` pasa a `backend/src/oversaight_agent/`, `agent/tests/` a `backend/tests/`, `agent/scripts/` a `backend/scripts/` y `agent/README.md` a `backend/README.md`; `agent/` deja de existir. Hay un solo `pyproject.toml`, `backend/pyproject.toml`, con su `uv.lock` al lado: deja de haber workspace de `uv`, el proyecto se llama `oversaight-agent` y las dependencias de desarrollo (`pytest`, `openpyxl`, `ruff`) quedan en un único grupo `dev`. No cambian el nombre de importación `oversaight_agent` ni el comando `oversaight`. Los comandos pasan a `uv sync --project backend`, `uv run --project backend oversaight …` y `uv run --directory backend pytest -q`; `Makefile`, `Dockerfile`, `AGENTS.md`, `README.md`, `SPECS.md` y la ficha de EXP-001 usan las rutas nuevas. `cli.py` busca la raíz del repo un nivel más arriba. Desvío de la spec A05, que mantenía un `pyproject.toml` en la raíz y otro en `agent/`.
- Python 3.13: `requires-python` pasa de `>=3.11` (el de `agent/`) a `>=3.13`, y se suma `.python-version` con `3.13`.
- La configuración de pytest pasa de `agent/pytest.ini` a `[tool.pytest.ini_options]` de `backend/pyproject.toml`, con el marker `slow` y `addopts = "-m 'not slow'"`. Todavía no hay tests `slow`: `pytest -m slow` no selecciona ninguno y termina en 5.
- `AGENTS.md` deja de listar `ruff` y el marker `slow` entre lo que todavía no existe, explica la estructura `backend/` + `frontend/` (este último todavía no existe) y suma la regla de un solo `pyproject.toml` de Python.
- Se agrega `ARCHITECTURE.md` con responsabilidades, recorrido del dato y cobertura de todos los módulos por capas. A06 comprueba importaciones absolutas, locales y relativas, cobertura exacta y excepciones vigentes; se retira el marcador salteado. Se actualiza el estado de `AGENTS.md`. Desvíos documentados: se usan los módulos reales `ratings`, `prompts` y `parsing` en lugar de crear `perfiles`, `escalas` o `ingesta`; `pipeline` queda en salida y orquestación. Se conservan únicamente las excepciones `agent → validation` y `agent → store`, sin reorganizar código.
- README con instalación y ejecución sin make desde PowerShell o bash, equivalencias de comandos, proveedores y recorrido Docker. Poppler es opcional salvo para reproducir EXP-001.
- Se agrega Git a la imagen y se documenta el montaje de `.git/` en solo lectura para ejecutar la suite completa. Verificación en clon limpio de Windows y Docker: 71 passed, 12 skipped; lint y ayuda de la CLI correctos.
- CI en PR y push a `main`: instala dependencias bloqueadas y ejecuta lint y tests rápidos en Ubuntu, sin secretos ni llamadas a modelos. Falta verificar la ejecución y duración reales en GitHub.
- Los tests saltean el corpus en CI y los recursos locales ausentes; los datos malformados siguen fallando.
- Tests de reglas del repositorio para importaciones, acceso al ground truth, identificadores concretos, archivos versionados y dependencias. El control de capas queda pendiente hasta definir la arquitectura.
- Se centralizan las rutas de evaluación y se retiran del índice los datos y detalles de EXP-001, conservando las copias locales, la ficha del experimento y la historia.
- Cierre del arnés. `AGENTS.md` deja de nombrar lo que no existe (`docs/decisiones_pendientes.md`, `docs/planes/`) y ya no manda a leer este archivo: el CHANGELOG pasa a ser un registro interno que se escribe al cerrar, y lo que el agente lee en cada sesión es `docs/memoria.md`. `CLAUDE.md` ya no nombra el subagente `spec-reviewer`. `README.md` y `ARCHITECTURE.md` dejan de citar ids del plan (A06, A13). Desvíos del plan: se descartan A09 (subagente revisor: sobreingeniería para este tamaño), A11 (no se trae el registro de decisiones del otro repo; su función pasa a «Abierto» de la memoria) y A14 (planes dentro del repo: volumen que no se mantiene); A08 se reduce a permisos, sin hook `Stop` ni bloqueo de commit y push; A10 se reduce a `specs/README.md`, con specs que se borran al cerrarlas, y `SPECS.md` no se mueve.

## Removed

- Salen del repo `.conversation/` y `.agents/`, los restos de Replit: 36 archivos, entre ellos 7 PDF y 14 PNG. No se rescató nada; ningún otro archivo los referenciaba, salvo `.gitignore` y `AGENTS.md`, que los nombran para que no vuelvan. La historia de git no se reescribe: los PDF siguen en los commits viejos. Desvío de la spec: esa deuda no quedó anotada en `docs/planes/deuda_tecnica.md` porque `docs/` todavía no existe; la anota A14 cuando cree el archivo.

## Added

- `docs/memoria.md`: fallos que no hay que repetir y dudas abiertas, con tope de 60 líneas. Arranca vacía.
- `specs/README.md`: formato de una spec y la regla de borrarla al cerrarla.
- `backend/tests/test_docs.py`: las rutas, los subcomandos `oversaight` y los objetivos de `make` que nombran `AGENTS.md`, `CLAUDE.md`, `ARCHITECTURE.md`, `README.md`, `specs/README.md` y `docs/memoria.md` tienen que existir; la memoria no pasa del tope ni suma secciones. No comprueba lo que está bajo `data/`, `runs/` y `artifacts/`.
- `.claude/settings.json`: Claude Code no puede leer `.env` y no pide permiso para los tests rápidos, `ruff` y los comandos de git de solo lectura. Falta probarlo en una sesión nueva.
- `SPECS.md` con el contrato y el recorrido que el programa implementa.
- `AGENTS.md` con las reglas para trabajar en este repositorio.
- `CLAUDE.md`, que importa `AGENTS.md` y suma solo lo propio de Claude Code (modo plan, subagente `spec-reviewer`, `/clear` entre specs).
- El `README.md` indica cómo correr con OpenAI, OpenRouter, Gemini u Ollama, y cómo definir la clave en la terminal.
- `ruff` como dependencia de desarrollo, con `line-length = 110` y las reglas `E`, `F`, `I`, `B` y `UP` en `[tool.ruff]` de `backend/pyproject.toml`. No se reformateó código: los 89 errores que ya había (69 `E501`, 7 `I001`, 5 `UP037`, 4 `UP017`, 3 `UP035`, 1 `B905`) quedan anotados en `per-file-ignores`, por archivo y por regla (18 archivos), y `uv run --directory backend ruff check` termina en 0.
- Se ignora todo reports/ salvo reports/experimentos/<ficha>/README.md; el detector de rutas y AGENTS.md reflejan la misma regla.
- Se agregaron casos para evaluacion.md, e1_ingesta.md y el README.md fuera de una ficha.
- Sin desvíos respecto del plan A16.
- Se agregó rutas.py en capa 0 con RAIZ, CONFIG, carpeta_corridas() y carpeta_artefactos(), sin importaciones internas. La CLI conserva ROOT y RUNS como alias y los valores predeterminados previos.
- Se documentó el módulo y se agregó una prueba de lectura dinámica de OVERSAIGHT_RUNS_DIR, incluida la variable ausente o vacía.
- Verificación: pytest (120 passed, 10 skipped), ruff check (All checks passed!) y oversaight --help (salida correcta).
- Desvíos respecto de B00: ninguno.
- Se fusionaron localmente los 117 registros de Local y los nueve del grupo, conservando doc_id y hashes, con lote, paginas y capa_texto. Particion temporal: 107 dev y 19 test; incluidos los seis UNTREF sin inventar metricas.
- Los nueve PDF del grupo se verificaron por hash y se midieron con el backend pypdf del parser existente; todos tienen texto. Los 117 PDF de Local siguen en sus carpetas de origen: no se copiaron, como establece B02.
- load_manifest expone los metadatos nuevos y mantiene compatibilidad con catalogos anteriores. carpeta_pdf lee OVERSAIGHT_DATA_DIR y la CLI la usa como corpus predeterminado.
- Se actualizaron Estado de AGENTS.md, arquitectura y la ficha EXP-001: sus cifras conservan la particion historica de siete test.
- Verificacion: evaluacion y manifiesto, 10 passed; suite completa, 137 passed; ruff check, All checks passed. Sin llamadas a LLM ni ingesta completa; datos fuera de git.
- Desvios: ninguno de alcance. Se agregaron pruebas sinteticas de compatibilidad y CLI, ademas del conteo local requerido.
- Se copió `config/escalas.yaml` sin cambios desde OversAIght-Local: cuatro escalas con vigencia y marca de verificación.
- Se agregó `pyyaml>=6.0.3` al backend y se actualizó `backend/uv.lock` con `uv add --project backend pyyaml`.
- La copia conserva el SHA-256 del original; la validación YAML devuelve 4 y ruff pasa. La integración con el código queda para B04.
- Sin desvíos de la spec.
- Verificación completa: `137 passed in 21.35s`; YAML: `4`; ruff: `All checks passed!`.
- ratings carga config/escalas.yaml desde rutas.CONFIG; incorpora version_vigente, indice y comparar con vigencias inclusivas, escalones con signo y códigos de motivo.
- notch_change conserva su retorno y admite fechas y una lista opcional de advertencias. Alertas, validación, agente y baseline pasan la fecha disponible; una comparación no determinable no implica confirmación.
- Se conservan las claves de ParsedRating, la normalización y las alertas crediticias. Las escalas sociales y verdes se comparan explícitamente sin generar alertas crediticias.
- Ampliación acordada respecto de B03: el YAML pasa de cuatro a seis escalas al trasladar las dos de corto plazo del código, con verificado: false y sin atribuirles fuentes nuevas. El YAML manda sobre los símbolos de largo plazo (Moody's incluye D.ar y excluye C.ar).
- Fechas ausentes: se reutiliza la única fecha disponible; sin ninguna se usa hoy, para mantener compatibilidad. El motivo se recoge mediante advertencias opcionales, sin cambiar el retorno de notch_change.
- ARCHITECTURE.md conserva ratings en capa 1 y documenta la lectura del YAML. Pruebas nuevas cubren configuración, vigencias, motivos, corto plazo y fechas en alertas, validación y baseline.
- MOODYS_LOCAL_AR_CP queda verificada contra las ediciones nov-2022 (p. 5) y 10-ene-2025 (p. 5, tabla 2), aportadas por la persona. Se completa el orden con ML B.ar, ML C.ar y ML D.ar.
- FIX_SCR_CP queda verificada contra las definiciones oficiales de FIX SCR (sección Calificaciones Nacionales de Corto Plazo), consultadas el 2026-11-17; se confirma el orden existente, incluido A1+(arg).
- Las fuentes y la fecha de verificación quedan en config/escalas.yaml. Se conservan vigencias abiertas: las fechas de edición o consulta no establecen su inicio. Esta entrada reemplaza el estado sin verificar documentado en el cierre inicial de B04.
- Se actualizan las pruebas de corto plazo y se cubren las categorías inferiores de Moody's, el modificador A1+ y el rechazo de A2+.
- Se documentaron las nueve equivalencias de Local, se conservaron los 13 IDs existentes y se agregó `cfo_deuda` como porcentaje. Todas las métricas tienen `sentido`; las cinco sin equivalente en Local quedan en `NEUTRO`, según lo acordado.
- Se incorporaron alias por agencia desde el YAML de Local y variantes verificadas en DEV, excluyendo TEST y la muestra DEV reservada para validación. No fue necesario revisar PDFs para resolver la atribución. Los indicadores UNTREF `patrimonio_fci_afectado` y `avance_obra` quedan en «Abierto» de la memoria.
- Se agregaron pruebas de colisiones normalizadas, extracción B2 con tablas sintéticas, contrato y prompts, y regresión sobre todos los fixtures PDF disponibles.
- Desvío acordado: agregar `cfo_deuda` amplía B2 con cinco observaciones por fixture Moody's; se aceptó esa ampliación y se exigió conservar idéntica toda la salida anterior. Comparación con referencia previa: nueve fixtures conformes. No se cambiaron reglas de B2, de alertas ni el formato de los prompts.
- Verificación: `uv run --directory backend pytest -q` → `219 passed in 32.27s`.

## 2026-11-17 · B05: perfiles por calificadora

- Se incorporan los cuatro YAML de OversAIght-Local y el módulo perfiles con detección, carga y consulta de escalas desde rutas.CONFIG.
- B2 usa los perfiles y conserva las reglas de extracción y el contrato v0.2: FIX y Moody’s mantienen sus nombres; UNTREF y desconocida se representan como Otra.
- Adaptación acordada: identificadores como strings, sin importar los enums del origen. GENERICO devuelve calificadora y escala None, con advertencia en logging; se conservan los metadatos requeridos por el contrato.
- Se documenta perfiles en la capa 1 y se agregan pruebas de detección, escalas e integración con B2.

## 2026-11-17 · B08 · Registro de corridas

- Se portaron registrar y log_de_corrida a oversaight_agent.runlog: JSONL acumulativo, identificadores únicos, latencia, campos extra y captura de logging con restauración del estado.
- Las rutas predeterminadas se resuelven con rutas.carpeta_corridas() en cada llamada; se conservaron los parámetros opcionales de ruta del origen.
- Se documentó runlog en capa 1 y se agregaron pruebas aisladas mediante OVERSAIGHT_RUNS_DIR y tmp_path. Sin desvíos de B08.

## 2026-11-17 · B09: literales numéricos ambiguos

- Se agregó `valores_posibles(literal) -> set[Decimal]`, adaptando las interpretaciones del normalizador local sin usar float ni perder precisión al negar valores.
- `ParsedValue` incorpora `ambiguo`; `parse_value` devuelve valor nulo y ambigüedad para notaciones inseguras o inválidas, conserva calificadores y distingue los marcadores de ausencia.
- Se agregaron pruebas de aceptación, lecturas alternativas, precisión, signos, calificadores y ausencia; los tests existentes quedaron sin cambios. No se modificó el router.
- Desvío documentado en `docs/memoria.md`: se conserva la convención argentina exigida por los tests vigentes aun cuando admita otra lectura. El origen interpreta `2.4885` y `5,628.748` como lecturas únicas extranjeras; se marcan ambiguos según B09. La regla general de múltiples lecturas requiere reconciliarse en el plan.
- Verificación: `uv run --directory backend pytest -q` → `302 passed in 32.64s`; `uv run --directory backend ruff check src/oversaight_agent/numbers.py tests/test_numbers.py` → `All checks passed!`.

### B09 · Aclaración de la convención numérica (2026-11-17)

- La persona confirmó que se conserva la lectura argentina; el objetivo es evitar aceptar literales mal formados como `5.628,77.4`.
- Se agregó ese ejemplo a las pruebas de `valores_posibles` (conjunto vacío) y `parse_value` (`value=None`, `ambiguo=True`); no hizo falta cambiar el parser.
- Se retiró de `docs/memoria.md` la duda resuelta sobre la convención.
- Verificación: `uv run --directory backend pytest -q` → `304 passed in 32.55s`; lint de los archivos de números → `All checks passed!`.

## 2026-11-17 — B10: contrato v0.3

- Evidencia con bloque_ref de Docling validado por prefijo #/ y bbox opcional de cuatro coordenadas; métricas con anualizado opcional y agencia UNTREF ACR UP admitida.
- Ratings, métricas y factores con revision opcional (estado, señales, revisor y fecha/hora validada) y metodo_extraccion; sin calcular señales ni implementar transiciones.
- Entradas v0.2 normalizadas a v0.3 al cargar, sin modificar los archivos originales ni el diccionario de entrada. Esquema JSON público v0.3.
- Documentación del contrato actualizada y pruebas de validación, serialización, compatibilidad y carga de todos los JSON locales.
- Desvío acordado respecto de la spec: metodo_extraccion admite null y lo usa por defecto para no inventar la procedencia de datos antiguos. La revisión usa datetime opcional, estado automatico y lista de señales vacía por defecto.
- Verificación: uv run --directory backend pytest -q → 338 passed in 33.19s; los nueve JSON locales cargan sin editarse. uv run --directory backend ruff check → All checks passed!

## 2026-11-17 · B07: ground truth de Local y contrato común

- Se agregó `backend/scripts/convertir_gt_local.py`: importa solo filas SI/CORREGIDO, valida sin escribir con `--check`, genera JSON para `load_ground_truth` e informa exclusiones con la fila original. Salidas locales, fuera de git, y escritura determinista.
- Se importaron 117 documentos: 113 ratings y 1.704 métricas; cuatro ausencias explícitas de rating y tres períodos puntuales quedan en el informe de exclusiones. Los nueve JSON previos se conservan.
- Ampliación acordada: `rating_watch` separado de perspectiva, migración SQLite idempotente, evaluación e historial. Las métricas comparten `value_raw` y `value` Decimal: Python normaliza lecturas seguras y una revisión confirmada/corregida resuelve literales atípicos; SQLite, evaluación y alertas usan el normalizado. La fidelidad literal se mide por separado. El esquema para LLM omite `value`.
- Integración acordada: reconocimiento de todas las escalas desde el YAML común, símbolos completos con espacios tipográficos y advertencia de evidencia no verificable en páginas sin texto (router: revisión, no aprobación automática). No se agregó OCR. B09 no cambia.
- Se auditaron los PDF y corrigieron 28 filas de las fuentes de Local: 24 ratings (23 páginas/dictámenes y una cita visual) y cuatro observaciones (una duración y tres literales decimales). Registro local: `data/ground_truth/auditoria_fuentes_b07.json`.
- La regresión histórica de alias B06 se limita al lote grupo, su corpus original; la validación y la evaluación del GT abarcan los 126 JSON. Tests sintéticos del conversor no requieren data ni red.
- Desvío respecto de B07: además del conversor se consolidaron valor normalizado, Watch y validación de las escalas/evidencias, por decisión de la persona. B11/B12 deberán contemplar los nuevos campos `value` y `rating_watch`.
- Verificación final: `uv run --directory backend pytest -q` → 390 passed in 166.58s; `uv run --directory backend ruff check` → All checks passed. `--check` no modifica archivos; dos generaciones resultan idénticas byte a byte, los nueve JSON previos siguen intactos y cargan los 126 documentos. Las 1.704 métricas importadas tienen literal y número normalizado.

## 2026-11-17 — Ground truth único en CSV

- Siete tablas canónicas en español reemplazan los JSON por informe como fuente activa de evaluación. El contrato interno, las predicciones y las fórmulas de puntuación se conservan.
- Lector/escritor centralizados con validación de encabezados, tipos, orden lógico, identificadores y referencias; múltiples evidencias, revisiones, regiones de factores y eventos conservados. Importaciones diferentes no sobrescriben anotaciones existentes.
- Importador de Local y preanotador escriben CSV; comparación manual usa el lector común y el valor normalizado revisado. Nuevos comandos de migración explícita y validación sin escritura.
- Migrados localmente los 126 informes: 152 ratings, 2.354 observaciones, 62 factores y cinco eventos. Conservación de todos los datos y metadatos comprobada frente a los JSON; respaldos intactos, check sin escrituras y segunda migración idéntica. Conservados obs_id y períodos originales de Local.
- Tests sintéticos cubren conservación, evaluación con predicciones fijas, conflictos, reordenamiento de planillas, formato incompleto, CLI y CI. Documentación y planes B07/B10/B11/D actualizados: B11 adaptará el mapa CSV al traducir el contrato, sin recrear JSON activos.
- Ampliación solicitada después de B07: CSV pasan a ser la fuente mantenida directamente, no una entrada que deba regenerar JSON.
- Verificación final: 410 tests rápidos aprobados (152,14 s), Ruff sin errores y validación CSV completa. Comparación con la planilla manual ejecutada: 39 filas comparadas, 38 coinciden y una sin dato; sin llamadas a modelos.

## 2026-11-17 — Auditoría de B-bases: ground truth en cinco tablas y poda

- Auditoría de B00–B10: los datos convertidos son correctos (126 informes idénticos a los JSON de respaldo y a los CSV de Local). Sobraban formato, código y tests.
- Ground truth aplanado de siete a cinco tablas: una fila por dato, con página y cita en la misma fila. Se van `gt_evidencias.csv`, `gt_textos.csv` y las columnas `orden`, `dato_id`, `tiene_revision`, `tiene_alcance`, `version_contrato`, `origen`, `metodo_extraccion`, `revisado_en` por dato, `fecha_cierre_original`, `tabla`, `bloque_ref` y `bbox_*` (vacías o redundantes en los 2.694 datos). `obs_id` conserva los identificadores de Local. Migración con un script de un solo uso, fuera del repo; `load_ground_truth` da registros idénticos antes y después. Las siete tablas anteriores quedan en `data/ground_truth/respaldo_7_tablas/`.
- `evaluation/dataset.py` solo lee (496 → 241 líneas): sin escritor, detección de conflictos ni diccionario intermedio. Cada error indica archivo y línea.
- Se borran los importadores de un solo uso `convertir_gt_local.py`, `migrar_gt_csv.py` y `build_ground_truth_prefill.py` (con `make gt-prefill`); sus datos ya están en los CSV y el código en la historia de git. Queda `validar_gt_csv.py`.
- `numbers.py`: se quitan `valores_posibles` e `_interpretaciones`, que no decidían el resultado de `parse_value`. `perfiles.py`: se quita el parámetro `carpeta`, que solo usaba un test.
- Tests: se quitan los que probaban a pydantic, las tautologías, la regresión de un solo uso de B06 y los tests de los propios tests (`test_ci.py`, detectores de `test_repo_rules.py` y `test_docs.py`); las reglas del repo se conservan todas. Los dos tests que recorren los 126 PDF pasan a `slow`.
- Arnés: `AGENTS.md` y `specs/README.md` fijan un test por criterio de aceptación, nada que la spec no pida y scripts de un solo uso fuera del repo. Guía de CSV reescrita.
- Desvíos: B07 queda sin conversor en el repo; B09.1 (`valores_posibles`) se retira hasta que C07, que la usa, la vuelva a traer. B11 y la hoja de ruta D pasan a hablar de cinco tablas.
