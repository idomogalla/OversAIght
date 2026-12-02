# D07e · Revisión humana sobre las métricas versionadas

- **Archivos:**
  - `backend/src/oversaight/revision/` (`acciones.py`, `consultas.py`, `lecturas_ficha.py`, `modelos.py`);
  - `backend/src/oversaight/ratios/` (recálculo de derivados como etapa `calculo`);
  - `frontend/paginas/` (`bandeja_hitl.py`, `ficha_emisor.py`, `resumen.py`) y `frontend/componentes/`;
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md` y `backend/src/oversaight/base/README.md`.
- **Depende de:** D07 (tablas versionadas, vistas de lo vigente y de la bandeja), D05 y D05b (revisión, auditoría
  a ciegas y re-auditoría) y D06 (interfaz web).
- **Va después de:** 09-D07. El código de ambas entró en `main` en el PR #40.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

D07 cambia la base: cada dato (`metrica`, `calificacion`, `factor`) tiene un UUID y una fila por etapa, y ya no
existen `informe`, `pendiente` ni `decision`. Esta spec adapta a ese esquema todo lo que revisa una persona:
- **La bandeja** lista los datos cuya última versión es `ruteo` con `revisar` o `bloquear`, ordenados por
  `puntaje` como hoy, y la cuenta por motivo.
- **Revisar un dato** inserta su versión siguiente con etapa `revision`: copia la anterior, aplica los campos
  corregidos y suma `decision` (`confirmar`, `corregir` o `no_esta`), `autor`, `duracion_seg`, `notas` y las señales
  que vio la persona. Cambiar de opinión es otra versión más.
- **La calculadora** (D10): al corregir un operando, recalcula cada derivado y le inserta una versión `calculo`
  con `autor = calculadora`. No cuenta como revisión humana.
- **Los problemas del informe** (CUIT o fecha que no coinciden con lo impreso) se corrigen en `catalogo`, y la
  razón social en `emisor`. Corregir o confirmar el informe deja resueltos los datos que esperaban solo por
  `informe_pendiente`.
- **La ficha del emisor y el resumen** leen las vistas de lo vigente.

Resultado esperado a primera vista:
- la bandeja muestra lo que el router mandó a revisión, con su motivo, sobre la base reextraída;
- confirmar o corregir un dato agrega una versión, y su historia lo muestra con autor y fecha;
- el conflicto por reproceso (`conflicto`, `snapshot_extraido`) desaparece, porque un dato ya no cambia debajo de
  su revisión.

## Revisión previa

Qué consultar: `revision/acciones.py` (snapshots, `_recalcular_derivados`, `_ctx_segunda_ronda`),
`revision/consultas.py`, las páginas de `frontend/paginas/` y las vistas que deja D07.

Decisiones ya tomadas (2026-12-02, en D07): la decisión de la persona es una versión `revision`, no una tabla
aparte; la etapa `reauditoria` existe para la re-auditoría a ciegas (desactivada abajo); la autonomía por grupo
está desactivada, así que las revisiones no alimentan ningún gate.

Decisiones respondidas (2026-12-02):
1. **Sin `resolver_duplicado`.** A la bandeja llegan solo los duplicados con valores distintos; la persona confirma
   el correcto y marca `no_esta` el otro, con los botones de siempre.
2. **Sin revisiones simultáneas:** no se contempla que dos personas revisen el mismo dato a la vez.
3. **Re-auditoría a ciegas desactivada para el MVP:** se borran la pestaña, sus consultas, la segunda ronda y el
   acuerdo entre revisores, y su configuración. La etapa `reauditoria` queda en la base, sin uso.
4. **Informe pendiente resuelto sin reextraer:** al escribir un informe pendiente, `escribir.guardar` guarda en
   `confianza` lo que el router habría decidido con el informe bien (`ruteo_sin_informe`); corregir o confirmar
   el informe le agrega a cada dato una versión `ruteo` con esa decisión. La fecha impresa se compara con la del
   catálogo, que es la que se corrige.

## Cambios

1. `revision/consultas.py`: bandeja, conteos por motivo y estado de cada informe sobre las vistas de D07.
2. `revision/acciones.py`: cada acción inserta una versión `revision` en una transacción; desaparecen los
   snapshots, el `conflicto`, `resolver_duplicado` y la segunda ronda.
3. `ratios`: el recálculo de derivados inserta versiones `calculo`.
4. Corrección del catálogo desde la bandeja para los problemas del informe.
5. `frontend/`: la bandeja, la ficha y el resumen leen las consultas nuevas; la ficha muestra la historia de un
   dato con `leer.historia`.

## Criterios de aceptación

1. Sobre una base migrada y reextraída por D07, la bandeja lista los datos cuya última versión es `ruteo` con
   `revisar` o `bloquear`, con sus motivos, ordenados por `puntaje`.
2. Confirmar, corregir o marcar `no_esta` inserta una versión `revision` con autor, duración y señales vistas, y lo
   vigente refleja la decisión; un segundo cambio de opinión es otra versión.
3. Corregir un operando inserta una versión `calculo` en cada derivado que cambió, y ninguna en los que no.
4. Corregir el CUIT o la fecha en el catálogo, o confirmar el informe, saca de la bandeja los datos que esperaban
   solo por `informe_pendiente` y deja en ella los que tienen otro motivo.
5. Funcionamiento: con la interfaz, revisar un dato de la fixture y ver su historia completa en la ficha.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona abre la interfaz sobre una base local extraída y revisa unos datos:
```powershell
uv run --no-sync streamlit run frontend/app.py
```
Desvío (2026-12-02): la revisión independiente se hizo el 2026-12-02. Toda escritura de la revisión es un
`INSERT`. Sus hallazgos (período de los derivados, cambiar de opinión desde la web, historia de los factores) están
en 09c-D07f. El control en el servidor lo hace la carga inicial (09e-D0q).

## Fuera de alcance

- El esquema, la migración, la escritura de `extraer` y `completar` y el router (09-D07).
- Reactivar la autonomía por grupo o la vigilancia.
- Las métricas de evolución del sistema (D13).
