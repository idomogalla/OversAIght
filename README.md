# OversAIght

Un informe de calificación crediticia entra como PDF y sale como una ficha estructurada, con alertas trazables. Trabajo final de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (FCEN, UBA). Grupo 4.

El pipeline que corre es el de experimentos, congelado en `backend/experimentos/`; el paquete del sistema, en `backend/src/oversaight/`, ya ingiere con Docling, extrae con reglas y escribe una base SQLite. El contrato de experimentos es el v0.3, y el del sistema, el 0.2 (`SPECS.md`). La propuesta de octubre de 2026 está en `assets/` y la distancia entre las dos, en [`DISTANCIA.md`](DISTANCIA.md).

| Carpeta                 | Contenido                                                                                     |
|-------------------------|-----------------------------------------------------------------------------------------------|
| `backend/experimentos/` | Ingesta, pipeline, baselines y evaluación (congelados). Ver [`README.md`](backend/experimentos/README.md) |
| `backend/src/oversaight/` | Paquete del sistema: ingesta, reglas de extracción y base SQLite; `backend/tests/` tiene sus tests y las reglas del repo |
| `data/`                 | Manifiesto del corpus y ground truth (guía en `backend/experimentos/GUIA_GROUND_TRUTH.md`)    |
| `config/`               | Configuración: `config/sistema/` (Docling, perfiles por calificadora, escalas y secciones) y `config/experimentos/` |
| `artifacts/`, `runs/`   | Locales, fuera de git: artefactos de la ingesta, la base SQLite y las corridas                |
| `assets/`               | Propuesta inicial de arquitectura y plan de evaluación (29 de octubre de 2026)                |
| `reports/experimentos/` | Fichas de experimentos. Las cifras vigentes son las de EXP-003                                |

## Instalación y tests

