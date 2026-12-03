# D0q · Carga inicial de la base de producción

- **Archivos:** CLI, completado, monitoreo, base SQLite, Compose, pruebas y guía de despliegue.
- **Depende de:** D07f, D07g, D0p, D01b y D0h.
- **Va después de:** 09d-D0p.
- **Aviso:** conservar esta spec hasta completar la verificación y marcar su fila cerrada.

## Objetivo

Construir una vez en la PC con GPU la base completa de producción. Transferir SQLite, las corridas y los
artefactos de ingesta a la VM. Dejar Producción, su copia de Testing, el respaldo inicial y la tarea diaria.
La excepción de 09e permite procesar los 39 informes de holdout en producción. La evaluación se limita a dev.

## Revisión previa

Decisiones aprobadas por la persona, tras revisión independiente (2026-12-02):

- La carga local corre sin tope monetario en ambas etapas. El servidor usa USD 5 por corrida de completado y
  otros USD 5 por corrida de monitoreo. Se conserva el límite de pasos por informe.
- La tarea diaria procesa lo nuevo y retoma pendientes por tope o error. Publica las alertas de baja de la
  calificación de emisor de largo plazo que ya soporta la web.
- La extracción vigente se identifica por su ejecución. Los monitoreos anteriores sin ese identificador se
  conservan. Un análisis cortado por presupuesto queda pendiente y vuelve a empezar en la siguiente corrida.
- Congelar escrituras antes del merge. La PC y CI pueden trabajar en paralelo. La instalación espera la copia
  verificada y CI exitoso para el código de la carga. El servidor estaba en 679796e, no en v16, con el
  catálogo sin la reclasificación de D0l (414 en holdout): §1 la aplica antes de exportar el corpus.

## Cambios

1. Aceptar `--tope-usd N` y `--sin-tope` en completar y monitorear. Registrar tope efectivo o null en meta.json.
2. Monitorear en lote por emisor y fecha, con selección de extracción pendiente y filtro de entorno. Volver a
   detectar en código las ya monitoreadas y monitorear las que una revisión humana cambió.
3. Registrar completado íntegro por extracción incluso si no tiene pedidos. La tarea procesa únicamente las
   etapas pendientes y monitorea las extracciones ya completadas cuando están listos sus antecedentes.
4. Documentar exportación, carga sin tope, instalación, respaldo inicial, Testing, activación y vuelta atrás.

## Criterios de aceptación

1. Cada comando respeta YAML, reemplazo y modo sin tope. Las llamadas ya lanzadas pueden terminar.
2. Repetir monitorear --all saltea las extracciones ya monitoreadas. Vuelven a entrar una extracción nueva y
   un informe cuya detección cambió por una revisión (motivo, anterior o notas comparadas).
3. En desarrollo, el monitoreo excluye holdout y test, incluidos sus antecedentes. En producción los incluye.
4. La tarea llega hasta alertas, espera los antecedentes del informe, retoma lo pendiente y conserva las
   extracciones históricas terminadas.
5. El operador verifica catálogo y cobertura, corridas, integridad, SHA, Producción, Testing, copias y timer.

## Verificación

El agente corre `uv run ruff check` y `uv run pytest -q`, simplifica el diff y pide revisión independiente.
Antes del merge se ensaya la migración sobre una copia de la base del servidor (v16 o v17). Los comandos de GPU,
LLM, Docker y servidor los corre
la persona según la guía de carga inicial de [deploy/carga-inicial.md](../deploy/carga-inicial.md). Se devuelven los controles agregados.
Se comprueba también el despliegue pendiente de 08f, 09 y 09b. La spec queda pendiente hasta recibir las salidas.

### Estado al 2026-12-02: parate operativo

- **Hecho:** los cuatro Cambios, en la rama `base-datos`. Ruff pasa y la suite da 654 aprobadas y 16 omitidas.
  Una revisión independiente sumó tres cosas, ya incorporadas:
  - re-detección en código de todo lo ya monitoreado, con o sin una nota que esperaba aprobación;
  - `por_tope` sin los informes que se iban a saltear;
  - `esperando_antecedentes` en meta.json.

  El evento `saltado` del monitoreo se quitó: un informe sin cambios no deja eventos. Se borraron dos
  entradas resueltas de `docs/abierto.md`.
