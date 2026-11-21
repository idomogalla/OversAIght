# OversAIght — Arquitectura y evaluación (iteración 2)

**Documento de diseño técnico**
**Fecha de referencia:** 20 de noviembre de 2026
**Proyecto:** Trabajo práctico integrador de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (UBA).

> **Estado.** Reemplaza a la iteración 1 (29-oct). Describe la arquitectura objetivo, lo que ya está construido y los
> tres experimentos hechos (EXP-001, EXP-002 y EXP-003). Lo que falta construir y los experimentos que siguen están
> en la hoja de ruta de la fase D (`plan/D-hoja-de-ruta.md`, fuera del repo). Las cifras salen de las fichas de
> `reports/experimentos/`.

## Índice

1. [Alcance e hipótesis](#1-alcance-e-hipótesis)
2. [El corpus](#2-el-corpus)
3. [Arquitectura objetivo](#3-arquitectura-objetivo)
4. [Extracción híbrida](#4-extracción-híbrida)
5. [Validación, confianza y revisión humana](#5-validación-confianza-y-revisión-humana)
6. [Contrato de datos y persistencia](#6-contrato-de-datos-y-persistencia)
7. [Catálogo de métricas](#7-catálogo-de-métricas)
8. [Comparación longitudinal y alertas](#8-comparación-longitudinal-y-alertas)
9. [Capa de consulta](#9-capa-de-consulta)
10. [Evaluación: los experimentos hechos](#10-evaluación-los-experimentos-hechos)
11. [Economía](#11-economía)
12. [Riesgos](#12-riesgos)
13. [Antecedentes](#13-antecedentes)
14. [Reproducibilidad y derechos](#14-reproducibilidad-y-derechos)
15. [Fuentes](#15-fuentes)

---

## 1. Alcance e hipótesis

### 1.1 Problema

Los informes de calificación de empresas argentinas mezclan datos estructurados (EBITDA, deuda, coberturas,
calificaciones, perspectivas) con narrativa sobre riesgos, fortalezas y condiciones de cambio de nota. Están en PDF,
cambian de formato entre calificadoras y a veces de definición dentro de una misma calificadora. OversAIght los
convierte en datos comparables **sin perder trazabilidad**: cada dato lleva su página y su cita, y cuando algo
cambia entre dos informes del mismo emisor, emite una alerta con evidencia.

**Fuera de alcance:** predicción de calificaciones, recomendación de inversión, informes fuera del ámbito CNV,
mercados en tiempo real.

**Límite semántico:** una calificación crediticia y una de bonos verdes (UNTREF) son evaluaciones distintas; no
comparten serie ni escala.

### 1.2 Hipótesis

- **De extracción:** un sistema con LLM, esquema estricto, validación y contexto histórico extrae con más exactitud
  que un LLM con un solo pedido (B1), que el mismo LLM leyendo el PDF (B1.5) y que reglas sobre tablas (B2).
- **Del parser:** con el mismo extractor, el texto de Docling no rinde peor que el de `pdftotext`.
- **De la revisión humana:** mandar a revisión solo lo que el router marca como dudoso mejora la calidad frente a
  aprobar todo, con un costo en minutos por documento que se mide.
- **De análisis:** un agente con acceso a datos validados, cálculo determinístico y evidencia explica la evolución
  de un emisor mejor que un LLM que responde desde el texto.

Se evalúan por separado: extraer mejor no prueba que se ahorre tiempo, ni ahorrar tiempo prueba que el resultado
sea correcto. Las dos primeras ya tienen experimentos (sección 10).

### 1.3 Áreas de profundización (consigna del TP)

| Área | Dónde | Qué se mide |
|---|---|---|
| **Evaluación** (benchmark propio, baselines) | Sección 10 | F1 por tipo de dato con IC por bootstrap, contra B1, B1.5 y B2 |
| **Human in the loop** | Sección 5 | % derivado a revisión, minutos por documento, errores que pasan sin revisión |
| **Uso de herramientas y orquestación** | Secciones 3 y 4 | herramientas tipadas, validación de cada envío, reintentos |
| **Observabilidad y guardrails** | Secciones 5 y 11 | bloqueos correctos, trazas por etapa, costo por informe |

---

## 2. El corpus

**126 informes** de 2022 a 2026 (`data/corpus/manifest.csv`): 81 de FIX SCR, 39 de Moody's Local AR y 6 de UNTREF ACR
UP. La partición es temporal: 107 en `dev` (hasta 2025) y 19 en `test` (2026). El ground truth (`data/ground_truth/`,
cinco CSV) tiene calificaciones en los 126 informes, métricas en 119 (8.373 observaciones), 619 notas, 896 factores
cualitativos en 119 informes y 84 eventos clave. Cada informe declara su alcance: qué tabla, qué calificaciones y qué
secciones de factores se evalúan.

Lo que el corpus mostró y el diseño tiene en cuenta:

| Observación | Consecuencia |
|---|---|
| Cada calificadora tiene varios diseños de página (Moody's con la tabla en la portada en 2022–24 y en el Anexo I en 2025–26; FIX integral, de actualización y planilla) | Un perfil por calificadora con variantes de diseño; un solo contrato de salida |
| Dos publicaciones pueden dar distinto valor para el mismo período | Se guardan las dos con fecha y evidencia, y se marca la reexpresión sin inferir la causa |
| Los montos en pesos cambian de moneda constante entre publicaciones | Entre informes se comparan ratios, no montos |
| Hay períodos de 3, 6, 9 y 12 meses y años móviles | Cada métrica lleva cierre, duración y tipo de período |
| Un informe escaneado (`ARCOR-ML-20221104`) | La ingesta aplica OCR por documento |
| El apalancamiento puede ser negativo por caja neta o por EBITDA negativo | Las alertas tienen que distinguirlos (pendiente en `docs/memoria.md`) |

El sistema detecta **discrepancias observables**; no adivina su causa (corrección, reexpresión, cambio de
metodología o error).

---

## 3. Arquitectura objetivo

### 3.1 Principios

1. **No se le pasa el PDF crudo al LLM.** Docling genera una representación con tablas, secciones, página y
   posición, que reduce tokens y permite citar.
2. **Lo determinístico primero.** Reglas, aritmética, validación, comparabilidad y detección de alertas son
   código. El LLM entra donde hace falta semántica: factores cualitativos, campos que las reglas no encontraron y la
   redacción de explicaciones.
3. **Ningún valor sin evidencia.** Página y cita literal, verificadas contra el texto. Sin evidencia, el dato es
   `null`.
4. **Revisión humana por excepción.** La persona ve solo los datos dudosos, y sus correcciones vuelven como ground
   truth.
5. **Una dependencia entra solo si mejora algo medible.**

### 3.2 Flujo

```mermaid
flowchart TD
    A[PDF del informe] --> B[Docling<br/>tablas, secciones, página, bbox]
    B --> C[Agente orquestador<br/>elige tools, reintenta, deriva a revisión]

    C --> T1[Tool 1 · Extracción híbrida]
    C --> T2[Tool 2 · Calculadora de ratios]
    C --> T3[Tool 3 · Validación + señales]
    C --> T4[Tool 4 · Historial del emisor]
    C --> T5[Tool 5 · Motor de alertas]

    T1 --> R1[Reglas sobre Docling<br/>tablas + regex del perfil]
    T1 --> R2[LLM solo texto<br/>factores con cita]
    R1 -- campo null --> R3[Respaldo LLM acotado<br/>solo ese campo y su fragmento]

    R1 & R2 & R3 --> V[Validación: esquema, coherencia,<br/>cita en la página, puntaje ≥ umbral]
    V --> RT{Router}
    RT -- aprobado --> K[Registro final]
    RT -- pendiente --> S[Staging: CSV por corrida]
    R3 -. siempre .-> S
    S --> H[Revisión humana]
    H --> K
    H --> GT[Ground truth + regresión]

    K --> DB[(PostgreSQL: hechos)]
    K --> VS[(pgvector: fragmentos)]
    T4 --> L[Comparación entre períodos<br/>solo datos aprobados]
    DB --> L
    L --> T5
    T5 --> AL[Alerta con cambio, magnitud,<br/>cita y página]

    subgraph Q[Capa de consulta]
        U[Pregunta] --> QR{Router}
        QR -->|valores exactos| SQL[SQL de solo lectura]
        QR -->|comparación| AG[Agente + historial]
        QR -->|pregunta abierta| RAG[RAG filtrado]
    end
    DB --> Q
    VS --> Q
```

### 3.3 Qué hace cada pieza

1. **Entrada y parsing.** Docling es el primer paso obligatorio. Se guarda el `DoclingDocument` en JSON por hash y
   configuración, y se reutiliza.
2. **Agente orquestador.** Decide qué tools llamar y en qué orden; puede reintentar con el error concreto, pedir
   otro fragmento o derivar a revisión. No decide si un dato se aprueba: eso es el router.
3. **Extracción híbrida.** Las reglas sacan de las tablas y de patrones claros todo lo que pueden (rápido, barato,
   auditable). El LLM recibe solo los fragmentos que necesitan interpretación. Cada valor sale con su `origin`.
4. **Validación estricta.** No se registra nada sin esquema válido, evidencia, coherencia numérica y puntaje mínimo.
5. **Revisión humana selectiva.** Solo lo que no pasó. La persona revisa datos, no informes enteros.
6. **Almacenamiento dual.** La base relacional tiene la verdad estructurada y las series; el índice vectorial, la
   narrativa con sus metadatos.
7. **Comparación longitudinal.** Siempre contra el historial del mismo emisor, con datos aprobados y publicados
   antes de la fecha del informe.
8. **Alertas.** La detección es determinística; el LLM solo redacta una explicación con cita.
9. **Consulta.** SQL primero (exacto y barato), el agente para comparaciones y RAG solo para preguntas abiertas.

### 3.4 Qué existe hoy

| Pieza | Estado al 20-nov | Dónde |
|---|---|---|
| Ingesta Docling | Hecha, con los 126 convertidos y tablas partidas unidas | `ingesta.py`, `oversaight parsear` |
| Orquestador | Hay un agente de extracción con 8 herramientas y validación de cada envío | `agent.py` |
| Reglas | B2 / B2b: alias exactos y columnas por posición en el texto | `baselines/deterministic.py` |
| Respaldo LLM acotado y LLM solo texto | No existen como piezas separadas; los factores los extraen B1 y el agente | — |
| Validación | Cita en la página, valores, unidades, columna, coherencia | `validation.py` |
| Señales y puntaje | No existen | — |
| Router | Aprobar, revisar o bloquear según modo e incidencias | `router.py` |
| Staging y revisión | No existen: `pending_review` es un valor de la columna `status` | `store.py` |
| Ratios | Controles de coherencia y deltas de alertas | `validation.py`, `alerts.py` |
| Historial | Herramienta del agente, por CUIT | `agent.py`, `store.py` |
| Alertas | Cambio de nota, perspectiva, retiro, umbral, variación y reexpresión | `alerts.py`, `narrative.py` |
| Base | SQLite | `store.py` |
| Vector store y consulta | No existen | — |

**Las secciones 4 a 9 describen el diseño objetivo.** Lo que ya está construido es lo que dice la tabla de arriba;
el resto se construye en la fase D.

### 3.5 Stack

| Capa | Elección | Nota |
|---|---|---|
| Parsing | Docling (CPU o GPU) | Parser por defecto desde la fase D |
| Contrato | Pydantic | v0.3, `schema.py` |
| LLM | SDK compatible con OpenAI (`llm.py`) | OpenRouter, Gemini u otros por configuración |
| Orquestación | Funciones Python y un agente con herramientas tipadas | Sin framework mientras no haga falta |
| Datos | SQLite hoy; PostgreSQL (`NUMERIC`) + pgvector como destino | |
| Evaluación | pytest + puntuación propia (`evaluation/`) | |
| Despliegue | Imagen Docker de producción, sin red | Los tests corren en local y en CI |

---

## 4. Extracción híbrida

### 4.1 Reglas sobre Docling

Tres pasos, cada uno con su test:

1. **Ubicar:** el perfil de la calificadora (`config/perfiles/*.yaml`) dice dónde está la tabla y qué secciones
   mirar, por variante de diseño.
2. **Leer:** cada tabla de Docling como DataFrame. La fila se reconoce por los alias del catálogo y la columna por
   el patrón de período del encabezado (no por la posición en caracteres, que es el límite de B2). Los campos fijos
   (nota, perspectiva, acción, fecha, emisor) salen con regex del perfil sobre los ítems de Docling.
3. **Construir:** el registro crudo pasa al contrato Pydantic. Ahí se convierten número, fecha, unidad y escala, y
   se comprueba la coherencia (un monto exige escala, un año móvil dura 12 meses).

Lo que la regla no encuentra queda `null`.

### 4.2 Respaldo LLM acotado

Solo para los campos del catálogo que quedaron `null`, con el fragmento que la regla ubicó. El esquema es estricto,
la cita es obligatoria y **el valor queda siempre pendiente de aprobación humana**: el sistema avanza, pero el dato
no entra al registro final hasta que alguien lo confirma.

### 4.3 LLM solo para texto

Los factores cualitativos (drivers, disparadores de suba y de baja, con categoría y polaridad) salen de una llamada
con salida estructurada que recibe solo los ítems narrativos de Docling. El esquema que ve el LLM no tiene campos
numéricos.

### 4.4 Patrón de pedido al LLM

```text
Extraé del fragmento solo lo que pide el esquema. Devolvé ÚNICAMENTE un JSON que cumpla el esquema.

Reglas:
1. Cada valor lleva al menos una evidencia: página y cita copiada literalmente del fragmento.
2. Si no encontrás el dato con evidencia clara, devolvé null.
3. Copiá el número tal como figura (por ejemplo "(5.904)" o "11,06"): no hagas cuentas.
4. Para métricas, usá solo los ids del catálogo que se te dan; no crees conceptos nuevos.
5. No inventes números, páginas ni citas.

Fragmento (con página y bloque):
---
{fragmento}
---
```

Python verifica después que la cita esté en el bloque citado y calcula el valor numérico.

---

## 5. Validación, confianza y revisión humana

### 5.1 Validación

Cada dato pasa por:
- **esquema:** el contrato Pydantic;
- **evidencia:** la cita está en la página indicada;
- **coherencia:** EBITDA / ventas ≈ margen y deuda neta / EBITDA (hoy, en `validation.py`); a construir: deuda neta
  menor que bruta y el mismo dato en el resumen y en el anexo;
- **columna:** el valor está en la columna del período declarado.

Una cita que no aparece en el documento bloquea el dato. Una cita en otra página lo manda a revisión.

### 5.2 Señales y puntaje

La confianza es una lista de señales determinísticas por dato (alias exacto o parcial, un solo número en la celda,
período reconocido, tabla sospechosa, OCR aplicado, cita encontrada, método de extracción) y un puntaje 0–1
derivado de ellas. Los pesos se calibran con el ground truth de `dev` y el umbral se fija antes de mirar `test`. No
se usa una confianza que declare el LLM.

### 5.3 Router y modos

El router es código. Decide aprobar, mandar a revisión o bloquear según las incidencias, el puntaje y el modo:

| Modo | Qué se autoaprueba | Para qué |
|---|---|---|
| Calibración | Nada | Medir el acuerdo entre sistema y persona y fijar el umbral |
| Supervisado | Solo lo que cumple reglas inequívocas | Ampliar la autonomía por calificadora y tipo de dato |
| Autónomo | Lo que no tiene incidencias o solo advertencias de bajo riesgo | Operación normal, con auditoría por muestreo |

### 5.4 Staging, revisión y persistencia

1. Cada corrida deja un CSV con una fila por dato (aprobados y pendientes): valor, `origin`, método, señales,
   puntaje, página, cita y posición, y las columnas vacías `decision` y `valor_corregido`.
2. La persona confirma, corrige o marca «no está en el informe».
3. Un comando valida el CSV con el contrato y persiste lo aprobado, con quién y cuándo. Una fila inválida se rechaza
   sin frenar las demás.
4. Cada corrección actualiza el ground truth y se suma como caso de regresión.
5. Se registran los minutos por documento.

La segunda etapa es una pantalla con la página del PDF y el recuadro del dato al lado de la extracción. Lee y escribe
el mismo CSV.

### 5.5 Qué se mide

- **Carga:** % de datos y de documentos derivados, minutos por documento.
- **Error residual:** de lo aprobado, cuánto está mal. Es la métrica para decidir si subir de modo.
- **Efecto:** de lo que está mal, cuánto fue a revisión.

Las decisiones tomadas en modo calibración ajustan el umbral, así que no cuentan también como test.

---

## 6. Contrato de datos y persistencia

### 6.1 Contrato v0.3

Vive en `backend/src/oversaight_agent/schema.py` (`ReportExtraction`, `schema_version = "0.3"`). Lo llenan todos los
sistemas, y el evaluador reconstruye el ground truth con el mismo modelo. El detalle está en `SPECS.md`.

Contiene los datos del informe, las calificaciones, las métricas del catálogo, los factores cualitativos y las notas
de comparabilidad. Cada afirmación trae evidencia: página, cita literal y, cuando viene de Docling, `bloque_ref` y
`bbox`.

**Tipos de valor.** El flujo habla de valores directos, calculados e inferidos. En el contrato son:

| Flujo | Contrato v0.3 |
|---|---|
| direct | `origin = "extracted"` |
| calculated | `origin = "derived"` |
| inferred | `origin = "inferred"` |
| quién lo extrajo | `metodo_extraccion = "regla"`, `"llm"` o `"humano"` |
| revisado por una persona | `revision.estado = "corregido"` o `"confirmado"` (además de `"automatico"` y `"pendiente"`) |

Ejemplo simplificado de una métrica:

```json
{
  "metric": "ebitda",
  "label_original": "EBITDA Operativo",
  "value_raw": "101.978",
  "value": "101978",
  "kind": "currency",
  "currency": "ARS",
  "scale": "millones",
  "period_end": "2024-12",
  "period_months": 12,
  "period_type": "fiscal_year",
  "origin": "extracted",
  "metodo_extraccion": "regla",
  "evidence": [{"page": 3, "quote": "EBITDA Operativo", "bloque_ref": "#/tables/2"}]
}
```

**Reglas de diseño:**
1. **El extractor transcribe, Python normaliza.** `value_raw` es la figura tal como aparece; `value` lo calcula
   `numbers.py`.
2. **Catálogo cerrado:** `metric` es uno de los 14 ids de `catalog.py`.
3. **Cada métrica trae período:** cierre `YYYY-MM`, meses y tipo (ejercicio, intermedio o año móvil). Un monto exige
   escala.
4. **Cada calificación trae nota, perspectiva, acción y nota anterior** (esta, solo si el informe la menciona).
5. **Evidencia obligatoria.** Sin evidencia, `null`.

### 6.2 Persistencia

Hoy, SQLite (`store.py`), sin servidor: guarda el JSON crudo de cada corrida en `extraction_run` y una fila por
calificación (`rating_obs`), métrica (`metric_obs`), factor (`factor_obs`) y alerta (`alert`). Los decimales se
guardan como texto, nunca como REAL.

El destino es **una sola base PostgreSQL**:
- `NUMERIC` para los valores;
- hechos al estilo XBRL: concepto, entidad, período, unidad, escala y fuente (informe, página, cita);
- pgvector para los fragmentos narrativos, con emisor, calificadora, fecha, sección y página como metadatos;
- `tsvector` para lo léxico y búsqueda híbrida en SQL.

Para miles de informes no hace falta una base vectorial aparte.

**Ausentes y fechas.** `NULL` no es cero. Hay cuatro fechas distintas: publicación, cierre del período,
incorporación al sistema y revisión. Un dato de junio de 2024 publicado en 2025 es una observación *sobre* 2024,
conocida *en* 2025.

---

## 7. Catálogo de métricas

`catalog.py` define 14 indicadores con sus alias por calificadora, y las categorías de factores. El extractor elige
un id o no reporta la fila: no crea conceptos. Una definición nueva o un alias nuevo es una decisión humana, que se
toma en la revisión y se agrega al catálogo.

Dos rótulos parecidos no son la misma métrica (por ejemplo, deuda / EBITDA general contra el ratio de un contrato de
emisión). La equivalencia no se presume por parecido léxico ni por coincidencia numérica.

---

## 8. Comparación longitudinal y alertas

### 8.1 Tres preguntas distintas

1. **Evolución económica:** ¿cómo cambió deuda / EBITDA entre períodos comparables?
2. **Evolución de lo publicado:** ¿qué valor del mismo período informaba cada publicación?
3. **Evolución de la definición:** ¿cuándo cambió el cálculo?

Que el mismo período aparezca con dos valores no es un deterioro económico: es una reexpresión.

### 8.2 Motor de alertas

Python compara los datos aprobados del informe nuevo con el informe anterior del mismo emisor y calificadora. Tipos:
- cambio de nota, con notches;
- cambio de perspectiva;
- retiro;
- umbral de un ratio;
- variación de un indicador entre períodos comparables;
- reexpresión del mismo período.

Los montos en pesos no se comparan entre informes, porque cada publicación usa otra moneda constante: se comparan
ratios. El LLM redacta la explicación de cada alerta solo con los datos y las citas que recibe; la redacción se
verifica contra ellos.

---

## 9. Capa de consulta

El usuario pregunta por un emisor o pide una comparación. Un router elige:

| Tipo de pregunta | Camino | Regla |
|---|---|---|
| Valores exactos | SQL de solo lectura | Consulta validada: solo `SELECT`, tablas permitidas, `LIMIT` |
| Comparación o evolución | Agente con historial y calculadora | Cálculo en Python; el LLM no reescribe cifras |
| Pregunta abierta | RAG sobre los fragmentos | Filtro por emisor y fecha de corte antes de buscar |

Reglas comunes:
- si un emisor o un período no está en la base, se dice antes de llamar al LLM;
- si falta un dato, la respuesta lo dice en lugar de completarlo;
- se responde con datos aprobados, y si hay pendientes se avisa;
- cada cifra de la respuesta tiene que estar en el dato o en la página citada.

La respuesta separa hechos publicados, cálculos, interpretación y advertencias, con su evidencia. No es consejo de
inversión ni predicción de calificación.

---

## 10. Evaluación: los experimentos hechos

### 10.1 Cómo se mide

- **Unidad:** cada dato extraído se compara con el ground truth, dentro del alcance que declara el informe.
- **Métricas:** acierta si coinciden indicador, período (cierre, meses y tipo), valor y escala.
- **Calificaciones:** se emparejan por tipo de instrumento, nombre y ámbito de moneda; acierta si la nota coincide.
- **Factores:** clase del factor y cita dentro de la región anotada.
- **Medidas:** precisión, recall y F1, con intervalos del 95% por bootstrap de informes (1.000 remuestreos). Además,
  recall de alertas, eventos clave detectados, evidencia verificada (citas que están literalmente en la página),
  costo, tokens y latencia por informe.
- **Regla de lectura:** se fija antes de correr. Una diferencia se atribuye a un factor solo si los intervalos no se
  solapan.

### 10.2 Sistemas comparados

| Sistema | Qué es | LLM | Lee |
|---|---|---|---|
| B2 | Reglas escritas a mano sobre las tablas y regex para las notas | No | `pdftotext` |
| B2b | Las mismas reglas sobre un texto armado desde Docling | No | Docling |
| B1 | Un solo pedido al LLM con el informe entero | Sí | Texto parseado |
| B1.5 | Igual que B1, con el PDF adjunto | Sí | PDF |
| Agente | Varias llamadas con herramientas; el programa valida cada envío y el router decide | Sí | Texto parseado |

**E1** es la evaluación de la ingesta: mide cuántas observaciones anotadas encuentra Docling en la celda esperada
(`oversaight eval-ingesta`). Es el techo de lo que pueden leer las reglas sobre las tablas de Docling.

### 10.3 EXP-001 · Línea de base (12-nov)

- **Pregunta:** ¿cuánto aporta el agente con validación frente a B1, B1.5 y B2?
- **Diseño:** 9 informes de 2 emisores (Camuzzi en FIX y Mercado Pago en Moody's), puntuados en 7;
  `gemini-3.5-flash-lite`; `pdftotext`; una corrida por sistema.
- **Resultado:** en métricas, B2 llegó al 100% (sus reglas se escribieron con esos informes) y el agente al 98,8%.
  En factores, los sistemas de un solo pedido superaron al agente (B1 97,9% y B1.5 100%, contra 71,6–84,1%). Con
  las validaciones nuevas, el router dejó 636 métricas aprobadas correctas y ninguna incorrecta (con las
  originales, 6 incorrectas).
- **Límite:** 2 emisores y 7 informes; los intervalos son anchos y las reglas estaban ajustadas a esos informes.

### 10.4 EXP-002 · Mismas reglas, dos parsers (19-nov)

- **Pregunta:** con el mismo extractor por reglas, ¿qué parser rinde más?
- **Diseño:** B2 sobre `pdftotext` contra B2b sobre Docling, en los 126 informes, sin LLM, con particiones `dev` y
  `test`; E1 como techo.
- **Resultado:**
  - métricas: F1 parecido con los dos parsers (`test`: 67,9% contra 67,5%; `dev`: 35,6% contra 36,3%);
  - notas: B2b un poco por debajo, sobre todo en FIX;
  - Docling deja el 90,5% de las observaciones anotadas en la celda esperada;
  - precisión del 95–98% y recall bajo: las reglas de 9 informes no generalizan a 126 (B2 extrae métricas en 64
    informes y B2b en 65).

### 10.5 EXP-003 · Los sistemas con LLM y los dos parsers (19 y 20-nov)

- **Pregunta:** cuando el extractor es un LLM, ¿cuánto cambia al leer Docling en lugar de `pdftotext`?
- **Diseño:** B1 y el agente con cada parser, B1.5 con el PDF, B2 y B2b como referencia; 126 informes;
  `openai/gpt-6-luna`; mismos prompts para los dos parsers.
- **Resultado (126 informes):**

| | B2 | B2b | B1 · pdftotext | B1 · Docling | Agente · pdftotext | Agente · Docling | B1.5 |
|---|---|---|---|---|---|---|---|
| F1 métricas | 41,3% | 41,8% | 93,1% | 93,7% | 95,1% | 95,4% | 95,1% |
| F1 calificaciones | 57,6% | 53,4% | 95,9% | 92,4% | 98,3% | 99,3% | 85,6% |
| F1 factores | — | — | 96,6% | 96,8% | 95,7% | 97,1% | 97,2% |
| Evidencia verificada | 100% | 100% | 95,7% | 99,3% | 93,5% | 99,9% | 91,6% |
| Costo por informe (USD) | 0 | 0 | 0,0071 | 0,0071 | 0,0066 | 0,0052 | 0,0111 |

- **Lectura:**
  - con LLM, los intervalos de los dos parsers se solapan en métricas y calificaciones: no hay diferencia atribuible
    al parser;
  - con Docling, las citas se verifican en el 99,3–99,9% de los casos;
  - el agente con Docling es el mejor en calificaciones y el más barato;
  - las reglas tienen 96% de precisión pero 26% de recall en métricas;
  - el router del agente dejó como aprobadas 3,8% de métricas incorrectas.

### 10.6 Qué se concluye para el diseño

- **Docling como parser:** con LLM, los intervalos se solapan con los de `pdftotext` en métricas y calificaciones
  (en calificaciones B1 baja 3,5 puntos y el agente sube 1,0); las citas se verifican mejor y da la estructura que
  necesitan las reglas. La fase D lo adopta como parser por defecto. Las reglas actuales pierden 4,1 puntos en
  calificaciones con Docling: es uno de los fallos que D1 tiene que corregir.
- **Extracción híbrida:** las reglas son precisas pero cubren poco, y el LLM cubre mucho. De ahí reglas primero y
  respaldo LLM con revisión humana para lo que falta.
- **Factores:** un solo pedido alcanza; no hace falta el loop de herramientas.
- **Router:** el 3,8% de aprobados incorrectos justifica las señales y el puntaje calibrado de la sección 5.

---

## 11. Economía

Las corridas con LLM de EXP-003 costaron USD 4,69 en total por OpenRouter (2.187 llamadas). Por informe, entre
USD 0,0052 (agente con Docling) y 0,0111 (B1.5), y unos 53 a 82 segundos con la conversión en GPU incluida. La
conversión con Docling se hace una vez y se reutiliza (0,54 s por página en GPU).

La comparación entre opciones se hace por **costo por dato aceptado**: LLM, cómputo, revisión humana (minutos por
documento) y mantenimiento. Un modelo más barato que extrae peor puede costar más si exige más revisión. Los minutos
de revisión todavía no están medidos.

---

## 12. Riesgos

| Riesgo | Mitigación |
|---|---|
| Extracciones sin respaldo, sobre todo cualitativas | Evidencia obligatoria y verificada; sin evidencia, `null` |
| Reglas que no generalizan a diseños nuevos | Variantes por perfil, respaldo LLM con revisión humana, medición por calificadora |
| Errores aprobados que contaminan las series | Señales con puntaje calibrado, modo supervisado, auditoría por muestreo |
| Confundir reexpresión con evolución económica | Reglas de comparabilidad y alertas de reexpresión separadas |
| El LLM reescribe cifras en una respuesta | Las cifras salen de SQL o de la calculadora y se verifican en la salida |
| Fuga temporal en consultas a fecha de corte | Filtro por fecha de publicación en SQL y en el índice |
| Recuperar la página correcta de otro período | Filtro por emisor y período antes de buscar |

---

## 13. Antecedentes

Proyectos parecidos, revisados el 20-nov-2026:

| Proyecto | Qué hace | Idea que se toma |
|---|---|---|
| financial_agentic_rag | Router numérico/textual sobre filings de la SEC, con herramientas de métricas y calculadora | Si falta el dato, decirlo (`MISSING_DATA`) en lugar de completarlo |
| S.E.C.T.R.A | Hechos XBRL en MySQL y texto de 10-K en Qdrant, con router SQL/texto | Validador de SQL de solo lectura con lista blanca y `LIMIT` |
| sec-edgar-analyzer | Mapeo de conceptos con prioridad y manejo de reexpresiones | El LLM narra solo números ya calculados (diseño sin implementar) |
| DocParse-RAG | Docling con tablas serializadas por celda y citas con página | Indexar las tablas como enunciados por celda |
| FinanceBench | Benchmark de preguntas sobre filings | Separar en la evaluación lo directo, lo calculado y lo inferido |
| TAT-QA | Preguntas sobre tablas y texto de informes financieros | Taxonomía de respuestas para los casos de la capa de consulta |

Además, en la literatura y el mercado: herramientas corporativas como Bloomberg y Refinitiv, plantillas OCR rígidas,
los patrones de *Agentic Document Extraction* y Golec & AlabdulJalil (2025).

---

## 14. Reproducibilidad y derechos

- Python con `uv`, imagen Docker de producción y CI con lint y tests rápidos. Cada ficha de
  `reports/experimentos/` tiene los comandos de sus corridas y aclara qué tablas salen de scripts de un solo uso
  o, como EXP-001, qué partición ya no se reproduce con el manifiesto actual.
- Los PDF, el ground truth, las corridas y los artefactos no se versionan: tienen texto de los informes. Se
  versionan el código, la configuración y las fichas. El manifiesto con los hashes vive con los datos, fuera de
  git.
- Los informes pueden tener restricciones de redistribución aunque sean públicos. Antes de publicar se revisan sus
  condiciones.
- El repositorio incluye los artefactos de desarrollo con asistentes de IA (`AGENTS.md`, `CLAUDE.md`, specs).

---

## 15. Fuentes

### 15.1 Documentos del proyecto
- **Proyecto IAA.docx:** propuesta original, hipótesis, baselines, métricas y límites.
- **Consigna TP – IA Agéntica 2026.docx:** requisitos del trabajo.
- Fichas de `reports/experimentos/` (EXP-001, EXP-002, EXP-003), `SPECS.md` y `ARCHITECTURE.md`.

### 15.2 Documentación técnica
- Docling: https://docling-project.github.io/docling/
- Pydantic: https://docs.pydantic.dev/latest/
- PostgreSQL, tipos numéricos: https://www.postgresql.org/docs/current/datatype-numeric.html
- pgvector: https://github.com/pgvector/pgvector
- ParadeDB, búsqueda híbrida en PostgreSQL: https://www.paradedb.com/blog/hybrid-search-in-postgresql-the-missing-manual
- SEC, taxonomía de historias de calificaciones: https://www.sec.gov/newsroom/whats-new/xbrl-taxonomy-update-disclosure-credit-rating-histories
- CNV, calificaciones: https://www.cnv.gov.ar/SitioWeb/Calificaciones

### 15.3 Proyectos parecidos
- https://github.com/33Domenico/financial_agentic_rag
- https://github.com/iamnitishsah/S.E.C.T.R.A
- https://github.com/austi20/sec-edgar-analyzer
- https://github.com/mrgransky/DocParse-RAG
- https://github.com/patronus-ai/financebench
- https://github.com/NExTplusplus/TAT-QA
