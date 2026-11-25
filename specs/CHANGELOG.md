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
| 02 | D0b · Ingesta con Docling en el paquete nuevo | pendiente | | |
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