- **Lo hace la persona, en este orden** (bloques de `deploy/carga-inicial.md`):
  1. §1 en la VM: congela y exporta.
  2. §2, clon de desarrollo: commit `feat(monitoreo): carga inicial y tarea diaria hasta las alertas (D0q)`, push y PR.
  3. §2, PC con GPU: ensayo, que tiene que llegar a v19 con 0 informes.
  4. §2: merge con CI verde.
  5. §3, PC: carga con `--sin-tope`.
  6. §4, PC: controles y `scp` del paquete.
  7. §5, VM: instalación, con CI de `main` verde.
  8. Control web.
  9. §6, VM: timers y primer ciclo.
- **2026-12-03, §1 en la VM, primera corrida:**
  - Quedaron apagados el timer de deploy, ui y cloudflared, y se exportó el catálogo: 2672 informes, 414 en
    holdout y 77 salteadas.
  - Cortó a propósito en el control de versión: el servidor estaba en `679796e`, no en v16.
  - §1 ahora aplica la reclasificación de D0l y acepta v16 o v17.
  - La parte final de §1 corrió bien: particiones 2102 dev, 156 test, 39 holdout y 375 produccion. El
    esquema era v17 y no había historia humana ni del LLM. `corpus.tar` y `ensayo.sqlite` quedaron en
    `intercambio`. El ensayo de la PC pasó a ser solo migración y conteos, sin LLM. **§1 cerrado.**
- **2026-12-03, §2:**
  - El PR #43 tuvo un fallo de CI: `monitorear` mostraba la falta de catálogo como opción inválida, y con
    colores el texto se partía. Lo corrigió `8d187f9`.
  - El ensayo en la PC con GPU (RTX 4060, `E:\carga-09e`) salió bien: v19 íntegra, 0 extracciones previas.
  - **SHA de la carga `8d187f9`, árbol `b6693252`.**
  - Los bloques de la PC se guardan como `.ps1` y corren con punto. **Sigue §3.**
- **2026-12-03, main avanzó durante la carga:**
  - Entró el PR #41 (`spec-web-demo`, la web de la demo), y main quedó en `312ebc7`, con CI verde. Como los
    timers siguen apagados desde §1, no se desplegó.
  - Cambia código fuera de la documentación: `Dockerfile` (`COPY .streamlit`), `.streamlit/config.toml`,
    `frontend/`, `revision/` (con `recorte.py`, que usa `pymupdf`, ya dependencia), `confianza.py` y
    `base/retiros.py`, donde dos revisiones humanas que discrepan dejan la más reciente. El esquema sigue en v19,
    sin migraciones, y `uv.lock`, `compose.yaml` y `.env` no cambian.
  - La carga hecha con `8d187f9` sigue valiendo: no tiene historia humana, así que `retiros.py` da lo mismo, y
    lo demás es solo de la web. §3 corre en el worktree fijo en `8d187f9`, sin `pull` ni `merge` ahí.
  - En el control web se va a ver la web nueva: tema índigo, bandeja como lista de tareas y recorte del PDF.
- **2026-12-03, §3 en la PC con GPU, sin errores:**
  - ingesta `20261203-052342-ingesta-35a3f2`: 2672 documentos. Las seis ingestas anteriores quedaron sin
    cierre; la última retomó con `ingestar --all`;
  - extracción `20261203-083040-extraccion-8c50f9`, con `--procesos 11`;
  - completado `20261203-085950-completado-66098f`: USD 15,537. La corrida `084046-completado-b09a30` se
    cortó con Ctrl+C;
  - monitoreo `20261203-104819-monitoreo-7547ab`: USD 0,63, 0 pendientes por tope.

  Base, artefactos, corridas y `data/` se pasaron al clon de desarrollo. `runs/archive` tiene corridas
  viejas que no viajan. **§3 cerrado.**
