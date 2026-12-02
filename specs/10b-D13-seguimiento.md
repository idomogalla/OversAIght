# D13 · Seguimiento de la calidad en el tiempo

- **Archivos** (se confirman en la revisión previa): `backend/src/oversaight/evaluacion/` (guardar cada resultado
  de `evaluar` y compararlo con una corrida de referencia), una migración nueva si el historial vive en la base,
  `backend/src/oversaight/revision/` (lecturas sobre `decision`), una página nueva en `frontend/paginas/`, tests
  unitarios y de funcionamiento, `ARCHITECTURE.md`, `SPECS.md` y `DISTANCIA.md`.
- **Depende de:**
  - D02 (señales de confianza en `pendiente` y en `decision.senales_vistas`, etiquetas de `evaluar` y la tabla
    «¿Las señales sirven?»);
  - D03 (modo de cada grupo y motivo de llegada en `decision`) y D03b (indicadores sin etiquetas y bajadas a
    `calibration`);
  - D07 (historia de lo que cambia al reprocesar, también en el registro final);
  - D05 (auditoría a ciegas y filas `null` en `pendiente`; las decisiones de revisor `calculadora`, con `motivo`
    NULL, no son etiquetas humanas y no se cuentan) y D05b (`ronda = 2` no entra a las cuentas por motivo; su
    acuerdo se puede seguir en el tiempo acá);
  - D06 (tabla `decision` y la interfaz web).
- **Va después de:** 09b-D07e.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`).

*Origen (2026-12-01, revisión previa de D02):* a la persona le preguntaron si, con el LLM, se calcularon métricas
nuevas. Las hay, pero cada `evaluar` pisa su reporte, y nada compara una corrida con la anterior ni muestra cómo
evoluciona el sistema. El ground truth tampoco es solo el de las planillas: se construye en la base con cada
revisión (`decision`, solo de alta, con `snapshot_extraido` y `senales_vistas`). Esta spec junta las dos fuentes
en una vista a lo largo del tiempo.

*Desarrollo y producción (decisión de la persona, 2026-12-01):* el ground truth de las planillas sirve solo
mientras se desarrolla. El historial de `evaluar` es la alarma de desarrollo: mide un cambio antes de subirlo. En
producción, las alarmas verdaderas son los indicadores sin etiquetas (D03b) y la auditoría al azar y a ciegas (D03,
D03b y D05). La métrica estrella y la tabla desde `decision` son de producción, y la página las separa de las de
desarrollo. Al cerrar, esta spec actualiza `docs/metricas.md` (lo crea D02).

## Objetivo

Ver cómo evoluciona la calidad del sistema y darse cuenta a tiempo de que algo empieza a fallar: el prompt, el
modelo, una regla o un cambio en los PDF.

- **Métrica estrella: quién cerró cada dato.** Por período y por grupo (calificadora × tipo de dato × origen del
  pedido): qué parte cerraron las reglas solas, qué parte el LLM con su grupo en `autonomous` y qué parte una
  persona, y cuánto se corrigió en cada uno. En un buen sistema, la persona revisa poco y nada. Ejemplo de lo que
  tiene que verse: «noviembre: reglas 70 %, LLM 5 %, persona 25 % · marzo: reglas 72 %, LLM 20 %, persona 8 %,
  con el error auditado ≤ 2 %».
- **Historial de `evaluar`** (alarma con planillas): cada resultado queda guardado, sin pisar el anterior, con su
  corrida, su fecha y la versión (modelo, prompt, hash de los perfiles). Una comparación contra una corrida de
  referencia marca qué variable o grupo bajó. Ejemplo: «con el prompt 5, el EBITDA de Moody's pasó de 90 % a 70 %
  de precisión».
- **«¿Las señales sirven?» desde `decision`** (alarma con personas): la tabla de D02, calculada con las
  decisiones humanas además de las planillas, **separada por motivo**. Lo auditado al azar mide el error de lo
  aprobado solo; lo que llegó por duda no sirve para eso (sesgo de selección).
- **Página en Streamlit** con las tres cosas y los indicadores sin etiquetas de D03b (los `null`, los candidatos,
  las lecturas no unánimes) a lo largo del tiempo.

Resultado esperado a primera vista: en la página se ve, por mes, cuánto cerró cada uno y cuánto se corrigió, y al
elegir dos corridas de `evaluar`, qué variables subieron o bajaron.

## Revisión previa

Sección del diseño: 5.4 (la cita D03). Confirmar en la revisión previa si hay otra sobre evaluación continua.

Incongruencias de partida:
1. **El historial de `evaluar` hoy está en `runs/`,** que es local y no llega al servidor. ¿El historial vive en
   la base (tabla nueva) o en archivos que se copian?
2. **Holdout y `test`:** `evaluar` sobre `test` solo puede mostrar «el número» (`AGENTS.md`), y el holdout no se
   mide. El historial de evaluación muestra `test` en agregado y excluye el holdout.
3. **Datos de operación:** desde D0l, producción ve todos los informes. «Quién cerró cada dato» y la auditoría
   usan las decisiones de esa base. En una copia de desarrollo, las consultas ocultan los 39 informes reservados.

Decisiones de la persona:
1. Dónde vive el historial de `evaluar` (incongruencia 1).
2. Cuál es la corrida de referencia: la última aprobada por la persona, una fija en configuración o la anterior.
3. Cuánto tiene que bajar una métrica para marcarla (por ejemplo, 5 puntos con un mínimo de datos).
4. El período de agregación de la métrica estrella (semana, mes o tanda de `extraer`).

## Cambios

Se escriben en la revisión previa de esta spec, con las decisiones respondidas.

## Criterios de aceptación

Se escriben en la revisión previa de esta spec. Como mínimo:
1. Dos `evaluar` sobre corridas distintas quedan guardados, y la comparación marca la variable que bajó.
2. La métrica estrella reparte cada dato cerrado entre reglas, LLM y persona, con las correcciones de cada uno.
3. La tabla desde `decision` separa por motivo y no mezcla la duda del router con la auditoría al azar.
4. El historial de evaluación muestra `test` en agregado y excluye el holdout. Los indicadores operativos
   respetan la visibilidad del entorno.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en el holdout y en que ninguna
cuenta mezcle los motivos.

## Fuera de alcance

- Calcular las señales (D02), el gate (D03) y los indicadores por grupo (D03b), y guardar la historia de la base (D07).
- Un modelo entrenado sobre las señales (`docs/abierto.md`).
