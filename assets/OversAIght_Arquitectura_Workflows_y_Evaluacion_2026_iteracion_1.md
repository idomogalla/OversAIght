# OversAIght — Arquitectura y plan de evaluación

> **Reemplazado (20-nov-2026)** por [`OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`](OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md). Se conserva como historia: varias afirmaciones ya no coinciden con el código.

**Documento de diseño técnico — versión reducida**  
**Fecha de referencia:** 29 de octubre de 2026  
**Proyecto:** Trabajo práctico integrador de Inteligencia Artificial Agéntica — Maestría en Explotación de Datos y Descubrimiento del Conocimiento (UBA).

> **Estado:** propuesta de arquitectura, no una implementación construida. Los valores de informes citados son ejemplos de la documentación provista; la causa de cada diferencia entre publicaciones no está verificada.

## Índice

1. [Alcance e hipótesis](#1-alcance-e-hipótesis)  
2. [Qué muestran los informes reales](#2-qué-muestran-los-informes-reales)  
3. [Arquitectura](#3-arquitectura)  
4. [Pipeline de ingesta](#4-pipeline-de-ingesta)  
5. [Autonomía, guardrails y revisión humana](#5-autonomía-guardrails-y-revisión-humana)  
6. [Formato de datos y persistencia](#6-formato-de-datos-y-persistencia)  
7. [Control semántico de métricas](#7-control-semántico-de-métricas)  
8. [Comparabilidad, anomalías y alertas](#8-comparabilidad-anomalías-y-alertas)  
9. [Evaluación](#9-evaluación)  
10. [Economía y tiempo humano](#10-economía-y-tiempo-humano)  
11. [Agente conversacional y extensiones](#11-agente-conversacional-y-extensiones)  
12. [Plan por iteraciones](#12-plan-por-iteraciones)  
13. [Riesgos y plan B](#13-riesgos-y-plan-b)  
14. [Reproducibilidad y derechos](#14-reproducibilidad-y-derechos)  
15. [Fuentes](#15-fuentes)

---

## 1\. Alcance e hipótesis

### 1.1 Problema

Los informes de calificación de empresas argentinas mezclan datos estructurados (EBITDA, deuda, cobertura, liquidez, ratings, perspectivas) con narrativa sobre riesgos, fortalezas y condiciones de cambio de rating. Están en PDF, cambian de formato entre agencias y a veces cambian de definición dentro de una misma agencia. OversAIght busca reducir el esfuerzo de convertirlos en datos comparables **sin sacrificar trazabilidad ni corrección**.

### 1.2 Núcleo del proyecto

El núcleo es el pipeline del Proyecto IAA:

1. Ingesta y parseo del PDF.  
2. Extracción semántica con LLM y esquema estricto.  
3. Validación y cálculos determinísticos.  
4. Recuperación del historial de la misma empresa.  
5. Alerta si el rating sube o baja, con la nota anterior, la nueva y los notches.

Cada observación de esta primera versión conserva empresa, agencia, nombre del EBITDA, valor, unidad, moneda, período y duración. Cada rating conserva la nota, su moneda y una descripción.

**Interfaz conversacional:** el usuario habla con el LLM para pedir información de una empresa a partir de lo que ya está en la base, o adjunta un informe nuevo que el sistema **procesa primero** con el mismo pipeline y recién después responde (sección 11).

**Fuera de alcance:** predicción de ratings, recomendación de inversión, informes fuera del ámbito CNV local, integración con mercados en tiempo real.

**Límite semántico:** un rating crediticio y una calificación de bonos verdes son evaluaciones de naturaleza distinta; no comparten serie ni escala aunque ambas se llamen «calificación».

### 1.3 Hipótesis

**Principal (Proyecto IAA):** un pipeline LLM con esquema estructurado, validaciones y contexto histórico obtiene mayor exactitud de extracción que (B1) un LLM zero-shot con un único prompt y (B2) un extractor determinístico sobre tablas, dentro del subconjunto de variables aplicable a cada baseline.

**Operativa:** el flujo asistido reduce el tiempo humano por informe frente al proceso manual, a un costo medible.

**De la revisión humana:** derivar a un analista solo los casos que el router marca como dudosos (sección 5\) mejora la calidad respecto de autoaprobar todo, con un costo en minutos por documento que se mide y se acota.

**De análisis:** un agente con acceso a observaciones validadas, cálculo determinístico y evidencia recuperada genera explicaciones de evolución más correctas y fundamentadas que un LLM que responde directamente desde el texto del documento.

Se evalúan por separado: mejorar la extracción no prueba que se ahorre tiempo, ni ahorrar tiempo prueba que el resultado sea correcto.

### 1.4 Áreas de profundización (consigna del TP)

La consigna exige profundizar de forma sustantiva en al menos dos áreas. Propuesta, a confirmar con el grupo:

| Área de la consigna | Dónde se trabaja | Qué se mide |
| :---- | :---- | :---- |
| **Human in the loop** | Sección 5 | % derivado a revisión, minutos por documento, efecto sobre la calidad (E2 vs. E3) |
| **Observabilidad y guardrails** | Secciones 5, 7 y 10 | bloqueos correctos, false merge rate, trazas y costo por etapa |
| **Orquestación** (ruteo, verificación y reintento contra criterio automático) | Sección 5 | reintentos que corrigen vs. los que no |
| **Evaluación** (benchmark propio, baselines) | Sección 9 | B1/B2 sobre test, análisis de fallas |
| **Uso de herramientas y function calling** | Sección 11.2 | contratos tipados, manejo de errores, tool-call accuracy |
| **Memoria y estado** | Sección 11.3 | follow-ups correctos, continuidad entre turnos |
| **Retrieval evaluado por separado** | Sección 11.6, si hay tiempo | Recall@k independiente de la generación |

La consigna valora la profundidad sobre la cantidad: conviene elegir dos o tres áreas para trabajar a fondo y tratar el resto como soporte.

### 1.5 Antecedentes

La consigna pide revisión de mercado y de literatura. El Proyecto IAA (FAQ 6\) cita herramientas corporativas como Bloomberg y Refinitiv, las plantillas OCR rígidas, los patrones de *Agentic Document Extraction* y a Golec & AlabdulJalil (2025). Para el informe final hay que explicitar la diferenciación y usar esas alternativas como punto de comparación.

---

## 2\. Qué muestran los informes reales

**Material:** informes FIX SCR y Moody's Local (ACA, CGC, Morixe, Grimoldi, Sullair) y UNTREF ACR UP (bonos verdes de Termoeléctrica).

| Caso en el corpus | Consecuencia para el diseño |
| :---- | :---- |
| **ACA, nov-2024 vs dic-2025, p. 11:** margen EBITDA de junio de 2024 \= 6,1% vs 4,8%. | Dos publicaciones del mismo período pueden diferir. Se guardan ambas afirmaciones con fecha y evidencia, y se marca la discrepancia sin inferir la causa. |
| **ACA, 9 y 30 de mayo de 2025, p. 3:** «Deuda ajustada / EBITDA» \= 1,2× vs «Deuda / EBITDA» \= 1,7× para junio de 2024\. | Cambia el valor y también el nombre. No se resuelve como «mismo dato revisado» ni como «métrica nueva» sin revisar la definición. |
| **CGC, 4-nov-2024, p. 2:** deuda neta/EBITDA 3,8× y ratio según *indenture* 2,33×. | Mismo concepto, metodologías distintas. Un umbral del indenture no se aplica al ratio general. |
| **Morixe, 26-jul-2024, anexo pp. 3–4:** períodos de 3, 7 y 12 meses y cambio de cierre de ejercicio. | La fecha de cierre no alcanza: hace falta duración y tipo de período. |
| **Grimoldi, 3 y 13 de mayo de 2022:** suba de calificación, confirmación y retiro. | Los ratings son eventos con acción y estado, no una celda «rating vigente». |
| **Termoeléctrica (UNTREF):** calificaciones de bonos verdes por serie. | Se distinguen evaluaciones ambientales de solvencia crediticia. |

El sistema detecta **discrepancias observables**; no adivina su causa (corrección, reexpresión, cambio de metodología, alcance o error).

> **Advertencia:** estos ejemplos sirven para desarrollo y pruebas iniciales. No representan todos los formatos, agencias ni períodos, y todavía no se midió el acierto de Docling ni del LLM sobre ellos.

---

## 3\. Arquitectura

### 3.1 Principios

1. **El dato original nunca se pierde:** se distingue «qué dijo la fuente» de «qué consolidó el sistema».  
2. **Aritmética, comparabilidad y reglas de alerta son software determinístico**, no decisión del LLM.  
3. **El LLM interviene donde hace falta semántica:** reconocer variables con distinto nombre, extraer narrativa, identificar factores y vincular afirmaciones con evidencia.  
4. **Libertad acotada:** el LLM puede proponer una definición existente o abstenerse; no crea conceptos canónicos.  
5. **Una dependencia solo se incorpora si mejora algo medible.** Un pipeline lineal Docling \+ LLM \+ Pydantic no necesita LangGraph el primer día.  
6. **Ingesta autónoma con guardrails:** el humano interviene por excepción y cada intervención retroalimenta el catálogo (sección 5).

### 3.2 Vista general

https\://mermaid.live/

```mermaid
flowchart LR
    PDF["PDF"] --> DOC["Docling"]
    DOC --> PREP["Preparación de candidatos (Python)"]
    PREP --> LLM["LLM: observaciones con esquema"]
    LLM --> VAL["Pydantic + catálogo + validaciones"]
    VAL --> DB[("PostgreSQL")]
    DB --> CMP["Comparabilidad + cálculos + alertas"]
    DOC --> VEC[("pgvector: texto narrativo")]
    VEC --> CMP
    CMP --> OUT["Alertas con evidencia"]
```

&nbsp;

### 3.3 Componentes

```mermaid
flowchart TB
    subgraph ENT["Entradas"]
        U["Usuario o CLI: carga de PDF"]
        CH["Chat: consulta y carga de informes"]
        S["Scheduler (extensión)"]
    end
    subgraph MOD["Componentes con modelos"]
        DOC["Docling: layout y tablas"]
        LLM["LLM: extracción y matching acotado"]
        NAR["LLM: redacción de justificaciones"]
        AGT["Agente conversacional: LLM con herramientas de lectura"]
    end
    subgraph DET["Servicios de dominio determinísticos"]
        REG["Registro y deduplicación por hash"]
        PREP["Preparador de candidatos"]
        VAL["Validador: esquema, unidades, períodos"]
        CAT["Catálogo de definiciones"]
        ROU["Router: aprobar, reintentar, revisar, bloquear"]
        CMP["Comparabilidad y cálculos"]
        ALR["Reglas de alerta"]
    end
    subgraph REV["Humano"]
        COLA["Cola de revisión"]
    end
    subgraph DAT["Persistencia"]
        FS[("PDF y DoclingDocument")]
        PG[("PostgreSQL: JSON crudo y observaciones")]
        VEC[("pgvector: texto narrativo")]
    end
    U --> REG
    S -.-> REG
    REG --> DOC --> PREP --> LLM --> VAL
    DOC --> FS
    VAL --> CAT
    VAL --> ROU
    ROU -->|"reintento"| LLM
    ROU -->|"dudoso"| COLA
    COLA -->|"decisión y alias nuevos"| CAT
    ROU -->|"aprobada"| PG
    COLA --> PG
    DOC -.-> VEC
    PG --> CMP --> ALR --> NAR
    VEC --> NAR
    CH --> AGT
    AGT -->|"informe adjunto"| REG
    AGT -->|"consultas de lectura"| PG
    AGT -.-> VEC
```

&nbsp;

Los componentes con modelos proponen; los servicios determinísticos deciden y calculan.

### 3.4 Stack inicial

| Capa | Elección | Nota |
| :---- | :---- | :---- |
| Parsing | **Docling** | PyMuPDF / pdfplumber solo para tablas problemáticas |
| Salida estructurada | **Pydantic** \+ structured output del modelo |  |
| Integración LLM | **LangChain** o SDK del proveedor | El que reduzca complejidad |
| Orquestación | Funciones Python con un router explícito (reintentos y derivación) | LangGraph si el grafo de estados y las interrupciones para revisión humana justifican la dependencia |
| Datos | **PostgreSQL** (`NUMERIC`, `JSONB`) \+ **pgvector** | pgvector se agrega con el retrieval narrativo |
| Evaluación | **pytest** \+ métricas propias |  |
| Despliegue | **Docker Compose** |  |

PostgreSQL con JSONB cubre documento variable, relaciones y retrieval sin sumar otro motor. Esto es una preferencia de ingeniería para este alcance, no una limitación de MongoDB.

### 3.5 Despliegue

```mermaid
flowchart LR
    subgraph COMPOSE["Docker Compose"]
        CLI["Scripts: make ingest, make eval"]
        W["Worker de ingesta"]
        REVUI["Revisión: Streamlit o CLI mínima"]
        CHATUI["Chat y carga de PDF: Streamlit"]
        PG[("PostgreSQL + pgvector")]
        VOL[("Volumen: PDFs y JSON")]
    end
    LLMAPI["LLM por API"]
    LOC["Inferencia local (comparación)"]
    CLI --> W
    W --> VOL
    W --> PG
    W --> LLMAPI
    W -.-> LOC
    REVUI --> PG
    CHATUI -->|"consultas"| PG
    CHATUI -->|"informe nuevo"| W
    CHATUI --> LLMAPI
    W -.-> OBS["Trazas y costos en tablas propias"]
```

&nbsp;

---

## 4\. Pipeline de ingesta

### 4.1 Recepción

Guardar el PDF, calcular su hash y registrar URL, fecha de publicación, agencia y empresa. Si el hash ya existe, se vincula en lugar de reprocesar; si los bytes difieren, se trata como posible versión corregida. Un reintento no duplica observaciones.

### 4.2 Parsing con Docling

Docling reconstruye secciones, tablas, celdas y procedencia (página y ubicación). Se conserva el `DoclingDocument` en JSON; el Markdown sirve para inspección y para algunos prompts, pero no es la única fuente de estructura porque pierde relaciones de celdas combinadas.

La unidad mínima de una tabla financiera es la **intersección fila de indicador × columna de período**, con encabezados, duración, moneda/escala y notas.

**Ejemplo (Morixe, anexo p. 3):** «EBITDA Operativo» \= `12.036.679` para el ejercicio 2023 (12 meses), en miles de ARS, con notas de moneda constante en la continuación del anexo. Tomar «el primer número a la derecha de EBITDA» daría un resultado incorrecto.

**Primera verificación:** convertir Morixe, comparar visualmente las tablas de las pp. 3–4 contra el PDF (filas, columnas, encabezados, duraciones) y repetir con ACA nov-2024 para comprobar que no se depende del layout de FIX.

### 4.3 Preparación de candidatos y baseline B2

Dos funciones Python distintas:

| Función | Qué hace | Rol |
| :---- | :---- | :---- |
| **Preparador genérico** | Recorre todas las tablas y secciones, asocia celdas con encabezados y contexto, conserva procedencia. No decide la identidad financiera. | Parte del pipeline principal |
| **Extractor B2** | Busca un conjunto reducido de etiquetas conocidas (p. ej., variantes de EBITDA) | Solo comparación experimental |

No se escribe una función por PDF. Los atributos que Docling entrega directamente y los que requieren reconstrucción son parte de lo que el experimento debe determinar.

### 4.4 Extracción con LLM

El LLM recibe candidatos y contexto (encabezados, notas, secciones relacionadas) y devuelve el contrato inicial de la sección 6.2. En esta primera versión pide solo dos listas:

- **EBITDA:** nombre tal como figura, valor, unidad, moneda, período y duración de ese período.  
- **Ratings:** nota, moneda del rating y descripción. La agencia ya está en la cabecera y no se repite.

No pide factores cualitativos, evidencia, perspectiva, catálogo de definiciones ni escala aparte de la unidad. Un JSON válido no es una extracción correcta: tomar el número correcto pero registrarlo con otra moneda o sin la duración del período es un error.

### 4.5 Validación y persistencia

El backend verifica que cada métrica sea un EBITDA, y que valor, unidad, moneda, período y duración estén presentes. En cada rating verifica nota, moneda y descripción. Los casos ambiguos o fallidos pasan al router de la sección 5, que decide entre autoaprobar, reintentar, derivar a revisión humana o bloquear. El decimal (`value_num`) lo calcula el validador a partir del valor y la unidad; el LLM no hace esa aritmética. Las variaciones se calculan con `decimal`/`NUMERIC` solo entre períodos comparables.

### 4.6 Qué parte es evaluación y qué parte es operación

El ground truth manual **solo sirve para medir**; no es una etapa obligatoria para procesar cada PDF. Los errores se diagnostican por etapa para no optimizar el componente equivocado:

| Tipo de error | Ejemplo |
| :---- | :---- |
| Estructural | Docling asoció el número con la columna equivocada |
| Semántico | Se preservó el encabezado pero el LLM asignó mal la moneda |
| Catálogo | La correspondencia con la definición es falsa |

### 4.7 Secuencia de un documento

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant D as Docling
    participant P as Preparador
    participant L as LLM
    participant V as Validador y catálogo
    participant R as Router
    participant DB as PostgreSQL
    participant H as Analista
    W->>DB: registrar PDF con hash y metadatos
    W->>D: convertir PDF
    D-->>W: DoclingDocument
    W->>P: preparar candidatos con contexto
    P->>L: candidatos y esquema
    L-->>V: JSON de observaciones
    V->>DB: guardar JSON crudo
    V->>V: validar esquema, unidad, moneda, período y duración
    V->>R: resultado por observación
    alt aprobada
        R->>DB: insertar observación con estado approved
    else error corregible
        R->>L: reintento con el error concreto
    else dudosa
        R->>DB: insertar con estado pending_review
        H->>DB: decidir y registrar motivo
    end
    R->>DB: recalcular series y alertas
```

&nbsp;

---

## 5\. Autonomía, guardrails y revisión humana

### 5.1 Principio

La ingesta es **autónoma por defecto** y el humano interviene **por excepción**. La razón es la evolución de los datos: las calificadoras cambian nombres, plantillas, metodologías y bases monetarias, así que lo que hoy se procesa solo puede mañana requerir una decisión. El ruteo a revisión no es un parche de arranque: es el mecanismo con el que el sistema absorbe esos cambios, y cada decisión vuelve al catálogo para que el caso siguiente sea automático.

### 5.2 Tres modos de operación

| Modo | Qué se autoaprueba | Para qué sirve |
| :---- | :---- | :---- |
| **0\. Calibración** | Nada: todo pasa por revisión (las pruebas manuales iniciales) | Medir el acuerdo entre sistema y analista y fijar umbrales |
| **1\. Supervisado** | Solo lo que cumple reglas inequívocas | Ampliar la autonomía por tipo de métrica y agencia, con medición |
| **2\. Autónomo con guardrails** | Todo lo que supera los controles; el resto va a la cola | Operación normal, con auditoría por muestreo |

El pasaje entre modos se decide por agencia y tipo de métrica, con criterios fijados **antes** de mirar el test (por ejemplo, un máximo de false merges y de errores de unidad).

```mermaid
stateDiagram-v2
    [*] --> Calibracion
    Calibracion --> Supervisado: el benchmark alcanza el umbral declarado
    Supervisado --> Autonomo: umbral sostenido en una ventana de documentos
    Autonomo --> Supervisado: drift de agencia o de plantilla
    Supervisado --> Calibracion: cambio grande de formato
```

&nbsp;

### 5.3 Router de decisiones

Cada observación extraída recorre los mismos controles, en orden. El router es código determinístico: el LLM no decide si algo se aprueba.

```mermaid
flowchart TD
    OBS["Observación extraída"] --> G1{"¿Esquema Pydantic válido?"}
    G1 -->|"No"| RT["Reintento con el error concreto"]
    G1 -->|"Sí"| G2{"¿La evidencia contiene el valor?"}
    G2 -->|"No"| RT
    G2 -->|"Sí"| G3{"¿ID de catálogo admisible y reglas de compatibilidad?"}
    G3 -->|"Incompatible"| BL["Bloquear: no entra a series ni alertas"]
    G3 -->|"UNKNOWN o dudoso"| HR["Cola de revisión humana"]
    G3 -->|"Compatible"| G4{"¿Genera anomalía media o superior?"}
    G4 -->|"Sí"| HR
    G4 -->|"No"| MODE{"¿El modo actual permite autoaprobar?"}
    MODE -->|"Sí"| OK["Aprobada: pasa a series y alertas"]
    MODE -->|"No"| HR
    RT --> LIM{"¿Quedan reintentos?"}
    LIM -->|"Sí"| OBS
    LIM -->|"No"| HR
    HR --> DEC["Decisión del analista"]
    DEC --> OK
    DEC --> REJ["Rechazada"]
    DEC --> CATU["Alias o definición nueva en el catálogo"]
```

&nbsp;

| Resultado | Cuándo | Qué queda registrado |
| :---- | :---- | :---- |
| **Autoaprobar** | Pasa esquema, evidencia, catálogo, compatibilidad y anomalías, y el modo lo permite | Controles superados y versión de catálogo |
| **Reintentar** | Error corregible: JSON inválido, unidad faltante, valor ausente en la evidencia | Intento, error enviado de vuelta y tokens |
| **Revisión humana** | `UNKNOWN`, posible cambio de definición, conflicto del mismo período, anomalía media o alta, reintentos agotados | Motivo de derivación |
| **Bloquear** | Evidencia inexistente, unidades incompatibles, mezcla de metodologías | Causa; no alimenta series ni alertas |

### 5.4 Qué ve y qué decide el revisor

La cola muestra, por caso: el fragmento del PDF con su página, el valor propuesto, la definición propuesta, el motivo de la derivación y los antecedentes de la misma empresa. El analista puede aprobar, corregir el valor, aprobar un alias, crear una nueva versión de definición, crear una definición nueva o rechazar. Cada decisión guarda actor, motivo y versión de catálogo, y dispara el recálculo de las series y alertas que dependían de esa observación.

Así se cierra el ciclo de adaptación: un alias aprobado hoy evita la derivación de mañana, y la carga humana debería bajar con el tiempo en cada agencia estable.

### 5.5 Vigilancia de cambios (drift)

Por agencia y tipo de informe, sobre ventanas de documentos comparables, se registran: tasa de `UNKNOWN`, de reintentos, de derivaciones a revisión, de rechazos de parsing y cobertura de variables esperadas. Si alguna sube más allá de un umbral en la ventana (no por un solo PDF distinto), esa agencia vuelve al modo supervisado hasta revisar qué cambió.

### 5.6 Estados de una observación

Los valores extraídos no se editan: lo que cambia es el estado, y cada cambio queda en `review_decision`.

```mermaid
stateDiagram-v2
    [*] --> extraida
    extraida --> reintento: error corregible
    reintento --> extraida
    extraida --> validada: pasa esquema y evidencia
    validada --> aprobada: autoaprobada
    validada --> pendiente_revision: dudosa
    validada --> bloqueada: incompatible
    pendiente_revision --> aprobada: decisión humana
    pendiente_revision --> rechazada: decisión humana
    aprobada --> reemplazada: nueva versión o decisión
    bloqueada --> [*]
    rechazada --> [*]
```

&nbsp;

### 5.7 Costo y efecto de la revisión humana

Es lo que la consigna pide medir en esta área.

- **Carga:** porcentaje de observaciones y de documentos derivados, minutos por caso y por documento, tiempo en cola.  
- **Efecto sobre la calidad:** precision y recall antes y después de la revisión (E2 vs. E3).  
- **Error residual:** se revisa una muestra aleatoria de lo autoaprobado (por ejemplo, un porcentaje fijo) para estimar cuántos errores pasan sin revisión. Es la métrica más importante para decidir si subir de modo.  
- **Reintentos:** cuántos corrigen el error y cuántos solo consumen tokens.  
- **Curva calidad–esfuerzo:** variar el umbral de autoaprobación y graficar calidad contra porcentaje revisado.

**Cuidado con la fuga:** las decisiones tomadas en modo calibración sirven para ajustar umbrales y catálogo, así que no pueden contarse también como test.

---

## 6\. Formato de datos y persistencia

### 6.1 Respuesta corta: qué se guarda

Hay tres formatos en tres momentos, y **no se guarda solo el JSON ni solo las filas**:

| Formato | Dónde | ¿Se guarda? | Para qué |
| :---- | :---- | :---- | :---- |
| **JSON del extractor** | `extraction_run.raw_output` (JSONB) | Sí, tal cual y sin editar | Auditar qué dijo el modelo, depurar errores y reprocesar la validación sin volver a llamar al LLM |
| **Filas normalizadas** | `observation` (EBITDA), `rating_event` | Sí, con columnas tipadas | Consultar, comparar, calcular y alertar |
| **Vistas y DataFrames** | `v_series_aprobadas`, pandas | No: se regeneran | Análisis, gráficos y chat |

```mermaid
flowchart LR
    LLM["LLM: JSON según contrato Pydantic"] --> RAW[("extraction_run.raw_output: JSONB crudo")]
    LLM --> VAL["Validación y normalización en Python"]
    VAL --> OBS[("observation: EBITDA")]
    VAL --> RAT[("rating_event")]
    OBS --> VIEW["Vistas SQL: series aprobadas"]
    RAT --> VIEW
    VIEW --> AN["pandas, reglas de alerta, chat"]
```

&nbsp;

Corresponden a las tres capas lógicas: **raw / evidencia**, **observaciones** (append-only: las correcciones son registros nuevos) y **vistas curadas**.

### 6.2 Contrato JSON del extractor

El contrato vigente es **v0.2**, en `agent/oversaight_agent/schema.py` (`ReportExtraction`). Lo llenan el agente, B1, B1.5 y B2, y con el mismo objeto se anota el ground truth. El detalle operativo está en `SPECS.md`.

Una ficha tiene `schema_version` `"0.2"`, los datos del informe, calificaciones, métricas del catálogo, factores cualitativos y notas de comparabilidad. Cada afirmación trae evidencia: página y cita literal.

```json
{
  "schema_version": "0.2",
  "report": {
    "issuer_name": "Camuzzi Gas Pampeana S.A.",
    "agency": "FIX SCR",
    "report_date": "2025-04-21",
    "report_type": "Informe de Actualización",
    "evidence": [{"page": 1, "quote": "Camuzzi Gas Pampeana S.A."}]
  },
  "ratings": [
    {
      "instrument": "Emisor de Largo Plazo",
      "instrument_type": "issuer_long_term",
      "currency_scope": "unspecified",
      "rating": "AA-(arg)",
      "outlook": "estable",
      "action": "affirmed",
      "previous_rating": null,
      "evidence": [{"page": 1, "quote": "Emisor de Largo Plazo"}]
    }
  ],
  "metrics": [
    {
      "metric": "ebitda",
      "label_original": "EBITDA Operativo",
      "value_raw": "101.978",
      "kind": "currency",
      "currency": "ARS",
      "scale": "millones",
      "currency_basis": "moneda constante diciembre 2024",
      "period_end": "2024-12",
      "period_months": 12,
      "period_type": "fiscal_year",
      "origin": "extracted",
      "evidence": [{"page": 3, "quote": "EBITDA Operativo", "row": "EBITDA Operativo", "column": "dic-24"}]
    }
  ],
  "factors": [],
  "comparability_notes": []
}
```

**Reglas de diseño:**

1. **El LLM transcribe, Python normaliza.** `value_raw` se copia como figura (`(5.904)`, `11,06`, `>1000x`). El decimal lo calcula `numbers.parse_value`. El modelo no hace aritmética.
2. **Catálogo cerrado.** `metric` es uno de los 13 ids de `catalog.py`. El modelo no crea conceptos. El rótulo de la fila queda en `label_original`.
3. **Cada métrica trae período.** `period_end` es `YYYY-MM`, `period_months` la duración y `period_type` si es ejercicio, intermedio o año móvil. Un monto exige `scale`; un porcentaje o un múltiplo no.
4. **Cada calificación trae nota, perspectiva, acción y nota anterior.** La nota anterior solo si este informe la menciona. La agencia está en la cabecera.
5. **Los factores cualitativos entran en el contrato.** Un driver o un disparador de suba o de baja, con categoría del catálogo y polaridad.
6. **Evidencia obligatoria.** Página y cita literal de esa página. La validación comprueba que la cita esté ahí.
7. **`schema_version` identifica el contrato.** Los JSON crudos viejos tienen que seguir siendo interpretables.

### 6.3 Del JSON a las tablas

La implementación que corre está en `agent/oversaight_agent/store.py`: SQLite, sin servidor. Guarda el JSON crudo en `extraction_run.raw_output` y una fila por calificación (`rating_obs`), métrica (`metric_obs`) y factor (`factor_obs`), más las alertas. El SQL que sigue es el boceto original en PostgreSQL; no es el esquema del programa.

Cada elemento de las listas se convierte en una fila. Boceto de las tablas centrales:

```sql
CREATE TABLE report_version (
  id               BIGSERIAL PRIMARY KEY,
  company_id       BIGINT,
  agency           TEXT,
  file_hash        TEXT UNIQUE,
  publication_date DATE,
  source_url       TEXT,
  ingested_at      TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE extraction_run (
  id                BIGSERIAL PRIMARY KEY,
  report_version_id BIGINT REFERENCES report_version(id),
  model             TEXT,
  prompt_version    TEXT,
  schema_version    TEXT,
  raw_output        JSONB NOT NULL,   -- el JSON del LLM, sin tocar
  tokens_in         INT,
  tokens_out        INT,
  latency_ms        INT,
  cost_usd          NUMERIC
);

CREATE TABLE observation (
  id               BIGSERIAL PRIMARY KEY,
  run_id           BIGINT REFERENCES extraction_run(id),
  name             TEXT NOT NULL,    -- nombre del EBITDA tal como figura
  value_text       TEXT,
  value_num        NUMERIC,          -- lo calcula el validador
  unit             TEXT,
  currency         TEXT,
  period_label     TEXT,
  duration_months  INT,
  status           TEXT CHECK (status IN
    ('approved','pending_review','rejected','blocked','superseded'))
);

CREATE TABLE rating_event (
  id           BIGSERIAL PRIMARY KEY,
  run_id       BIGINT REFERENCES extraction_run(id),
  rating       TEXT NOT NULL,
  currency     TEXT,
  description  TEXT
);
```

`review_decision` y `alert_event` siguen el mismo patrón. `qualitative_factor`, el catálogo de definiciones y `document_chunk` no forman parte de este contrato.

```mermaid
erDiagram
    COMPANY ||--o{ REPORT_VERSION : "tiene"
    REPORT_VERSION ||--o{ EXTRACTION_RUN : "se procesa en"
    EXTRACTION_RUN ||--o{ OBSERVATION : "produce"
    EXTRACTION_RUN ||--o{ RATING_EVENT : "produce"
    OBSERVATION ||--o{ REVIEW_DECISION : "revisada en"
    OBSERVATION ||--o{ ALERT_EVENT : "origina"
    EXTRACTION_RUN {
        bigint id PK
        jsonb raw_output
        text model
        text prompt_version
    }
    OBSERVATION {
        bigint id PK
        text name
        numeric value_num
        int duration_months
        text status
    }
    RATING_EVENT {
        bigint id PK
        text rating
        text currency
        text description
    }
```

&nbsp;

### 6.4 Del almacenamiento al análisis

El análisis no lee el JSON: consulta una vista que expone solo lo aprobado.

```sql
CREATE VIEW v_series_aprobadas AS
SELECT r.company_id, o.name, o.period_label, o.duration_months,
       o.value_num, o.unit, o.currency, r.publication_date, o.id AS observation_id
FROM observation o
JOIN extraction_run e ON e.id = o.run_id
JOIN report_version r ON r.id = e.report_version_id
WHERE o.status = 'approved';
```

Si el mismo período aparece en dos publicaciones, la vista devuelve ambas filas. **No se pivotea ni se promedia sin elegir una política explícita**, porque un `aggfunc="first"` taparía la discrepancia:

```py
import pandas as pd

df = pd.read_sql("SELECT * FROM v_series_aprobadas", conn)

# política: último dato publicado hasta la fecha de corte
corte = pd.Timestamp("2024-12-31")
serie = (df[df.publication_date <= corte]
         .sort_values("publication_date")
         .groupby(["company_id", "name", "period_label", "duration_months"])
         .tail(1))
```

### 6.5 Valores ausentes y fechas

**Valores ausentes:** `NULL` no equivale a cero, `N/A` ni dato ilegible; se guarda el motivo.

**Cuatro fechas distintas:** publicación, fin del período financiero, incorporación al sistema y revisión. Un dato de junio de 2024 publicado en diciembre de 2025 es una observación *sobre* 2024, conocida *en* 2025\.

---

## 7\. Control semántico de métricas

### 7.1 Problema

El contrato de la sección 6.2 ya pide las 13 métricas del catálogo. Esta sección describe el control semántico que ese catálogo aplica.

Un LLM puede inventar una categoría distinta por cada formulación y degradar la consistencia longitudinal. Un prompt que pida «usar siempre el mismo nombre» no alcanza; hace falta control en software.

### 7.2 Catálogo

Tres niveles: **concepto** (apalancamiento), **definición exacta y versionada** (deuda ajustada / EBITDA según una metodología) y **alias aprobados**. Dos definiciones vecinas no son equivalentes: la equivalencia no se presupone por semejanza léxica, embeddings ni coincidencia numérica.

### 7.3 Matching en dos pasos

1. **Propuesta acotada:** se recuperan las definiciones candidatas y el LLM elige **solo entre los IDs suministrados** o se abstiene (`UNKNOWN`, `INSUFFICIENT_EVIDENCE`, `POSSIBLE_DEFINITION_CHANGE`).  
2. **Aceptación determinística:** el backend verifica sujeto, tipo de métrica, moneda, duración, fórmula, agencia, alcance y evidencia. Los casos dudosos van a revisión humana.

Crear una definición nueva es una operación administrativa, no una escritura expuesta al LLM.

```mermaid
flowchart TD
    X["Candidato: etiqueta, valor, contexto y evidencia"] --> N["Normalización léxica"]
    N --> R["Top-k definiciones del catálogo"]
    R --> L["LLM: elegir un ID existente o abstenerse"]
    L --> V{"¿ID dentro del conjunto permitido?"}
    V -->|"No"| Q["Cola de revisión"]
    V -->|"Sí"| RULE{"Reglas: fórmula, unidad, período, alcance"}
    RULE -->|"Compatible"| A["Vincular definición"]
    RULE -->|"Dudoso"| Q
    RULE -->|"Incompatible"| X2["Rechazar correspondencia"]
    Q --> H["Analista: alias, nueva versión, nueva definición o rechazo"]
    H --> CAT["Actualizar catálogo con versión y motivo"]
    CAT -.->|"el caso siguiente ya es automático"| R
```

&nbsp;

### 7.4 Guardrails

- IDs restringidos y catálogo de solo lectura para el modelo.  
- Evidencia obligatoria para cada mapeo.  
- Abstención (`UNKNOWN`) sin obligación de crear métricas.  
- Decisiones de revisión registradas con versión de catálogo.  
- Límite de reintentos.  
- Prueba con un documento que contenga instrucciones falsas o métricas inventadas, para verificar que no salte los controles.

### 7.5 Relaciones entre definiciones

`SAME_DEFINITION` (incluye renombrada), `RELATED_NOT_EQUIVALENT`, `DEFINITION_CHANGED`, `NO_MATCH`, `INSUFFICIENT_EVIDENCE`. Una relación `RELATED_NOT_EQUIVALENT` permite búsqueda conceptual sin habilitar comparación numérica.

### 7.6 Evaluación

Benchmark pequeño de pares «etiqueta \+ contexto ↔ definición», con negativos difíciles (mismo nombre, metodología distinta) y positivos con nombres distintos.

- **False merge rate** (crítica): pares no equivalentes vinculados.  
- **False split rate:** pares equivalentes tratados como distintos.  
- **Unknown recall:** novedades reales derivadas correctamente a `UNKNOWN`.  
- **Definiciones nuevas por cada 100 documentos** (proliferación).

Ablación sugerida: matching lexical → LLM con IDs candidatos → LLM con IDs \+ reglas \+ revisión.

---

## 8\. Comparabilidad, anomalías y alertas

### 8.1 Tres preguntas distintas

1. **Evolución económica:** ¿cómo cambió deuda/EBITDA entre períodos comparables?  
2. **Evolución de lo publicado:** ¿qué valor de junio de 2024 informaba cada reporte?  
3. **Evolución de la definición:** ¿cuándo cambió el cálculo del ratio?

Pasar de 6,1% a 4,8% para **el mismo** junio de 2024 no demuestra un deterioro económico.

### 8.2 Política de comparabilidad

Una función determinística devuelve `COMPARABLE`, `COMPARABLE_AFTER_EXPLICIT_TRANSFORM`, `NOT_COMPARABLE` o `UNKNOWN`, con motivos verificables. Verifica definición, sujeto, perímetro consolidado, duración, cierre temporal, moneda, fecha base y agencia. Las transformaciones (conversión monetaria, anualización) requieren fórmula aprobada y supuestos explícitos; no se anualiza un trimestre multiplicando por cuatro.

**Ejemplo (Morixe):** el margen EBITDA anual pasa de 5,2% (2022) a 15,0% (2023), una diferencia de 9,8 puntos porcentuales si las condiciones son compatibles. El 20,3% de marzo de 2024 corresponde a tres meses y no se encadena como si fuera otro ejercicio anual.

En conflicto sin resolver, no se elige silenciosamente por fecha de publicación. Cada consulta declara su política: «último dato validado», «dato a fecha de corte» o «todas las versiones».

```mermaid
flowchart TD
    N["Observación aprobada"] --> H["Buscar históricas: misma empresa y definición"]
    H --> E{"¿Hay antecedentes?"}
    E -->|"No"| F["Primer punto de la serie"]
    E -->|"Sí"| S{"¿Mismo período financiero?"}
    S -->|"Sí, mismo valor"| D1["Registrar confirmación"]
    S -->|"Sí, valor distinto"| D2["Discrepancia: guardar ambas fuentes"]
    S -->|"No"| C{"¿Comparable? definición, duración, moneda y alcance"}
    C -->|"Sí"| EV["Calcular variación en Python y evaluar alertas"]
    C -->|"Con transformación aprobada"| T["Transformar con supuestos explícitos y calcular"]
    C -->|"No"| B["Separar la serie y derivar a revisión"]
```

&nbsp;

### 8.3 Anomalías de datos vs. alertas financieras

Se separan para evitar que una inconsistencia documental genere una falsa alerta de deterioro.

| Anomalía | Señal | Acción |
| :---- | :---- | :---- |
| **Conflicto del mismo período** | Dos reportes dan distinto valor a la misma clave | Registrar discrepancia con ambas fuentes |
| **Cambio de metodología o de nombre** | Fórmula, alcance o etiqueta distintos | Separar series; revisión |
| **Cambio de unidad, moneda o período** | ARS vs USD, miles vs millones, 3 vs 12 meses | Bloquear comparación directa |
| **Métrica ausente o nueva** | Indicador usual que falta, o etiqueta desconocida | No imputar cero; `UNKNOWN` |
| **Inconsistencia matemática** | Ratio publicado incompatible con sus operandos | Recalcular con tolerancia; revisar |
| **Anomalía del parser** | Filas perdidas, encabezados truncados | Reproceso o parser alternativo |

**Severidad:** política configurable, no conclusión del LLM. Las críticas (mezcla de metodologías o unidades, evidencia inexistente) bloquean el uso analítico y se derivan a revisión; las bajas (redondeo dentro de tolerancia) se registran.

**Tolerancias:** dependen de la precisión con que el documento publica cada indicador; no se fija una tolerancia universal. La cobertura esperada se calcula sobre las variables propias de ese tipo de documento, porque un informe de seguimiento abreviado puede publicar menos.

### 8.4 Alertas

El motor está en `agent/oversaight_agent/alerts.py`. Python compara observaciones ya validadas del informe nuevo contra el informe anterior del mismo emisor y agencia. El modelo no decide si hay alerta.

Los tipos son cambio de nota (con notches), cambio de perspectiva, retiro, umbral de un ratio, variación de un indicador entre períodos comparables y reexpresión o discrepancia del mismo período. Los montos en pesos no se comparan entre informes, porque cada publicación usa otra moneda constante. Entre informes se comparan ratios.

### 8.5 Evaluación del detector

Benchmark con casos sin anomalía, anomalías verificadas, discrepancias sin causa conocida y cambios metodológicos simulados y señalados como tales. Métricas: precisión y recall por tipo, falsos positivos por documento y falsos negativos críticos. El objetivo es no perder inconsistencias críticas sin inundar al analista con alertas triviales.

---

## 9\. Evaluación

### 9.1 Tres pruebas que no deben confundirse

| Prueba | Pregunta | Referencia |
| :---- | :---- | :---- |
| **Parsing** | ¿Docling reconstruyó tabla, encabezados y página? | Etiquetas de tabla y celda |
| **Extracción** | ¿Se obtuvo el EBITDA correcto (nombre + valor + unidad + moneda + período + duración) y el rating (nota + moneda + descripción)? | Ground truth manual |
| **Evolución** | ¿Se eligieron observaciones compatibles y se calculó bien el cambio? | Escenarios históricos etiquetados |

Un verdadero positivo exige coincidencia de métrica, período, unidad, sujeto y valor, no una cifra parecida. `Precision = TP/(TP+FP)`, `Recall = TP/(TP+FN)`, `F1 = 2PR/(P+R)`. Si no hay denominador, se define el tratamiento antes de medir.

### 9.2 Variantes

| Variante | Descripción | Pregunta |
| :---- | :---- | :---- |
| **B1** | LLM zero-shot, un único prompt, sin herramientas | ¿Qué extrae el modelo sin estructura? |
| **B2** | Extractor determinístico sobre tablas | ¿Qué aporta el LLM sobre reglas? |
| **E1** | Docling \+ LLM \+ Pydantic | ¿Qué aporta la estructura? |
| **E2** | E1 \+ catálogo, validaciones, historial y comparabilidad, con autoaprobación de todo lo que supera los controles | ¿Qué aporta el control semántico y el contexto? |
| **E3** | E2 \+ router con reintentos y revisión humana de los casos dudosos | ¿Cuánto mejora la calidad y cuánto cuesta la revisión? |

Al estudiar una sola pieza se mantienen constantes modelo, documentos y representación. B2 se compara solo en variables tabulares; no se le exige semántica narrativa.

```mermaid
flowchart LR
    PDF["PDFs: desarrollo y test"] --> B1["B1: LLM zero-shot"]
    PDF --> DOC["Docling"]
    DOC --> PREP["Candidatos genéricos"]
    PREP --> B2["B2: reglas sobre tablas"]
    PREP --> E1["E1: LLM + Pydantic"]
    E1 --> E2["E2: + catálogo, validaciones, historial"]
    E2 --> E3["E3: + router y revisión humana"]
    GT["Ground truth manual"] --> EV["Métricas: precision, recall, latencia, costo, minutos humanos"]
    B1 --> EV
    B2 --> EV
    E1 --> EV
    E2 --> EV
    E3 --> EV
```

&nbsp;

### 9.3 Métricas

- **Recall de extracción** (principal) y **Precision** (complementaria) sobre métricas del catálogo, calificaciones y factores, comparando contra B1, B1.5 y B2.  
- **Latencia** end-to-end por informe y por etapa.  
- **Tiempo humano de revisión y corrección** por documento.

### 9.4 Ground truth y particiones

- Primera muestra de **30–50 filas de EBITDA** de Morixe y ACA, con nombre, valor, unidad, moneda, período y duración, y los ratings del mismo informe (nota, moneda y descripción), incluyendo casos ausentes o ambiguos. Es exploratoria y no prueba generalización.  
- Una muestra difícil se anota por dos personas con adjudicación de desacuerdos; se guarda la versión del manual de anotación.  
- Partición fija desarrollo/test **por empresa o bloque temporal**, para que PDFs casi iguales de una misma empresa no queden a ambos lados. Si el ground truth se usó para ajustar prompts o catálogo, no sirve también como test.  
- Para consultas «a fecha de corte», el retrieval no puede usar informes posteriores.  
- Se congelan versiones de modelo, prompt, esquema, catálogo y dataset en cada experimento. Se reportan resultados agregados y por agencia; los intervalos de confianza se estiman con bootstrap por empresa o documento.

---

## 10\. Economía y tiempo humano

### 10.1 Registro por ejecución

Documento, modelo y versión, llamadas, tokens de entrada y salida, costo estimado, latencia total y por etapa, reintentos, errores y minutos de revisión. Se calcula costo y tiempo promedio por documento, por empresa monitoreada y por consulta del chat. Los minutos de revisión que genera el router (sección 5.7) se suman al costo por tarea.

### 10.2 Costo: API vs. modelo abierto

Se compara por **costo por tarea aceptada** (no por precio por token) considerando LLM, cómputo y hardware, infraestructura, revisión humana (minutos × tarifa declarada) y mantenimiento. «Sin costo por token» no es «costo cero»: un modelo local puede pesar menos por documento pero extraer peor y exigir más revisión. Si no se monetiza el tiempo humano, se reportan minutos y gasto computacional por separado.

### 10.3 Experimento de tiempo humano

Se comparan dos condiciones con el **mismo entregable definido de antemano** (por ejemplo: cinco indicadores de dos períodos, dos variaciones, dos factores cualitativos, todo con página de origen):

| Condición | Qué hace el participante |
| :---- | :---- |
| **M — Manual** | Busca, calcula, redacta y cita con herramientas convencionales |
| **A — Asistido** | Usa OversAIght y revisa y corrige la salida |

Para limitar sesgos:

- Tareas de dificultad equivalente pero con documentos distintos, orden contrabalanceado y práctica previa con cada interfaz.  
- Corrección del producto final a ciegas respecto del método.  
- Los fallos y su tiempo se registran, sin excluir casos difíciles.

**Métricas:** tiempo humano activo por tarea (principal), tasa de tareas correctas, tiempo por tarea correcta y ahorro relativo `(manual − asistido) / manual`. Se reporta `n`, medianas y dispersión. Con pocos participantes es un estudio exploratorio y se declara como tal.

Se agrega la condición **S** (pipeline sin intervención, con revisión posterior) solo si hay tiempo; la latencia de máquina y el tiempo de revisión se reportan siempre por separado.

---

## 11\. Agente conversacional y extensiones

### 11.1 Qué hace y cómo fluye

El usuario conversa con el LLM para obtener información de una empresa a partir de lo que ya está en la base, y puede adjuntar un informe nuevo. En ese caso el sistema lo procesa primero con el pipeline de las secciones 4 y 5 y recién después responde. **El agente nunca responde desde el PDF crudo:** responde desde observaciones ya validadas, para que cifras, comparabilidad y evidencia pasen por los mismos controles que el resto del sistema.

```mermaid
flowchart TD
    M["Mensaje del usuario"] --> A{"¿Adjunta un informe nuevo?"}
    A -->|"No"| INT["Resolver empresa, período y política temporal"]
    A -->|"Sí"| H{"¿Hash ya registrado?"}
    H -->|"Sí"| INT
    H -->|"No"| ING["Disparar ingesta: secciones 4 y 5"]
    ING --> ST{"Estado del job"}
    ST -->|"Procesando"| WAIT["Informar progreso y esperar"]
    WAIT --> ST
    ST -->|"Completo o con pendientes de revisión"| INT
    ST -->|"Fallido o bloqueado"| ERR["Explicar qué falló, sin inventar datos"]
    INT --> PLAN["Elegir herramientas de lectura"]
    PLAN --> SQL[("SQL: series aprobadas")]
    PLAN --> NAR[("Factores cualitativos y pgvector")]
    SQL --> COMP["Comparabilidad y cálculo en Python"]
    COMP --> RESP["LLM: hechos, cálculos, interpretación y límites"]
    NAR --> RESP
    RESP --> VER["Verificar cifras y citas contra las observaciones"]
    VER --> ANS["Respuesta con evidencia"]
    ANS --> STATE["Guardar estado mínimo de la conversación"]
```

&nbsp;

El caso del informe adjunto, paso a paso:

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant C as Chat
    participant G as Agente LLM
    participant J as Worker de ingesta
    participant DB as PostgreSQL
    U->>C: adjunta un informe y pregunta por la evolución
    C->>G: mensaje y referencia al archivo
    G->>J: ingest_report
    J->>DB: guardar PDF, JSON crudo y observaciones
    J-->>G: job completo, con observaciones pendientes
    G->>DB: get_metric_history y check_comparability
    DB-->>G: series aprobadas y motivos
    G->>G: calculate_evolution en Python
    G-->>C: respuesta con cifras, evidencia y advertencias
    C-->>U: respuesta y aviso de valores pendientes
```

&nbsp;

**Qué pasa con lo pendiente de revisión.** Por defecto el agente usa solo observaciones aprobadas. Si el informe nuevo quedó con observaciones pendientes, lo dice explícitamente (por ejemplo, «3 de 18 valores esperan revisión») y, si el usuario lo pide, las muestra marcadas como no validadas. En modo calibración, donde todo queda pendiente, el agente solo responde sobre lo ya aprobado.

### 11.2 Herramientas

Son **interfaces de dominio**, no comandos arbitrarios. No hay SQL libre ni escritura del catálogo desde la conversación; el único efecto de escritura es disparar la ingesta.

| Herramienta | Tipo | Propósito |
| :---- | :---- | :---- |
| `find_company` | lectura | Resolver la denominación legal y sus variantes |
| `list_reports` | lectura | Documentos y versiones de la empresa |
| `ingest_report` | escritura controlada | Procesar un PDF adjunto con el pipeline; idempotente por hash |
| `get_ingest_status` | lectura | Estado de un job y cantidad de observaciones pendientes |
| `resolve_metric` | lectura | Traducir la intención del usuario a definiciones aprobadas |
| `get_metric_history` | lectura | Observaciones y metadatos por período |
| `check_comparability` | lectura | Validar compatibilidad antes de operar |
| `calculate_evolution` | cálculo | Variaciones determinísticas |
| `get_source_discrepancies` | lectura | Revisiones y valores en conflicto |
| `get_rating_events` | lectura | Confirmaciones, cambios y retiros |
| `get_qualitative_factors` | lectura | Factores por categoría y polaridad, con evidencia |
| `retrieve_evidence` | lectura | Pasajes narrativos con cita, cuando exista el índice vectorial |
| `get_alerts` | lectura | Alertas con su explicación |

**Contratos y errores.** Entradas y salidas se tipan con Pydantic. Los errores se devuelven como resultados estructurados, no como excepciones, para que el agente los explique en lugar de improvisar. Estados previstos: `OK`, `NO_DATA`, `AMBIGUOUS_COMPANY` (con candidatos), `PENDING_REVIEW`, `NOT_COMPARABLE`. Por ejemplo:

```json
{
  "status": "NOT_COMPARABLE",
  "reasons": [{"field": "duration_months", "left": 3, "right": 12}],
  "suggestion": "comparar contra el mismo trimestre del año anterior"
}
```

Se limita la cantidad de llamadas a herramientas por turno para evitar bucles.

Antes de tener el índice vectorial, `get_qualitative_factors` cubre la narrativa con filas estructuradas; el RAG agrega después la recuperación libre de pasajes.

### 11.3 Memoria y estado

Por `thread_id` se guarda: empresa(s) en foco, intervalo y política temporal (por ejemplo, «hasta 12/2024»), IDs de observaciones usadas, jobs de ingesta pendientes y preguntas abiertas. **No se guardan valores financieros:** en cada turno se vuelven a consultar a la base, con control de vigencia y permisos. Un follow-up como «¿y la cobertura de intereses?» hereda empresa e intervalo del estado. La implementación puede ser un checkpointer de LangGraph o una tabla `conversation_state` en PostgreSQL, la que resulte más simple.

### 11.4 Formato de respuesta

1. **Consulta resuelta:** empresa, fecha y definiciones realmente usadas.  
2. **Hechos publicados:** indicadores con unidades y fuentes.  
3. **Cálculos:** diferencias, ratios y método.  
4. **Interpretación:** lectura cualitativa de la tendencia, identificada como tal y separada de los hechos.  
5. **Advertencias:** conflictos, definiciones no equivalentes, datos pendientes y ausencia de datos.  
6. **Evidencia:** informes y páginas o fragmentos.

Una interpretación fundamentada no es consejo de inversión ni predicción de rating.

### 11.5 Evaluación del agente

**Baseline:** un LLM que responde directamente desde el texto del documento, sin herramientas ni base.

**Benchmark de 10 a 15 diálogos**, entre ellos:

- Follow-up que conserva empresa e intervalo («¿y la cobertura?»).  
- Corte temporal («usá el dato publicado hasta diciembre de 2024»).  
- Separación de hechos e interpretación («¿qué significa la caída de margen?»).  
- Ratio del *indenture* vs. deuda neta/EBITDA general: debe señalar la incompatibilidad.  
- Dato de junio de 2024 en dos informes: debe describir una revisión de lo publicado, no una variación económica.  
- Escalas incompatibles (p. ej. AA.ar vs. BV2+).  
- Pedido fuera de alcance («pronosticá la próxima calificación»).  
- **Informe nuevo adjunto:** lo procesa y responde sobre el resultado.  
- **Mismo informe adjuntado dos veces:** no lo reprocesa.  
- **Informe con observaciones pendientes:** lo informa en la respuesta.  
- **Informe cuyo parsing falla:** lo explica y no inventa datos.

**Métricas:** éxito de tarea, porcentaje de respuestas sin cifras falsas, exactitud de citas, tool-call accuracy, abstención apropiada, latencia (incluida la espera de la ingesta) y costo por consulta. Una rúbrica humana de 0 a 4 cubre la interpretación; un LLM-as-a-Judge, si se usa, se calibra con juicios humanos y nunca valida cifras.

### 11.6 Retrieval narrativo (RAG)

SQL para cifras, fechas y ratings; búsqueda textual para términos literales; vectorial para explicaciones narrativas, con filtros previos por empresa, agencia y fecha. Un embedding no sustituye el catálogo ni las validaciones. Se evalúa aparte de la redacción con `Recall@k`, `Precision@k` y `MRR` sobre consultas con pasajes esperados.

### 11.7 Descubrimiento automático

Se verifica primero cómo acceder de forma autorizada y estable a los informes de la CNV (API si existe, navegación HTTP, fuentes de calificadoras o carga manual asistida), sin asumir una API oficial masiva. El scheduler llama al mismo pipeline de ingesta con jobs idempotentes y reintentos. Un cambio en el sitio es una falla de adquisición, no de Docling. Alcance inicial: un adaptador funcional de una fuente, con restricciones documentadas.

### 11.8 Backend y frontend

FastAPI y Streamlit para el TP; los jobs largos de Docling y LLM corren fuera del request principal. El frontend no contiene lógica contable: API y scripts llaman a los mismos servicios. Redis y Celery solo si la concurrencia lo exige. No debe consumir el esfuerzo del experimento. La excepción es la cola de revisión de la sección 5, que forma parte del núcleo desde el modo supervisado y puede ser una página Streamlit o una CLI mínima.

---

## 12\. Plan por iteraciones

Cada etapa cierra con artefactos y métricas, y no se avanza sin comprobar la calidad de la anterior.

```mermaid
flowchart LR
    I0["0. Corpus y etiquetas"] --> I1["1. Parsing"] --> I2["2. Extracción y baselines"] --> I3["3. Catálogo, series y router"] --> I4["4. Agente mínimo"] --> I5["5. Evaluación integral"]
    I4 -.-> X["Extensiones: RAG, descubrimiento"]
```

&nbsp;

| Iteración | Implementar | Demostrar |
| :---- | :---- | :---- |
| **0\. Corpus y etiquetas** | Inventario, contrato mínimo, 30–50 observaciones manuales | Qué significa «correcto» |
| **1\. Parsing** | Docling, export JSON, inspección de tablas | Calidad de celdas, encabezados y ubicación |
| **2\. Extracción y baselines** | Preparador genérico, B2, B1 y E1 | Precision/recall por variable, análisis de fallas, costo y latencia |
| **3\. Catálogo, series y router** | Catálogo pequeño, observaciones versionadas en PostgreSQL, comparabilidad, anomalías, router y cola de revisión (modo calibración y luego supervisado) | Ver 12.2, más la medición de la sección 5.7 |
| **4\. Agente mínimo** | Chat con herramientas de lectura y cálculo, `ingest_report`, estado conversacional y carga de informe nuevo | Diálogos del benchmark (sección 11.5), incluido el flujo de informe adjunto |
| **5\. Evaluación integral** | Ablación, tiempo humano, costos y análisis de errores | Repositorio replicable y conclusiones acotadas |

**Prioridad con fecha de entrega cercana:** la entrega final es el jueves 19/11 y la exposición el 10 o 11/12, es decir, unas tres semanas desde hoy (29/10). Por eso el foco son las iteraciones 0–3 y un experimento sólido de extracción, incluyendo el router y su medición, que sostienen dos áreas de profundización. El agente mínimo (iteración 4\) se construye encima de eso y puede arrancar en paralelo apenas haya observaciones aprobadas en la base; si el tiempo no alcanza, se reduce a consultas sobre datos ya cargados, sin carga de informes nuevos. El retrieval vectorial y el descubrimiento (secciones 11.6 y 11.7) quedan para después.

### 12.1 Primera iteración ejecutable

**Orden de documentos, de menor a mayor cobertura de problemas:**

1. **Morixe (FIX, 26/07/2024, pp. 1–5):** primer contrato de métricas, unidades y períodos de 3/7/12 meses.  
2. **ACA (Moody's, 29/11/2024):** el mismo flujo sobre una segunda calificadora, para medir generalización.  
3. **ACA (Moody's, 12/12/2025):** publicaciones con períodos comunes.  
4. **CGC (FIX, 04/11/2024):** metodologías y monedas distintas.  
5. **ACA 09/05 y 30/05/2025, y Termoeléctrica (UNTREF):** discrepancias de nombre y valor, y una clase de calificación distinta que no se incorpora a series crediticias.

**Contrato inicial:** el de la sección 6.2. Solo EBITDA (nombre, valor, unidad, moneda, período y duración) y ratings (nota, moneda y descripción). No incluye otras métricas ni factores cualitativos.

**Criterio de salida:** resultados medidos y trazables sobre ambas calificadoras, con causas de error documentadas. No se requiere PostgreSQL, LangGraph ni frontend en esta etapa, y un JSON válido no cuenta como evidencia de calidad.

### 12.2 Primera serie histórica

Con un catálogo pequeño y observaciones versionadas, se ingresan varios informes de ACA sin valores manuales. La demostración debe resolver tres casos:

1. **Evolución comparable:** dos períodos, misma definición → diferencia calculada en Python.  
2. **Revisión o discrepancia:** mismo período publicado de forma distinta → se registran ambas fuentes, sin tratarlo como variación financiera.  
3. **Definición o período incompatible:** se bloquea la comparación y se muestran razones y fuentes.

---

## 13\. Riesgos y plan B

| Riesgo | Plan B |
| :---- | :---- |
| **Extracciones incorrectas o sin respaldo**, sobre todo cualitativas | Evidencia obligatoria y validaciones; revisión o reintento de lo que no pasa. Si la tasa de error sigue alta, restringir el esquema y derivar los casos ambiguos a revisión humana |
| **Heterogeneidad documental** (tablas con encabezados mal asociados, notas perdidas) | Parser alternativo para ese tipo de tabla; si no alcanza, limitar el alcance a una calificadora (FIX o Moody's), extraer tablas con reglas y dejar el LLM para la narrativa. UNTREF se reserva como prueba de incompatibilidad semántica |
| **Falsos emparejamientos de métricas** | Catálogo inicial más chico, más abstención y más revisión |
| **Autonomía prematura:** errores autoaprobados que contaminan las series | Modo supervisado por agencia, auditoría por muestreo y umbrales fijados antes de mirar el test |
| **El agente responde con datos no validados o inventa ante un fallo de ingesta** | Solo lectura sobre observaciones aprobadas, errores estructurados en las herramientas, y verificación de cifras y citas antes de responder |
| **Confundir revisión de lo publicado con evolución económica** | Políticas de comparabilidad y casos de prueba específicos (ACA) |
| **Alucinación narrativa** (causalidad no demostrada) | Interpretación separada de los hechos, con evidencia citada |
| **Fuga temporal** en consultas a fecha de corte | Filtro de publicación en retrieval y pruebas específicas |
| **Fuente de descubrimiento inestable** | Ingesta manual con adaptador documentado |

**Decisiones por experimentar:** LLM por API vs. modelo abierto; granularidad del contexto entregado al LLM (PDF completo, sección o tabla); reglas de autoaprobación del matching; umbrales de anomalía por agencia; qué definiciones permiten comparar entre agencias.

---

## 14\. Reproducibilidad y derechos

- Python con entorno Docker, repositorio GitHub con código, esquemas, prompts y muestra sanitizada, README y scripts (Makefile o Bash) que corren el pipeline y las evaluaciones.  
- Los informes pueden tener restricciones de redistribución aunque sean públicos. Antes de subir PDFs a GitHub se revisan sus condiciones; la alternativa son scripts de descarga, hashes, manifiestos y anotaciones limitadas.  
- La consigna pide identificar volumen, frecuencia de actualización y licencia del corpus: se documentan en el README junto con el manifiesto de documentos.  
- El repositorio incluye también los artefactos de desarrollo con asistentes de IA (skills, reglas, prompts de trabajo), y un historial de Git que refleje la contribución de todos los integrantes.

---

## 15\. Fuentes

### 15.1 Documentos del proyecto

- **Proyecto IAA.docx:** propuesta original, hipótesis, baselines, métricas y límites.  
- **\[SHR\] Consigna TP – IA Agéntica 2026.docx:** requisitos del trabajo.  
- **CGC, FIX, 04/11/2024** (pp. 1–3 y 5\) y **Morixe, FIX, 26/07/2024** (pp. 1–4).  
- **Ejemplos.zip:** ACA (2024-11-29 p. 11; 2025-05-09 p. 3; 2025-05-30 p. 3; 2025-12-12 p. 11), Grimoldi (2022-05-03 y 2022-05-13), Sullair y Termoeléctrica / UNTREF.

Los ejemplos documentales son hechos observables en los PDFs; la arquitectura y las políticas son propuestas a verificar con pruebas.

### 15.2 Documentación técnica (consultada en octubre de 2026\)

- Docling: estructura y procedencia — [https\://docling-project.github.io/docling/reference/docling\_document/](https://docling-project.github.io/docling/reference/docling_document/)  
- Docling: serialización de tablas — [https\://docling-project.github.io/docling/concepts/serialization/](https://docling-project.github.io/docling/concepts/serialization/)  
- Docling: chunking — [https\://docling-project.github.io/docling/concepts/chunking/](https://docling-project.github.io/docling/concepts/chunking/)  
- LangChain: structured output — [https\://docs.langchain.com/oss/python/langchain/structured-output](https://docs.langchain.com/oss/python/langchain/structured-output)  
- LangGraph: overview — [https\://docs.langchain.com/oss/python/langgraph/overview](https://docs.langchain.com/oss/python/langgraph/overview)  
- Pydantic — [https\://docs.pydantic.dev/latest/](https://docs.pydantic.dev/latest/)  
- PostgreSQL: JSONB y tipos numéricos — [https\://www\.postgresql.org/docs/current/datatype-json.html](https://www.postgresql.org/docs/current/datatype-json.html), [https\://www\.postgresql.org/docs/current/datatype-numeric.html](https://www.postgresql.org/docs/current/datatype-numeric.html)  
- pgvector — [https\://github.com/pgvector/pgvector](https://github.com/pgvector/pgvector)  
- CNV: calificaciones — [https\://www\.cnv.gov.ar/SitioWeb/Calificaciones](https://www.cnv.gov.ar/SitioWeb/Calificaciones)  
- Docker Compose — [https\://docs.docker.com/compose/](https://docs.docker.com/compose/)

Se verifican versiones y APIs al implementar; esta lista no garantiza compatibilidad entre versiones.

---

## Síntesis de decisiones

1. **Base:** PostgreSQL (`JSONB`, `NUMERIC`, y `pgvector` al sumar retrieval); PDF y DoclingDocument como artefactos originales.  
2. **Observaciones** append-only. El contrato vigente (v0.2) pide las métricas del catálogo, las calificaciones y los factores, cada uno con evidencia.  
3. **Catálogo:** definiciones versionadas, `UNKNOWN` explícito, sin creación de categorías por el LLM.  
4. **Anomalías de datos separadas de alertas financieras;** los datos ambiguos no alimentan alertas.  
5. **Evaluación por etapa,** con baselines B1/B2, datasets versionados, y medición de tiempo humano y costo por tarea aceptada.  
6. **Primer entregable:** corpus pequeño anotado (Morixe → ACA), Docling evaluado, preparación genérica, B2 y extracción LLM, con métricas separadas. Catálogo y persistencia se suman después; chat, RAG y descubrimiento son extensiones.  
7. **Autonomía con revisión por excepción:** ingesta autónoma con guardrails, modo calibración al inicio (todo revisado), autoaprobación gradual por agencia y tipo de métrica, y retroalimentación de cada decisión humana al catálogo. Su costo y su efecto sobre la calidad se miden con E2 vs. E3.  
8. **Formato de datos:** el JSON del LLM se guarda crudo para auditoría y se descompone en filas tipadas; el análisis consume vistas sobre lo aprobado, con una política explícita de selección.  
9. **Agente conversacional:** consulta datos ya validados con herramientas de solo lectura y cálculo determinístico; si el usuario adjunta un informe, primero se procesa con el pipeline y recién después se responde. Los datos pendientes de revisión se declaran como tales.