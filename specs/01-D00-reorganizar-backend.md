# D00 · Congelar los experimentos y abrir el paquete del sistema

- **Archivos:**
  - `backend/` se reorganiza:
    - `backend/experimentos/` (nuevo): el código, los scripts y los tests de hoy;
    - `backend/src/oversaight/` (nuevo): el paquete del sistema, vacío;
    - `backend/tests/`: se queda solo con las reglas del repo.
  - Configuración:
    - `pyproject.toml` (raíz) y `backend/experimentos/pyproject.toml` (nuevo);
    - `backend/src/oversaight/ruff.toml` (nuevo);
    - `uv.lock`.
  - Docker y CI:
    - `Dockerfile` (raíz, nuevo desde cero) y `.dockerignore`;
    - `backend/experimentos/Dockerfile` y `backend/experimentos/Dockerfile.dockerignore` (nuevos, para reproducir
      las fichas);
    - `.github/workflows/ci.yml`.
  - Tests de reglas: `backend/tests/test_repo_rules.py` y `backend/tests/test_docs.py`.
  - Documentación:
    - `AGENTS.md`, `ARCHITECTURE.md`, `README.md`, `SPECS.md`, `docs/memoria.md`, `.claude/settings.json`,
    `specs/README.md`;
    - `backend/README.md`, que pasa a `backend/experimentos/README.md`, y `backend/GUIA_GROUND_TRUTH.md` (una ruta);
    - `CHANGELOG.md` raíz y `specs/CHANGELOG.md`;
    - la sección «Reproducción» de las tres fichas de `reports/experimentos/`;
    - las rutas y los comandos de `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`.
- **Depende de:** fases A–C cerradas (ingesta con Docling, EXP-001 a EXP-003, ground truth completo de los 126).
- **Va después de:** nada. Es la primera de la fase D.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Separar el código que produjo EXP-001 a EXP-003, congelado y reproducible, del paquete donde se construye el sistema
final. D00 deja solo las bases:
- el paquete nuevo nace **vacío**, con sus reglas de calidad, seguridad y trazabilidad ya escritas, configuradas y
  comprobadas;
- tiene su propia imagen Docker de producción, armada desde cero, con un target de desarrollo.

Resultado esperado:
- `uv run oversaight-exp score …` da byte a byte lo mismo que daba `uv run oversaight score …`;
- los tests de experimentos pasan sin otro cambio que los de la lista cerrada del paso 2;
- `uv run pytest -q` corre solo las reglas del repo, y pasan.

Cada spec D siguiente escribe sus `.py` y sus tests en el paquete nuevo. Puede consultar el paquete de experimentos
para ver cómo se resolvió algo, pero no importa de ahí ni copia archivos enteros.

## Revisión previa

Lista de partida. La revisión previa (ver `specs/README.md`) la completa antes de editar.

1. **uv workspace.** Hay que confirmar en la documentación vigente de uv:
   - dónde van los extras `cpu`/`cuda`, los índices de torch y el `conflicts`. Hoy están en la raíz y los usa la
     ingesta, que pasa a experimentos; D0b la va a necesitar en el paquete nuevo. Propuesta: en la raíz, que es la
     que define el entorno del workspace, con `conflicts` adaptado si uv pide nombrar el paquete;
   - si `uv sync --frozen --package oversaight` necesita el `pyproject.toml` del miembro dentro de la imagen de
     producción para leer el lock;
   - qué bandera reemplaza a `--no-install-project` cuando hay miembros (`--no-install-workspace`);
   - si `tool.uv.sources` con `extra = "cpu"` en la raíz aplica a las dependencias de un miembro;
   - si `conflicts` necesita `{ package = …, extra = … }`;
   - si `--extra` junto con `--all-packages` aplica a cualquier miembro que declare el extra.
2. **«Código comentado» como regla de test.** Detectarlo sin falsos positivos es difícil: una línea de comentario
   puede ser una explicación. Opciones:
   - test con una heurística acotada, por ejemplo un comentario que es Python válido de más de una palabra;
   - regla solo escrita en `AGENTS.md`, revisada por el subagente de cierre.

   Decide la persona.
