# D01b · Respaldo LLM acotado: los campos que las reglas dejaron `null`

- **Archivos** (paquete `backend/src/oversaight/`):
  - `llm.py`: el único módulo que importa el SDK del proveedor;
  - `extraccion/respaldo_llm.py`;
  - el prompt versionado;
  - `config/sistema/precios.yaml` si hace falta (copia de `config/experimentos/precios.yaml`, que no se edita);
  - `pyproject.toml` (SDK con cota);
  - tests unitarios y de funcionamiento con un LLM falso;
  - `ARCHITECTURE.md`, `SPECS.md`.
- **Depende de:** D01 (lista de `null` con su fragmento), D0b (registro de corrida).
- **Va después de:** 03f-D0e.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07b (2026-11-26):* la persona decidió que la revisión con LLM no se limite a la extracción determinística:
también revisa la clasificación del texto. Cada fragmento de la tabla `fragmento` trae una `categoria` de sección
(`config/sistema/secciones.yaml`; tabla y regla de asignación en `SPECS.md`, «Categorías de sección»), y lo que
ninguna regla reconoce queda en `otra` (2,1 % del texto de FIX y 0,8 % del de Moody's). Hay que decidir qué revisa el
LLM (los fragmentos en `otra`, títulos dudosos), cómo queda registrada su propuesta y cuándo pasa a una persona, de modo
que las revisiones queden completas o lleguen a un humano.

*Aviso de D07c (2026-11-26):* cada fragmento trae además `seccion_padre` (dos niveles de títulos, de la tipografía del
PDF) y `rotulo` (el rótulo en negrita que lo abre, también en `texto`), y el `documento.md` de cada artefacto marca
secciones con `##`, subsecciones con `###` y rótulos en negrita: es mejor contexto para el LLM que el texto plano. Con
la herencia de la categoría, `otra` bajó a 0,23 % del texto de FIX y 0,73 % del de Moody's.

*Aviso de D07d (2026-11-26):* la caja de la portada de Moody's (la tabla de notas, que ya leen las reglas, con su nota
«(*)», contactos y servicio al cliente) ya no cuenta como texto: queda en `administrativo`, que `buscar` saltea, en
los dos formatos de portada. El texto anterior al primer título toma la categoría `sin_titulo` de su calificadora
(`fundamentos` en FIX). `otra` queda en 0,16 % del texto de FIX y 0,57 % del de Moody's, sobre todo fideicomisos
(`SPECS.md`, «Texto narrativo»).

*Aviso de D0e (2026-11-27):* va antes de esta spec el benchmark del extractor (`03f-D0e`): `oversaight evaluar --run
<run_id>` mide las reglas contra el ground truth de los 126 informes (recall, precisión y F1 por variable, costos y
partición `dev`/`test`). La medición opcional EXP-004b (decisión 7) se hace con ese comando, y los tokens, el costo
y la latencia que escribe `llm.py` en el registro de la corrida (criterio 6) son los que el reporte suma.

*Aviso de cierre de D0e (2026-11-29):* la línea de base está en la fila de 03f de `specs/CHANGELOG.md`. `evaluar` cuenta la acción `not_stated` como `null` (faltante): las reglas aciertan la acción cuando la leen (85,7 %) pero la encuentran en el 6,5 % de las notas emparejadas, así que el respaldo se mide por cuánto sube ese recall. Lo `pendiente` no acierta nunca porque le falta justo la clave (cierre, meses, tipo o escala) que el evaluador exige: completarla es lo que lo vuelve puntuable. El evento `llm` del monitoreo todavía escribe `entrada`/`salida` (ver «Abierto» en `docs/memoria.md`): esta spec usa los campos que lee `evaluar`.

*Aviso de D07a (2026-11-26):* ya existe la base SQLite (`backend/src/oversaight/base/`). `extraer` escribe cada informe en ella, y todo dato con `revision.estado = pendiente` (o de un informe pendiente) va a la tabla de staging `pendiente`, no al registro final. Lo que complete el LLM (siempre `pendiente`) entra ahí solo si pasa por `base.escribir.informe`. La decisión 5 queda respondida por esa tabla.

