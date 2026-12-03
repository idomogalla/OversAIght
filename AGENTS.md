# OversAIght

Extrae notas, indicadores y factores de informes de calificación (PDF), con página y cita. Alerta sobre cambios
entre informes de un emisor.

- **Sistema** (`backend/src/oversaight/`, CLI `oversaight`): lo nuevo va acá. Interfaz web en `frontend/`.
- **Experimentos** (`backend/experimentos/`, CLI `oversaight-exp`): congelado.

Reglas locales en cada `AGENTS.md`. Para una spec: [`specs/README.md`](specs/README.md).
Hacé solo lo que pide; lo que falte o te haga dudar va a `docs/abierto.md`. Commits, tags y push
los pide la persona. Idioma: español en código, comentarios y documentación.

## Comandos
Siempre `uv run`, desde la raíz; nunca `pip` ni `python` suelto, y sin `&&` (PowerShell 5.1).

| Para | Comando |
|---|---|
| Instalar (CPU / GPU / UI) | `uv sync --all-packages` (`--extra cpu` / `--extra cuda` / `--extra ui`) |
| Tests rápidos | `uv run pytest -q` |
| Lint | `uv run ruff check` |
| Interfaz web | `uv run --no-sync streamlit run frontend/app.py` |
| CLI | `uv run oversaight --help` / `uv run oversaight-exp --help` |
| Catálogo y copias | `uv run oversaight cargar --catalogo`, `uv run oversaight exportar --catalogo`, `uv run oversaight respaldar` |
| Dependencia nueva | `uv add <paquete>` (`--dev` si es de desarrollo) |

**Los corre la persona** (largos, pagos o con red): todo lo que llama a un LLM (`oversaight completar`,
`oversaight monitorear`, `oversaight-exp predict` con LLM, `oversaight-exp ingest`), `oversaight descargar`,
`oversaight ingestar --all`, GPU, Docker y los tests lentos (`-m slow`). Dejá el comando exacto y seguí desde su salida.

## Reglas
- La clave va solo en el entorno: nunca en código, commits ni chat, y no la imprimas.
- Dato faltante: `null`. Nunca inventes valores, páginas ni citas.
- No cambies el pedido de extracción para mejorar un número de evaluación.
- **El agente no usa el holdout** ([partición](docs/particion.md)): ni sus PDF, artefactos, filas ni medirlo,
  tampoco con `OVERSAIGHT_ENTORNO=produccion`, salvo la medición final pedida y la carga de 09e. Regla del
  agente, no del producto: Producción del servidor lo ve. Ajustá con `dev`; del benchmark, solo el número.
- Producción no se reconstruye ni pierde datos; se prueba en testing ([specs](specs/README.md)).
- Fuera de git: `data/`, PDF, `runs/`, `artifacts/`, bases SQLite, `.env` y `reports/` (salvo el `README.md` de
  cada ficha). Rutas, bases y procesos: variables `OVERSAIGHT_*` ([`README.md`](README.md)).
- Capas, imports y documentación los controlan tests de `backend/tests/` y ruff: su mensaje dice cómo corregir.

## Cómo se escribe código
- Lo más simple que cumpla el criterio. Antes de crear, buscá qué existe y extendelo. Sin clase, parámetro, opción
  de config ni archivo nuevo si hoy no tiene dos usos.
- Primero la versión directa y correcta; se optimiza solo si una medición lo pide.
- Tocá solo lo que pide el cambio: no reescribas, renombres ni borres código o comentarios ajenos. Lo que tu
  cambio deja sin uso, lo borrás.
- Sin supuestos en silencio: si la spec, el código o los datos no cierran, o hay dos caminos razonables, preguntá
  con el trade-off. Si la spec pide más de lo que su Objetivo necesita, decilo.

## Dónde está cada cosa
| Ruta | Qué es |
|---|---|
| [`SPECS.md`](SPECS.md) | Contrato v0.3 y lo que el programa hace hoy |
| `ARCHITECTURE.md` | Módulos, recorrido del dato, capas y reglas del sistema |
| `DISTANCIA.md` | Distancia entre la arquitectura propuesta y el programa |
| `specs/` | Specs pendientes, su proceso y su estado |
| `docs/memoria.md` | Fallos que no hay que repetir (se lee en cada sesión) |
| `docs/abierto.md` | Dudas abiertas: se consulta, no se lee en cada sesión |
| `docs/metricas.md`, `docs/router.md` | Guías humanas de métricas y router; no se leen en cada sesión |
| `docs/impacto.txt` | Qué documento describe cada parte del código |
| `backend/src/oversaight/base/README.md` | La base SQLite |
| `deploy/` | Servidor ([guía](deploy/README.md)) |
| `assets/` | Diseño largo, para humanos: no lo leas salvo que lo pida la spec |

## Gotchas
- **`pdftotext` tiene que ser el de poppler**, no el de xpdf (en Windows, el de Git suele estar primero).
- **Windows:** archivos siempre con `encoding="utf-8"`; la consola puede no ser UTF-8.
- **`uv sync` es exacto:** sin `--all-packages` desinstala experimentos; sin el extra, Docling y torch. Con GPU:
  `uv run --all-packages --extra cuda …` o `uv run --no-sync …`.