3. **CMD de la imagen de producción con el paquete vacío.** Propuesta: comprobar que el paquete se importa
   (`python -c "import oversaight"`). La CLI llega en D0b.
4. **Duración del CI.** Hoy tiene 3 minutos de tope. Con dos suites y `--all-packages` puede no alcanzar: medirlo
   y subir el tope solo si hace falta.
5. **`runlog._no_es_oversaight`** (experimentos) filtra los logs cuyo nombre empieza con `oversaight`, así que
   también va a filtrar los del paquete nuevo. No afecta: el paquete nuevo tiene su propio registro. Se anota y no
   se toca.

## Cambios

### 1. Mover el paquete actual a experimentos

1. Mover, sin cambiar la lógica:

   | Desde | Hacia |
   |---|---|
   | `backend/src/oversaight_agent/` (30 `.py`, con `baselines/` y `evaluation/`) | `backend/experimentos/src/oversaight_experimentos/` |
   | `backend/scripts/` (`aggregate_repeats.py`, `compare_manual_annotation.py`, `validar_gt_csv.py`) | `backend/experimentos/scripts/` |
   | `backend/tests/`: `conftest.py`, `fixtures/docling_manual.py` y los 24 `test_*.py` | `backend/experimentos/tests/` |
   | `backend/README.md` | `backend/experimentos/README.md` |

   Excepciones:
   - **No se mueven** `backend/tests/test_repo_rules.py` ni `backend/tests/test_docs.py`: son reglas del repo y
     cubren los dos paquetes (paso 4);
   - **No se mueve** `backend/GUIA_GROUND_TRUTH.md`: el formato del ground truth es del repo, no de los
     experimentos.

   Los `__pycache__` no se mueven: se borran.
2. Lista **cerrada** de cambios dentro de lo movido. Cualquier otro rompe la regla de congelado:
   - `oversaight_agent` → `oversaight_experimentos` en los imports y en los textos que nombran el paquete:
     - `getLogger("oversaight_agent.cli")` en `cli.py`;
     - el docstring `python -m oversaight_agent`;
     - `logger="oversaight_agent.parsing"` en `test_parsing.py`;
     - el programa armado como texto en `test_manifest.py`;
   - la profundidad de las rutas. Si no se corrige, la raíz apunta a `backend/` sin dar error:
     - `rutas.py`: `parents[3]` pasa a `parents[4]`;
     - `scripts/aggregate_repeats.py`, `scripts/compare_manual_annotation.py` y `tests/conftest.py`: `parents[2]`
       pasa a `parents[3]`;
   - las rutas escritas en texto:
     - `evaluation/e1_ingesta.py:485` escribe en el informe la ruta de sus definiciones;
     - `cli.py:84` y los docstrings de los dos scripts citan `backend/scripts/…`.

     Pasan a la ruta nueva. Las menciones a `backend/GUIA_GROUND_TRUTH.md` quedan como están;
   - los textos que nombran la CLI vieja:
     - el docstring de `cli.py:1`, `prog="oversaight"` (`cli.py:181`) y las ayudas que dicen
       `oversaight parsear` (`cli.py:201` y `:227`) pasan a `oversaight-exp`;
     - `scripts/aggregate_repeats.py:3` (`oversaight score`) pasa a `oversaight-exp score`;
     - el docstring de `tests/test_ingesta_docling.py:3-4` pasa a
       `uv run --extra cuda pytest -q -m slow backend/experimentos/tests`, porque `testpaths` ya no los encuentra.

   El cambio de `e1_ingesta.py:485` altera una línea de la salida de `eval-ingesta` frente al
   `reports/e1_ingesta.md` de hoy. Se anota en la ficha de EXP-002. No afecta al criterio byte a byte, que es
   sobre `score`.

   `backend/experimentos/README.md` es documentación y no entra en la lista cerrada: sus cambios están en el
   paso 20.
3. Regla nueva, escrita en `AGENTS.md` y en `ARCHITECTURE.md`: **nada en experimentos cambia**, salvo para corregir
   un fallo que impida reproducir una ficha. Ese cambio se anota en la ficha.

### 2. pyproject y workspace

