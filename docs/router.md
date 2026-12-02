# Cómo funciona el router de OversAIght

Guía humana para entender qué decide el router con cada dato extraído, cuándo algo se aprueba solo, cuándo va a revisión humana, cómo se habilita (y se apaga) la autonomía y qué comandos se usan.

> Para quién es: lectura humana (operación, análisis y revisión). A diferencia de [`docs/memoria.md`](memoria.md), **no es lectura obligatoria en cada sesión del agente**; solo se actualiza al cerrar una spec que modifique el router o su vigilancia. Para el detalle técnico de señales y métricas de evaluación, ver [`docs/metricas.md`](metricas.md).

---

## 1. Qué es y para qué sirve (en palabras simples)

OversAIght extrae datos de los PDF de dos formas: con **reglas automáticas** (código fijo que lee tablas y textos conocidos) y con un **modelo de lenguaje (LLM)** (que completa huecos o resuelve casos dudosos).

El **router** es el filtro de entrada entre la extracción y la base de datos. Para cada dato, decide si está listo para quedar publicado como vigente o si conviene que primero lo mire una persona.

La idea central tiene dos reglas de seguridad:
1. **El LLM nunca se aprueba a sí mismo.** Quien decide es siempre código determinístico ([`router.py`](../backend/src/oversaight/router.py)), nunca el modelo.
2. **Ante cualquier duda, revisa una persona.** Todo lo que toca el LLM arranca en modo de prueba (*calibración*) y solo puede pasar a aprobarse solo si demuestra en revisiones humanas reales que casi no se equivoca.

```text
Extracción (reglas + LLM)
  → Validaciones y señales de confianza
  → Router (reglas fijas, nunca decide el LLM)
      ├─ Aprobar   → registro final (datos vigentes)
      ├─ Revisar   → bandeja humana (pendiente)
      └─ Bloquear  → bandeja humana (bloqueado por fallo grave)
```

---

## 2. Las tres decisiones posibles

| Decisión | Qué significa en la práctica | Adónde va el dato |
|---|---|---|
| **Aprobar** (`aprobar`) | El dato pasó todas las comprobaciones y no necesita revisión previa. | Registro final de la base (`hecho`, `nota`, `factor`), ya vigente. |
| **Revisar** (`revisar`) | Hay una duda, el dato está en calibración, o salió sorteado para auditoría. | Tabla `pendiente` y bandeja web humana, con su motivo. |
| **Bloquear** (`bloquear`) | Falló una comprobación básica de evidencia (por ejemplo, la cita no existe en el PDF). | Tabla `pendiente` y bandeja web marcado como `bloqueado`; nunca se aprueba solo. |

---

## 3. Cómo decide paso a paso

El router evalúa cada dato en un **orden fijo de preguntas** (en [`router.py`](../backend/src/oversaight/router.py)). Apenas encuentra un problema, frena la aprobación automática:

1. **¿El informe completo tiene un problema de cabecera?**
   Si al informe le falta el CUIT, el CUIT es inválido o la fecha impresa no coincide con la del archivo, **todo el informe** y todos sus datos van a revisión (`informe_pendiente`).
   *(Cuando una persona confirma o corrige la cabecera del informe en la bandeja, los datos limpios pasan solos a vigentes, mientras que los que tenían otros problemas siguen esperando revisión).*
2. **¿Falló una verificación básica de evidencia?**
   Si la página no existe en el PDF, la cita literal no aparece o el número no está en esa página, el dato se **bloquea** (`bloqueado`).
3. **¿Hay dos datos distintos para lo mismo?**
   Si en el informe aparecen valores distintos para la misma métrica o nota (y no se trata simplemente del mismo número con distinto redondeo en dos tablas), van a revisión (`duplicado`).
4. **¿Lo sacaron las reglas automáticas sin advertencias?**
   Si el dato viene de las reglas (o es un ratio calculado a partir de ellas) y no tiene señales de alerta ni campos faltantes, **se aprueba solo**.
