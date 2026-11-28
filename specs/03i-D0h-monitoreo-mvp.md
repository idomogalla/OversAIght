# D0h · Agente de monitoreo y alertas (MVP: downgrade)

- **Archivos** (paquete `backend/src/oversaight/`):
  - `llm.py`: el único módulo que importa `langchain_openai`;
  - `base/leer.py`: lecturas de notas y de informes previos;
  - `monitoreo/`: `deteccion.py`, `herramientas.py`, `skills.py`, `control.py`, `grafo.py`, `trazas.py` y
    `salida.py`, más `prompt_sistema.md` y `skills/<nombre>/SKILL.md` (el comportamiento del agente, junto a su
    código);
  - `monitoreo/recorrido.py` (una ejecución de punta a punta; *desvío:* no estaba en la lista);
  - `rutas.py`: la configuración del agente, los precios, la carpeta de MLflow y la partición de cada `doc_id`;
  - `cli.py`: `oversaight monitorear --doc <doc_id>`;
  - `config/sistema/agentes/monitoreo.yaml`: modelo, temperatura, seed y topes (lo que se ajusta sin tocar código);
  - `config/sistema/precios.yaml`: copia de `config/experimentos/precios.yaml`, que no se edita;
  - `pyproject.toml` y `uv.lock`: `langgraph`, `langchain-openai` y `mlflow`, con cota;
  - tests unitarios y de funcionamiento con una fixture y un LLM falso;
  - `backend/tests/test_repo_rules.py`: la regla de imports de `openai` se extiende a `langchain_openai`;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`, `AGENTS.md` y `docs/memoria.md`;
  - avisos en D01b, D08, D11 y D12.
- **Depende de:** D07a (base, `base.leer` y vistas), D0b (artefacto de la ingesta), D01 (escalas y notas), D0g
  (`split` del catálogo).
- **Va después de:** 03h. Va **fuera de orden**, por decisión de la persona (2026-11-28): puede empezar con 03f
  pendiente y no la bloquea. Adelanta una parte de D11 (historial) y de D12 (alertas), que siguen pendientes con su
  aviso.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D01c (2026-11-28):* la primera corrida real (METALFOR, 2025-06-11) dio una alerta falsa: el informe anterior tenía dos notas de emisor de largo plazo vigentes (BBB(arg) en la página 1 y A(arg) leída de «bajó a BBB desde A» en la página 12), y la detección se quedó con la segunda. Lo corrigió D01c en la extracción, cerrada el 2026-11-28, y la detección no cambia. Con la base reprocesada, METALFOR-FIX-20250611 da `sin_cambio` y la lista de candidatos de `dev` baja de 65 a 41.

## Objetivo

Un agente que corre **después de la extracción**, con el informe nuevo ya en la base. Primero decide en código si
hubo un downgrade. Si lo hubo, explica sus causas a partir del informe nuevo y de los dos anteriores del mismo
emisor y la misma calificadora, con citas verificadas, y exporta un JSON. Si no lo hubo, igual exporta un JSON con
el motivo, para auditar. Cada ejecución queda trazada en MLflow para evaluarla.

Resultado esperado a primera vista: sobre un informe de `dev` con una baja de nota de emisor de largo plazo, el
comando deja `runs/<run_id>/alertas/<doc_id>.json` con los notches, causas con página y cita literal y un resumen,
y una traza en MLflow con cada nodo, tool y llamada al LLM. Sobre un informe sin baja, el JSON dice
`alerta: false`, trae el motivo y no hay ninguna llamada al LLM.

## Revisión previa

Qué consultar en experimentos: `alerts.py` (`rating_alerts` y notches), `narrative.py` (`grounded`), `llm.py`
(tabla `PROVIDERS` y costo) y `agent.py` (bucle de herramientas y tope de turnos). Del diseño: §3.2 (tools 4 y 5),
§3.3 (puntos 7 y 8) y §8. Para LangGraph, LangChain y MLflow, la documentación vigente.

Decisiones de la persona (2026-11-28, ya respondidas):
1. **Framework:** LangGraph, con un grafo **híbrido**. La detección y el control son nodos en código, y el análisis
   es un nodo agéntico (ReAct) que elige sus tools y sus skills. El LLM no decide si hay alerta (D12, diseño §3.3).
2. **Disparador:** la nota `issuer_long_term` del informe nuevo baja uno o más notches respecto del informe anterior
   del mismo CUIT y calificadora. Se compara con el orden de la versión de `config/sistema/escalas.yaml` vigente en
   la fecha. Los dos datos se emparejan por `alcance_moneda`. Otros disparadores quedan para después.
3. **Tiempo:** todo se ordena y se corta por `informe.fecha_publicacion`, la fecha validada contra el `doc_id`.
   Nunca por la fecha de descarga ni por `incorporado_en`. El anterior y los previos se publicaron antes que el
   nuevo.
4. **Datos:**
   - variables (notas y métricas): **solo aprobadas**, de `v_nota_vigente`, `v_hecho_vigente` y
     `v_informe_vigente`;
   - documentos parseados (`documento.md` del artefacto vigente): **siempre**, aunque el informe esté pendiente.
5. **Contexto del análisis:** el documento completo del informe nuevo y de los **2 previos** de la misma
   calificadora.
6. **SQL:** consultas fijas y parametrizadas, por la conexión de solo lectura. El LLM no escribe SQL.
7. **Skills:** cada skill es un `SKILL.md` con frontmatter (`name`, `description` y `version`), en una carpeta
   **propia del agente, junto a su módulo**: `backend/src/oversaight/monitoreo/skills/<nombre>/` (respondida en la
   sesión de implementación: una skill es comportamiento, como `prompts.py` de experimentos, y cambia con el código
   y los tests que la leen). Las del agente de extracción irán en `extraccion/skills/`. Los parámetros (modelo,
   temperatura, seed y topes) van en `config/sistema/agentes/monitoreo.yaml`. Se usa divulgación progresiva: el prompt de sistema lista nombre y
   descripción, y el agente lee el cuerpo con la tool `cargar_skill`.
8. **Control de citas:** determinístico, en código. No lo hace un LLM ni una skill.
9. **Holdout:** `monitorear` rechaza un `doc_id` con `split = holdout` en el catálogo.
10. **Salida:** un JSON en `runs/<run_id>/alertas/<doc_id>.json`. No hay tabla en la base ni PDF.
11. **Trazas:** MLflow local, en `artifacts/mlflow/` (fuera de git, porque trae texto de los informes).
12. **Modelo fijo:** `openai/gpt-6-luna` por OpenRouter, con temperatura 0 y seed, en `config/sistema/agentes/monitoreo.yaml`. Fue el mejor y
    el más barato en EXP-003, aunque no está medido en análisis de causas. Cambiarlo es un cambio versionado que
    queda en cada traza.
13. **LangChain y el SDK:** `llm.py` arma un `ChatOpenAI` (`langchain-openai`) con el `base_url` de OpenRouter,
    porque es el formato que esperan LangGraph y `mlflow.langchain.autolog()`. Sigue siendo el único módulo que
    conoce al proveedor.

Incongruencias con otras specs (cada una lleva su aviso):
1. **D01b** planeaba crear `llm.py` con el SDK de OpenAI. Lo crea esta spec, con LangChain, y D01b construye sobre
   él.
2. **D08, decisión central:** para el monitoreo queda decidida (LangGraph híbrido). Para la extracción sigue
   abierta.
3. **D12, «el LLM solo redacta»:** acá además infiere las causas del downgrade. La detección sigue determinística,
   y las causas pasan el control.
4. **D11, «solo aprobados»:** se cumple para las variables. Los documentos parseados entran siempre (decisión 4).
5. **D11, decisión 1** (filtrar por calificadora): para el monitoreo, sí.
6. **Modelo:** experimentos usa `gpt-5-mini` por defecto, y este agente fija `openai/gpt-6-luna`.
7. **Diseño, iteración 1 §3.1** («LangGraph si se justifica»): se justifica por el bucle ReAct, el reintento
   condicionado y los próximos disparadores. Se documenta en `SPECS.md`.

## Cambios

1. **`llm.py`.**
   - Arma el modelo de chat desde `config/sistema/agentes/monitoreo.yaml` (proveedor, modelo, temperatura y seed), con la clave solo del
     entorno.
   - Calcula el costo de cada llamada con `config/sistema/precios.yaml`, o con el que informa OpenRouter.
   - Un modelo sin precio da `costo_usd = null`.
2. **Lecturas** en `base/leer.py`, con el patrón de `hechos()`:
   - `informe(conexion, doc_id)`: CUIT, calificadora, fecha, estado y `config_hash` del informe;
   - `notas(conexion, doc_id)` y `hechos_de(conexion, doc_id)`: las notas y las métricas vigentes de un informe
     vigente;
   - `informes_previos(conexion, cuit, calificadora, fecha_corte, n)`: los `n` últimos informes con fecha
     publicados antes del corte, de cualquier estado. El primero es el **anterior**: si su nota no está vigente,
     el motivo es `anterior_sin_nota_aprobada` y no se busca una más vieja.

   *Desvío de la implementación:* `anterior_vigente` no se hizo. Saltar a un informe más viejo habría comparado la
   nota nueva contra una de hace dos informes.
3. **Detección** (`monitoreo/deteccion.py`): notches con `escalas.cargar()`. Con baja, devuelve `downgrade`. Si no,
   devuelve uno de estos motivos fijos, con un detalle de los datos que llevaron a él:
   - `sin_cambio`
   - `suba`
   - `sin_anterior`
   - `anterior_sin_nota_aprobada`
   - `nota_nueva_sin_aprobar`
   - `nota_fuera_de_escala`
   - `sin_fecha`
4. **Tools** (`monitoreo/herramientas.py`):
   - `leer_informe(doc_id)`: el `documento.md` de `ingesta.carpeta(doc_id, informe.config_hash)`, solo para los 3
     `doc_id` del estado. Cualquier otro da un error;
   - `consultar_historial()`: notas y métricas aprobadas de esos informes, con página y cita;
   - `cargar_skill(nombre)`: el cuerpo de un `SKILL.md` del agente.
5. **Skills:**
   - `analizar_causas`: cómo comparar el informe nuevo con los previos y proponer causas con `doc_id`, página y
     cita literal;
   - `redactar_alerta`: cómo escribir el resumen usando solo cifras de las citas o de los datos aprobados.

   El prompt de sistema va versionado en `prompt_sistema.md`.
6. **Control** (`monitoreo/control.py`). Por cada causa:
   - el `doc_id` es uno de los 3;
   - la página existe;
   - la cita está literal en el texto de esa página (con espacios normalizados);
   - cada cifra del resumen está en una cita aceptada o en los datos aprobados.

   Los errores concretos vuelven al analista **una vez**. Lo que sigue fallando se descarta y queda en el JSON con
   su error.

   *Sumado en la revisión independiente:*
   - la cita tiene que tener al menos 4 palabras después de normalizarla. Antes, una cita de solo `_` o `#` quedaba
     vacía y pasaba en cualquier página;
   - una cifra tiene que figurar entera en la fuente, no como subcadena;
   - las fuentes de cifras no incluyen el CUIT, el `doc_id` ni la fecha entera de publicación;
   - las descartadas de todas las rondas quedan en el JSON, con su ronda;
   - una causa repetida se acepta una vez;
   - la entrega pide al menos una causa;
   - los eventos `llm` se escriben al llegar cada respuesta;
   - el costo cobra también la escritura en caché.
