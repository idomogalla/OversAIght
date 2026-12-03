# OversAIght

Un sistema agéntico que lee informes de calificación crediticia de empresas argentinas (PDF publicados en la CNV),
los convierte en datos con su página y su cita verificada, y avisa cuando a una empresa le bajan la nota,
explicando por qué con citas del informe.

Trabajo final de Inteligencia Artificial Agéntica, Maestría en Explotación de Datos y Descubrimiento del
Conocimiento (FCEN, UBA), 2026. Grupo 4: Nicolas Caricati, Hugo Granchetti, Ignacio Monteros Domogalla,
Facundo San Martino y Sofia Scaiano.

## Qué problema resuelve

Los informes de calificación son PDF con formatos que cambian según la calificadora y el período, y mezclan tablas
financieras con narrativa (riesgos y factores que explican la nota). Extraerlos y compararlos con el informe
anterior es trabajo manual. Hay tres formas de hacerlo hoy y cada una resuelve una parte:

| Hoy | Lo que hace | Lo que le falta |
|---|---|---|
| Lectura manual | Un analista entiende el porqué de la nota | Escala: comparar con el informe anterior es rearmarlo a mano |
| Terminales financieras | Ratios del balance, normalizados y con historia | La mirada de la calificadora y de qué página sale cada dato |
| Un LLM con un pedido | Lee el informe completo, números y texto | Verificar lo que cita y decidir qué se aprueba |

OversAIght junta las tres: **reglas** que leen las tablas, un **LLM** para lo que falta y para los factores,
**código** que verifica cada cita y decide qué se aprueba, una **persona** que revisa solo lo dudoso y una
**alerta explicada** cuando baja la nota. Está pensado para analistas financieros y de riesgo crediticio y para
científicos de datos.

Cada dato que entrega tiene emisor, período, valor, unidad, página, cita literal y método (regla o LLM). Si un dato
no está en el informe, queda `null`: el sistema nunca inventa valores, páginas ni citas.

## Cómo funciona

El principio es que **el código decide y el LLM lee solo lo que falta**. Siete pasos, cada uno con un responsable:

```mermaid
flowchart LR
    CNV[(CNV)] --> D

    subgraph codigo1 [Código]
        D[1. Descargar<br/>informes nuevos de la CNV] --> I[2. Ingestar<br/>Docling: texto, tablas<br/>y página de cada bloque]
        I --> E[3. Extraer<br/>reglas por calificadora:<br/>notas y métricas]
    end

    subgraph llm [LLM]
        C[4. Completar<br/>huecos y factores,<br/>tres lecturas]
    end

    subgraph codigo2 [Código]
        K{5. Control<br/>cita literal y<br/>número en la página}
    end

    subgraph persona [Persona]
        R[6. Revisión<br/>bandeja con recorte del PDF]
    end

    subgraph ambos [Código + LLM]
        M[7. Monitorear<br/>el código detecta la baja,<br/>un agente ReAct la explica con citas]
    end

    E --> C --> K
    K -->|lectura limpia de las reglas| A[(Base SQLite<br/>datos versionados)]
    K -->|lo tocó el LLM o hay duda| R
    K -->|la cita o el número no están en la página| B[Bloqueado]
    R --> A
    A --> M --> AL[Alerta con causas citadas]
```

1. **Descargar** (`oversaight descargar`): busca en la CNV los informes de empresas que faltan, baja el PDF y
   registra su fila en el catálogo.
2. **Ingestar** (`oversaight ingestar`): Docling convierte el PDF en texto y tablas con la página de cada bloque;
   la jerarquía de títulos se lee de la tipografía del PDF con PyMuPDF.
3. **Extraer** (`oversaight extraer`): reglas por calificadora y por variante de diseño del informe
   (`config/sistema/perfiles/`) leen notas, montos y ratios. Sin LLM y sin costo.
4. **Completar** (`oversaight completar`): un LLM lee solo lo que las reglas dejaron en `null` o con dudas, y los
   factores de la nota. Cada pedido se hace tres veces; Python verifica que cada cita esté literal en su página.