4. `pyproject.toml` raíz:
   - proyecto `oversaight`, versión `0.1.0`, `requires-python = ">=3.13"`;
   - sin dependencias de ejecución: el paquete está vacío. Cada spec suma las suyas, con cota. Desde D0b entran
     `pydantic`, `pyyaml` y Docling;
   - `[tool.uv.build-backend]` con `module-name = "oversaight"` y `module-root = "backend/src"`;
   - `[tool.uv.workspace] members = ["backend/experimentos"]`;
   - el grupo `dev` de hoy;
   - `[tool.pytest.ini_options]` con `testpaths = ["backend/tests"]` y los mismos `markers` y `addopts`;
   - `[tool.ruff]` con `line-length` y `select` de hoy, y `src = ["backend/src", "backend/experimentos/src"]`.
     Sin `src`, vuelve el `I001` que registra `docs/memoria.md`;
   - sin `per-file-ignores` y sin `[project.scripts]`.
5. `backend/experimentos/pyproject.toml`:
   - proyecto `oversaight-experimentos`, versión `0.3.0`, `requires-python = ">=3.13"`;
   - `[build-system]` con `uv_build`, con la misma cota que la raíz. Sin build-system, uv lo trata como proyecto
     virtual: no instala el script y `oversaight-exp` no existe. Sin `requires-python`, ruff cambia las reglas UP;
   - las dependencias de hoy (`pydantic`, `pypdf`, `openai`, `pdfplumber`, `pyyaml`, `pandas`) con sus cotas;
   - `[project.scripts] oversaight-exp = "oversaight_experimentos.cli:main"`;
   - su `module-name`;
   - su `[tool.ruff]`: `line-length = 110`, el mismo `select`, `src = ["src"]` y los 17 `per-file-ignores` de hoy
     reescritos a rutas relativas a esa carpeta.
6. Extras, índices y `conflicts`: donde decida la revisión previa (punto 1). Hay que fijar también el `uv sync`
   exacto de la imagen de experimentos, y que el paquete de experimentos declare Docling, que `ingesta.py` usa.
   El entorno es uno solo: `uv sync --all-packages` con `--extra cpu` o `--extra cuda`.
   - `uv sync` es exacto: sin `--all-packages`, desinstala experimentos y `uv run pytest -q` falla, porque las
     reglas del repo importan su CLI;
   - sin el extra, desinstala Docling y torch.

   Por eso **cada** `uv sync` y `uv run --extra` de la documentación pasa a llevar `--all-packages` (pasos 18 y
   20).
7. Regenerar `uv.lock`.

### 3. Paquete nuevo, vacío

8. `backend/src/oversaight/__init__.py` con una docstring de una línea y nada más.
9. `backend/src/oversaight/ruff.toml`:
   - `extend = "../../../pyproject.toml"`;
   - `[lint] extend-select`:
     - `C901`;
     - `PLR0912`, `PLR0913`, `PLR0915`;
     - `S` (bandit: `eval`, `subprocess` con shell, SQL armado con strings, `assert` en código, temporales
       inseguros);
     - `N` (nombres), `SIM` (simplificaciones) y `T20` (sin `print`);
   - `[lint.mccabe] max-complexity = 8`;
   - `[lint.pylint] max-args = 5`, `max-branches = 10` y `max-statements = 30`;
   - sin `per-file-ignores`: una regla que molesta se discute, no se silencia.

### 4. Reglas del repo, para los dos paquetes

