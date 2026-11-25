# D0b · Ingesta con Docling en el paquete nuevo

- **Archivos** (paquete `backend/src/oversaight/`; los nombres finales se fijan en la revisión previa):
  - `rutas.py`: raíz del repo y carpetas de datos, artefactos y corridas, con verificación de que la ruta de
    entrada quede adentro;
  - `registro.py`: log de corrida (`eventos.jsonl` y `resumen.json`);
  - `ingesta/`: conversión, unión de tablas partidas y escritura de artefactos;
  - `documento.py`: lectura del `DoclingDocument` guardado (ítems y tablas con su procedencia);
  - `cli.py` y `__main__.py`: la CLI `oversaight` con el subcomando `ingestar`;
  - `pyproject.toml`: Docling (extras `cpu`/`cuda`) y `[project.scripts] oversaight`. Desde D00, las sources y
    los índices de torch están en `backend/experimentos/pyproject.toml` (uv no acepta en la raíz una source con
    `extra` si la raíz no declara ese extra) y el `conflicts` de la raíz nombra solo los extras de experimentos.
    Al sumar los extras a la raíz hay que sumar sus sources (mover los índices a la raíz o duplicarlos) y
    ampliar `conflicts` con los de `oversaight`;
  - `Dockerfile` (etapa `prod`): Docling en CPU y sus modelos, sin red;
  - la configuración propia del sistema (carpeta definida en la revisión previa, por ejemplo `config/sistema/`),
    con su copia de la configuración de Docling. Experimentos lee `config/docling.yaml`, y cambiarlo cambia su
    `config_hash`: el sistema no lo edita;
  - tests en `backend/tests/unitarios/` y `backend/tests/funcionamiento/`, con un **juego de fixtures con nombre**
    (`DoclingDocument` armados a mano) que usan las specs siguientes, y un convertidor falso que devuelve una
    fixture en lugar de correr Docling;
  - `ARCHITECTURE.md` (filas de los módulos nuevos), `SPECS.md` (primera ficha del sistema), `AGENTS.md`
    (comando).
- **Depende de:** D00.
- **Va después de:** 01-D00.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que el sistema tenga su propia entrada: convertir un PDF con Docling (el único parser del sistema) y dejar
artefactos reutilizables. Hoy esa pieza solo existe en experimentos.
- **Reutilización:** se reutiliza un artefacto solo si coinciden el hash del PDF y el de la configuración.
- **Lectura:** cada ítem y cada tabla se leen con su página, su `bloque_ref` (`self_ref` de Docling), su `bbox` y su
  capa de contenido.
- **Registro:** cada corrida deja el log definido en D00, que también usan todas las specs siguientes.

Resultado esperado a primera vista:
- `uv run oversaight ingestar --doc <doc_id>` deja los artefactos y `runs/<run_id>/eventos.jsonl`;
- una segunda corrida no reconvierte;
- un PDF que falla no frena a los demás y queda en `resumen.json` con la etapa donde se frenó.

## Revisión previa

Qué consultar en experimentos (sin importar ni copiar): `ingesta.py`, `parsing.py` (lectura de Docling), `runlog.py`,
`rutas.py`, `config/docling.yaml` y `tests/fixtures/docling_manual.py`.

Incongruencias y decisiones de partida:
1. **Identidad del artefacto.** En experimentos la carpeta se nombra por `doc_id`, y `parse_pdf` toma el primer
   manifest con el mismo `sha256` sin comparar `config_hash` ni `version_ingesta`. Puede leer artefactos de otra
   configuración. No repetirlo.
   - El sistema escribe bajo **su propia raíz** (por ejemplo `artifacts/sistema/ingesta/`), nunca en
     `artifacts/ingesta/`, que reproduce EXP-002 y EXP-003. Puede leer de ahí si se decide en el punto 2.
   - Falta decidir la clave de la carpeta (por `doc_id` con el manifest validado, o por hash y configuración) y si
     conviven artefactos de dos configuraciones.
2. **Reutilizar los 126 ya convertidos** (`version_ingesta` 4, mismo `config_hash`, convertidos en GPU). Hay que
   decidir si el paquete nuevo los lee tal cual, si los regenera desde `docling.json` sin reconvertir (sin GPU), o
   si se reconvierte, cosa que corre la persona.
3. **Capa `furniture`** (encabezados y pies). Hoy el markdown por página no la trae, y una cita tomada de ahí no se
   ubica (duda abierta en `docs/memoria.md`). Opción: la lectura la conserva con su `content_layer` y la etapa que
   la use decide. Decide la persona.
4. **OCR por documento entero o por página** (duda abierta en `docs/memoria.md`). En los 126 no hubo una página
   escaneada dentro de un PDF con texto. Decide la persona.
5. **`bbox` de las tablas.** En experimentos, `TablaParseada` no trae `bbox`, y una tabla unida entre páginas tiene
   un `bbox` por fragmento. Hay que decidir qué se guarda (propuesta: uno por página).
