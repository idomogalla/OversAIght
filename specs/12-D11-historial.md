# D11 · Historial del emisor

- **Archivos:** `backend/src/oversaight/historial.py`, tests unitarios y de funcionamiento, `ARCHITECTURE.md` y
  `SPECS.md`.
- **Depende de:** D07 (lectura a fecha de corte), D06 (datos aprobados).
- **Va después de:** 11-D06.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de D07 (2026-12-02):* la base cambió de esquema (migración 17). No hay `informe`, `hecho`, `nota`, `pendiente` ni `decision`: cada dato está en `metrica`, `calificacion` o `factor`, con un UUID y una fila por etapa (`reglas`, `llm`, `ruteo`, `revision`…); la decisión de una persona es la columna `decision` de la versión `revision`. Emisor, calificadora y fecha salen de `catalogo`; lo vigente, de `v_metrica_vigente`, `v_calificacion_vigente` y `v_factor_vigente` (con `estado`), y la bandeja, de `v_bandeja`. La autonomía por grupo está desactivada (`activa: false`): no hay grupos, `candidato_en_calibracion` ni `auditoria_azar`, y lo del LLM va a revisión con motivo `llm`. Lo que esta spec dice sobre esas tablas, grupos o autonomía hay que leerlo así (`backend/src/oversaight/base/README.md`).

*Aviso de 09d y 09e (2026-12-02):* la base de producción se arma una vez (09e) y no se reconstruye: lo que cambie el esquema se ensaya sobre la base de testing y migra conservando los datos («Datos de producción», `specs/README.md`).

*Aviso de D07a (2026-11-26):* la base SQLite ya existe. La lectura por emisor (CUIT) y fecha de corte es `base.leer.hechos`, sobre `v_hecho_vigente` y `v_informe_vigente` (informes aprobados, o pendientes con una decisión `confirmar` sobre la clave `informe`) y `fecha_publicacion < corte`. La historia de notas está en `v_historial_notas`.

*Aviso de D0h (2026-11-28):* el monitoreo adelanta una parte de esta spec. `base.leer` suma `informe`, `informes_previos` (mismo CUIT y calificadora, `fecha_publicacion < corte`, de cualquier estado), `notas` y `hechos_de` (los dos, solo de informes vigentes). Para el monitoreo, la decisión 1 quedó respondida: el historial se filtra por calificadora. La decisión 2 (carga en orden inverso) sigue abierta.

## Objetivo

Dar el historial de un emisor para comparar entre períodos (notas, perspectivas e indicadores), con dos condiciones:
- usa **solo datos aprobados**;
- solo de informes **publicados antes de la fecha del informe** que se analiza. No hay fuga temporal.

Es la herramienta que usan las alertas (D12), el orquestador (D08) y la consulta (D09).

Resultado esperado a primera vista: el historial de un emisor con tres informes, pedido a la fecha del segundo,
devuelve solo lo aprobado del primero.

## Revisión previa

Qué consultar en experimentos: `store.history_summary`, `store.issuer_key_for` y la herramienta
`get_issuer_history` de `agent.py`.

Incongruencias que no se repiten:
1. **El historial de experimentos no filtra por estado:** devuelve también lo pendiente y lo bloqueado.
2. **El corte temporal depende de una fecha que pone el LLM.** Si viene vacía, no filtra nada.
3. **No filtra por calificadora.** Las alertas sí filtran.

Ya decidido en D07: de dónde sale la fecha de publicación y cuál es la clave del emisor. Un informe sin fecha no
tiene historial.

Decisiones de la persona:
1. **Calificadora:** el diseño (8.2) compara «mismo emisor y calificadora». ¿El historial se filtra siempre por
   calificadora? Una nota de FIX y una de Moody's no son la misma serie.
2. **Carga en orden inverso:** si se carga un informe viejo después de uno nuevo, ¿se recalcula lo que depende del
   historial? Es una duda abierta en `docs/abierto.md`. Se decide acá una sola vez, y D12 lo aplica a las alertas.

## Cambios

1. Lectura del historial por emisor (y calificadora, si se decide) a fecha de corte, solo con lo aprobado.
2. Resumen para las herramientas del agente: serie de notas, perspectivas e indicadores por período, con la fuente
   de cada dato.

## Criterios de aceptación

1. No aparece ningún dato pendiente ni bloqueado en el historial.
2. Ningún informe publicado en la fecha de corte o después aparece en el historial.
3. Un informe sin fecha devuelve un historial vacío, con el motivo.
4. Cada dato del historial trae su fuente: informe, página y cita.
5. Funcionamiento: dos informes del mismo emisor en la base, y el historial del segundo trae lo aprobado del primero.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en la fuga temporal.

## Fuera de alcance

Detectar alertas (D12).