10. `backend/tests/test_repo_rules.py`:
    - **Funciones con parámetros.** Las reglas pasan a ser funciones que reciben la carpeta y el nombre del
      paquete. Hoy `_importaciones_internas` tiene `"oversaight_agent"` escrito en las líneas 186, 190 y 210.
      Así un test puede comprobar que una regla falla sobre un archivo malo en `tmp_path`, sin tocar el repo.
    - **Reglas de hoy, para los dos paquetes:**
      - solo `llm.py` importa `openai`;
      - ningún CUIT ni `doc_id` concreto;
      - capas contra la tabla de cada paquete en `ARCHITECTURE.md`.
    - **Ground truth:** en experimentos, solo `evaluation/` y `scripts/` lo leen. Qué módulo del sistema puede leerlo
      lo decide D06; hasta entonces, ninguno.
    - **`test_archivos_versionados`:** sigue como está.
    - **`test_rutas_cli_conservadas`:** importa la CLI de experimentos y prueba su comportamiento, no una regla del
      repo. Se queda en `backend/tests/` con el import cambiado, como excepción anotada en el docstring, porque es lo
      que protege las rutas por defecto de `score`.
    - **`test_dependencias_con_version`:** lee los dos `pyproject.toml`.
    - **Reglas nuevas, solo para el paquete nuevo**:
      - un archivo no pasa de 250 líneas;
      - una función no pasa de 40;
      - cada módulo y cada función pública tienen una docstring;
      - no hay `except …: pass`, `# type: ignore` sin motivo escrito ni `TODO`;
      - código comentado, según la revisión previa;
      - no hay cita fija de evidencia (un placeholder como `"(sin evidencia)"`);
      - no importa `oversaight_experimentos`.
    - **Imports cruzados en los dos sentidos:**
      - ningún test de `backend/experimentos/tests/` importa el paquete `oversaight`;
      - ningún test del sistema, salvo los dos de reglas, importa `oversaight_experimentos`.

      La comparación es por nombre exacto o prefijo con punto (`== "oversaight"` o `startswith("oversaight.")`),
      porque `oversaight_experimentos` también empieza con «oversaight».
11. `backend/tests/test_docs.py`:
    - `ROOT` sigue en `parents[2]`, porque el archivo no se mueve;
    - las bases de `_existe` quedan fijas:
      - la carpeta del documento;
      - `ROOT`;
      - `ROOT/backend` y `ROOT/backend/experimentos`;
      - la carpeta de cada paquete;
    - el regex de subcomandos reconoce `oversaight-exp X` y lo comprueba contra la CLI de experimentos;
    - una mención `oversaight X` es un error mientras el sistema no tenga CLI: la documentación todavía no puede
      nombrar comandos del sistema. D0b lo conecta con la CLI nueva.

### 5. ARCHITECTURE.md

12. Títulos exactos, que el test lee:
    - `## Módulos · experimentos` y `## Excepciones · experimentos`: las tablas de hoy, con la nota de que el
      paquete está congelado. Ahí vale «no se crean módulos». La sección «Módulos previstos que todavía no existen»
      queda dentro de experimentos, como historia;
    - `## Módulos · oversaight`: las mismas capas (0 contrato y catálogo → 7 CLI) y una sola fila, `__init__`;
    - `## Excepciones · oversaight`: con encabezado y sin filas. Una excepción nueva se discute en su spec.

    El test de capas lee cada par de tablas contra su paquete, y cada spec D suma las filas de sus módulos.
13. Sección «Reglas del paquete nuevo». La comprueban los tests de la spec que escriba el módulo correspondiente.
    - **Salida del LLM:** es entrada no confiable y pasa por el contrato Pydantic antes de usarse.
    - **SQL:** siempre parametrizado. Las consultas de lectura usan una conexión de solo lectura.
    - **Claves:** se leen solo del entorno y nunca aparecen en logs, errores ni artefactos.
    - **Rutas de entrada:** se resuelven y se verifica que estén dentro de `data/`, `artifacts/` o `runs/`.
    - **Evidencia:** un dato sin evidencia es `null`. Nunca se inventan página ni cita.
    - **Separación de experimentos:** el sistema no escribe en las carpetas que usa experimentos (por ejemplo,
      `artifacts/ingesta/`) ni cambia los YAML que experimentos lee. Su configuración va en una carpeta propia
      (por ejemplo, `config/sistema/`), que se define en D0b.
    - **Trazabilidad:** cada corrida deja `runs/<run_id>/eventos.jsonl`, con una línea por evento.
      - Campos: `ts`, `run_id`, `doc_id`, `etapa`, `evento` (inicio, fin, reintento, error, saltado) y
        `duracion_ms`.
      - En un error: tipo, mensaje y traceback.
      - En una llamada al LLM: modelo, tokens, costo y versión de prompt, sin el texto del informe.
      - Además deja `runs/<run_id>/resumen.json`, con la última etapa alcanzada por documento.
      - Los logs de consola usan `logging` con el mismo `run_id` y `doc_id`.

      El módulo lo escribe D0b.
    - **Código:**
      - una función hace una cosa y su nombre lo dice;
      - antes de escribir, se busca si ya existe;
      - un fallo se arregla en su causa;
      - sin parámetros, opciones ni ramas «por si acaso».

