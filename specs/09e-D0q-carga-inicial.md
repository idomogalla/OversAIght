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
  - **El §5 va a cortar** en el control del árbol, porque main ya no tiene `b6693252` («Cambió un archivo
    ajeno a la documentación operativa»).
  - **Después de §3, en `base-datos`:** `git merge origin/main`; en `deploy/carga-inicial.md`, un paso antes
    de §5 que acepte el árbol de main ya revisado escribiéndolo en `intercambio/arbol` (el control sigue
    activo para cualquier otro cambio); registrar aquí la salida de §3, y commitear junto con los cambios
    pendientes de `deploy/carga-inicial.md` y de esta spec.
  - En el control web se va a ver la web nueva: tema índigo, bandeja como lista de tareas y recorte del PDF.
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
