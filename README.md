# OversAIght

Un informe de calificación crediticia entra como PDF y sale como una ficha estructurada, con alertas trazables. Trabajo final de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (FCEN, UBA). Grupo 4.

Hay un solo pipeline, en `backend/`. El contrato es el v0.3 (`SPECS.md`).

| Carpeta                 | Contenido                                                                                     |
|-------------------------|-----------------------------------------------------------------------------------------------|
| `backend/`              | Pipeline, baselines B1, B1.5 y B2, y evaluación. Ver [`backend/README.md`](backend/README.md) |
| `data/`                 | Manifiesto del corpus, ground truth y guía de etiquetado                                      |
| `assets/`               | Documento de arquitectura y plan de evaluación                                                |
| `reports/experimentos/` | Fichas de experimentos. EXP-001 es la primera corrida                                         |

## Instalación y tests sin make

Requisitos: Git y [uv](https://docs.astral.sh/uv/getting-started/installation/). uv instala Python 3.13 según
`.python-version`; la primera instalación necesita conexión. En Windows se puede usar PowerShell 5.1
o posterior. Abrí una terminal en la raíz del clon y ejecutá cada línea por separado:

```powershell
uv sync --frozen
uv run pytest -q
uv run ruff check
uv run oversaight --help
```

Los mismos comandos sirven en bash. El proyecto Python (`pyproject.toml`, `uv.lock`) está en la raíz, al lado de
los datos; el código está en `backend/`.

Docling es opcional: `uv sync --extra docling --extra cpu` lo instala con torch de CPU (predeterminado) y
`uv sync --extra docling --extra cuda`, con torch para GPU NVIDIA. Los dos bajan varios GB.

Los tests rápidos no llaman a modelos ni requieren claves, make o poppler. En un clon sin datos se saltean los
tests que necesitan PDF, manifiesto o ground truth. El resultado
esperado es la suite vigente sin fallos, con esos skips: la cantidad de aprobados cambia al agregar tests o datos.

## Datos y parser

Para predecir y evaluar, obtené por separado los datos del grupo: PDF en `data/corpus/pdf/`, catálogo con hashes
y particiones en `data/corpus/manifest.csv`, y referencia en los CSV de `data/ground_truth/`.
El formato editable está en [la guía de ground truth](backend/GUIA_GROUND_TRUTH.md).
`data/` entera es local y no se versiona. Las corridas van en `runs/`, también fuera de git; se puede cambiar
esa carpeta con `OVERSAIGHT_RUNS_DIR`. Los ejemplos de abajo suponen el valor predeterminado.

La ingesta con Docling deja un `artifacts/ingesta/<doc_id>/` por informe (con su manifest). `artifacts/` es
local y no se versiona: trae el texto de los informes. Para compartirla, copiá `artifacts/ingesta/` entera al
almacenamiento del grupo; quien la reciba la pone en `artifacts/ingesta/` dentro del repo. Lo mismo vale para
`artifacts/experimentos/<nombre>/`. Copiada así no se reconvierte nada: la ingesta reutiliza cada documento si
coinciden el `sha256` del PDF, el `config_hash` de `config/docling.yaml` y la versión de la ingesta. El parser
`docling` (`parse_pdf(..., backend="docling")`) no convierte: busca los artefactos por el `sha256` del PDF, así
que necesita los mismos PDF en `data/corpus/pdf/` y la carpeta de artefactos; si falta alguno, falla con un aviso.

Poppler es opcional para el uso general. El parser usa `pdftotext` si lo encuentra en PATH; si no está, elige
`pdfplumber` y, si este no está disponible, `pypdf`. No cambia automáticamente de backend cuando falla el elegido.
En Windows puede encontrarse el `pdftotext` de xpdf: el programa no lo distingue del de poppler y su texto puede
tener otro layout.

Para reproducir los resultados de [EXP-001](reports/experimentos/exp-001_corpus-v0.2-test7_gemini-3.5-flash-lite_s1/README.md),
sí hace falta el `pdftotext -layout` de poppler 25.07 registrado en la ficha, además de los datos y la configuración
del experimento. Comprobá con `pdftotext -v` que sea poppler, no xpdf. Los resultados con otros parsers no son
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

## Equivalencias con el Makefile

Todos los comandos se ejecutan desde la raíz. El Makefile sigue disponible. Los ejemplos fijan OpenAI,
`gpt-5-mini`, partición `test` y nombres de corrida explícitos para que después se puedan puntuar esas carpetas.
Predecir con LLM e ingerir PDF pueden consumir cuota; los ejecuta la persona que tenga la clave.

| Objetivo de make | Comando sin make |
|---|---|
| `make help` | `uv run oversaight --help` (ayuda de la CLI; esta tabla describe los objetivos de make) |
| `make setup` | `uv sync` (usar `--frozen` para instalar el lockfile como arriba) |
| `make test` | `uv run pytest -q` |
| `make b2` | `uv run oversaight predict --system deterministic --split test --run-name deterministic` |
| `make b1 PROVIDER=openai MODEL=gpt-5-mini` | `uv run oversaight predict --system zero_shot --split test --provider openai --model gpt-5-mini --run-name zero_shot_gpt-5-mini` |
| `make b15 PROVIDER=openai MODEL=gpt-5-mini` | `uv run oversaight predict --system zero_shot_pdf --split test --provider openai --model gpt-5-mini --run-name zero_shot_pdf_gpt-5-mini` |
| `make agent PROVIDER=openai MODEL=gpt-5-mini` | `uv run oversaight predict --system agent --split test --provider openai --model gpt-5-mini --run-name agent_gpt-5-mini` |
| `make eval` | `uv run oversaight score runs/agent_gpt-5-mini runs/zero_shot_gpt-5-mini runs/zero_shot_pdf_gpt-5-mini runs/deterministic --split test` |
| `make ingest PDFS='ruta/al/informe.pdf' PROVIDER=openai MODEL=gpt-5-mini` | `uv run oversaight ingest "ruta/al/informe.pdf" --provider openai --model gpt-5-mini` |

La ruta del PDF de ingesta es un marcador: reemplazala por un archivo existente; para varios PDF, pasá cada ruta
como argumento separado, entre comillas si tiene espacios. No hace falta expansión de comodines de bash.

Para hacer lo mismo que `make all PROVIDER=openai MODEL=gpt-5-mini`, ejecutá las filas B2, B1, B1.5, agente y
evaluación en ese orden, y continuá solo si cada comando termina correctamente. El reporte queda en
`reports/evaluacion.md` y su JSON asociado. `make eval` descubre todas las corridas que coinciden con sus patrones;
el comando de la tabla evalúa las cuatro carpetas indicadas. Ajustá la lista si usaste otros nombres o una carpeta
de corridas externa. `score` requiere al menos una carpeta de corrida existente.

`--split dev|test|all` define la partición puntuada; la predicción procesa el corpus completo en orden cronológico
para conservar el historial. `--run-name` define la subcarpeta de resultados. Con OpenRouter, make reemplaza `/`
por `-` en el nombre del modelo al construir el nombre de corrida. Si se omite `MODEL` en make, usa el sufijo
`default`, aunque la CLI elija un modelo concreto.

`SEED=1` equivale a agregar `--seed 1` y el sufijo `_s1` al nombre de corrida. En Gemini la semilla solo identifica
la repetición. `RESUME=1` equivale a `--resume`, manteniendo el mismo modelo, configuración y nombre de corrida:
saltea informes ya procesados sin error y conserva el historial. Por ejemplo, tras agotar la cuota de Gemini:

```powershell
uv run oversaight predict --system agent --split test --provider gemini --model gemini-3.5-flash-lite --run-name agent_gemini-3.5-flash-lite --resume
```

## Docker para evaluadores

Requisito: Docker con el motor de contenedores Linux iniciado (Docker Desktop en Windows). No hace falta instalar
Python, uv, make ni poppler en el host. Desde la raíz del clon, en PowerShell:

```powershell
# El Dockerfile copia data/: crearla vacía permite construir también en un clon sin datos.
mkdir data -Force
docker build -t oversaight .
docker run --rm -e CI=true -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/app --mount "type=bind,source=$($PWD.Path)/.git,target=/app/.git,readonly" oversaight uv run pytest -q
```

En bash usá `mkdir -p data` y reemplazá `$($PWD.Path)` por `$(pwd)` en el montaje. Los tests del contenedor no
requieren claves y saltean el corpus con `CI=true`. La imagen incluye Git; el montaje de `.git` en solo lectura
permite comprobar los archivos versionados sin copiar el historial a la imagen. Las variables `GIT_CONFIG_*`
autorizan únicamente `/app` para esa ejecución, por si el propietario del montaje difiere del usuario del contenedor.
Ejecutá este comando desde un clon normal con `.git/` propio, no desde un worktree con `.git` como archivo.
La imagen incluye también make y poppler; esto evita instalarlos en Windows.
Su poppler proviene de la distribución base y no garantiza la versión 25.07 de EXP-001.

Para ejecutar con datos locales y conservar resultados, prepará `data/` como se indica arriba y, en PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path runs, reports | Out-Null
docker run --rm --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" --mount "type=bind,source=$($PWD.Path)/reports,target=/app/reports" oversaight uv run oversaight predict --system deterministic --split test --run-name deterministic
docker run --rm --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" --mount "type=bind,source=$($PWD.Path)/reports,target=/app/reports" oversaight uv run oversaight score runs/deterministic --split test
```

Para una corrida con LLM, definí primero la clave en el host y agregá `-e OPENAI_API_KEY` a `docker run`, antes
del nombre de imagen; luego usá los argumentos de predicción de la tabla. Para otro proveedor, transmití su
variable correspondiente. Así se pasa la clave del entorno sin escribirla en el comando. En bash, creá las
carpetas con `mkdir -p runs reports` y reemplazá `$($PWD.Path)` por `$(pwd)` en los montajes.