5. **¿El dato del LLM quedó incompleto o no reúne las comprobaciones de confianza?**
   Si falta algún campo (por ejemplo, hubo empate en la categoría o polaridad de un factor) o no cumple todas las condiciones estrictas para cerrarse solo (`cerrado_candidato`: cita literal encontrada, número presente, encabezado claro y coincidencia entre lecturas o con las reglas; el detalle está en [`docs/metricas.md`](metricas.md)), va a revisión (`duda_router`).
6. **¿Ese tipo de dato del LLM ya tiene autonomía habilitada?**
   Si ese grupo y su versión siguen en calibración —o tuvieron una baja automática reciente—, aunque el dato haya pasado todas las pruebas va a revisión (`candidato_en_calibracion`). Así se juntan revisiones reales para medir si el sistema acierta.
7. **Sorteo de control continuo (5 %):**
   Incluso cuando un grupo ya es autónomo, el router separa un **5 %** al azar (de forma reproducible, siempre el mismo subconjunto para el mismo informe y dato) y lo manda a revisión (`auditoria_azar`) para vigilar que la calidad no caiga con el tiempo.
8. **Si superó todos los pasos anteriores:**
   El dato **se aprueba solo**.

### ¿Qué pasa cuando el LLM responde que un dato no existe (`null`)?

Cuando se le pidió al LLM buscar un dato que las reglas no encontraron (por ejemplo, una métrica vacía, notas faltantes o factores):

- **Si el LLM no logró dar una respuesta válida** después de reintentar (`llm_agotado`): **siempre va a revisión**, para que una persona busque el dato en el PDF.
- **Si el LLM confirmó que el dato no figura en el informe** (`null_confirmado`): el router sortea un **10 %** (`muestra_null`) para que una persona verifique que realmente no estaba, y al otro 90 % lo aprueba como ausente.

Los pedidos de datos enteros (métricas, notas y factores) que van a revisión por `llm_agotado` o `muestra_null` abren su propia fila en la bandeja humana para poder corregirlos o confirmar que no están.

---

## 4. Autonomía ganada: cómo un grupo pasa de calibración a autónomo