5. **Control**: el código, nunca el modelo, decide. Aprueba la lectura limpia de las reglas, manda a revisión lo
   que tocó el LLM o dejó dudas, y bloquea lo que no está en la página.
6. **Revisión** (web, página Bandeja): una persona confirma o corrige con el recorte del PDF a la vista. Cada
   revisión es una versión nueva del dato; corregir un dato recalcula sus ratios.
7. **Monitorear** (`oversaight monitorear`): el código compara la nota con la del informe anterior. Si bajó, un
   analista LLM (un loop ReAct en LangGraph) lee el informe nuevo, los dos anteriores y el historial de notas,
   carga sus skills (analizar causas, redactar la alerta) y entrega un análisis. El control en código acepta una
   causa solo si su cita, de al menos cuatro palabras, está literal en su página; si no, le devuelve los errores
   una vez. Tope de 12 llamadas al LLM y traza en MLflow.

En el servidor los siete pasos corren solos cada día sobre lo nuevo. A mano, `oversaight flujo` lleva un informe
de punta a punta (también desde la página En vivo de la web), en unos 2,5 minutos en CPU.

### La interfaz web

Streamlit (`frontend/app.py`), con estas páginas:

| Página | Para qué |
|---|---|
| En vivo | Elige una presentación nueva de la CNV y corre el flujo completo mostrando cada paso |
| Bandeja | Datos pendientes de revisión, con el recorte del PDF: confirmar, corregir o marcar que no está |
| Emisores | Ficha de cada emisor: nota vigente, ratios por ejercicio, historia de un dato, alertas y búsqueda en el texto |
| Alertas | Las bajas de nota con sus causas y citas, y los últimos cambios de nota |
| Estado | Entorno, base, totales y último deploy; descargar la base, reintentar un deploy y regenerar Testing |

En el servidor hay dos bases: **Producción** y **Testing** (una copia de Producción para probar sin riesgo). La
cabecera muestra en cuál estás por nombre y color.

### Cifras de la carga completa

Del catálogo procesado de punta a punta (`presentation/datos/sistema.csv`, con la fuente de cada número):
2.672 informes de la CNV de 2022 a 2026, de 190 emisores. Las reglas y Docling no tienen costo; el LLM costó
USD 15,5 en completar y USD 0,63 en monitorear, menos de un centavo por informe. Cómo se mide la calidad y los
resultados están en las fichas de `reports/experimentos/` y en la presentación.

## El repositorio

| Ruta | Qué es |
|---|---|
| `backend/src/oversaight/` | **El sistema**: paquete y CLI `oversaight`. Lo nuevo va acá |
| `frontend/` | Interfaz web (Streamlit) |
| `config/sistema/` | Docling, perfiles de reglas por calificadora, escalas, secciones, agentes LLM y precios |
| `backend/tests/` | Tests del sistema y reglas del repo (capas, imports y documentación) |
| `backend/experimentos/` | Experimentos congelados (CLI `oversaight-exp`): la base conceptual que eligió el método. [README](backend/experimentos/README.md) |
| `deploy/` | Servidor: Compose, scripts de deploy y timers de systemd. [Guía](deploy/README.md) |
| `presentation/` | Presentación del TP (Quarto). [README](presentation/AGENTS.md) |
| `reports/experimentos/` | Fichas de cada experimento con sus cifras |
| `specs/` | Specs de cada cambio y su estado. [Proceso](specs/README.md) |
| `docs/` | Partición de los datos, métricas, router, memoria de fallos y dudas abiertas |
| `assets/` | Propuesta inicial de arquitectura y plan de evaluación (octubre de 2026) |

Documentos de referencia:

| Documento | Qué cuenta |
|---|---|
| [`SPECS.md`](SPECS.md) | El contrato de datos y lo que el programa hace hoy |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Módulos, recorrido del dato, capas y reglas del sistema |
| [`DISTANCIA.md`](DISTANCIA.md) | Qué cambió entre la arquitectura propuesta y la construida |
| [`backend/src/oversaight/base/README.md`](backend/src/oversaight/base/README.md) | Tablas, columnas y relaciones de la base SQLite |
| [`backend/src/oversaight/ingesta/README.md`](backend/src/oversaight/ingesta/README.md) | Cómo un PDF termina en fragmentos buscables, y por qué |
| [`docs/particion.md`](docs/particion.md) | Cómo se separan desarrollo, test, holdout y producción (por emisor) |
| [`AGENTS.md`](AGENTS.md) | Reglas para trabajar en el repo, para personas y asistentes de IA |

Fuera de git (locales): `data/` (PDF, catálogo y ground truth), `artifacts/` (artefactos de Docling y la base
SQLite), `runs/` (log de cada corrida) y `.env`. Traen texto de los informes o claves.

## Instalación y tests

Requisitos: Git y [uv](https://docs.astral.sh/uv/getting-started/installation/). uv instala Python 3.13 según
`.python-version`. Desde la raíz del clon, una línea por vez (en PowerShell 5.1 no hay `&&`):

```powershell
uv sync --frozen --all-packages
uv run pytest -q
uv run pytest -q backend/experimentos/tests
uv run ruff check
uv run oversaight --help
```

El repo es un workspace de uv con dos miembros (el sistema y los experimentos) y un solo entorno. **Cada
`uv sync` lleva `--all-packages`**: sin esa bandera desinstala experimentos. Los extras se suman a la misma línea:

| Extra | Para qué |
|---|---|
| `--extra cpu` | Docling con torch de CPU (para `ingestar`; baja varios GB) |
| `--extra cuda` | Docling con torch para GPU NVIDIA |
| `--extra ui` | La interfaz web |

Los tests rápidos no llaman a modelos ni necesitan claves, poppler ni datos: en un clon sin datos se saltean los
que necesitan PDF o ground truth. Los lentos se corren con `uv run pytest -m slow`.

## Comandos importantes

Todos desde la raíz. Los marcados con **LLM** tienen costo y necesitan `OPENROUTER_API_KEY`.

| Para qué | Comando |
|---|---|
| Ayuda | `uv run oversaight --help` (y `--help` de cada subcomando) |
| Bajar de la CNV lo nuevo | `uv run oversaight descargar` (`--desde AAAA-MM-DD` para buscar más atrás) |
| Ingestar con Docling | `uv run --all-packages --extra cpu oversaight ingestar --doc <doc_id>` (`--all`, `--pendientes`; `--force` reconvierte) |
| Extraer con reglas | `uv run oversaight extraer --doc <doc_id>` (`--all`, `--pendientes`; `--force` tras cambiar reglas o perfiles) |
| Completar con el LLM (**LLM**) | `uv run oversaight completar --doc <doc_id>` (`--all`, `--pendientes`; `--tope-usd` fija el presupuesto) |
| Detectar bajas y explicarlas (**LLM**) | `uv run oversaight monitorear --doc <doc_id>` (`--all`, `--pendientes`; `--tope-usd`) |
| Un informe de punta a punta (**LLM**) | `uv run oversaight flujo --doc <doc_id>` (o `--url <presentación de la CNV>`) |
| Medir contra el ground truth | `uv run oversaight evaluar --split dev` (sin red ni LLM) |
| Ver el gate de autonomía | `uv run oversaight autonomia` |
| Restaurar el catálogo desde los CSV | `uv run oversaight cargar --catalogo` |
| Regenerar los CSV del catálogo | `uv run oversaight exportar --catalogo` |
| Recargar la base desde una corrida | `uv run oversaight cargar --run <run_id>` |
| Respaldar la base | `uv run oversaight respaldar` (`--pruebas` regenera Testing) |
| Interfaz web | `uv sync --all-packages --extra ui` y `uv run --no-sync streamlit run frontend/app.py` |

Cada corrida deja su log en `runs/<run_id>/` (`runs/<run_id>/eventos.jsonl` y `runs/<run_id>/meta.json`, con tokens, costo y latencia); el
monitoreo deja además sus trazas de MLflow en `artifacts/mlflow/`. El modelo, las lecturas y el tope de gasto por
defecto del LLM están en `config/sistema/agentes/`.

### Claves y variables de entorno

La clave del LLM va solo en el entorno, nunca en el código ni en commits. En PowerShell:

```powershell
$env:OPENROUTER_API_KEY = 'la-clave'
if ($env:OPENROUTER_API_KEY) { 'definida' } else { 'falta OPENROUTER_API_KEY' }
```

En bash, `export OPENROUTER_API_KEY='la-clave'`. Para leer variables de un archivo local:
`uv run --env-file .env oversaight …`.

| Variable | Qué fija | Por defecto |
|---|---|---|
| `OVERSAIGHT_BASE` | Archivo SQLite de producción | `artifacts/base/oversaight.sqlite` |
| `OVERSAIGHT_BASE_PRUEBAS` | Base de Testing; habilita las pestañas Producción y Testing de la web | sin Testing |
| `OVERSAIGHT_RESPALDOS` | Carpeta de respaldos (últimas siete copias y la inicial) | carpeta `respaldos` junto a la base |
| `OVERSAIGHT_DATA_DIR` | Carpeta de los PDF | `data/corpus/pdf/` |
| `OVERSAIGHT_RUNS_DIR` | Carpeta de las corridas | `runs/` |
| `OVERSAIGHT_PROCESOS` | Procesos para `extraer` y `cargar --run` (`--procesos N` tiene prioridad) | una CPU menos que las disponibles |
| `OVERSAIGHT_ENTORNO` | `produccion` ve todas las particiones; sin definir, se oculta el holdout | sin definir |
| `OVERSAIGHT_DATOS` | En el servidor, la carpeta de datos fuera del clon | (solo Compose) |

En un contenedor, la cuenta de CPU no respeta el límite de Compose: ahí fijá `OVERSAIGHT_PROCESOS`.

### Datos

`data/` no se versiona: se copia del almacenamiento del grupo. El sistema usa `data/corpus/pdf/` (los PDF),
`data/corpus/manifest.csv` y `data/corpus/cnv_salteadas.csv` (respaldo del catálogo, que vive en la base) y
`data/sistema/ground_truth/` (solo para `evaluar`; si falta un CSV, `evaluar` dice cuál). Los artefactos de
Docling (`artifacts/ingesta/`) se comparten copiando la carpeta entera: la ingesta reutiliza lo convertido si
coinciden el PDF y la configuración.

## El servidor

En producción el sistema corre en una VM con Docker Compose: la web detrás de un túnel de Cloudflare con Cloudflare
Access (Streamlit no tiene login propio), cada commit de `main` con el CI en verde desplegado solo y una tarea
diaria que procesa lo nuevo. La guía completa, con la restauración de respaldos y la vuelta atrás de una migración,
está en [`deploy/README.md`](deploy/README.md); la primera carga del catálogo, en
[`deploy/carga-inicial.md`](deploy/carga-inicial.md).

```mermaid
flowchart LR
    U[Usuario] --> CF[Cloudflare Access<br/>+ túnel] --> UI[ui<br/>Streamlit]
    GH[GitHub main<br/>CI en verde] -->|cada 5 min| DEP[desplegar.sh]
    DEP --> CAT[catalogo<br/>migra la base] --> UI
    T[tareas, 03:00<br/>descargar → ingestar → extraer<br/>→ completar → monitorear] --> DB[(SQLite<br/>Producción)]
    RES[respaldo, 02:30] --> DB
    UI --> DB
```

Los pasos, en resumen:

1. **VM**: Debian 13, 4 vCPU con tipo de CPU `host` (torch necesita AVX2), 8 GB de RAM y 60 GB de disco local
   (SQLite en modo WAL no funciona sobre NFS ni SMB). Instalar `git`, `gh` y Docker; crear el usuario
   `oversaight` y las carpetas `/srv/oversaight` (el clon) y `/srv/oversaight-datos` (datos, artefactos,
   respaldos y corridas).
2. **Repo**: clonar con un token de GitHub de solo lectura (Contents y Actions) usando `gh`.
3. **Datos**: copiar `data/corpus` y `artifacts/ingesta`, `artifacts/base` desde la PC con `scp`.
4. **Cloudflare**: un túnel hacia `ui:8501` y una aplicación de Access que deja entrar solo a los mails del grupo.
5. **Arrancar**: crear `/srv/oversaight/.env` (permisos 600) y levantar Compose:

   ```bash
   OVERSAIGHT_DATOS=/srv/oversaight-datos
   OVERSAIGHT_BASE_PRUEBAS=/app/artifacts/base/pruebas.sqlite
   OVERSAIGHT_RESPALDOS=/srv/oversaight-datos/respaldos
   TUNNEL_TOKEN=<token del túnel>
   OVERSAIGHT_PROCESOS=2
   OPENROUTER_API_KEY=<clave>
   ```

   ```bash
   cd /srv/oversaight
   sudo OVERSAIGHT_COMMIT="$(git rev-parse HEAD)" docker compose up -d --build
   ```

6. **Deploy automático, tarea diaria y respaldo**: copiar las unidades de systemd y habilitar los timers (el de
   tareas, después de verificar la carga inicial).

   ```bash
   sudo cp /srv/oversaight/deploy/oversaight-*.service /srv/oversaight/deploy/oversaight-*.timer /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now oversaight-deploy.timer oversaight-respaldo.timer oversaight-tareas.timer
   ```

`compose.yaml` define cuatro servicios: `catalogo` (aplica las migraciones pendientes antes de que arranque la
web, con una copia previa de la base), `ui`, `cloudflared` y `tareas` (perfil aparte, lo lanza el timer). El
deploy construye la imagen nueva y migra antes de reemplazar la web: si algo falla, la web anterior sigue en pie y
la página Estado lo muestra en rojo, con un botón para reintentar. Para ver qué pasó:
`journalctl -u oversaight-deploy`, `journalctl -u oversaight-tareas.service` y
`journalctl -u oversaight-respaldo.service`.

### Imágenes Docker

El `Dockerfile` de la raíz construye la imagen del sistema, con tres targets:

| Target | Qué trae |
|---|---|
| `prod` | El paquete con Docling en CPU y sus modelos: `ingestar` corre sin red |
| `dev` | Lo anterior más las dependencias de desarrollo, para trabajar con el repo montado |
| `ui` | La interfaz web; es la imagen que usa `compose.yaml` |

```powershell
$commitImagen = git rev-parse HEAD
docker build --build-arg "OVERSAIGHT_COMMIT=$commitImagen" --target prod -t oversaight .
```

`data/`, `artifacts/` y `runs/` no van en la imagen: se montan al correr. Si el build no resuelve el CDN de los
modelos de OCR (`cdn-lfs-cn-1.modelscope.cn`), sumá `--add-host cdn-lfs-cn-1.modelscope.cn=<IP>`.

## Cómo se trabaja en el repo

Cada cambio es una spec corta con criterios de aceptación ([`specs/README.md`](specs/README.md)): se propone un
plan, se aprueba antes de editar, cada criterio tiene su test y, al cerrar, lo revisa un agente que no lo
escribió. [`AGENTS.md`](AGENTS.md) reúne las reglas del repo y `docs/memoria.md`, los fallos que no hay que
repetir. El CI (`.github/workflows/`) corre lint, los tests del sistema y los de experimentos, y genera la
presentación cuando cambia.

Algunas cosas que conviene saber:

- **`pdftotext` tiene que ser el de poppler**, no el de xpdf (en Windows, el de Git suele estar primero en el PATH).
  El parser descarta el de xpdf y, si no hay poppler, usa `pdfplumber` o `pypdf`. Solo hace falta para
  reproducir los experimentos.
- **Windows**: los archivos se abren siempre con `encoding="utf-8"`; la consola puede no ser UTF-8.
- **Licencia de PyMuPDF**: la tipografía del PDF se lee con PyMuPDF (AGPL-3.0 o comercial de Artifex). Si el
  sistema se ofrece como servicio, la AGPL obliga a publicar su código.

## Experimentos (congelados)

Antes de armar el sistema comparamos cuatro métodos que extraen todo solos sobre 126 informes: reglas sin LLM,
un pedido al LLM con el texto, el PDF entero al LLM y un agente con herramientas. Las reglas acertaban casi
siempre pero encontraban pocos datos; los tres con LLM encontraban casi todo. De ahí salió el diseño: reglas
primero, porque aciertan y no cuestan, y el LLM verificado para lo que falta. Ese código queda congelado en
`backend/experimentos/` y sus cifras, en `reports/experimentos/` (las vigentes son las de EXP-003).

Datos: PDF en `data/experimentos/corpus/pdf/`, catálogo en `data/experimentos/corpus/manifest.csv` y referencia
en `data/experimentos/ground_truth/` ([guía](backend/experimentos/GUIA_GROUND_TRUTH.md)).

| Para qué | Comando |
|---|---|
| Reglas (B2, sin LLM) | `uv run oversaight-exp predict --system deterministic --split test --run-name deterministic` |
| Reglas sobre Docling (B2b) | `uv run oversaight-exp predict --system deterministic --parser docling --split test --run-name deterministic_docling` |
| Un pedido (B1) | `uv run oversaight-exp predict --system zero_shot --split test --provider openai --model gpt-5-mini --run-name zero_shot_gpt-5-mini` |
| PDF al LLM (B1.5) | `uv run oversaight-exp predict --system zero_shot_pdf --split test --provider openai --model gpt-5-mini --run-name zero_shot_pdf_gpt-5-mini` |
| Agente | `uv run oversaight-exp predict --system agent --split test --provider openai --model gpt-5-mini --run-name agent_gpt-5-mini` |
| Puntuar | `uv run oversaight-exp score runs/agent_gpt-5-mini runs/deterministic --split test` (reporte en `reports/evaluacion.md`) |
| Ingerir un PDF | `uv run oversaight-exp ingest "ruta/al/informe.pdf" --provider openai --model gpt-5-mini` |
| Convertir con Docling | `uv run --all-packages --extra cpu oversaight-exp parsear --doc <doc_id>` |

Proveedores: `openai` (`OPENAI_API_KEY`), `openrouter` (`OPENROUTER_API_KEY`), `gemini` (`GEMINI_API_KEY` o
`GOOGLE_API_KEY`) y `ollama` (sin clave, con el servidor local encendido). B1.5 no admite Ollama.

Opciones de `predict`: `--split dev|test|all` define qué se puntúa (la predicción recorre todo el corpus en orden
cronológico, porque las alertas dependen del informe anterior); `--seed <n>` fija la semilla y suma `_s<n>` al
nombre; `--resume` continúa una corrida cortada con el mismo modelo, configuración, parser y nombre. Sin
`--run-name`, la carpeta se llama `<sistema>[_<modelo>][_<parser>]`. `score` puntúa solo lo que el ground truth
anota en cada informe (columnas `alcance_*`) y verifica las citas con el parser registrado en la corrida.

Para reproducir EXP-001 hace falta el `pdftotext -layout` de poppler 25.07; la imagen de experimentos
(`backend/experimentos/Dockerfile`) trae poppler 25.03, que da el mismo texto en los 126 informes, y Docling con
sus modelos para convertir sin red:

```powershell
docker build -f backend/experimentos/Dockerfile -t oversaight-exp .
New-Item -ItemType Directory -Force -Path runs, reports | Out-Null
docker run --rm --mount "type=bind,source=$($PWD.Path)/data,target=/app/data,readonly" --mount "type=bind,source=$($PWD.Path)/runs,target=/app/runs" --mount "type=bind,source=$($PWD.Path)/reports,target=/app/reports" oversaight-exp uv run oversaight-exp predict --system deterministic --split test --run-name deterministic
```

Para una corrida con LLM, sumá `-e OPENAI_API_KEY` (o la variable de tu proveedor) antes del nombre de la imagen;
para B2b, el montaje de `artifacts/` y `--parser docling`. En bash, `mkdir -p runs reports` y `$(pwd)` en lugar
de `$($PWD.Path)`.
