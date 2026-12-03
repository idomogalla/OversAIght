# D13 · Seguimiento de la calidad en el tiempo

- **Archivos** (se confirman en la revisión previa): `backend/src/oversaight/evaluacion/` (guardar cada resultado
  de `evaluar` y compararlo con una corrida de referencia), una migración nueva si el historial vive en la base,
  `backend/src/oversaight/revision/` (lecturas de versiones `revision`), una página nueva en `frontend/paginas/`, tests
  unitarios y de funcionamiento, `ARCHITECTURE.md`, `SPECS.md` y `DISTANCIA.md`.
- **Depende de:**
  - D02 (señales y etiquetas de `evaluar`), D03 (motivo del ruteo), D05 (bandeja) y D06 (interfaz web);
  - D07 y D07e (versiones por dato, revisión con autor y recálculo de derivados).
- **Va después de:** 09e-D0q.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*D07.* La unidad de seguimiento es el UUID dentro de una extracción. Reextraer crea UUID nuevos. El LLM propone y el router deriva a revisión. La autonomía por grupo, la vigilancia y la re-auditoría están desactivadas.

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`).

*Origen (2026-12-01, revisión previa de D02):* a la persona le preguntaron si, con el LLM, se calcularon métricas
nuevas. Las hay, pero cada `evaluar` pisa su reporte, y nada compara una corrida con la anterior ni muestra cómo
evoluciona el sistema. El ground truth tampoco es solo el de las planillas: se construye en la base con cada
revisión. Las versiones `ruteo` y `revision` conservan las señales, el valor que vio la persona y su decisión.
Esta spec junta las dos fuentes en una vista a lo largo del tiempo.

*Desarrollo y producción (decisión de la persona, 2026-12-01):* el ground truth de las planillas sirve solo
mientras se desarrolla. El historial de `evaluar` es la alarma de desarrollo: mide un cambio antes de subirlo. En
producción se sigue el resultado de la revisión humana. La página separa ambos orígenes. Si se reactiva la
autonomía, habrá que incorporar la vigilancia y las auditorías previstas por D03b y D05b. Al cerrar esta spec
se actualiza `docs/metricas.md`.

## Objetivo

Ver cómo evoluciona la calidad del sistema y darse cuenta a tiempo de que algo empieza a fallar: el prompt, el
modelo, una regla o un cambio en los PDF.

- **Métrica estrella: quién cerró cada dato.** Por período, calificadora, tipo de dato y origen del pedido,
  mostrar cuántos datos aprobaron las reglas y cuántos cerró una persona. Entre los revisados, distinguir los que
  tuvieron intervención del LLM y contar cuántos se corrigieron. Para los cierres cuentan los UUID en estado
  `aprobado` o `revisado`. Un retiro o una suspensión por discrepancia queda en la historia. Los recálculos de
  la calculadora tienen etapa `calculo` y se excluyen de las decisiones humanas.
- **Historial de `evaluar`** (alarma con planillas): cada resultado queda guardado, sin pisar el anterior, con su
  corrida, su fecha y la versión (modelo, prompt, hash de los perfiles). Una comparación contra una corrida de
  referencia marca qué variable o grupo bajó. Ejemplo: «con el prompt 5, el EBITDA de Moody's pasó de 90 % a 70 %
  de precisión».
- **«¿Las señales sirven?» con revisiones humanas.** Comparar las señales del ruteo previo con la decisión de la persona sobre el mismo UUID.
  La ficha admite varias versiones `revision` por UUID. Al definir el indicador, distinguir una nueva revisión
  de una nueva lectura del extractor. Desglosar las correcciones por motivo de llegada a la bandeja. Con el muestreo
  desactivado, el error de los datos aprobados automáticamente queda sin estimación.
- **Página en Streamlit** con esos resultados y el historial de `evaluar`. En la revisión previa se determinará
  cuáles de los indicadores de D03b se pueden reconstruir con las corridas disponibles.

Resultado esperado a primera vista: en la página se ve, por mes, cuánto cerró cada uno y cuánto se corrigió, y al
elegir dos corridas de `evaluar`, qué variables subieron o bajaron.

## Revisión previa

Sección del diseño: 5.4 (la cita D03). Confirmar en la revisión previa si hay otra sobre evaluación continua.

Incongruencias de partida:
1. **El historial de `evaluar` hoy está en `runs/`,** que es local y no llega al servidor. ¿El historial vive en
   la base (tabla nueva) o en archivos que se copian?
2. **Holdout y `test`:** `evaluar` sobre `test` solo puede mostrar «el número» (`AGENTS.md`), y el holdout no se
   mide. El historial de evaluación muestra `test` en agregado y excluye el holdout.
3. **Datos de operación:** las consultas de la página usan la base de la sesión. Producción ve todos los
   informes. Testing y Local respetan la visibilidad de desarrollo del catálogo.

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
2. La métrica estrella separa cierres por reglas y por revisión humana, e identifica la intervención del LLM.
3. La tabla de señales usa el ruteo anterior a la revisión del mismo dato y separa los resultados por motivo.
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