### 6. Docker

14. `backend/experimentos/Dockerfile`: el `Dockerfile` de hoy (poppler 25.03 de trixie, Docling en CPU, modelos
    descargados, sin red), con estos cambios:
    - copia también `backend/experimentos/pyproject.toml` antes del primer `uv sync`;
    - el `uv sync` exacto que fije la revisión previa (punto 1) para instalar experimentos con el extra `cpu`;
    - su CMD es `oversaight-exp --help`;
    - su `Dockerfile.dockerignore` es el `.dockerignore` de hoy con las rutas nuevas.

    Construye con el mismo `--add-host` que usan las fichas:
    `docker build --add-host cdn-lfs-cn-1.modelscope.cn=<IP del host> -f backend/experimentos/Dockerfile -t oversaight-exp .`.
15. `Dockerfile` raíz, **desde cero**, en dos etapas:
    - `prod`:
      - `python:3.13-slim-trixie` y uv fijado;
      - copia solo el lock, los `pyproject` que uv necesite y `backend/src/oversaight/`;
      - instala solo el paquete `oversaight`, sin el grupo dev, sin poppler y sin nada de experimentos;
      - corre sin red;
      - CMD según la revisión previa;
    - `dev`: parte de `prod` y suma el grupo dev. Sirve para trabajar con el repo montado; no copia tests ni
      documentos.

    Más adelante, D0b le suma Docling, sus modelos y su configuración, y D07 suma PostgreSQL por compose para el
    entorno dev.
16. `.dockerignore` raíz. Excluye:
    - `backend/experimentos/`, salvo su `pyproject.toml` si uv lo pide (`!backend/experimentos/pyproject.toml`);
    - `backend/tests/`;
    - `data/`, `runs/`, `artifacts/` y `reports/`;
    - `docs/`, `assets/`, `specs/` y `.github/`;
    - `.claude/`, `.venv/`, `.git/` y `.env`;
    - las cachés.

### 7. CI

17. `ci.yml`:
    - `uv lock --check`;
    - `uv sync --frozen --all-packages`;
    - `uv run ruff check`;
    - dos pasos separados, para que la falla diga qué se rompió:
      - `uv run pytest -q` (sistema);
      - `uv run pytest -q backend/experimentos/tests` (experimentos).

    Correrlos juntos en un solo pytest daría «import file mismatch» si un archivo de test se llama igual en las dos
    suites (modo `prepend`). Queda anotado para D0b.

### 8. Documentación

18. `AGENTS.md`, sin pasar de 100 líneas (lo nuevo reemplaza texto):
    - «Estado» (líneas 8–10): dos miembros del workspace. Experimentos está congelado e incluye B1, B1.5, B2, B2b
      y el agente de EXP-001 a EXP-003. El paquete del sistema está vacío;
    - «Reglas»:
      - «Un solo paquete» (línea 58) pasa a «dos miembros del workspace; experimentos no cambia; el comportamiento
        nuevo va en el paquete del sistema»;
      - «un solo `pyproject.toml`» pasa a «uno por miembro, cada dependencia con cota»;
      - la regla de `test_docs.py` nombra todos los documentos que revisa, incluidos `specs/README.md` y
        `docs/memoria.md`;
    - «Comandos» (líneas 40–47):
      - `uv sync --all-packages`, y con Docling, `uv sync --all-packages --extra cpu` o `--extra cuda`;
      - tests lentos: `uv run pytest -q -m slow backend/experimentos/tests`;
      - un archivo de test, la CLI y el script con las rutas y el nombre nuevos (`oversaight-exp`,
        `backend/experimentos/scripts/…`);
    - «Dónde está cada cosa» (líneas 65–85): las rutas nuevas;
    - Gotchas: el `uv sync` con `--all-packages`.
19. `SPECS.md` describe lo que hace experimentos, que es lo único que corre. `oversaight-agent` y los comandos pasan
    a `oversaight-exp`. El paquete nuevo suma su parte cuando tenga algo que correr.
