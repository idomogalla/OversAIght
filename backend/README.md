# OversAIght — agente de extracción, alertas y evaluación (`oversaight-agent`)

Paquete que implementa el pipeline del Proyecto IAA sobre el contrato de extracción **v0.3**:

```mermaid
flowchart LR
    PDF[/"📄 PDF"/] --> Parseo["parseo<br/>(pdftotext -layout)"]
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

Este es el único pipeline del repositorio. El contrato está en `schema.py`.

## Ground truth

Cinco tablas CSV en `data/ground_truth/` (fuera de git), una fila por dato. Se editan a mano: el formato y cómo
agregar un dato están en [la guía de CSV](GUIA_GROUND_TRUTH.md). Después de editar, desde la raíz del repositorio:

```powershell
uv run python backend/scripts/validar_gt_csv.py
```

No escribe nada; si algo está mal, dice el archivo y la línea. `--gt` señala la carpeta de las tablas al evaluador.

El contrato v0.3 agrega `rating_watch` opcional (`positiva`, `negativa`, `en_desarrollo`),
independiente de `outlook` (perspectiva). Un Watch Negativo sin perspectiva declarada usa
`rating_watch="negativa"` y `outlook=null`. SQLite migra la columna al abrir una base anterior;
la evaluación compara ambos campos por separado. No se agregan alertas de Watch.

Las métricas conservan `value_raw` para auditar la transcripción y `value` (Decimal serializado como
texto) como número común para persistencia, evaluación y alertas. Python calcula los formatos seguros;
los ambiguos quedan en `null` hasta revisión. El conversor importa `valor` del CSV verificado con su
estado y revisor, sin corregir silenciosamente el literal. El LLM solo transcribe `value_raw`.

La auditoría de las fuentes quedó en `data/ground_truth/auditoria_fuentes_b07.json` (local).
Las páginas sin texto verificable requieren OCR o revisión visual: producen una advertencia y el
router las deriva a revisión, incluso en modo autónomo. No se incorporó un motor OCR en B07.

## Qué hay

| Módulo | Rol |
|---|---|
| `schema.py` | Contrato v0.3 (Pydantic): calificaciones con perspectiva y Watch separados, métricas con literal y valor normalizado, factores cualitativos, evidencia obligatoria y estado de revisión. |
| `catalog.py` | Catálogo cerrado de métricas y alias por agencia; categorías de factores. El LLM no crea conceptos. |
| `parsing.py` | PDF → texto por página con layout (`pdftotext` de poppler → pdfplumber → pypdf). El backend `docling` no convierte: lee los artefactos de `ingesta`, con las tablas unidas entre páginas; el texto por página y los ítems, sin unir. |
| `llm.py` | Cliente agnóstico (API compatible con OpenAI): **openai, openrouter, gemini, ollama**. Registra tokens, latencia y costo por etapa (`pricing.json`). |
| `agent.py` | Agente con tool calling. Herramientas: `submit_report_info`, `get_issuer_history`, `submit_ratings`, `submit_financial_table`, `submit_factors`, `search_document`, `read_pages`, `finish`. Cada `submit_*` valida contra el PDF y devuelve los errores para que el modelo corrija. |
| `validation.py` | Controles determinísticos: cita literal en la página, valor presente en la página, escala de rating por agencia, coherencia acción ↔ nota anterior, período, margen ≈ EBITDA/ventas, deuda neta ≤ deuda bruta, **valor bajo el encabezado de período correcto** (`value_wrong_column`, por alineación del layout) y **rótulo dentro de los alias del catálogo** (`label_not_alias`, advertencia). |
| `router.py` | Aprobar / revisión humana / bloquear por observación; modos `calibration`, `supervised`, `autonomous`. |
| `store.py` | Historial por emisor (CUIT del nombre de archivo CNV): informes, JSON crudo, observaciones tipadas, alertas. Sin fuga temporal. |
| `ratings.py` | Escalas FIX (`(arg)` LP y CP) y Moody's Local (`.ar`, `ML A-x.ar`); notches. Escala desconocida = error, no se adivina. |
| `alerts.py` | Cambio de nota (notches), de perspectiva, retiro; umbrales de apalancamiento y cobertura; caída de margen; caída real de EBITDA/ventas **dentro del mismo informe**; reexpresiones vs. discrepancias. Tolerancia según la precisión publicada. |
| `narrative.py` | Justificación por plantilla; redacción LLM opcional que se descarta si menciona cifras o páginas que no están en la alerta. |
| `baselines/zero_shot.py` | **B1**: mismo modelo y reglas, un único prompt, sin herramientas, validación ni historial. **B1.5** (`extract_zero_shot_pdf`): igual que B1 pero con el PDF adjunto y sin parser, como haría alguien que le pasa el informe a un LLM. |
| `baselines/deterministic.py` | **B2**: reglas sobre las tablas (columnas por posición, filas por alias exacto) y regex para ratings. Sin LLM. Con `--parser docling` (**B2b**), las mismas reglas sobre un texto con layout dibujado desde la ingesta. |
| `evaluation/` | Matching, P/R/F1 con IC bootstrap por documento, alertas derivadas, eventos clave, latencia, tokens, costo y minutos humanos. |

## Uso

Desde la raíz del repositorio, en PowerShell o bash:

```powershell
uv sync --frozen
uv run pytest -q
uv run oversaight --help
```

La instalación, las claves por proveedor, los comandos de predicción, evaluación e ingesta, la reanudación y el
recorrido Docker están en el [README principal](../README.md).

Cada corrida queda en `runs/<sistema>_<modelo>/` (con `_s<n>` al final si se pasó `--seed`): `meta.json` + una
predicción por informe con tokens, latencia y traza de herramientas. `uv run oversaight score runs/<corrida> ...`
compara las corridas que se le pasen.

Poppler es opcional para instalar, correr tests y usar el programa. El parser busca el `pdftotext` de poppler en
todo el PATH e ignora el de xpdf; si no lo encuentra, avisa en el log y elige `pdfplumber` o `pypdf`. No cambia de
backend automáticamente si falla. Para reproducir EXP-001, usá el poppler 25.07 de su ficha (`pdftotext -v`);
otros parsers cambian el layout y sus resultados no son directamente comparables.

Los PDFs van en `data/corpus/pdf/` (no se versionan; `data/corpus/manifest.csv` tiene los hashes y la partición).

## Evaluación

- Ground truth: `data/ground_truth/` (guía en `GUIA_GROUND_TRUTH.md`). 126 informes, todos revisados
  (`reviewed`): 2.374 celdas, 152 calificaciones y 84 eventos clave; 62 factores, solo en los 9 de Camuzzi y Mercado Pago.
- Partición: columna `split` de `data/corpus/manifest.csv` (107 `dev`, 19 `test`). Todos los sistemas procesan el corpus completo en
  orden cronológico (las alertas dependen del informe anterior); la partición define qué se puntúa.
- Grupos: métricas tabulares (estricto y relajado), calificaciones, factores (no aplica a B2), evidencia verificada,
  alertas vs. referencia, eventos clave, latencia, llamadas, tokens, costo y minutos de revisión.

### Resultado de B2 en EXP-001 (`pdftotext`, 7 informes de test; B2 y B2b sobre los 126 quedan para EXP-002)

| | B2 (reglas) |
|---|---|
| Métricas tabulares, F1 estricto | **100%** (501/501 en test) |
| Calificaciones, F1 | 96,9% (no lee instrumentos con el nombre partido en dos líneas) |
| Eventos clave | 5/5 (sobre los 5 eventos de entonces; sin volver a medir con los 84 actuales) |

Con dos emisores y dos calificadoras de tablas muy regulares, **las reglas ya resuelven las variables tabulares**: la
hipótesis (b) no se puede sostener para lo tabular con este corpus. El aporte medible del LLM está en factores cualitativos,
acciones de calificación y robustez ante formatos nuevos. Ver la sección «Próximos pasos».

## Decisiones de diseño

1. **Tabla como estructura, no como celdas sueltas.** El agente declara las columnas una vez (cierre, duración, tipo) y
   envía filas con valores literales; Python expande a observaciones. Menos tokens de salida y menos errores
   período ↔ valor.
2. **Montos solo se comparan dentro del mismo informe.** Cada informe reexpresa en otra moneda constante/homogénea
   (EBITDA dic-24 de Mercado Pago: 47.981 → 50.866 → 53.901 en tres informes); entre informes solo se comparan ratios, y
   las diferencias de montos se registran como `data_restatement` informativa, no como variación económica.
3. **Tolerancia según la precisión publicada.** FIX imprime `(1)` donde la tabla en USD dice `(0,67)`: un salto de
   apalancamiento tiene que superar el umbral descontando medio dígito impreso.
4. **SQLite en lugar de PostgreSQL** para que el TP corra con `uv` sin servicios; el esquema lógico es el de la
   sección 6 del documento de arquitectura y migra cambiando el driver.
5. **Sin framework de agentes.** El loop de tool calling tiene ~150 líneas, es auditable y corre igual contra los cuatro
   proveedores.

## Próximos pasos

- Revisar el ground truth (estado `prefilled_needs_review`) y adjudicar una muestra con dos anotadores.
- Correr la secuencia de evaluación del [README principal](../README.md) con el modelo elegido, y el agente
  con un modelo local vía Ollama para la comparación de costo.
- **Ampliar el corpus** con emisores de otros sectores y otras calificadoras/formatos (otras plantillas de FIX y Moody's,
  informes con cambio de cierre de ejercicio, informes abreviados) para que la comparación contra B2 sea informativa.
- Medir minutos de revisión humana (`data/ground_truth/review_log.csv`) por sistema.
- Ablaciones del agente: sin `get_issuer_history`, sin validación en `submit_*` (equivale a E1/E2 del documento).
