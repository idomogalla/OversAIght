# D08a · Flujo en vivo de un informe desde la web

- **Archivos:**
  - `backend/src/oversaight/cli.py` (comando `flujo`) y `backend/src/oversaight/descarga.py` (presentaciones
    nuevas y la descarga de una sola);
  - `frontend/paginas/en_vivo.py` (hoy un lugar vacío; las tarjetas de la web están en
    `frontend/componentes/tarjetas.py`) y `frontend/componentes/estado.py` (lanzar y leer el flujo);
  - `compose.yaml` (la web escribe en `data/` y recibe la clave del LLM);
  - tests unitarios y de funcionamiento con CNV, convertidor y LLM falsos;
  - `SPECS.md`, `ARCHITECTURE.md`, `DISTANCIA.md`, `README.md` y `deploy/README.md`.
- **Depende de:** D06b (la fila de revisión de la bandeja), D0f (descarga de la CNV), D01b (completado), D0h
  (monitoreo) y D07 (base).
- **Va después de:** 09f-D06b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

El objetivo de la demo: un botón corre el flujo entero para un informe nuevo y la web muestra cómo avanza.
- **Elegir:** la página «En vivo» lista las últimas presentaciones de la CNV que todavía no están en el catálogo;
  si no hay nuevas, deja elegir uno ya descargado para correrlo de nuevo.
- **Correr:** «▶ Correr todo» lanza en segundo plano `oversaight flujo`, que encadena para ese informe: descarga,
  ingesta (Docling), extracción, completado con el LLM y monitoreo. Un flujo a la vez.
- **Ver:** una fila de pasos (descarga → ingesta → extracción → LLM → monitoreo) con el estado y la duración de
  cada uno, leída de `runs/<run_id>/eventos.jsonl` cada dos segundos.
- **Revisar:** al terminar, los datos de ese informe que quedaron para revisar, con la fila de la bandeja (D06b),
  y el resultado del monitoreo (alerta o no, con sus causas).

Es un adelanto de D08 (orquestador): los pasos se encadenan en código, sin un LLM que decida.

Resultado esperado a primera vista: elegir un informe nuevo, apretar el botón, ver los pasos completarse en uno o
dos minutos y revisar sus datos en la misma página.

## Revisión previa

Qué consultar: `descarga.py` (`presentaciones`, `Catalogo.guardar`), `cli.py` (`ingestar`, `extraer`,
`completar`, `monitorear`), `lotes.py`, `registro.Corrida` (eventos y cierre) y `compose.yaml`.

Decisiones respondidas (2026-12-02):
1. **Dónde corre:** la web lanza el flujo como subproceso en su propio contenedor, sin servicio nuevo.
2. **Cuándo se revisa:** al terminar el flujo; mientras corre, solo se ven los pasos.
3. **Paso a paso:** una fila de pasos (no un feed de eventos ni un tablero por etapas).
4. **Origen:** las presentaciones nuevas de la CNV; si no hay, uno ya descargado.
5. **Prototipo aprobado:** la lista de presentaciones nuevas como filas para elegir, «▶ Correr todo», los cinco
   pasos en una fila de tarjetas (✓ hecho con su dato y duración, «en curso…» resaltado, «pendiente» en gris) con
   una barra de avance y el reloj de la corrida; al terminar, a la izquierda los datos para revisar del informe
   (filas de la bandeja) y a la derecha el monitoreo con un enlace a la ficha del emisor.

Decisiones respondidas (2026-12-03):
6. **Base:** el flujo corre sobre la base elegida en la barra lateral (Producción o Testing), sin `--force`: un
   informe ya extraído no se reextrae. Con Testing, solo `--doc`: la carpeta de PDF es compartida, y un PDF
   bajado con la fila solo en Testing haría que la descarga de Producción salteara esa presentación.
7. **Pasos:** stepper de círculos numerados y, debajo, una lista de tareas que se tilda (spinner en la que corre,
   ✓ con duración, ✕ con el mensaje si falla).