*Aviso de D0h (2026-11-28):* `llm.py` ya existe y lo creó el monitoreo, con LangChain (`ChatOpenAI` de `langchain-openai`) y no con el SDK de OpenAI directo. Arma el modelo de un agente desde `config/sistema/agentes/<nombre>.yaml` y calcula tokens y costo con `config/sistema/precios.yaml`, que también ya existe. Esta spec construye sobre ese módulo. La regla de imports ahora cubre `openai` y `langchain_openai`.

*Aviso de D01c (2026-11-28):* una nota de emisor leída de una frase «a X desde Y» queda `pendiente` con la señal `nota_con_desde`, y dos notas de emisor distintas del mismo tipo y alcance van las dos a `pendiente` con `clave_repetida`. Esta spec decide cómo las revisa el LLM: cuál es la vigente, cuál la anterior y qué acción hubo, con la cita. Lo que proponga sigue pendiente.

*Aviso de la revisión del monitoreo (2026-11-29):* tema a tratar en esta spec. El monitoreo ve solo notas
vigentes, así que una baja escrita «bajó a BBB(arg) desde A(arg)» en un informe sin tabla queda pendiente por
`nota_con_desde`, y `monitorear` responde `nota_nueva_sin_aprobar`: no se alerta. Esa baja entra al monitoreo
cuando esta spec la proponga y una persona la valide; la detección no lee notas pendientes. Además, `llm.uso`
ya devuelve `tokens_entrada`, `tokens_salida`, `tokens_cache` y `tokens_cache_escrita` (`null` sin datos de uso),
y el evento `llm` del monitoreo guarda `costo_usd` como número: el formato que suma `evaluar`.

*Aviso de la revisión de confianza (2026-11-27, revisado el 2026-11-30):* ajustes a tratar en la revisión
previa.
- **Decidido por la persona (2026-11-27):**
  - al LLM van los `null` **y los datos que las reglas resolvieron con una incidencia** (`monto_sin_escala`,
    `periodo_sin_cierre`, `nota_con_desde`, `clave_repetida`…). Los avisos de D01 y D01c ya van en esa dirección,
    pero el texto del Objetivo y del criterio 1 sigue diciendo «solo los `null`»: se corrige al empezar la spec, y
    responde en parte la decisión 2;
  - **lo que agota los reintentos va a una persona.** Choca con los cambios 3 y 4 y con los criterios 4 y 5, donde queda
    `null` y nadie lo mira. Propuesta: sale `null` con una marca en `revision.senales` (nombre a decidir, como
    `llm_agotado`) para que D03 lo mande siempre a revisión. Para que llegue a la cola, ese `null` necesita una
    fila en `pendiente`: hoy los `null` viven solo en `runs/<run_id>/reglas/<doc_id>.json` (lo define D05).
- **A revisar:**
  - **Reintento con el error concreto:** el plan de esta spec deja `null` una cita que no verifica, sin insistir. La
    alternativa es volver a pedir diciéndole al modelo qué falló («la cita no está en el fragmento») y recién
    después dejarlo `null` y marcado. Ya hay un precedente propio: el control del monitoreo devuelve al analista
    las citas que no encontró, hasta `reintentos_control` veces (`backend/src/oversaight/monitoreo/grafo.py`).
  - **Datos con incidencia pedidos a ciegas:** sin mostrarle al LLM lo que leyeron las reglas, para que no confirme
    lo que ve (anclaje), y que Python compare las dos lecturas. La coincidencia sería una señal para D02.
  - **«No está» no es verificable:** una ausencia no tiene cita. Un `null` confirmado por el LLM no cuenta como
    resuelto: sale con su marca (como `null_confirmado`) para que D03 lo meta en la muestra al azar.
  - **Cascada (opcional, decisión 4):** si el modelo barato agota sus intentos, pedirle lo mismo a uno más fuerte
    antes de mandar a una persona. Hoy `ConfigAgente` (`llm.py`) acepta un solo `modelo` y rechaza campos de más:
    la cascada pide un campo nuevo en la configuración del agente.
  - **Confianza verbalizada:** si se decide medirla, el esquema la pide como un campo más, se guarda y no la usa
    nadie (ni el puntaje de D02 ni la pantalla de revisión). Revisar el criterio 2, que lista lo que el LLM no ve.