- **2026-12-03, merge de main en `base-datos` (`0c540b4`) y arreglos de la web de 09f:**
  - regenerar Testing y un `despliegue.json` ilegible muestran el error, en lugar de cortar la página;
  - la base descargada lleva el commit que corre;
  - el aviso de Testing faltante ya no apunta a la barra lateral;
  - se borró `frontend/.streamlit/config.toml`, que no se leía;
  - volvieron los tests de D07g sobre errores y bloqueos;
  - `deploy/README.md` y `docs/router.md` describen la web nueva.

  Como esto toca código, el árbol a desplegar ya no es el de `312ebc7`. §4 corre ahora en el clon, con el
  PR en main: exige que `HEAD^{tree}` sea igual a `origin/main^{tree}` y lo deja en `arbol`, sin un paso
  extra en la VM. El control web usa el ingreso y la página Estado.
- **2026-12-03, §4 en el clon:**
  - árbol `de6f6eda`, que coincide con main `402953d`, con CI verde;
  - `meta.json` registra USD 13,97 de completado y USD 0,63 de monitoreo, con tope null. La consola mostró
    USD 15,537 de completado, probablemente sumando lo reutilizado de la corrida cortada `b09a30`;
  - ingesta con `cuda:0` en los 2672;
  - particiones completas: dev 2102, holdout 39, produccion 375 y test 156;
  - motivos del monitoreo: 81 `downgrade`, 107 `upgrade`, 1784 `sin_cambio`, 233 `sin_anterior`,
    203 `sin_nota_de_emisor`, 159 `nota_nueva_sin_aprobar` y 105 `anterior_sin_nota_aprobada`;
  - el paquete pesa 5393 MB y se copió completo a la VM.
- **2026-12-03, §5, primera corrida:** el traspaso de los datos terminó, pero el deploy de `402953d` falló en
  `imagen`: `COPY .streamlit` de 09f no encontraba la carpeta, porque `.dockerignore` no la habilitaba, y el CI
  no construye la imagen. Se arregla con `!.streamlit/**` y un test que exige que cada `COPY` del Dockerfile
  esté habilitado. Con el arreglo en main y CI verde, un bloque aparte retoma §5 desde el despliegue, sin
  volver a mover datos.
- **2026-12-03, `bloque5b.sh` y control web:**
  - `29b2000` quedó desplegado, con `COMMIT_IMAGEN` correcto en `ui` y en `tareas`;
  - las tres copias están en v19 con los mismos conteos: 2672 informes, 62440 propuestas, 2672 monitoreos y
    81 alertas, que coinciden con los 81 `downgrade`;
  - en la web, Testing muestra 2633 informes (holdout oculto), 246 pendientes, 72.274 datos en la bandeja y
    0 revisiones;
  - el horario: los contenedores corrían en UTC («Revisando desde las 15:30» a las 12:30), lo que mezclaba
    las horas de Argentina de la carga con horas UTC del servidor. Se arregla con `TZ: "<-03>3"` en
    `catalogo`, `ui` y `tareas`, y un test. Lo despliega el timer cuando llega a main. Lo que el servidor
    escribió antes, como el respaldo `oversaight-20261203-152810-…`, conserva la hora UTC.
- **2026-12-03, §6, frenado a propósito:**
  - se habilitaron los tres timers y arrancó el primer ciclo;
  - la descarga de la CNV (`20261203-153300-descarga-931783`) vio 12 presentaciones y guardó 11, con 0 errores;
  - la persona frenó el ciclo durante la ingesta (`20261203-153441-ingesta-608612`), para conservar informes
    nuevos para la demo en vivo de 09g: deshabilitó `oversaight-tareas.timer` y detuvo el contenedor y el
    servicio, que quedó `failed`;
  - los 11 informes descargados quedan en el catálogo, pendientes de ingesta;
  - el deploy (cada 5 minutos) y el respaldo (02:30) están activos. El deploy que esperaba el bloqueo terminó
    bien, y `despliegue.json` sigue en `29b2000`, `desplegado`;
  - `ui` y `cloudflared` están `Up`;
  - no corrieron los controles del final de §6.

  **Para retomar**, cuando la persona lo decida: `sudo systemctl enable --now oversaight-tareas.timer`, y,
  para empezar en el momento, `sudo systemctl start oversaight-tareas.service`. Procesa los pendientes con
  `--pendientes`.
