# Estado de las specs

Registro de cierre de cada spec, con su id. Lo lee el agente antes de empezar una spec (parate, en `README.md` de
esta carpeta). El detalle de cada cambio está en el `CHANGELOG.md` de la raíz y en la historia de git.

Estados:
- `pendiente`: no se empezó o está en curso. La spec siguiente no puede empezar.
- `cerrada`: la Verificación pasó entera.
- `omitida`: la persona decidió no hacerla. El motivo es obligatorio.

| Orden | Spec | Estado | Fecha | Desvíos o motivo |
|---|---|---|---|---|
| 01 | D00 · Congelar los experimentos y abrir el paquete del sistema | cerrada | 2026-11-25 | Sources e índices de torch en `backend/experimentos/pyproject.toml`, no en la raíz (uv los rechaza en un proyecto sin esos extras); corregida D0b. La CLI ya era Typer: lista cerrada con `name=` (`cli.py:207`), `make_context` (`:327`) y ayudas `:220`/`:224`; `typer` en las dependencias de experimentos. Tres líneas partidas por E501 (`cli.py` ×2, `e1_ingesta.py`) con el mismo texto. Docstring de `test_ingesta_docling.py` con `--all-packages`. Código comentado: `ERA` de ruff, sin test propio. La imagen del sistema no copia el `pyproject.toml` de experimentos (uv no lo pide). `DISTANCIA.md:81` pasa a `oversaight-exp`. `ARCHITECTURE.md` sin el ejemplo `config/sistema/` (`test_docs.py` lo marcaría como ruta inexistente). Tope del CI (3 min) sin medir en CI: la suite de experimentos tarda ~2 min en local. |
| 02 | D0b · Ingesta con Docling en el paquete nuevo | cerrada | 2026-11-25 | Decisiones de la persona en la spec: carpeta por hash del PDF y de la config (con versión; D0c la pasa a `artifacts/ingesta/<doc_id>/<config_hash>/`), los 126 de experimentos no se reutilizan, furniture con su capa, OCR de zonas con disparo por página (`paginas_ocr`, no un booleano: corregida D02), siete informes falsos en `backend/tests/documentos_falsos.py`, CSV por tabla unida y `--force`. La unión no toca `docling.json`: los grupos van al manifest y `documento.tablas` arma la tabla (una continuación no repite encabezado). Regex de período propia: suma «31/12/23» y no toma «Margen 2023» (no medida contra la de experimentos). Sin test propio de `caracteres_por_pagina` (ningún criterio lo pide): lo cubrió ARCOR-ML-20221104 en Docker sin red (CPU) y con CUDA, las 6 páginas con OCR. Rutas permitidas: también las de `OVERSAIGHT_DATA_DIR`/`OVERSAIGHT_RUNS_DIR`. `documento.leer` solo acepta carpetas de `artifacts/sistema/ingesta/`. Sin `tiktoken`. Índices de torch duplicados en los dos pyproject (experimentos sin cambios); el lock solo cambió marcadores. `test_docs.py` comprueba `oversaight X` contra la CLI nueva. Corregidas D01 (carpeta de perfiles) y D04 (furniture). |
| 02b | D0c · Experimentos en su propia carpeta: configuración y artefactos | pendiente | | |
| 03 | D01 · Reglas sobre Docling | pendiente | | |
| 04 | D01b · Respaldo LLM acotado | pendiente | | |
| 05 | D04 · LLM solo para texto (factores) | pendiente | | |
| 06 | D10 · Calculadora de ratios | pendiente | | |
| 07 | D02 · Validación y señales de confianza | pendiente | | |
| 08 | D03 · Router | pendiente | | |
| 09 | D07 · Base de datos: hechos y texto | pendiente | | |
| 10 | D05 · Staging de lo pendiente | pendiente | | |
| 11 | D06 · Revisión humana y persistencia | pendiente | | |
| 12 | D11 · Historial del emisor | pendiente | | |
| 13 | D12 · Motor de alertas | pendiente | | |
| 14 | D08 · Agente orquestador | pendiente | | |
| 15 | D09 · Capa de consulta | pendiente | | |
