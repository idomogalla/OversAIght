# D05b · Re-auditoría a ciegas y acuerdo entre revisores

- **Archivos:** una migración nueva en `backend/src/oversaight/base/migraciones/` (la siguiente libre; `decision` y
  `v_ultima_decision`), `backend/src/oversaight/revision/` (`acciones.py`, `consultas.py`, `modelos.py`),
  `frontend/paginas/bandeja_hitl.py`, tests unitarios y de funcionamiento, `SPECS.md`, `DISTANCIA.md`,
  `ARCHITECTURE.md`, `backend/src/oversaight/base/README.md` y `docs/metricas.md`.
- **Depende de:** D06 (`decision`, `registrar_revision` y la bandeja) y D05 (la primera revisión a ciegas y las filas
  `null`).
- **Va después de:** 08c-D05. Separada de D05 el 2026-12-02.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Medir cuánto ruido tienen las decisiones humanas con una segunda revisión a ciegas de datos ya decididos, que **no
reemplaza** a la primera. Si el ruido es mucho, las cotas de error del gate de D03 (≤ 2 % con 150 casos) quedan
optimistas.

Hoy la interfaz no lo permite:
- «Solo sin resolver» oculta lo decidido;
- el formulario viene precargado con la corrección anterior, y el historial muestra quién decidió;
- `confirmar` arrastra la corrección anterior (`revision/acciones.py`, `_resolucion_decision`);
- `v_ultima_decision` toma la última decisión por `(doc_id, clave)`, así que una segunda revisión reemplazaría a la
  primera en `v_*_vigente`.

Resultado esperado a primera vista: una persona abre la re-auditoría en la bandeja y ve datos ya decididos, sin la
decisión anterior ni quién la tomó. Lo que decide queda en `decision` como segunda ronda, lo vigente no cambia y
`docs/metricas.md` dice cuánto coinciden las dos rondas.

## Revisión previa

Decisiones de la persona:
1. **Qué datos se re-auditan.**
   - Una muestra al azar reproducible de lo decidido (semilla, `doc_id` y clave, como el sorteo de D03), ¿de qué
     tamaño? ¿Solo `auditoria_azar` y `candidato_en_calibracion`, que son las etiquetas que miden el error?
   - ¿O una marca a mano?
2. **Quién.** ¿El segundo revisor tiene que ser distinto del primero? Hoy `revisor` es texto libre de la barra lateral.
3. **La medida.** Acuerdo simple o kappa, por tipo de dato y por motivo. ¿Dónde se publica: `docs/metricas.md`, la
   evolución de D13 o los dos?
4. **Qué cuenta como acuerdo.** Mismo valor y campos, o misma acción (`confirmar` / `corregir` / `no_esta`).

Para revisar al planear:
- La migración toma el número siguiente al último de `base/migraciones/` y rehace `v_ultima_decision` y las vistas que
  dependen de ella, partiendo de su última versión: `v_hecho_vigente` y `v_pendiente_estado` son las de la `0013`
  (D05: en `pendiente`, solo una decisión humana aprueba; la de revisor `calculadora` no es etiqueta ni se re-audita).
- Que la segunda ronda no cambie el gate de D03, la vigilancia de D03b ni las cuentas por motivo de D13.

## Cambios

1. Migración: una columna de ronda en `decision` (la primera por defecto), y que `v_ultima_decision` ignore la
   segunda.
2. `registrar_revision` con ronda: la segunda no arrastra la corrección anterior y no exige fila en `pendiente`.
3. La selección de lo que se re-audita (decisión 1) y su lectura en `revision/consultas.py`.
4. Un modo de re-auditoría en la bandeja: sin precarga, sin historial y sin el filtro «Solo sin resolver».
5. El cálculo del acuerdo (decisiones 3 y 4) y su número en `docs/metricas.md`.
6. La documentación de lo que cambió.

## Criterios de aceptación

1. Una decisión de segunda ronda no cambia `v_*_vigente` ni `v_ultima_decision`.
2. Una decisión de segunda ronda no arrastra la corrección anterior y no cuenta en el gate de D03 ni en la vigilancia.
3. La selección devuelve siempre los mismos datos para la misma semilla, y solo datos ya decididos en primera ronda.
4. En el modo re-auditoría, la bandeja no muestra la decisión anterior, ni su revisor, ni el historial.
5. El acuerdo calculado sobre decisiones armadas a mano da el número esperado.
6. Funcionamiento: sobre la fixture, una primera decisión y una de segunda ronda sobre el mismo dato dejan dos filas
   en `decision`, lo vigente igual al de la primera y el acuerdo en la salida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```

Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que la segunda ronda no tenga
ningún camino a lo vigente ni a las cuentas del gate.

## Fuera de alcance

- El CSV de exportar y aplicar (`docs/abierto.md`).
- Usar el acuerdo para corregir las cotas del gate de D03: aquí solo se mide.
