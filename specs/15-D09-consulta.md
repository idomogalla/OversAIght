# D09 · Capa de consulta

- **Archivos:**
  - `backend/src/oversaight/consulta/`: router, SQL validado, agente con historial y RAG;
  - `cli.py` (subcomando de consulta);
  - tests unitarios y de funcionamiento con un LLM falso;
  - `ARCHITECTURE.md`, `SPECS.md` y `AGENTS.md`.
- **Depende de:** D07 (base y fragmentos), D11 (historial), D10 (ratios), D08 (herramientas).
- **Va después de:** 14-D08.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`).

*Aviso de D07a (2026-11-26):* la base es SQLite (no PostgreSQL). La conexión de solo lectura es `base.lectura()` (`mode=ro` + `query_only`), y la búsqueda léxica es FTS5 (`base.leer.buscar`, sobre `fragmento_fts`, solo en informes de `v_informe_vigente`).

*Aviso de D07 (2026-12-02): los embeddings y la búsqueda híbrida pasaron a esta spec.* La persona decidió que no
hacen falta para el MVP y que solo los usa la consulta. Antes de sumarlos, medir si FTS5 alcanza para las preguntas
abiertas. Si no alcanza:
- un embedding por fragmento en sqlite-vec (verificar la versión vigente y su carga en Windows, macOS y Linux);
- `leer.buscar` combina FTS5 y el vector con Reciprocal Rank Fusion (RRF), con los filtros que ya tiene;
- decidir el modelo: local, en la imagen, o por API, que rompe la regla de que producción corre sin red;
- en los tests, un embedder falso determinístico.

*Aviso de D0j (2026-11-29):* las alertas del monitoreo se leen de `v_alerta` y sus causas, de `monitoreo_causa`, con las lecturas de `base.leer` (spec 03l).

*Aviso de D10 (2026-12-01):* la base tiene hechos calculados por D10 (`origen = 'derived'`, con la evidencia de
sus operandos) donde el informe no publica el ratio. Al separar «hechos publicados» de «cálculos», se distinguen
por `origen`.

## Objetivo

Responder preguntas sobre emisores con un router que elige el camino:

| Tipo de pregunta | Camino | Regla |
|---|---|---|
| Valores exactos (nota vigente, EBITDA de un período) | SQL de solo lectura | Consulta validada: solo `SELECT`, tablas en lista blanca y `LIMIT` obligatorio |
| Comparación o evolución | Agente con historial (D11) y calculadora (D10) | El cálculo es Python; el LLM no reescribe cifras |
| Pregunta abierta | RAG sobre los fragmentos | Se filtra por emisor y fecha de corte antes de buscar |

Reglas comunes:
- un emisor o un período que no está en la base se rechaza antes de llamar al LLM;
- si falta un dato, la respuesta lo dice (`MISSING_DATA`) y no lo completa;
- se responde solo con datos aprobados, y si hay pendientes se avisa;
- cada cifra de la respuesta tiene que estar en el dato o en la página citada;
- la respuesta separa hechos publicados, cálculos, interpretación y advertencias, cada uno con su evidencia. No es
  consejo de inversión.

Resultado esperado a primera vista:
- «¿qué nota tiene X?» sale por SQL con la cita;
- «¿cómo evolucionó el apalancamiento de X?» sale por el agente con cifras calculadas;
- una pregunta sobre un emisor que no existe se rechaza sin llamar al LLM.

## Revisión previa

Sección del diseño: 9. Decisiones de la persona:
1. **Interfaz.** ¿Subcomando de la CLI o API? Hoy `SPECS.md` deja fuera la web y la API.
2. **Cómo se reconoce el emisor sin LLM:** por argumento (`--emisor`) o con una búsqueda determinística contra los
   nombres y CUIT de la base.
3. **Lista blanca** de tablas y columnas para el SQL generado.
4. **Ranking:** ¿cómo se ordena el resultado de la búsqueda híbrida (RRF en SQL), y con qué tamaño?
5. **Riesgo:** recuperar la página correcta de un período equivocado. Se filtra por emisor y período antes de buscar.
6. **Medición opcional:** un conjunto de preguntas propio, separado en directas, calculadas e inferidas, como en
   FinanceBench (un benchmark público de preguntas sobre informes financieros de empresas de Estados Unidos).

## Cambios

1. Router por tipo de pregunta, determinístico donde se pueda.
2. Validador de SQL: solo `SELECT`, lista blanca, `LIMIT` obligatorio y conexión de solo lectura.
3. Camino del agente con historial y calculadora.
4. RAG filtrado por emisor y fecha de corte, con búsqueda híbrida.
5. Control de la salida: cada cifra está en un dato o en una página citada.

## Criterios de aceptación

1. El validador rechaza un `UPDATE`, un `DELETE`, una tabla fuera de la lista blanca y una consulta sin `LIMIT`.
   Acepta un `SELECT` válido.
2. Un emisor inexistente se rechaza sin llamar al LLM. Lo comprueba un LLM falso que falla si lo llaman.
3. Si falta un dato, la respuesta es `MISSING_DATA`, sin valor inventado.
4. El RAG no devuelve fragmentos de otro emisor ni de fechas posteriores al corte.
5. Una respuesta con una cifra que no está en los datos citados no pasa el control.
6. Con datos pendientes del emisor, la respuesta lo avisa.
7. Funcionamiento: una pregunta de cada tipo sobre la fixture en la base.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la inyección de SQL, la fuga
temporal y las cifras reescritas.

## Fuera de alcance

- Interfaz web.
- Consejo de inversión.
- Predecir calificaciones.