20. `README.md` y `backend/experimentos/README.md`:
    - en `README.md`:
      - los comandos pasan a `oversaight-exp`;
      - cada `uv sync` y `uv run --extra` lleva `--all-packages` (líneas 21, 30–31 y 108);
      - la sección «Docker» explica las dos imágenes;
      - `backend/scripts/…` pasa a la ruta nueva;
    - en `backend/experimentos/README.md`:
      - el título `oversaight-agent` pasa a `oversaight-experimentos`;
      - los enlaces relativos se corrigen: `GUIA_GROUND_TRUTH.md` pasa a `../GUIA_GROUND_TRUTH.md`, y
        `../ARCHITECTURE.md`, `../README.md` y `../reports/…` pasan a `../../…`;
      - `backend/scripts/validar_gt_csv.py` y los comandos `oversaight X` pasan a las rutas y al nombre nuevos.
21. `backend/GUIA_GROUND_TRUTH.md` (línea 72): `backend/scripts/validar_gt_csv.py` pasa a la ruta nueva.
22. `docs/memoria.md`: las líneas que nombran `backend/tests/test_docs.py`, `oversaight_agent` y la ruta de
    `dataset.py` se actualizan.
23. `.claude/settings.json`:
    - permite `uv run pytest -q backend/experimentos/tests*` y `uv run oversaight-exp --help`;
    - quita `uv run oversaight --help`.
24. Fichas de EXP-001, EXP-002 y EXP-003:
    - en «Reproducción», `oversaight` pasa a `oversaight-exp`;
    - la imagen `oversaight` pasa a `oversaight-exp`, construida con el Dockerfile de experimentos;
    - los scripts pasan a `backend/experimentos/scripts/`;
    - en EXP-002, también la línea 18 («Imagen Docker `oversaight`») y la 38 (`oversaight eval-ingesta`), y la
      nota sobre la línea de `e1_ingesta.py` que cambia.

    Las cifras no cambian.
25. Documento de iteración 2:
    - la nota de la línea 9 apunta a `specs/` en lugar de a la hoja de ruta fuera del repo;
    - `backend/src/oversaight_agent/schema.py` pasa a la ruta de experimentos;
    - `oversaight parsear` y `oversaight eval-ingesta` pasan a `oversaight-exp`.

    El contenido de diseño no se toca, y el documento de iteración 1 queda como historia.
26. `specs/README.md`, sección «Verificación»: si una spec toca `pyproject.toml`, `uv.lock` o `config/`, también
    corre `uv run pytest -q backend/experimentos/tests`. No se puede escribir antes de D00, porque `test_docs.py`
    marcaría la ruta como inexistente.
27. `CHANGELOG.md` raíz: una entrada genérica, por tema. `specs/CHANGELOG.md`: la fila de D00.

## Criterios de aceptación

Cada criterio dice cómo se comprueba: con un test, o con un comando de la Verificación.

1. *(comando)* `uv run oversaight-exp score` sobre las siete corridas de EXP-002 y EXP-003 da un `.md` y un `.json`
   **idénticos byte a byte** a los que daba `uv run oversaight score` antes del cambio.
2. *(comandos)* Los tests rápidos de `backend/experimentos/tests/` pasan. El diff de lo movido, visto como
   renombres, contiene solo la lista cerrada del paso 2.
3. *(comando)* Los archivos versionados de `backend/src/oversaight/` son solo `__init__.py` y `ruff.toml`.
4. *(comando)* Los archivos versionados de `backend/tests/` son solo `test_repo_rules.py` y `test_docs.py`, y
   `uv run pytest -q` pasa con el entorno sincronizado con `--all-packages`.
5. *(test)* Cada regla nueva de `test_repo_rules.py` falla contra un archivo malo en `tmp_path` y pasa contra uno
   bueno:
   - más de 250 líneas;
   - una función de más de 40;
   - un módulo o una función pública sin docstring;
   - `except …: pass`;
   - `# type: ignore` sin motivo;
   - `TODO`;
   - código comentado, si la revisión previa lo decidió como test;
   - una cita `"(sin evidencia)"`;
   - un import de `oversaight_experimentos` en el paquete nuevo;
   - un import de `oversaight` en un test de experimentos;
   - un import de `openai` fuera de `llm.py`;
   - un CUIT escrito en el paquete nuevo.
