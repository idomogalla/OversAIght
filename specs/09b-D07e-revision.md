# D07e · Revisión humana sobre las métricas versionadas

- **Archivos:**
  - `backend/src/oversaight/revision/` (`acciones.py`, `consultas.py`, `lecturas_ficha.py`, `modelos.py`);
  - `backend/src/oversaight/ratios/` (recálculo de derivados como etapa `calculo`);
  - `frontend/paginas/` (`bandeja_hitl.py`, `ficha_emisor.py`, `resumen.py`) y `frontend/componentes/`;
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md` y `backend/src/oversaight/base/README.md`.
- **Depende de:** D07 (tablas versionadas, vistas de lo vigente y de la bandeja), D05 y D05b (revisión, auditoría
  a ciegas y re-auditoría) y D06 (interfaz web).
- **Va después de:** 09-D07. **Se mergea junto con 09-D07.**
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
- **La re-auditoría a ciegas** (D05b) inserta versiones `reauditoria`, que nunca son la vigente.
- **La calculadora** (D10): al corregir un operando, recalcula cada derivado y le inserta una versión `calculo`
  con `autor = calculadora`. No cuenta como revisión humana.
- **Los problemas del informe** (CUIT, fecha o tipo que no coinciden con lo impreso) se corrigen en `catalogo`.
  Corregir el catálogo deja los datos del informe con el motivo `informe_pendiente` resuelto.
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
aparte; la re-auditoría a ciegas (la `ronda = 2` de hoy) son versiones `reauditoria`; la autonomía por grupo está desactivada, así que las
revisiones no alimentan ningún gate.

Preguntas para la persona:
1. **`resolver_duplicado`.** Hoy existe como decisión aparte. Con versiones, elegir una de dos métricas duplicadas
   es `confirmar` la correcta y `no_esta` la otra. ¿Alcanza, o hace falta un botón que haga las dos cosas?
2. **Revisar varias a la vez.** Si dos personas confirman el mismo dato al mismo tiempo, la segunda falla por la PK.
   ¿La interfaz recarga el dato y avisa, o reintenta sola?

## Cambios

1. `revision/consultas.py`: bandeja, conteos por motivo y estado de cada informe sobre las vistas de D07.
2. `revision/acciones.py`: cada acción inserta una versión `revision` (o `reauditoria`) en una transacción;
   desaparecen los snapshots y el `conflicto`.
3. `ratios`: el recálculo de derivados inserta versiones `calculo`.
4. Corrección del catálogo desde la bandeja para los problemas del informe.
5. `frontend/`: la bandeja, la ficha y el resumen leen las consultas nuevas; la ficha muestra la historia de un
   dato con `leer.historia`.

## Criterios de aceptación

1. Sobre una base migrada y reextraída por D07, la bandeja lista los datos cuya última versión es `ruteo` con
   `revisar` o `bloquear`, con sus motivos, ordenados por `puntaje`.
2. Confirmar, corregir o marcar `no_esta` inserta una versión `revision` con autor, duración y señales vistas, y lo
   vigente refleja la decisión; un segundo cambio de opinión es otra versión.
3. Una revisión a ciegas inserta `reauditoria` y no cambia lo vigente ni la bandeja.
4. Corregir un operando inserta una versión `calculo` en cada derivado que cambió, y ninguna en los que no.
5. Corregir el CUIT o la fecha en el catálogo saca de la bandeja los datos que esperaban solo por
   `informe_pendiente`.
6. Dos revisiones simultáneas del mismo dato: una se guarda y la otra falla sin dejar filas a medias.
7. Funcionamiento: con la interfaz, revisar un dato de la fixture y ver su historia completa en la ficha.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona abre la interfaz sobre la copia migrada y reextraída en el ensayo de 09-D07 y revisa unos datos:
```powershell
uv run --no-sync streamlit run frontend/app.py
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que toda escritura de la
revisión sea una versión nueva y nunca un `UPDATE`.

## Fuera de alcance

- El esquema, la migración, la escritura de `extraer` y `completar` y el router (09-D07).
- Reactivar la autonomía por grupo o la vigilancia.
- Las métricas de evolución del sistema (D13).