- **Lo que queda** (decidido el 2026-12-03: la spec sigue abierta hasta el primer ciclo completo):
  1. La persona hace el commit y el merge del arreglo de `TZ`. Lo despliega el timer de deploy. Comprobar en la
     web que «Revisando desde las» muestre la hora de Argentina y que Estado muestre el SHA nuevo.
  2. 09g, en una conversación aparte. La tarea diaria sigue pausada durante la demo. **Hecho:** 09g cerrada el
     2026-12-03.
  3. **Corregir los emisores con el nombre de la calificadora** (decidido el 2026-12-03). La regla de Moody's
     tomaba como emisor la sociedad de la nota de portada («… Agente de Calificación de Riesgo S.A., Registro
     No.3»). La regla ya está corregida, pero el deploy no reextrae: en la carga quedaron 48 de 190 emisores
     con ese nombre. Sin reextraer, se corrige solo la tabla `emisor` con una lista revisada por la persona:
     - **Hecho en el clon:** `artifacts/transferencia/emisores-nombres.csv` (`cuit,nombre`, fuera de git), con
       46 emisores y el título de la portada de sus informes. El script, probado sobre una copia de la carga,
       corrigió 46 de 46 y una segunda pasada no cambió nada.
     - **Fuera de la lista:** 33711316839 y 30708329122. El catálogo asigna a esos CUIT informes de varios
       emisores (Profertil, Special Grains, Tecnovax y Minera Exar; un fideicomiso de TMF Trust y Pan American).
       Quedan en `docs/abierto.md`.
     - **Lo corre la persona:** §7 de [`deploy/carga-inicial.md`](../deploy/carga-inicial.md), después de
       desplegar el fix de la regla. Copia el CSV a la VM, respalda, corrige solo los emisores que siguen con
       el nombre de la calificadora (con `nombre_corregido = 1`) y regenera Testing. Se espera «46 de 46» y,
       como pendientes, solo los dos CUIT de arriba. Después, sacar el `emisor` de Agroempresa Colón de
       `config/sistema/demo.yaml`.
     - **Hecho en la VM el 2026-12-03,** con `cde9309` desplegado a las 14:45 (Estado, en hora de Argentina): respaldo `oversaight-20261203-175331-340201`
       (nombre en UTC), «46 de 46» y pendientes `33711316839` y `30708329122`; Testing regenerada. Control de
       las dos bases, iguales: 190 emisores, 2 con el nombre de la calificadora, 46 corregidos, catálogo 2683
       (11 de la CNV sin ingestar), 2672 monitoreos, 81 alertas. Falta: el `emisor` de `demo.yaml`, después
       de la demo.
  4. Después de la demo, **repetir §6 tal como está en la guía**: habilita los tres timers (si ya están
     habilitados, no cambia nada), corre un ciclo completo y hace todos los controles del final. Procesa los
     11 informes que quedaron pendientes y lo nuevo de la CNV. Las corridas que revisa son las de ese ciclo,
     no la cortada del 2026-12-03.
  5. Con esa salida, contrastar los criterios 4 (la tarea llega hasta las alertas en el servidor) y 5 (el
     timer de tareas). Si cierran, cerrar la spec según [`README.md`](README.md).
- **Al volver, la persona trae:**
  - el SHA de la carga y el desplegado;
  - la salida de §4: gastos, `evaluar` dev, dispositivos `cuda`, conteos por partición y motivos del monitoreo;
  - las tres líneas v19 de §5;
  - el control web;
  - la salida de §6: corridas `completa`, tope, gasto y `esperando_antecedentes`.
- **Para cerrar:** contrastar esas salidas con los Criterios 1 a 5. Si cierran, cerrar la spec según
  [`README.md`](README.md): fila `cerrada` en `CHANGELOG.md` y entrada en `historial.md`. Si algo falló,
  diagnosticar desde la salida y la «Vuelta atrás» de la guía, sin reconstruir producción.

## Fuera de alcance

Medir el holdout, reconstruir producción en posteriores despliegues, los demás tipos de alerta (D12)
y el orquestador general (D08).