7. **Grafo** (`monitoreo/grafo.py`):

   ```
   validar_entrada → detectar → (sin alerta → exportar)
                              → analista (ReAct) → controlar_citas → (reintento → analista) → exportar
   ```

   - El tope de pasos del ReAct y de reintentos va en `config/sistema/agentes/monitoreo.yaml`.
   - La salida del analista pasa por un esquema Pydantic estricto: `AnalisisDowngrade`, con `causas[]`
     (`enunciado`, `doc_id`, `pagina` y `cita`) y `resumen`.
8. **Salida** (`monitoreo/salida.py`): el JSON trae estos campos:
   - `alerta`, `motivo` y su detalle;
   - el informe nuevo y el anterior, con fecha, nota, página y cita de cada nota, y los notches;
   - `causas` aceptadas y `causas_descartadas` con su error;
   - `resumen`;
   - `motivo_sin_causas: "control_fallido"` si ninguna causa pasó;
   - modelo, versiones del prompt y de las skills usadas, tokens y costo.
9. **Trazas** (`monitoreo/trazas.py`):
   - `mlflow.langchain.autolog()` y un run por ejecución en el experimento `monitoreo`, en `artifacts/mlflow/`
     (base `mlflow.db` y carpeta `artefactos/`), con la telemetría de MLflow apagada;
   - **parámetros:** `doc_id`, proveedor, modelo, temperatura, seed y versiones;
   - **métricas:** `alerta`, `notches`, causas propuestas, aceptadas y descartadas, reintentos, pasos, tokens,
     costo y latencia;
   - **artefacto:** el JSON.

   Además se escribe `runs/<run_id>/eventos.jsonl` y `resumen.json` con `registro.Corrida`, sin texto del informe.