Que el LLM funcione bien en una tarea (por ejemplo, leer factores en informes de FIX) no significa que pueda aprobarse solo en otras (como completar métricas de Moody's). Por eso la autonomía se gana por separado:

- **Por grupo:** cada combinación de `calificadora · tipo_dato · origen` se evalúa aparte (por ejemplo, `FIX SCR · factor · null` o `Moody's Local AR · metrica · incidencia`).
- **Atado a una versión exacta:** cada grupo se mide para una combinación exacta de modelo, proveedor que realmente respondió, *prompt*, cantidad de lecturas y perfil de reglas. Si se cambia cualquiera de esas piezas, la versión cambia y el grupo vuelve automáticamente a calibración hasta probarse de nuevo. Además, si el proveedor no informó qué modelo respondió, esa versión nunca se aprueba sola.
- **El requisito mínimo (el *gate*):** hacen falta al menos **150 datos candidatos revisados por personas** (de calibración o auditoría al azar, sin contar los informes reservados del `holdout`) con una cota estadística superior de error del **2 % o menos** (Clopper-Pearson al 95 % de confianza). En la práctica, con 150 revisiones hacen falta 0 errores; si aparece algún error, hay que juntar más revisiones limpias hasta que la cota vuelva a estar en 2 % o menos.
- **El encendido siempre lo hace una persona:** el sistema nunca se habilita solo. Cuando el comando `oversaight autonomia` muestra `habilitado=sí`, una persona edita [`config/sistema/autonomia.yaml`](../config/sistema/autonomia.yaml), pasa ese grupo a `modo: autonomous` y copia su `version` y los cinco indicadores de referencia (`linea_base`). Si falta alguno de los cinco indicadores, el router mantiene al grupo en calibración por seguridad.

---

## 5. La red de seguridad: cuándo la autonomía se apaga sola

Habilitar un grupo es manual, pero **apagarlo es automático** ([`vigilancia.py`](../backend/src/oversaight/vigilancia.py)) para frenar cualquier deterioro apenas aparece:

1. **Alarma de cambios bruscos sin esperar revisiones (Alarma B):**
   Al cerrar cada corrida que pasa por el router (`extraer`, `completar` o `cargar`), si un grupo autónomo tuvo al menos **30 datos** en esa corrida, el sistema compara cinco proporciones de salud contra la `linea_base` guardada en `config/sistema/autonomia.yaml`:
   - qué porcentaje de datos del informe pidió el grupo (`pedidos`),
   - cuántos calificaron como candidatos (`candidatos`),
   - cuánto discreparon las reglas y el LLM (`difiere`),
   - qué porcentaje de lecturas del LLM no coincidieron entre sí (`no_unanimes`),
   - cuántas veces se agotó el LLM sin verificar (`agotado`).

   Si cualquiera de esas proporciones sube al **doble** o cae a la **mitad** respecto de su línea de base (cuando la base es menor al 1 %, se usa un piso de 1 % y solo salta si sube al 2 %), el grupo vuelve automáticamente a calibración.
2. **Alarma por errores en auditoría (Alarma C):**
   Al empezar cada corrida que pasa por el router, el sistema mira las últimas **150 decisiones humanas de auditoría al azar** (`auditoria_azar`) de ese grupo y versión. Si la ventana está completa y la cota superior de error supera el **2 %** (1 error en 150 ya alcanza), el grupo vuelve automáticamente a calibración.

### Qué pasa tras una bajada automática y cómo se reactiva

La bajada se guarda en la base de datos (tabla `autonomia_baja`) y en el log de la corrida (`eventos.jsonl`), **sin modificar** [`config/sistema/autonomia.yaml`](../config/sistema/autonomia.yaml).

Mientras la bajada esté vigente, aunque el YAML diga `autonomous`, el modo efectivo del grupo es `calibration` y todos sus candidatos vuelven a ir a la bandeja humana. Después de investigar qué pasó y corregirlo, para volver a habilitar el grupo hay que poner en `config/sistema/autonomia.yaml` una `fecha` estrictamente posterior a la de la bajada.

> [!TIP]
> Una `fecha` escrita sin hora (por ejemplo `"2026-12-02"`) cuenta como las `00:00` de ese día. Si querés volver a habilitar un grupo el mismo día en que bajó, tenés que incluir la hora (por ejemplo `"2026-12-02T15:30:00"`).

---

## 6. Cómo lo vive quien revisa en la bandeja web

- **Orden inteligente, pero revisión a ciegas:** la bandeja web ordena primero los datos con menor puntaje de confianza, las filas `null` y los duplicados, pero **no muestra** al revisor ni el puntaje ni el motivo del router (`candidato_en_calibracion`, `auditoria_azar`, `duda_router`, etc.). Así, una muestra de auditoría al azar se revisa exactamente igual que cualquier otro caso, sin sesgo.
- **Re-auditoría a ciegas:** el **20 %** de las decisiones humanas de calibración y auditoría al azar se sortean para una segunda revisión en una pestaña separada, sin mostrar qué decidió el primer revisor. Esto permite medir si dos revisiones humanas coinciden entre sí.

---

## 7. Comandos relacionados y dónde ver cada cosa

Todos los comandos se ejecutan desde la raíz del proyecto con `uv run`:

- **Ver el estado de autonomía de todos los grupos** (si habilitan, sus cinco indicadores para copiar al YAML, la ventana de auditoría, las bajadas activas y el acuerdo entre revisores):
  ```powershell
  uv run oversaight autonomia
  ```
- **Extraer informes con reglas** (reaplica lo ya respondido por el LLM, corre el router, guarda en la base y evalúa las alarmas C y B):
  ```powershell
  uv run oversaight extraer --doc <doc_id>
  uv run oversaight extraer --all --force
  ```
- **Completar huecos, incidencias y factores con el LLM** (tiene costo; también rutea y evalúa alarmas C y B):
  ```powershell
  uv run oversaight completar --doc <doc_id>
  ```
- **Recargar en la base una corrida ya guardada** sin volver a extraer ni llamar al LLM (vuelve a pasar por el router con la configuración actual y evalúa alarmas C y B):
  ```powershell
  uv run oversaight cargar --run <run_id>
  ```
- **Abrir la bandeja web de revisión humana:**
  ```powershell
  uv run --no-sync streamlit run frontend/app.py
  ```
- **En desarrollo**, estimar sobre `dev` (con ground truth) qué grupos estarían cerca de cumplir el gate:
  ```powershell
  uv run oversaight evaluar --run <run_id> --split dev
  ```

### Cómo leer la salida de `oversaight autonomia`

Por cada grupo y versión, el comando imprime líneas con este formato:

```text
FIX SCR · factor · null | yaml=calibration | efectivo=calibration | n=160 | errores=1 | cobertura=73.3% | cota=2.9% | habilitado=no | ventana=0/150 (err=0) | <version>
  indicadores (n=250): pedidos=16.0% | candidatos=73.3% | difiere=0.0% | no_unanimes=26.7% | agotado=0.0%
```

- **`yaml` vs. `efectivo`:** `yaml` es lo que está escrito en [`config/sistema/autonomia.yaml`](../config/sistema/autonomia.yaml); `efectivo` es lo que el router aplica realmente (puede quedar en `calibration` si falta la `linea_base` o si hay una bajada automática activa).
- **`n` y `errores`:** cuántas revisiones humanas de `candidato_en_calibracion` + `auditoria_azar` juntó ese grupo/versión y en cuántas la persona tuvo que corregir o marcar `no_esta`.
- **`cobertura`:** proporción de datos candidatos a cerrarse solos dentro del grupo.
- **`cota` y `habilitado`:** la cota superior de error al 95 %; `habilitado=sí` aparece cuando `n ≥ 150` y `cota ≤ 2,0 %`.
- **`ventana`:** avance de las últimas 150 revisiones de `auditoria_azar` usadas por la Alarma C.
- **`indicadores`:** los cinco valores listos para copiar bajo `linea_base` en `config/sistema/autonomia.yaml` al habilitar el grupo (y cuando ya es autónomo, muestra al lado su `(base X%)` de referencia).

### Archivos clave

| Archivo | Qué guarda |
|---|---|
| [`config/sistema/autonomia.yaml`](../config/sistema/autonomia.yaml) | Tasas de auditoría (5 % / 10 % / 20 %), topes y la lista de grupos habilitados con su versión y `linea_base`. |
| `runs/<run_id>/router/<doc_id>.json` | Qué decidió el router para cada dato y cada `null` en esa corrida, con su motivo, grupo y señales. |
| `runs/<run_id>/eventos.jsonl` | Log de eventos de la corrida, incluidas las bajadas automáticas (`etapa: "vigilancia"`, `evento: "baja"`). |
| [`backend/src/oversaight/router.py`](../backend/src/oversaight/router.py) | Reglas de decisión del router, sorteos reproducibles y cálculo del *gate*. |
| [`backend/src/oversaight/vigilancia.py`](../backend/src/oversaight/vigilancia.py) | Alarmas B y C, registro de bajadas y armado del reporte de `oversaight autonomia`. |
| [`backend/src/oversaight/base/README.md`](../backend/src/oversaight/base/README.md) | Esquema de las tablas `pendiente`, `decision`, `autonomia_baja` y vistas vigentes en SQLite. |

---

## Cambios

- **2026-12-02:** creación inicial de la guía humana del router, cubriendo decisión paso a paso y `null` (D03), autonomía ganada y vigilancia automática con alarmas B y C (D03b), revisión a ciegas en bandeja (D05) y re-auditoría a ciegas (D05b).