8. **Un flujo a la vez:** candado del sistema operativo sobre `runs/flujo.lock` (`fcntl` o `msvcrt`, sin
   dependencia nueva), que se libera solo si el proceso muere.

Incongruencias de partida:
1. **Servidor:** hoy la web monta `data/` en solo lectura y no recibe `OPENROUTER_API_KEY`. El cambio va en
   `compose.yaml`, que el deploy aplica solo; la clave ya está en el `.env` del servidor (la usa `tareas`).
   Ignacio, que administra el servidor, lo revisa en el PR: no hay pasos a mano si el `.env` ya la tiene.
2. **Duración:** la ingesta con Docling en CPU tarda alrededor de un minuto por informe y el LLM otro tanto; se
   mide en la Verificación.
3. **`descargar`** baja hoy todas las presentaciones nuevas: el flujo necesita bajar una sola, por su URL.

Estado del servidor al empezar (2026-12-03, ver 09e):
- La carga inicial está en producción. **La tarea diaria (`oversaight-tareas.timer`) está pausada** para que
  las presentaciones nuevas de la CNV queden sin ver hasta la demo. Deploy y respaldo siguen activos.
- **Hay 11 informes descargados en el ciclo frenado del 2026-12-03 y pendientes de ingesta.** Están en el
  catálogo, así que no aparecen en la lista de nuevas: sirven como «uno ya descargado».
- `compose.yaml` ya tiene `TZ: "<-03>3"` en `catalogo`, `ui` y `tareas` (contenedores en hora de Argentina).
  El cambio del Cambio 4 se suma a eso.
- Después de la demo se retoma la tarea diaria repitiendo §6 de `deploy/carga-inicial.md`, para cerrar 09e.

## Cambios

1. `descarga`: las últimas presentaciones que no están en el catálogo (sin bajarlas) y bajar una por su URL
   (busca su fecha y calificadora en la búsqueda global de los últimos 30 días; la baja `Catalogo.guardar`).
2. `oversaight flujo --url <url> | --doc <doc_id>`: una corrida propia que encadena los cinco pasos para ese
   informe con las funciones que ya usan sus comandos; deja un evento de inicio y de fin (o error) por paso con su
   duración; un error frena los pasos siguientes. Un flujo a la vez: un segundo se rechaza con un mensaje.
3. Página «En vivo»: la lista para elegir, el botón, la fila de pasos que se refresca sola mientras corre
   (`st.fragment`) y, al terminar, los datos a revisar del informe y el resultado del monitoreo.
4. `compose.yaml`: la web monta `data/` con escritura y recibe `OPENROUTER_API_KEY`.

## Criterios de aceptación

1. `flujo --doc` sobre un informe de prueba (convertidor y LLM falsos) corre los cinco pasos en orden y deja un
   evento de fin por paso con su duración; si un paso falla, los siguientes no corren y el error queda registrado.
2. `flujo --url` baja esa presentación de una CNV falsa, la da de alta en el catálogo y sigue con la ingesta.
3. Un segundo flujo mientras otro corre se rechaza sin tocar la base.
4. La página «En vivo» lista las presentaciones nuevas (CNV falsa) y muestra cada paso como pendiente, en curso,
   terminado o con error según los eventos de la corrida.
5. Al terminar, la página muestra los datos para revisar de ese informe y el resultado del monitoreo.
6. En `compose.yaml`, la web monta `data/` con escritura y recibe la clave del LLM.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona corre la web en local y un flujo real sobre un informe nuevo (llama al LLM: tiene costo, de centavos):
```powershell
uv run --no-sync streamlit run frontend/app.py
```
y anota cuánto tardó cada paso. Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en
que el subproceso no quede huérfano, en el bloqueo de un flujo a la vez y en que la clave no aparezca en logs.

## Fuera de alcance

- El orquestador con LLM, reintentos y herramientas tipadas (D08).
- Correr varios informes a la vez o una cola de pedidos.
- Revisar mientras el flujo corre.
