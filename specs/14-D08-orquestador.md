# D08 · Agente orquestador

- **Archivos:**
  - `backend/src/oversaight/orquestador.py`;
  - las herramientas tipadas que envuelven D01, D01b, D04, D10, D02, D03, D11 y D12;
  - `cli.py` (el comando de punta a punta);
  - `Dockerfile` (etapa `prod` completa);
  - tests unitarios y de funcionamiento con un LLM falso;
  - `ARCHITECTURE.md`, `SPECS.md`, `README.md` (Docker) y `AGENTS.md` (comando).
- **Depende de:** todas las anteriores.
- **Va después de:** 13-D12.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`). `monitorear --all` (09e) ya recorre lo que falta: el orquestador lo puede sumar a `tareas`.

*Aviso de D07a (2026-11-26):* el paso 7 ya ocurre dentro de `oversaight extraer` (etapa `base`), y `oversaight cargar --run` recarga una corrida. La base es un archivo SQLite local: no hace falta red para alcanzarla.

*Aviso de D0h (2026-11-28):* para el monitoreo, la decisión central ya está tomada: es un grafo de LangGraph híbrido, con la detección y el control en código y un analista ReAct (`backend/src/oversaight/monitoreo/grafo.py`). Las trazas van a MLflow local. Para la extracción, la decisión sigue abierta. El paso 9 (alertas) puede llamar a `monitoreo.recorrido.ejecutar`.

*Aviso de la revisión de confianza (2026-11-27, revisado el 2026-11-30):* se miró si LangGraph o LangChain
facilitan el router o la revisión humana. Ya son dependencia por el monitoreo, así que usarlos acá no suma nada al
`pyproject.toml`, pero tampoco aportan:
- **Router (D03):** una rama de LangGraph es una función Python común, y nada en LangGraph ni en LangChain calcula
  confianza, muestrea o audita.
- **Revisión humana (D06):** su pausa (`interrupt()`) pide un checkpointer, que hoy no se usa, y frena un hilo por
  vez. D06 resolvió la revisión en la interfaz web sobre la tabla `decision`, sin un grafo esperando.

Solo pesan acá si se elige que un LLM orqueste la extracción. En ese caso, conviene el mismo patrón que
`backend/src/oversaight/monitoreo/grafo.py`: las precondiciones y las decisiones quedan en código.

## Objetivo

Procesar un informe ya ingerido de punta a punta, en este orden:
1. D01, reglas;
2. D01b, para lo que quedó `null` o con incidencia (decidido en el aviso de D01b);
3. D04, factores;
4. D10, ratios;
5. D02, validación y señales;
6. D03, router;
7. escribir en la base (D07): hechos, fragmentos y decisiones; y lo pendiente en staging (D05);
8. D11, historial;
9. D12, alertas.

El orquestador puede reintentar una herramienta con el error concreto, pedir otro fragmento o derivar a staging.

Lo que se conserva del agente de EXP-003 (el mejor y el más barato con Docling): herramientas tipadas, validación de
cada envío con devolución del error al modelo y tope de turnos.

Diferencias con ese agente:
- el LLM no extrae las métricas de las tablas: las pide a D01 y solo completa con D01b;
- aprobar o bloquear lo decide D03, en código, nunca el LLM.

Cada paso queda en `eventos.jsonl`: qué herramienta, con qué entrada resumida, cuánto tardó, qué devolvió y dónde se
frenó. La imagen de producción queda completa: ingesta y procesamiento con la CLI del sistema.

Resultado esperado a primera vista: un comando procesa un informe y deja los datos aprobados en la base, lo pendiente
en staging, las alertas y un log que muestra cada paso.

## Revisión previa

Qué consultar en experimentos: `agent.py` (`ExtractionAgent.run`: 8 herramientas, tope de 16 turnos, reintentos de
`finish`) y `pipeline.py`.

Decisión central de la persona:
- Si el orden de las herramientas es fijo, ¿hace falta un LLM que orqueste? La alternativa es un recorrido en código
  donde el LLM solo actúa en los pasos que lo necesitan (D01b, D04 y la redacción de D12) y en los reintentos.
- Se decide con datos: qué decisiones toma realmente el LLM, cuánto cuesta y qué agrega. Las dos opciones dejan la
  misma traza.

Otras:
1. Tope de turnos y de reintentos por herramienta.
2. Qué entrada resumida va al log de cada herramienta, sin texto del informe.
3. **Imagen de producción:** la imagen necesita llegar a la base, según lo que decidió D07, y al proveedor del LLM.
   La regla «sin red» se ajusta solo para esos dos destinos y se documenta.
4. **Medición opcional:** costo y latencia por informe contra EXP-003 (agente con Docling: USD 0,0052 por informe).

## Cambios

1. Herramientas con entrada y salida Pydantic, una por pieza.
2. El orquestador, según la decisión: el LLM con herramientas o el recorrido en código.
3. Comando de punta a punta en la CLI.
4. Etapa `prod` del Dockerfile completa.

## Criterios de aceptación

1. **Precondiciones.** El código impone las precondiciones de cada herramienta: si un LLM falso llama al router
   antes que a la validación, recibe un error concreto y el paso no corre. Con un recorrido en código, el orden
   queda fijo y se prueba que no se salta pasos. El criterio exacto depende de la decisión central.
2. Funcionamiento: el recorrido sobre la fixture deja base, staging, alertas y log coherentes.
3. Un error de una herramienta vuelve al modelo con el mensaje concreto. Al agotar los reintentos, el informe queda
   frenado en esa etapa en `resumen.json` y la corrida sigue con el siguiente.
4. El LLM no puede aprobar ni bloquear: no hay herramienta para eso, y una decisión de aprobar que venga en su
   respuesta se ignora.
5. Al alcanzar el tope de turnos, la corrida se corta y lo deja en el log.
6. La imagen de producción procesa un informe de la fixture sin más red que la base y, si se decidió, el proveedor
   del LLM. En la prueba, el LLM se reemplaza por el falso.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
La persona corre, porque tiene costo y GPU:
```powershell
uv run oversaight <comando de punta a punta> --doc <doc_id>
docker build --target prod -t oversaight .
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la trazabilidad (cada paso en el
log) y en que el LLM no decida aprobaciones.

## Fuera de alcance

La capa de consulta (D09).
