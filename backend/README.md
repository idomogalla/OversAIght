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

## Importar el ground truth de Local

Desde la raíz del repositorio:

```powershell
uv run --project backend python backend/scripts/convertir_gt_local.py --source ../OversAIght-Local/ground_truth --check
uv run --project backend python backend/scripts/convertir_gt_local.py --source ../OversAIght-Local/ground_truth
```

`--check` valida en memoria sin escribir, incluidos conflictos con anotaciones existentes.
Sin esa opción, genera las siete tablas CSV de `evaluation/dataset.py` en `data/ground_truth/` y las exclusiones en
`data/ground_truth/filas_no_convertidas.csv`. `--manifest` y `--out` permiten cambiar las rutas.
Solo importa filas `SI` o `CORREGIDO`, sin PDF, red ni LLM; los datos quedan fuera de git.
Cada documento indica revisión importada, revisores y factores fuera de alcance. No completa
duraciones, páginas ni ratings ausentes. Los ratings anteriores inferidos quedan en notas,
sin presentarse como explícitos. Cada exclusión conserva la fila original y su motivo.

Los CSV son la única fuente activa de evaluación: se editan directamente y no se regeneran
desde Local después de corregirlos. Una importación idéntica no cambia los archivos; una diferente
para un documento existente se detiene para proteger las correcciones. El formato y sus relaciones
están en [la guía de CSV](GUIA_GROUND_TRUTH.md).

Para migrar los antiguos JSON (se conservan como respaldo) y validar futuras ediciones:

```powershell
uv run --project backend python backend/scripts/migrar_gt_csv.py --local-source ../OversAIght-Local/ground_truth --check
uv run --project backend python backend/scripts/migrar_gt_csv.py --local-source ../OversAIght-Local/ground_truth
uv run --project backend python backend/scripts/validar_gt_csv.py
```

`--local-source` comprueba que Local coincide con el respaldo y conserva sus `obs_id`, fechas y
períodos originales. Sin esa opción se migra exclusivamente lo conservado en los JSON.
El evaluador nunca consulta el respaldo; `--gt` señala la carpeta de las tablas CSV.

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
| `parsing.py` | PDF → texto por página con layout (pdftotext → pdfplumber → pypdf). Docling se enchufa como otro backend. |
| `llm.py` | Cliente agnóstico (API compatible con OpenAI): **openai, openrouter, gemini, ollama**. Registra tokens, latencia y costo por etapa (`pricing.json`). |
| `agent.py` | Agente con tool calling. Herramientas: `submit_report_info`, `get_issuer_history`, `submit_ratings`, `submit_financial_table`, `submit_factors`, `search_document`, `read_pages`, `finish`. Cada `submit_*` valida contra el PDF y devuelve los errores para que el modelo corrija. |
| `validation.py` | Controles determinísticos: cita literal en la página, valor presente en la página, escala de rating por agencia, coherencia acción ↔ nota anterior, período, margen ≈ EBITDA/ventas, deuda neta ≤ deuda bruta, **valor bajo el encabezado de período correcto** (`value_wrong_column`, por alineación del layout) y **rótulo dentro de los alias del catálogo** (`label_not_alias`, advertencia). |
| `router.py` | Aprobar / revisión humana / bloquear por observación; modos `calibration`, `supervised`, `autonomous`. |
| `store.py` | Historial por emisor (CUIT del nombre de archivo CNV): informes, JSON crudo, observaciones tipadas, alertas. Sin fuga temporal. |
| `ratings.py` | Escalas FIX (`(arg)` LP y CP) y Moody's Local (`.ar`, `ML A-x.ar`); notches. Escala desconocida = error, no se adivina. |
| `alerts.py` | Cambio de nota (notches), de perspectiva, retiro; umbrales de apalancamiento y cobertura; caída de margen; caída real de EBITDA/ventas **dentro del mismo informe**; reexpresiones vs. discrepancias. Tolerancia según la precisión publicada. |
| `narrative.py` | Justificación por plantilla; redacción LLM opcional que se descarta si menciona cifras o páginas que no están en la alerta. |
| `baselines/zero_shot.py` | **B1**: mismo modelo y reglas, un único prompt, sin herramientas, validación ni historial. **B1.5** (`extract_zero_shot_pdf`): igual que B1 pero con el PDF adjunto y sin parser, como haría alguien que le pasa el informe a un LLM. |
| `baselines/deterministic.py` | **B2**: reglas sobre las tablas (columnas por posición, filas por alias exacto) y regex para ratings. Sin LLM. |
| `evaluation/` | Matching, P/R/F1 con IC bootstrap por documento, alertas derivadas, eventos clave, latencia, tokens, costo y minutos humanos. |

## Uso

Desde la raíz del repositorio, en PowerShell o bash:

```powershell
uv sync --project backend --frozen
uv run --directory backend pytest -q
uv run --project backend oversaight --help
```

La instalación, las claves por proveedor, los comandos de predicción, evaluación e ingesta, la reanudación y el
recorrido Docker están en el [README principal](../README.md). No requieren make en el host.

Cada corrida queda en `runs/<sistema>_<modelo>/` (`meta.json` + una predicción por informe con tokens, latencia y traza
de herramientas). `make eval` compara todas las corridas presentes.

Poppler es opcional para instalar, correr tests y usar el programa. Si no encuentra `pdftotext` en PATH, el parser
elige `pdfplumber` o `pypdf`. Si encuentra el de xpdf, también lo usa: no distingue implementaciones ni cambia de
backend automáticamente si falla. Para reproducir EXP-001, usá el poppler 25.07 de su ficha (`pdftotext -v`);
otros parsers cambian el layout y sus resultados no son directamente comparables.

Los PDFs van en `data/corpus/pdf/` (no se versionan; `data/corpus/manifest.csv` tiene los hashes y la partición).

## Evaluación

- Ground truth: `data/ground_truth/` (guía en `GUIA_ETIQUETADO.md`). 9 informes, 650 celdas, 39 calificaciones, 62 factores,
  5 eventos clave. **Estado: pre-anotado, pendiente de revisión humana.**
- Partición: `dev` = primer informe de cada emisor; `test` = 7 restantes. Todos los sistemas procesan el corpus completo en
  orden cronológico (las alertas dependen del informe anterior); la partición define qué se puntúa.
- Grupos: métricas tabulares (estricto y relajado), calificaciones, factores (no aplica a B2), evidencia verificada,
  alertas vs. referencia, eventos clave, latencia, llamadas, tokens, costo y minutos de revisión.

### Resultado con B2 sobre el corpus actual

| | B2 (reglas) |
|---|---|
| Métricas tabulares, F1 estricto | **100%** (501/501 en test) |
| Calificaciones, F1 | 96,9% (no lee instrumentos con el nombre partido en dos líneas) |
| Eventos clave | 5/5 |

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