10. **CLI:** `oversaight monitorear --doc <doc_id>`.
11. **Documentación:**
    - `ARCHITECTURE.md`: filas y recorrido del monitoreo;
    - `SPECS.md`: «Monitoreo (MVP)»;
    - `DISTANCIA.md`: fila de Alertas;
    - `AGENTS.md`: el comando, que corre la persona porque es pago, en lugar de texto existente;
    - avisos en D01b, D08, D11 y D12;
    - «Abierto» de `docs/memoria.md`: ground truth de monitoreo, persistencia de alertas en la base, recálculo por
      carga en orden inverso y más disparadores.

## Criterios de aceptación

1. Una baja de 2 notches en la nota `issuer_long_term` respecto del anterior de la misma calificadora da
   `downgrade` con `notches = 2`. Una suba o la misma nota dan `alerta: false` con `suba` o `sin_cambio`.
2. Cada motivo de `alerta: false` sale en su caso, con su detalle:
   - sin anterior;
   - anterior sin nota aprobada;
   - nota nueva pendiente;
   - nota fuera de escala;
   - sin fecha.
3. Ni un informe de otra calificadora ni uno publicado en la fecha del nuevo o después se usan como anterior ni
   como previo.
4. Una nota pendiente no dispara una alerta. El `documento.md` de un informe previo pendiente sí llega al analista.
5. `monitorear` rechaza un `doc_id` con `split = holdout`, antes de leer la base o el artefacto.
6. `leer_informe` con un `doc_id` que no es uno de los 3 devuelve un error y no lee el archivo.
7. Control: se rechaza una causa con la cita en otra página, con una cita inventada, con un `doc_id` ajeno o con
   menos de 4 palabras (una cita de solo marcas de Markdown incluida), y un resumen con una cifra que no está
   entera en las citas aceptadas ni en los datos aprobados (el CUIT, el `doc_id` y la fecha entera no cuentan como
   fuente). El error vuelve al analista una vez y después la causa queda descartada; las descartadas de todas las
   rondas quedan en el JSON, y una causa repetida se acepta una sola vez.