6. **Imagen de producción.** Modelos de Docling descargados en el build y corrida sin red. Verificar en la
   documentación de Docling vigente el comando de descarga y si hace falta `--add-host` (las fichas lo usan sin
   explicar por qué).
7. **Comandos largos.** Convertir los 126 lo corre la persona. Regenerar desde `docling.json`, sin GPU, lo puede
   correr el agente con `uv run --no-sync`.
8. **Juego de fixtures.** Las specs siguientes piden, como mínimo:
   - una fixture por variante de diseño: Moody's con la tabla en la portada, Moody's con Anexo I y FIX integral;
   - un informe sin tabla financiera (como los UNTREF);
   - dos informes del mismo emisor en fechas distintas;
   - una tabla partida entre páginas;
   - un documento con OCR.

   Se definen acá con nombre, y las specs siguientes las citan. Una fixture nueva se agrega donde haga falta, no
   por anticipado.
9. **Primer uso de la CLI.** D0b conecta `test_docs.py` con la CLI nueva: desde acá, una mención `oversaight X`
   se comprueba contra ella. Al pytest se le suma el paso de experimentos si se toca `pyproject.toml` o `uv.lock`
   (`specs/README.md`).

## Cambios

1. `rutas.py`: raíz del repo, `OVERSAIGHT_DATA_DIR` y `OVERSAIGHT_RUNS_DIR`, y una función que resuelve una ruta de
   entrada y la rechaza si queda fuera de `data/`, `artifacts/` o `runs/`.
2. `registro.py`, con los campos de «Trazabilidad» de `ARCHITECTURE.md`:
   - abre una corrida con su `run_id`;
   - escribe un evento por línea en `eventos.jsonl`;
   - al cerrar, escribe `resumen.json` con la última etapa por documento;
   - nunca escribe una clave ni el texto del informe.
3. `ingesta/`, en funciones cortas y separadas: hash del PDF, hash de la configuración, conversión (con la política
   de OCR decidida), unión de tablas partidas y escritura de artefactos con su manifest. Si el manifest coincide en
   hash, configuración y versión, la corrida reutiliza el artefacto.
4. `documento.py`: carga el `DoclingDocument` y devuelve ítems y tablas.
   - Cada ítem trae su texto, etiqueta, página, `bloque_ref`, `bbox` y capa.
   - Cada tabla trae sus celdas con fila, columna y encabezado, su página, su `bloque_ref` y su `bbox` según lo
     decidido. Si la tabla está unida, trae también la página de cada fila.
   - El documento dice si se le aplicó OCR. D02 lo usa como señal.
   - Es lo único que leen las specs siguientes: nadie más abre `docling.json`.
5. `cli.py`: `oversaight ingestar --doc <doc_id>` o `--all`, con el registro de corrida.
6. `pyproject.toml` y `Dockerfile` según la revisión previa.
7. Documentación:
   - `ARCHITECTURE.md`: módulos y capas (0 rutas; 1 registro; 2 ingesta y documento; 7 CLI);
   - `SPECS.md`: sección del sistema con el recorrido de la ingesta;
   - `AGENTS.md`: el comando.

## Criterios de aceptación

1. **Reutilización.** Lo comprueba la función que compara el manifest, con el convertidor falso contando las
   llamadas:
   - una segunda ingesta del mismo PDF con la misma configuración no reconvierte;
   - con otra configuración, reconvierte;
   - con otra versión de ingesta, reconvierte.
2. La lectura de la fixture armada a mano devuelve:
   - para cada ítem y cada tabla, la página, el `bloque_ref`, el `bbox` y la capa que la fixture declara;
   - si se aplicó OCR.
3. Una tabla partida entre dos páginas se lee como una sola, con las filas de las dos páginas y la página de cada
   fila.
4. La ingesta del sistema no crea ni modifica nada bajo `artifacts/ingesta/` ni en los YAML que lee experimentos.
5. Una ruta de entrada fuera de las carpetas permitidas se rechaza con un error claro.
6. Si un documento falla (el convertidor falso lanza un error, como haría un PDF ilegible):
   - `eventos.jsonl` tiene el evento `error` con tipo, mensaje y traceback;
   - los demás documentos siguen;
   - `resumen.json` muestra la etapa donde se frenó.
7. `eventos.jsonl` no contiene texto del informe. Lo comprueba un test de funcionamiento sobre la fixture.
8. Funcionamiento: `ingestar` con el convertidor falso deja artefactos, eventos y resumen coherentes entre sí.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
uv run --no-sync oversaight ingestar --doc <un doc_id ya convertido>   # reutiliza, no convierte; --no-sync no pisa torch CUDA
```
La persona corre (GPU o modelos):
```powershell
uv run --all-packages --extra cuda oversaight ingestar --doc <doc_id> --force   # si la revisión previa define --force
docker build --target prod -t oversaight .
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que no quede ningún camino que
lea artefactos de otra configuración.

## Fuera de alcance

- Extraer datos: empieza en D01.
- `pdftotext`, `pdfplumber` y `pypdf`: quedan solo en experimentos.
- Cambiar los artefactos de experimentos.
