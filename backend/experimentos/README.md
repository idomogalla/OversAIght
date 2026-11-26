# OversAIght — agente de extracción, alertas y evaluación (`oversaight-experimentos`)

Paquete que implementa el pipeline del Proyecto IAA sobre el contrato de extracción **v0.3**:

```mermaid
flowchart LR
    PDF[/"📄 PDF"/] --> Parseo["parseo<br/>(pdftotext de poppler<br/>o artefactos de Docling)"]
    Parseo --> LLM["agente LLM<br/>con herramientas"]
    LLM --> Val{"validación + router"}
    Val -- "errores (reintento)" --> LLM
    Val --> DB

    subgraph Post[" "]
        direction TB
        DB[("SQLite (historial)")] --> Alertas["alertas determinísticas"]
        Alertas --> Justificacion["justificación con grounding"]
    end
    
    style Post fill:none,stroke:none
```

Es el pipeline congelado de experimentos; el sistema tiene el suyo en `backend/src/oversaight/`. El contrato está en `schema.py`.

## Ground truth

Cinco tablas CSV en `data/experimentos/ground_truth/` (fuera de git), una fila por dato. Se editan a mano: el formato y cómo
agregar un dato están en [la guía de CSV](GUIA_GROUND_TRUTH.md). Después de editar, desde la raíz del repositorio:

```powershell
uv run python backend/experimentos/scripts/validar_gt_csv.py
```

No escribe nada; si algo está mal, dice el archivo y la línea. `--source` señala otra carpeta de tablas.

El contrato v0.3 agrega `rating_watch` opcional (`positiva`, `negativa`, `en_desarrollo`),
independiente de `outlook` (perspectiva). Un Watch Negativo sin perspectiva declarada usa
`rating_watch="negativa"` y `outlook=null`. SQLite migra la columna al abrir una base anterior;
la evaluación compara ambos campos por separado. No se agregan alertas de Watch.

Las métricas conservan `value_raw` para auditar la transcripción y `value` (Decimal serializado como
texto) como número común para persistencia, evaluación y alertas. Python calcula los formatos seguros;
los ambiguos quedan en `null` hasta revisión. El ground truth guarda el `valor` verificado con su estado y
revisor, sin corregir silenciosamente el literal. El LLM solo transcribe `value_raw`.

Las páginas sin texto verificable producen una advertencia y el router las deriva a revisión, incluso en
modo autónomo. La ingesta con Docling aplica OCR automático a los documentos escaneados; `pdftotext` no hace OCR.

## Qué hay

Los módulos principales; la lista completa, por capas, está en [`ARCHITECTURE.md`](../../ARCHITECTURE.md).

| Módulo | Rol |
|---|---|
| `schema.py` | Contrato v0.3 (Pydantic): calificaciones con perspectiva y Watch separados, métricas con literal y valor normalizado, factores cualitativos, evidencia obligatoria y estado de revisión. |
| `catalog.py` | Catálogo cerrado de métricas y alias por agencia; categorías de factores. El LLM no crea conceptos. |
| `ingesta.py` | Convierte cada PDF con Docling (`oversaight-exp parsear`) y deja en `artifacts/experimentos/ingesta/<doc_id>/` el texto por página, las tablas (las partidas entre páginas, ya unidas) y un manifest; reutiliza lo que está al día. |
| `parsing.py` | PDF → texto por página con layout (`pdftotext` de poppler → pdfplumber → pypdf). El backend `docling` no convierte: lee los artefactos de `ingesta`, con las tablas unidas entre páginas; el texto por página y los ítems, sin unir. |
| `llm.py` | Cliente agnóstico (API compatible con OpenAI): **openai, openrouter, gemini, ollama**. Registra tokens, latencia y costo por etapa: el que informa la API (OpenRouter) o, si no, el calculado con `config/experimentos/precios.yaml`. |
| `agent.py` | Agente con tool calling. Herramientas: `submit_report_info`, `get_issuer_history`, `submit_ratings`, `submit_financial_table`, `submit_factors`, `search_document`, `read_pages`, `finish`. Cada `submit_*` valida contra el PDF y devuelve los errores para que el modelo corrija. |
| `validation.py` | Controles determinísticos: cita literal en la página, valor presente en la página, escala de rating por agencia, coherencia acción ↔ nota anterior, período, margen ≈ EBITDA/ventas, deuda neta ≤ deuda bruta, **valor bajo el encabezado de período correcto** (`value_wrong_column`, por alineación del layout) y **rótulo dentro de los alias del catálogo** (`label_not_alias`, advertencia). |
| `pipeline.py` | Orquesta `ingest`: parseo, agente, validación, router, historial y alertas. |
| `router.py` | Aprobar / revisión humana / bloquear por observación; modos `calibration`, `supervised`, `autonomous`. |
| `store.py` | Historial por emisor (CUIT del nombre de archivo CNV): informes, JSON crudo, observaciones tipadas, alertas. Sin fuga temporal. |
| `ratings.py` | Escalas de `config/experimentos/escalas.yaml`: FIX (`(arg)` LP y CP), Moody's Local (`.ar`, `ML A-x.ar`) y UNTREF; notches. Escala desconocida = error, no se adivina. |
| `alerts.py` | Cambio de nota (notches), de perspectiva, retiro; umbrales de apalancamiento y cobertura; caída de margen; caída real de EBITDA/ventas **dentro del mismo informe**; reexpresiones vs. discrepancias. Tolerancia según la precisión publicada. |
| `narrative.py` | Justificación por plantilla; redacción LLM opcional que se descarta si menciona cifras o páginas que no están en la alerta. |
| `baselines/zero_shot.py` | **B1**: mismo modelo y reglas, un único prompt, sin herramientas, validación ni historial. **B1.5** (`extract_zero_shot_pdf`): igual que B1 pero con el PDF adjunto y sin parser, como haría alguien que le pasa el informe a un LLM. |
| `baselines/deterministic.py` | **B2**: reglas sobre las tablas (columnas por posición, filas por alias exacto) y regex para ratings. Sin LLM. Con `--parser docling` (**B2b**), las mismas reglas sobre un texto con layout dibujado desde la ingesta. |
| `evaluation/dataset.py` | Lee el ground truth de los CSV y rechaza, con archivo y línea, una fila fuera del alcance de su informe. |
| `evaluation/e1_ingesta.py` | `oversaight-exp eval-ingesta`: mide qué recupera la ingesta con Docling contra el ground truth. |
| `evaluation/` | Matching dentro del alcance que anota el ground truth de cada informe (lo de afuera, «no evaluado»), P/R/F1 con IC bootstrap por documento, alertas derivadas, eventos clave, latencia, tokens, costo y minutos humanos. |