Requisitos: Git y [uv](https://docs.astral.sh/uv/getting-started/installation/). uv instala Python 3.13 según
`.python-version`; la primera instalación necesita conexión. En Windows se puede usar PowerShell 5.1
o posterior. Abrí una terminal en la raíz del clon y ejecutá cada línea por separado:

```powershell
uv sync --frozen --all-packages
uv run pytest -q
uv run pytest -q backend/experimentos/tests
uv run ruff check
uv run oversaight-exp --help
```

Los mismos comandos sirven en bash. El repo es un workspace de uv con dos miembros: el paquete del sistema
(`backend/src/oversaight/`, CLI `oversaight`) y los experimentos congelados (`backend/experimentos/`, CLI
`oversaight-exp`), con un solo entorno. `uv run pytest -q` corre las reglas del repo y los tests del sistema
(`backend/tests/`); la segunda línea, los tests de experimentos. Cada `uv sync` lleva `--all-packages`: sin esa bandera desinstala experimentos.

Docling es opcional: `uv sync --all-packages --extra cpu` lo instala con torch de CPU (predeterminado) y
`uv sync --all-packages --extra cuda`, con torch para GPU NVIDIA. Los dos bajan varios GB.

La tipografía del PDF (nivel de los títulos, títulos partidos y rótulos en negrita) se lee con PyMuPDF, que tiene
licencia AGPL-3.0 (o la comercial de Artifex): si el sistema se ofrece como servicio, la AGPL obliga a publicar su
código. Cómo el texto de un PDF termina en fragmentos buscables en la base está en [`SPECS.md`](SPECS.md),
«Texto narrativo», y el porqué de cada decisión, en
[`backend/src/oversaight/ingesta/README.md`](backend/src/oversaight/ingesta/README.md).

Los tests rápidos no llaman a modelos ni requieren claves ni poppler. En un clon sin datos se saltean los
tests que necesitan PDF, manifiesto o ground truth. El resultado
esperado es la suite vigente sin fallos, con esos skips: la cantidad de aprobados cambia al agregar tests o datos.

## Datos y parser

Para predecir y evaluar, obtené por separado los datos del grupo: PDF en `data/experimentos/corpus/pdf/`, catálogo con hashes
y particiones en `data/experimentos/corpus/manifest.csv`, y referencia en los CSV de `data/experimentos/ground_truth/`.
El catálogo del sistema vive en la base SQLite del servidor. Una copia local contiene las mismas particiones.
La [guía de carga inicial](deploy/carga-inicial.md) reúne los comandos para la PC con GPU y la VM. La PC usa
`completar --all --sin-tope` y `monitorear --all --sin-tope`. La tarea diaria continúa los informes pendientes
con un presupuesto de USD 5 por etapa de LLM y corrida.

La CLI usa `OVERSAIGHT_ENTORNO=produccion` para ver todos los informes. En la web del servidor, Producción muestra
todos los informes y Testing oculta el holdout. En la PC, todas las pestañas lo ocultan.
Los PDF viven en `data/corpus/pdf/` u `OVERSAIGHT_DATA_DIR`.
`oversaight evaluar` mide contra el ground truth del sistema, los CSV de `data/sistema/ground_truth/`: no están en
git (traen texto de los informes) y se copian desde el Drive del grupo; si falta uno, `evaluar` dice cuál.
`uv run oversaight descargar` trae de la CNV los informes de Empresas que faltan: el PDF a `data/corpus/pdf/` y su
fila al catálogo. Desde el 2026-05-01 asigna `produccion`; antes, conserva la partición de desarrollo o benchmark
del emisor si la tiene y asigna `produccion` a los emisores nuevos. Consulta las fuentes y presentaciones
salteadas ya registradas en SQLite y regenera los CSV al terminar; una corrida sin nada nuevo tarda alrededor de un minuto (recorre el histórico entero). `--desde AAAA-MM-DD` corta la búsqueda en esa fecha. Para correrlo solo, una línea de crontab
(macOS o Linux):
`0 7 * * * cd /ruta/al/repo; uv run oversaight descargar >> runs/descarga.log 2>&1`; después van `ingestar` y
`extraer` sobre los informes nuevos (su `doc_id` está como `informe` en `runs/<run_id>/eventos.jsonl`).
El formato editable está en [la guía de ground truth](backend/experimentos/GUIA_GROUND_TRUTH.md).
`data/` entera es local y no se versiona. Las corridas van en `runs/`, también fuera de git; se puede cambiar
esa carpeta con `OVERSAIGHT_RUNS_DIR`. Los ejemplos de abajo suponen el valor predeterminado.
La base SQLite del sistema es un solo archivo, `artifacts/base/oversaight.sqlite` (o el que diga `OVERSAIGHT_BASE`),
también fuera de git. No hay servidor que levantar: `oversaight extraer` escribe cada informe al terminarlo, y
`uv run oversaight cargar --run <run_id>` restaura las extracciones de una corrida. `uv run oversaight cargar --catalogo` restaura el catálogo vacío
desde `data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv`. `uv run oversaight exportar --catalogo`
regenera ambos respaldos. Sus tablas, columnas y
relaciones están en [`backend/src/oversaight/base/README.md`](backend/src/oversaight/base/README.md).

`uv run oversaight respaldar` guarda una copia completa en `OVERSAIGHT_RESPALDOS` (por defecto, la carpeta
`respaldos` junto a la base). Conserva las últimas siete y la copia permanente de `--inicial`.
`--pruebas` crea un respaldo nuevo y regenera el archivo configurado en `OVERSAIGHT_BASE_PRUEBAS`.
Esa variable habilita las pestañas superiores Producción y Testing. En tu PC se suma Local para ingresar
otra ruta. La cabecera identifica el entorno por nombre y color y muestra el archivo que la sesión consulta,
revisa y descarga.

Para `extraer` y la recarga de predicciones con `cargar --run`, `--procesos N` tiene prioridad sobre
`OVERSAIGHT_PROCESOS`. Sin configurar se usa una CPU lógica menos que las disponibles (mínimo 1, máximo 61 en
Windows), hasta la cantidad de informes a procesar. Con `--procesos 1` todo corre en el principal. Para leer
la variable de un archivo local usá `uv run --env-file .env oversaight extraer …`. En Linux, la cuenta respeta la
afinidad de CPU, pero no el límite de un contenedor (`cpus:` de Compose): ahí fijá `OVERSAIGHT_PROCESOS`. En macOS
cuenta también los núcleos de eficiencia.

La ingesta del sistema deja sus artefactos en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/`, separados de
los de experimentos; se comparten igual, copiando `artifacts/ingesta/` entera.

La ingesta con Docling deja un `artifacts/experimentos/ingesta/<doc_id>/` por informe (con su manifest). `artifacts/` es
local y no se versiona: trae el texto de los informes. Para compartirla, copiá `artifacts/experimentos/ingesta/` entera al
almacenamiento del grupo; quien la reciba la pone en `artifacts/experimentos/ingesta/` dentro del repo.
Copiada así no se reconvierte nada: la ingesta reutiliza cada documento si
coinciden el `sha256` del PDF, el `config_hash` de `config/experimentos/docling.yaml` y la versión de la ingesta. El parser
`docling` (`parse_pdf(..., backend="docling")`) no convierte: busca los artefactos por el `sha256` del PDF, así
que necesita los mismos PDF en `data/experimentos/corpus/pdf/` y la carpeta de artefactos; si falta alguno, falla con un aviso.

Poppler es opcional para el uso general. El parser busca el `pdftotext` de poppler en todo el PATH e ignora el
de xpdf, aunque aparezca primero (en Windows, Git trae uno). Por cada uno que descarta y si no encuentra ninguno
de poppler, avisa en el log y elige `pdfplumber` y, si este no está disponible, `pypdf`. Con
`--parser pdftotext` y sin poppler, falla. No cambia automáticamente de backend cuando falla el elegido.

Para reproducir los resultados de [EXP-001](reports/experimentos/exp-001_corpus-v0.2-test7_gemini-3.5-flash-lite_s1/README.md),
sí hace falta el `pdftotext -layout` de poppler 25.07 registrado en la ficha, además de los datos y la configuración
del experimento. Sirve también la imagen Docker: su poppler 25.03 da en los 126 informes el mismo texto que la 25.07
(medido el 2026-11-19). Otras versiones cambian el texto, aunque no los números: la 24.04 de MiKTeX en 68 informes
y la 26.11 en 83. Comprobá con `pdftotext -v` que sea poppler, no xpdf. Los resultados con otros parsers no son
directamente comparables. No hace falta instalar poppler para seguir la sección de instalación y tests.

## Proveedores y claves en Windows

Cada persona usa el proveedor que tenga. Estos son argumentos para `predict` e `ingest`:

| Proveedor                                             | Argumentos de ejemplo                             | Clave                |
|-------------------------------------------------------|---------------------------------------------------|----------------------|
| OpenAI                                                | `--provider openai --model gpt-5-mini`            | `OPENAI_API_KEY`     |
| OpenRouter                                            | `--provider openrouter --model openai/gpt-5-mini` | `OPENROUTER_API_KEY` |
| Gemini                                                | `--provider gemini --model gemini-3.5-flash-lite` | `GEMINI_API_KEY`     |
| Ollama (servidor local encendido y modelo descargado) | `--provider ollama --model qwen2.5:14b`           | ninguna              |

B1 y el agente admiten los cuatro proveedores. B1.5 envía el PDF crudo y no admite Ollama. B2 no usa LLM.
Los modelos de la tabla son ejemplos explícitos; EXP-001 usó Gemini, que no es un requisito del proyecto.

La clave va solo en el entorno de la terminal; el programa no carga `.env`. En PowerShell, definí únicamente la
del proveedor elegido y verificá su presencia sin imprimirla (reemplazá el marcador localmente):

```powershell
$env:OPENAI_API_KEY = 'la-clave'
# $env:OPENROUTER_API_KEY = 'la-clave'
# $env:GEMINI_API_KEY = 'la-clave'
if ($env:OPENAI_API_KEY) { 'definida' } else { 'falta OPENAI_API_KEY' }
```

En bash, el equivalente para esa terminal es:

```bash
export OPENAI_API_KEY='la-clave'
if [ -n "$OPENAI_API_KEY" ]; then echo definida; else echo 'falta OPENAI_API_KEY'; fi
```

Para otro proveedor, cambiá el nombre de variable también en la comprobación. Gemini acepta `GOOGLE_API_KEY`
si no está `GEMINI_API_KEY`. Si falta una clave requerida, la CLI termina con un error que identifica la variable.

En el sistema, `oversaight completar` (completado con LLM, tiene costo) usa OpenRouter: necesita
`OPENROUTER_API_KEY`. El modelo, el proveedor de destino y el tope por corrida están en
`config/sistema/agentes/completado.yaml`, no en opciones.

## Comandos

Todos los comandos se ejecutan desde la raíz. Los ejemplos fijan OpenAI, `gpt-5-mini`, partición
`test` y nombres de corrida explícitos para que después se puedan puntuar esas carpetas.
Predecir con LLM e ingerir PDF pueden consumir cuota; los ejecuta la persona que tenga la clave.

| Para qué | Comando |
|---|---|
| Ayuda de la CLI | `uv run oversaight-exp --help` |
| Instalar | `uv sync --all-packages` (usar `--frozen` para instalar el lockfile como arriba) |
| Tests | `uv run pytest -q` y `uv run pytest -q backend/experimentos/tests` |
| B2 (determinístico, sin LLM) | `uv run oversaight-exp predict --system deterministic --split test --run-name deterministic` |
| B2b (B2 sobre Docling; necesita `artifacts/experimentos/ingesta/`) | `uv run oversaight-exp predict --system deterministic --parser docling --split test --run-name deterministic_docling` |
| B1 (zero-shot) | `uv run oversaight-exp predict --system zero_shot --split test --provider openai --model gpt-5-mini --run-name zero_shot_gpt-5-mini` |
| B1.5 (zero-shot con el PDF adjunto) | `uv run oversaight-exp predict --system zero_shot_pdf --split test --provider openai --model gpt-5-mini --run-name zero_shot_pdf_gpt-5-mini` |
| Agente | `uv run oversaight-exp predict --system agent --split test --provider openai --model gpt-5-mini --run-name agent_gpt-5-mini` |
| Puntuar | `uv run oversaight-exp score runs/agent_gpt-5-mini runs/zero_shot_gpt-5-mini runs/zero_shot_pdf_gpt-5-mini runs/deterministic --split test` |
| Ingerir PDF | `uv run oversaight-exp ingest "ruta/al/informe.pdf" --provider openai --model gpt-5-mini` |
| Convertir un informe con Docling | `uv run --all-packages --extra cpu\|cuda oversaight-exp parsear --doc <doc_id>` |
| Sistema: descargar de la CNV lo nuevo | `uv run oversaight descargar` (`--desde AAAA-MM-DD` para el backfill) |
| Sistema: ingestar con Docling | `uv run --all-packages --extra cpu\|cuda oversaight ingestar --doc <doc_id>` (o `--all`; `--force` reconvierte) |
| Sistema: extraer con reglas y escribir la base | `uv run oversaight extraer --doc <doc_id>` (o `--all`; pide la ingesta hecha; saltea lo que ya está en la base, salvo `--force`) |
| Sistema: un informe de punta a punta (con LLM, tiene costo) | `uv run oversaight flujo --doc <doc_id>` (o `--url <presentación de la CNV>`; también desde la página «En vivo» de la web) |
| Sistema: recargar la base desde una corrida | `uv run oversaight cargar --run <run_id>` |
| Interfaz web HITL (Streamlit) | `uv sync --all-packages --extra ui` y `uv run --no-sync streamlit run frontend/app.py` |

La ruta del PDF de ingesta es un marcador: reemplazala por un archivo existente; para varios PDF, pasá cada ruta
como argumento separado, entre comillas si tiene espacios. No hace falta expansión de comodines de bash.

### Corrida completa

Ejecutá las filas B2, B1, B1.5, agente y puntuar, en ese orden, y continuá solo si cada comando termina
correctamente. El reporte queda en `reports/evaluacion.md` y su JSON asociado. `score` evalúa las carpetas que
se le pasan: ajustá la lista si usaste otros nombres o una carpeta de corridas externa. Requiere al menos una
carpeta de corrida existente.

`--split dev|test|all` define la partición puntuada; la predicción procesa el corpus completo en orden cronológico
para conservar el historial. `--run-name` define la subcarpeta de resultados. Sin `--run-name`, el nombre es
`<sistema>[_<modelo>][_<parser>]`, con `/` y `:` cambiados por `-` en el modelo. El parser se suma solo con
`--parser` (salvo en `zero_shot_pdf`, que no parsea): B2b sin `--run-name` queda en `runs/deterministic_docling`, y
dos corridas del mismo sistema con distinto parser no se pisan. `runs/<corrida>/meta.json` y cada predicción
registran el parser efectivo (el pedido o, sin la opción, el que eligió `parse_pdf`) y, con `docling`, el
`config_hash` de la ingesta. `score` verifica las citas de cada corrida con el parser registrado; las corridas sin
ese campo se verifican con el que elige `parse_pdf`. El reporte suma la fila «Parser».

`score` puntúa solo lo que el ground truth anota en cada informe (columnas `alcance_*` de
`data/experimentos/ground_truth/gt_informes.csv`; formato en `backend/experimentos/GUIA_GROUND_TRUTH.md`). Lo que un sistema extrae fuera de
ese alcance no suma ni resta: el reporte lo cuenta en la fila «No evaluados (fuera del alcance del ground truth)» de
cada grupo, y en factores muestra cuántos informes tienen factores anotados. Las alertas no se limitan al alcance.

`--seed <n>` fija la semilla del modelo y, sin `--run-name`, suma `_s<n>` al final del nombre, así las repeticiones
no se pisan (`backend/experimentos/scripts/aggregate_repeats.py` las agrupa por ese sufijo). En Gemini la semilla solo identifica
la repetición. `--resume`, con el mismo modelo, configuración y nombre de corrida, saltea informes ya procesados
sin error y conserva el historial. Si la carpeta tiene predicciones de otro parser (o anteriores a que se registrara),
falla sin procesar nada: corré sin `--resume`, con otro `--run-name` o con el `--parser` de esa carpeta. Por ejemplo, tras agotar la cuota de Gemini:

```powershell
uv run oversaight-exp predict --system agent --split test --provider gemini --model gemini-3.5-flash-lite --run-name agent_gemini-3.5-flash-lite --resume
```

## Docker

Hay dos imágenes. Requisito: Docker con el motor de contenedores Linux iniciado (Docker Desktop en Windows). No
hace falta instalar Python, uv, poppler ni Docling en el host. Las dos se construyen desde la raíz del clon.

- **Experimentos** (`backend/experimentos/Dockerfile`): reproduce las fichas de `reports/experimentos/` con el
  pipeline y la ingesta con Docling, sin tests ni dependencias de desarrollo.
- **Sistema** (`Dockerfile` de la raíz): el paquete `oversaight`, sin nada de experimentos. El target `prod` trae
  Docling en CPU con sus modelos (layout, TableFormer y el OCR en español) y corre `oversaight ingestar` sin red;
  `dev` le suma las dependencias de desarrollo para trabajar con el repo montado; `ui`, la interfaz web, que en un
  servidor se levanta con `compose.yaml` (túnel de Cloudflare y deploy de `main`: [`deploy/README.md`](deploy/README.md)). Si el build no resuelve el CDN
  de los modelos de OCR (`cdn-lfs-cn-1.modelscope.cn`), sumá `--add-host cdn-lfs-cn-1.modelscope.cn=<IP>`: es un
  arreglo de DNS de la red local, no algo que pida Docling.

```powershell
docker build -f backend/experimentos/Dockerfile -t oversaight-exp .
$commitImagen = git rev-parse HEAD
docker build --build-arg "OVERSAIGHT_COMMIT=$commitImagen" --target prod -t oversaight .
docker build --build-arg "OVERSAIGHT_COMMIT=$commitImagen" --target dev -t oversaight-dev .
docker build --build-arg "OVERSAIGHT_COMMIT=$commitImagen" --target ui -t oversaight-ui .
```

El resto de esta sección usa la de experimentos. Trae Docling con torch de CPU, sus modelos (layout, TableFormer y
el OCR en español) y el vocabulario de tiktoken: la ingesta corre sin red. Ocupa 2,5 GB sin comprimir
(`docker image ls oversaight-exp`). Trae
también poppler 25.03, de Debian trixie, que da en los 126 el mismo texto que la 25.07 de EXP-001. `data/`, `artifacts/` y
`runs/` no están en la imagen: se montan al correr. Para convertir sin red, con `data/` preparada y en PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path artifacts, runs | Out-Null
docker run --rm --network none --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/artifacts,target=/app/artifacts" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" oversaight-exp uv run oversaight-exp parsear --doc <doc_id>
```

La del sistema se corre igual, con los mismos montajes, la imagen `oversaight` y el comando
`oversaight ingestar --doc <doc_id>`. Su configuración (`config/sistema/`) viene en la imagen. Deja los artefactos en
`artifacts/ingesta/<doc_id>/<config_hash[:12]>/` y el log en `runs/<run_id>/`.

Con `artifacts/` montada, la ingesta reutiliza lo ya convertido y el parser `docling` encuentra los artefactos. Lo
que haya que convertir se convierte en CPU, bastante más lento que en GPU. En bash, `mkdir -p artifacts runs` y
`$(pwd)` en lugar de `$($PWD.Path)`.

Para ejecutar con datos locales y conservar resultados, prepará `data/` como se indica en «Datos y parser» y, en PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path runs, reports | Out-Null
docker run --rm --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" --mount "type=bind,source=$($PWD.Path)/reports,target=/app/reports" oversaight-exp uv run oversaight-exp predict --system deterministic --split test --run-name deterministic
docker run --rm --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" --mount "type=bind,source=$($PWD.Path)/reports,target=/app/reports" oversaight-exp uv run oversaight-exp score runs/deterministic --split test
```

B2b (`--parser docling`) necesita además los artefactos de la ingesta: sumá
`--mount "type=bind,source=$($PWD.Path)/artifacts,target=/app/artifacts,readonly"` y `--parser docling`.
`score` también: con ese montaje puntúa en la imagen corridas de los dos parsers, cada una con el texto de su
parser y el `pdftotext` de poppler 25.03.

Para una corrida con LLM, definí primero la clave en el host y agregá `-e OPENAI_API_KEY` a `docker run`, antes
del nombre de imagen; luego usá los argumentos de predicción de la tabla. Para otro proveedor, transmití su
variable correspondiente. Así se pasa la clave del entorno sin escribirla en el comando. En bash, creá las
carpetas con `mkdir -p runs reports` y reemplazá `$($PWD.Path)` por `$(pwd)` en los montajes.