- **Lo que `llm.py` todavía no tiene** (lo pide el cambio 1): salida estructurada con un esquema, reintentos acotados
  y configurables por límite y por conexión (hoy solo los implícitos de `ChatOpenAI`, sin tope propio ni test), `duracion_ms` y el modelo falso dentro del módulo (hoy el del monitoreo está en
  `backend/tests/monitoreo_falso.py`).

## Objetivo

Completar con un LLM solo los campos del catálogo que D01 dejó `null`, sin que ninguno de esos valores se apruebe
solo.
- **Entrada:** por informe, los campos `null` y el fragmento que D01 ubicó (la tabla o la sección, con su
  `bloque_ref`). Si D01 no ubicó nada, la sección que indica el perfil.
  *Aviso de D01:* los `null` están en `runs/<run_id>/reglas/<doc_id>.json` (`nulos`: `campo` como
  `metrics.ebitda` o `report.issuer_name`, `periodo`, `fragmento`, `bloque_ref`, `pagina`), uno por métrica y por
  tabla ubicada. La persona duda de que esta spec se haga: la lista no depende de ella.
  *Aviso de D01 (2026-11-26):*
  - el contrato del sistema es la versión 0.2: «todo entra». El período se guarda como figura (`period_raw`) y
    cierre, meses, tipo, escala, instrumento y emisor pueden quedar `null`;
  - la entrada suma los valores con `revision.estado = "pendiente"` y el motivo en `revision.senales`
    (`periodo_sin_cierre`, `monto_sin_escala`, `nota_sin_instrumento`…), en `predictions/<doc_id>.json` y en
    `runs/<run_id>/observaciones.csv`;
  - solo FIX y Moody's tienen perfil (UNTREF salió). Un informe de otra calificadora sale con
    `extraction: null` y lista todos los campos como `null`: hay que decidir si se saltea (decisión 2).
- **Salida:**
  - el mismo contrato, con esquema estricto y cita literal obligatoria;
  - `metodo_extraccion = "llm"` y `revision.estado = "pendiente"`, siempre;
  - el sistema avanza, pero esos valores no entran al registro final ni a las series hasta que una persona los
    confirma (D06).
- **Sin evidencia, `null`:** un valor sin evidencia verificable queda `null`. Nunca un placeholder.

Resultado esperado a primera vista: los `null` de un informe con tabla ubicada se completan con valores pendientes,
cada uno con una cita que está literalmente en el fragmento.

## Revisión previa

Sección del diseño: 4.2 y 4.4. Qué consultar en experimentos: `llm.py` (proveedores, reintentos, `UsageTracker`, `ScriptedChatModel`), `prompts.py`,
`baselines/zero_shot.py` y `schema.llm_json_schema`.

Incongruencias que no se repiten:
1. **Placeholder de evidencia.** Cuando falla la llamada o el JSON, `zero_shot.py` escribe una cita
   `"(sin evidencia)"`. En el sistema no existe: un test de reglas de D00 lo impide.
2. **Esquema que ve el LLM.** En experimentos, `llm_json_schema` y los esquemas de herramientas exponen
   `revision`, `metodo_extraccion`, `bloque_ref` y `bbox`. El LLM podría escribirlos. En el sistema el LLM no los
   ve: los llena Python.
3. **Modo JSON.** En experimentos solo hay `response_format={"type": "json_object"}`. Verificar en la documentación
   vigente si el proveedor elegido soporta un esquema estricto (`json_schema`) y cómo se simplifica para los que no.

Decisiones de la persona:
1. **Política única para una cita que no se verifica.** Vale también para D04, y D02 y D03 la toman como dada.
   - Propuesta: el extractor descarta lo que no verifica. El valor queda `null` y el motivo va al log y a
     `revision.senales`.
   - Lo que llega a D02 ya pasó esa verificación. `quote_not_found` en D02 queda como defensa: si aparece, es un
     error del extractor y bloquea.