## Uso

Desde la raíz del repositorio, en PowerShell o bash:

```powershell
uv sync --frozen --all-packages
uv run pytest -q backend/experimentos/tests
uv run oversaight-exp --help
```

La instalación, las claves por proveedor, los comandos de predicción, evaluación e ingesta, la reanudación y el
recorrido Docker están en el [README principal](../../README.md).

Cada corrida queda en `runs/<sistema>[_<modelo>][_<parser>][_s<n>]/` (el parser, si se pasó `--parser`; la
semilla, si se pasó `--seed`): `meta.json` + una predicción por informe con tokens, latencia, traza de herramientas
y el parser usado (con `docling`, también el `config_hash` de la ingesta). `uv run oversaight-exp score runs/<corrida> ...`
compara las corridas que se le pasen.

Poppler es opcional para instalar, correr tests y usar el programa. El parser busca el `pdftotext` de poppler en
todo el PATH e ignora el de xpdf; si no lo encuentra, avisa en el log y elige `pdfplumber` o `pypdf`. No cambia de
backend automáticamente si falla. Para reproducir EXP-001, usá el poppler 25.07 de su ficha (`pdftotext -v`);
otros parsers cambian el layout y sus resultados no son directamente comparables.

Los PDFs van en `data/experimentos/corpus/pdf/` (no se versionan; `data/experimentos/corpus/manifest.csv` tiene los hashes y la partición).

## Evaluación

- Ground truth: `data/experimentos/ground_truth/` (guía en `GUIA_GROUND_TRUTH.md`). 126 informes revisados (124 `reviewed` y 2
  `adjudicated`): 8.373 observaciones, 619 notas, 896 factores (en 119 informes) y 84 eventos clave. Las columnas
  `alcance_*` de `gt_informes.csv` dicen qué se puntúa en cada informe.
- Partición temporal: columna `split` de `data/experimentos/corpus/manifest.csv` (107 `dev` hasta 2025, 19 `test` de 2026).
  Todos los sistemas procesan el corpus completo en orden cronológico (las alertas dependen del informe anterior); la partición define qué se puntúa.
- Grupos: métricas tabulares (estricto y relajado), calificaciones, factores (no aplica a B2), evidencia verificada,
  alertas vs. referencia, eventos clave, latencia, llamadas, tokens, costo y minutos de revisión.

### Resultados

Las cifras vigentes están en las fichas de [EXP-002](../../reports/experimentos/exp-002_parser-docling/README.md) (B2
contra B2b) y [EXP-003](../../reports/experimentos/exp-003_corpus-126_parsers/README.md) (todos los sistemas sobre los 126).
En EXP-001, con 7 informes de dos emisores, B2 llegaba al 100% en métricas. Sobre los 126, las reglas bajan a un F1 de
métricas de ≈ 41%, mientras que los sistemas con LLM quedan en 93–95%.

## Decisiones de diseño

1. **Tabla como estructura, no como celdas sueltas.** El agente declara las columnas una vez (cierre, duración, tipo) y
   envía filas con valores literales; Python expande a observaciones. Menos tokens de salida y menos errores
   período ↔ valor.
2. **Montos solo se comparan dentro del mismo informe.** Cada informe reexpresa en otra moneda constante/homogénea
   (EBITDA dic-24 de Mercado Pago: 47.981 → 50.866 → 53.901 en tres informes); entre informes solo se comparan ratios, y
   las diferencias de montos se registran como `data_restatement` informativa, no como variación económica.
3. **Tolerancia según la precisión publicada.** FIX imprime `(1)` donde la tabla en USD dice `(0,67)`: un salto de
   apalancamiento tiene que superar el umbral descontando medio dígito impreso.

## Próximos pasos

La distancia a la propuesta de octubre está en [`DISTANCIA.md`](../../DISTANCIA.md).

- Registrar los minutos de revisión humana por sistema en `data/experimentos/ground_truth/review_log.csv`. Es un
  registro de la revisión, no código del backend.