8. Sin downgrade, el LLM no se llama.
9. `cargar_skill` lee solo skills de `backend/src/oversaight/monitoreo/skills/`, y el JSON registra cuáles se
   usaron y su versión.
10. Solo `llm.py` importa `langchain_openai` u `openai` (`test_repo_rules.py`).
11. Funcionamiento: sobre la fixture (3 informes de un emisor ficticio con un downgrade) y un LLM falso, el comando
    deja el JSON con causas aceptadas, `eventos.jsonl` sin texto del informe y un run de MLflow con los parámetros
    y métricas del cambio 9, en una carpeta temporal.
12. *Sumado en la revisión independiente:* el grafo no se cae ni pasa el tope. Una tool call con JSON inválido
    recibe un error, sin quedar sin respuesta. Si en un mensaje hay una entrega inválida y una válida, se controla
    la válida. Los reintentos respetan `max_pasos`. Un informe sin `documento.md` da un error al analista y queda
    anotado en el evento `analisis`.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la fuga temporal, el holdout,
las citas y que el LLM no decida si hay alerta.

La persona corre, porque tiene costo:
1. El agente le deja una consulta de solo lectura (desde una carpeta temporal, no entra al repo) que lista informes
   `dev` con una baja de la nota `issuer_long_term`.
2. Corre 2 o 3 de esos informes:
   ```powershell
   uv run oversaight monitorear --doc <doc_id>
   uv run mlflow ui --backend-store-uri sqlite:///artifacts/mlflow/mlflow.db
   ```
3. Se revisan juntos el JSON y la traza.

## Fuera de alcance

- Otros disparadores: perspectiva, Rating Watch, retiro, umbrales y variación de ratios, y reexpresión (D12).
- Persistir las alertas en la base y recalcularlas cuando se carga un informe en orden inverso.
- Ground truth y evaluación del monitoreo (casos alertados y no alertados, con causas).
- Integrar el monitoreo en `extraer` o en el orquestador (D08).