6. *(comando)* Ruff falla con un `print` o un `subprocess.run(..., shell=True)` en un archivo temporal **dentro**
   de `backend/src/oversaight/`, porque es la carpeta que toma `ruff.toml`. Sin ese archivo, pasa. El archivo se
   borra.
7. *(test)* Las rutas y los comandos `oversaight-exp X` que nombran los documentos de `test_docs.py` existen.
8. *(test)* El test de capas valida cada paquete contra sus tablas de `ARCHITECTURE.md`.
9. *(comandos de la persona)* Imágenes:
   - las tres se construyen (experimentos, `prod` y `dev`);
   - con la de experimentos, `oversaight-exp score` sobre las corridas de EXP-002 da el mismo
     `reports/exp002_test.md`;
   - la de producción importa `oversaight`, y no puede importar `oversaight_experimentos`, `pypdf` ni
     `pdfplumber` ni tiene `pdftotext`.

## Verificación

Antes de mover nada (el agente):
```powershell
uv run --no-sync oversaight score runs/deterministic_pdftotext runs/deterministic_docling runs/zero_shot_openai-gpt-6-luna_pdftotext_s1 runs/zero_shot_openai-gpt-6-luna_docling_s1 runs/agent_openai-gpt-6-luna_pdftotext_s1 runs/agent_openai-gpt-6-luna_docling_s1 runs/zero_shot_pdf_openai-gpt-6-luna_s1 --split all --out <carpeta temporal>/antes.md
#   deja antes.md y antes.json
```
Después (el agente):
```powershell
uv sync --all-packages --extra cpu            # o --extra cuda si el entorno tiene GPU: sin extra se pierde Docling
uv lock --check
uv run --no-sync ruff check
uv run --no-sync pytest -q                              # reglas del repo
uv run --no-sync pytest -q backend/experimentos/tests   # experimentos congelados
uv run --no-sync oversaight-exp --help
uv run --no-sync oversaight-exp score <las mismas siete corridas> --split all --out <carpeta temporal>/despues.md
#   antes.md = despues.md y antes.json = despues.json (fc.exe /b o cmp)
git add -N .                                  # registra los archivos nuevos sin preparar contenido; no es un commit
git diff -M --stat                            # los movimientos aparecen como renombres; revisar que el diff sea la lista cerrada
git ls-files backend/src/oversaight backend/tests
```
La persona corre (bajan modelos):
```powershell
docker build --add-host cdn-lfs-cn-1.modelscope.cn=<IP del host> -f backend/experimentos/Dockerfile -t oversaight-exp .
docker run --rm --network none @m oversaight-exp uv run oversaight-exp score runs/deterministic_pdftotext runs/deterministic_docling --split test --out reports/d00_exp002_test.md
#   igual a reports/exp002_test.md ($m: los montajes de la ficha de EXP-002)
docker build --target prod -t oversaight .
docker build --target dev -t oversaight-dev .
docker run --rm --network none oversaight
docker run --rm --network none oversaight python -c "import pypdf"   # tiene que fallar
```
Revisión independiente con subagentes, con el checklist de `specs/README.md`, y además:
- todos los archivos del inventario tienen destino;
- no queda ningún `parents[N]` mal calculado;
- un grep de `oversaight_agent|oversaight-agent|backend/scripts|backend/src/oversaight_agent|backend/tests/test_[a-z]`
  no encuentra nada fuera de estas excepciones:
  - `CHANGELOG.md`;
  - `assets/…_iteracion_1.md`;
  - `specs/`;
  - los informes locales de `reports/`.

## Fuera de alcance

- Escribir módulos del sistema: empiezan en D0b.
- Cambiar el contrato v0.3, el ground truth o la lógica de experimentos.
- Volver a correr los experimentos con LLM.
- Corregir las incongruencias de experimentos que encontró la revisión, salvo que impidan reproducir. Quedan
  anotadas en las specs que las resuelven en el paquete nuevo. Por ejemplo, las alertas que usan pendientes se
  resuelven en D12, y `parse_pdf` sin `config_hash` en D0b.
