# D03 · Router

- **Archivos:** `backend/src/oversaight/router.py`, los umbrales por modo en `config/`, tests unitarios y de
  funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D02 (incidencias, señales y puntaje).
- **Va después de:** 07-D02.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07a (2026-11-26):* hoy `base/escribir.py` reparte sin router: lo que no tiene `revision.estado = pendiente`, de un informe aprobado, va al registro final (`hecho`, `nota`, `factor`) y lo demás a `pendiente`. El router reemplaza ese criterio en ese módulo. Guardar sus decisiones pide una migración nueva.

*Aviso de la revisión de confianza (2026-11-27, revisado el 2026-11-30):* ajustes a tratar en la revisión
previa.
- **Motivo de llegada a revisión:** aparte del motivo del criterio 6 (qué incidencia o qué puntaje), el router
  produce el motivo que D05 guarda: por duda del router, por auditoría al azar de lo aprobado, por la muestra de los `null` o porque el LLM agotó sus intentos.
  Las decisiones de una persona solo sirven para medir el error si esos orígenes no se mezclan en las cuentas.
- **La decisión 3 (auditoría por muestreo) suma dos poblaciones:** una muestra al azar de los `null` (también los
  que D01b marque `null_confirmado`), para medir cuántos datos existían y se perdieron, y lo que D01b marque
  `llm_agotado`, que va siempre a revisión. Conviene que la auditoría sea al azar y a ciegas (quien revisa no
  sabe que el dato fue aprobado solo; lo decide D05, decisión 8). Hay que decidir el porcentaje de cada muestra.
- **El router del cambio 1 no recibe `null`:** su entrada son datos con incidencias, señales y puntaje (cambio 1), y un
  `null` no tiene fila en la base. Cómo llegan se define junto con D05.

## Objetivo

Decidir por código, para cada dato, si se **aprueba**, va a **revisión** o se **bloquea**. La decisión sale del
puntaje de D02, de las incidencias que bloquean y del modo:

| Modo | Qué se aprueba solo | Para qué |
|---|---|---|
| `calibration` | Nada | Medir el acuerdo entre sistema y persona |
| `supervised` | Solo lo que cumple reglas inequívocas | Ampliar la autonomía por calificadora y tipo de dato |
| `autonomous` | Lo que no tiene incidencias o tiene solo advertencias de bajo riesgo y supera el umbral | Operación normal, con auditoría por muestreo |

Lo que sale del respaldo LLM (D01b) va a revisión en cualquier modo. Los factores (D04) siguen lo que decidió D04.
El LLM nunca decide.

*Aviso de D01 (2026-11-26):* un dato de regla con una incidencia (le falta el cierre, la escala, el instrumento…)
llega con `revision.estado = "pendiente"` y el motivo en `revision.senales`; uno con solo la convención del perfil
llega `automatico`, con la señal `periodo_por_convencion` a la vista. Hay que decidir qué hace cada modo con los
dos. La persona decidió que lo pendiente espera en staging (D05) y la base guarda solo lo aprobado.

Resultado esperado a primera vista: en `autonomous`, un dato de regla con puntaje alto y sin incidencias se aprueba;
uno del respaldo LLM va a revisión; uno con una cita que no está en el documento se bloquea.

## Revisión previa

Sección del diseño: 5.3. Qué consultar en experimentos: `router.py` y `validation.py`.

Incongruencias de partida:
1. **`calibration` en experimentos no manda todo a revisión.** Los códigos que bloquean se evalúan antes que el modo.
   ¿Se conserva así (lo que bloquea se bloquea en cualquier modo) o `calibration` manda también eso a revisión?
2. **Incidencias de informe.** En experimentos, las incidencias de nivel informe (`report.*`) y `core_metric_missing`
   no se asocian a ningún dato y el router las ignora. ¿Qué hace el sistema con ellas?
3. **`supervised`:** el documento de diseño dice «reglas inequívocas». Hay que escribir cuáles son.

Decisiones de la persona:
1. Umbral de puntaje por modo.
2. Lista de incidencias que bloquean y lista de advertencias de bajo riesgo. Se parte de experimentos:
   `quote_wrong_page` va a revisión y `quote_not_found` bloquea.
3. **Auditoría por muestreo** en `autonomous` (diseño 5.3): ¿se construye acá, en D05, o queda fuera de alcance?
4. **Medición opcional (EXP-006):** sus métricas son, de lo aprobado, cuánto está mal, y de lo que está mal, cuánto
   fue a revisión. Punto de partida, en EXP-003 con el agente y Docling:
   - de 7.847 métricas aprobadas con celda en el ground truth, 298 estaban mal (3,8%);
   - de las 323 incorrectas, 25 fueron a revisión.

   Medirlo pide el ground truth o decisiones humanas.

## Cambios

1. Una función de ruteo por dato que recibe incidencias, señales, puntaje, método y modo, y devuelve la decisión y
   el motivo.
2. Umbrales y listas de códigos en configuración, no en el código.
3. Ruteo de un informe completo: cada dato con su decisión y su motivo, y las incidencias de informe según lo
   decidido.

## Criterios de aceptación

1. **Bloqueo:** una incidencia que bloquea bloquea el dato en los tres modos, o según lo decidido para
   `calibration`.
2. **`calibration`:** no aprueba nada.
3. **Respaldo LLM:** un valor que viene del respaldo (D01b) nunca se aprueba solo, en ningún modo. Un factor (D04)
   sigue lo decidido en D04.
4. **`supervised`:** un dato que cumple las reglas inequívocas decididas se aprueba, y uno que no las cumple va a
   revisión.
5. **`autonomous`:**
   - aprueba un dato sin incidencias y con puntaje por encima del umbral;
   - manda a revisión uno por debajo.
6. Cada decisión lleva su motivo legible: qué incidencia o qué puntaje la causó.
7. Funcionamiento: extracción, señales y router sobre la fixture, con la cantidad por decisión en el log de la
   corrida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que ninguna rama apruebe por
defecto un dato que no cumple.

## Fuera de alcance

- Guardar decisiones en la base (D07) y staging (D05).
- La revisión humana (D06).