2. **Qué es un «campo `null`»:**
   - la granularidad: ¿métrica por período (cierre, meses, tipo)?
   - ¿entran los campos de calificación (perspectiva, nota anterior, fecha, emisor)?
   - ¿qué pasa con un informe sin tabla esperada? Propuesta: si el perfil dice que la calificadora no publica
     tabla financiera, no se piden métricas, para no invitar al LLM a inventarlas;
   - ¿y con un informe fuera de alcance (sin perfil: S&P, PRS, Evaluadora, UNTREF)? Propuesta: se saltea, sin
     llamar al LLM;
   - ¿y con un valor que ya entró pendiente (le falta el cierre o la escala)? ¿Se completa solo lo que falta?
3. **Tope de costo por corrida.** ¿Cuánto y qué pasa al alcanzarlo?
4. Proveedor y modelo por defecto (EXP-003 usó `openai/gpt-6-luna` por OpenRouter).
5. **Dónde vive lo pendiente** hasta que existan base (D07) y staging (D05). Propuesta: en la salida de la corrida,
   marcado `pendiente`, para que D05 lo tome. *Aviso de D01:* así quedó en D01 (`predictions/` y
   `observaciones.csv`), y la persona decidió que la base guarda solo lo aprobado y lo pendiente espera en staging.
6. ¿Se prueba ScaleDown como alternativa barata? Es una duda abierta en `docs/memoria.md`.
7. **Medición opcional (EXP-004b):** cuánto recall agrega el respaldo sobre D01 y cuántos de sus valores la persona
   corrige. Si se hace, la corre la persona porque tiene costo.

## Cambios

1. `llm.py`:
   - la clave solo del entorno, sin aparecer en logs ni errores;
   - salida estructurada con el esquema que se pase;
   - reintentos acotados por límite y por conexión;
   - tokens, costo y latencia al registro de corrida, sin el texto del informe, en los campos que suma
     `oversaight evaluar`: `tokens_entrada`, `tokens_salida`, `costo_usd` y `duracion_ms`;
   - un modelo falso con respuestas fijas para los tests.
2. Prompt versionado, con el patrón de pedido del documento de diseño (sección 4.4):
   - solo los ids del catálogo que se piden;
   - cita copiada literal;
   - el número tal como figura;
   - `null` si no hay evidencia clara.
3. `respaldo_llm.py`:
   - arma el pedido con los `null` y su fragmento;
   - valida la respuesta con el contrato;
   - verifica que cada cita esté literalmente en el fragmento: si no está, el valor queda `null` y se registra el
     motivo;
   - Python calcula el valor numérico (`numbers.py`) y completa `metodo_extraccion`, `revision`, `bloque_ref` y
     `bbox`.
4. Si falla la llamada o la respuesta no valida, los campos siguen `null`, el error queda en el registro y la corrida
   sigue con el informe siguiente.

## Criterios de aceptación

1. El pedido al LLM contiene solo los campos `null` y su fragmento. Un campo que D01 resolvió no se pide.
2. El esquema que recibe el LLM no tiene `revision`, `metodo_extraccion`, `bloque_ref` ni `bbox`.
3. **Estado de lo que sale:**
   - todo valor del respaldo sale con `metodo_extraccion="llm"` y `revision.estado="pendiente"`;
   - ningún camino lo deja `automatico`, ni siquiera cuando el LLM falso responde con `revision.estado` en el JSON.
4. Una cita que no está en el fragmento deja el campo `null`, con el motivo en el registro.
5. Una respuesta inválida o una llamada fallida deja los campos `null`, sin placeholder, y la corrida sigue.
6. El registro de corrida tiene modelo, tokens, costo y versión de prompt de cada llamada, y no tiene el texto del
   informe ni la clave.
7. Ante un error de límite o de conexión del modelo falso, `llm.py` reintenta hasta el tope y después falla con un
   error que no contiene la clave.
8. Un informe sin tabla esperada, según su perfil, no genera pedidos de métricas.
9. Funcionamiento: D01 seguida del respaldo, sobre la fixture y con el LLM falso, deja los valores de regla como
   estaban y los del respaldo pendientes.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
La persona corre, porque tiene costo:
```powershell
uv run oversaight <subcomando> --doc <doc_id> --provider <proveedor> --model <modelo>
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la seguridad: salida del LLM
validada antes de usarse, clave fuera de logs y ninguna ruta que apruebe un valor del LLM.

## Fuera de alcance

- Los factores (D04).
- Aprobar valores: es de D03 y D06.
- Persistir en la base (D07).
