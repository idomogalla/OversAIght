# D06c · Tarjetas reutilizables de alertas y monitoreo en la web

- **Archivos:**
  - ya implementados en `feat/tarjetas-alerta`: `frontend/componentes/tarjetas_alerta.py`,
    `frontend/componentes/_tarjetas_alerta_aux.py` y `backend/tests/funcionamiento/test_tarjetas_alerta.py`;
  - integración pendiente tras mergear `09c-D06b` (PR #41) y `09d-D08a`: `frontend/paginas/alertas.py`,
    `frontend/paginas/ficha_emisor.py` (`_alertas`), `frontend/paginas/en_vivo.py` y
    `backend/tests/funcionamiento/test_ui_smoke.py`;
  - documentación al cerrar: `SPECS.md`, `specs/CHANGELOG.md`, `specs/historial.md` y `CHANGELOG.md`.
- **Depende de:** D0j (tablas `monitoreo` y `monitoreo_causa`, vistas `v_ultimo_monitoreo` y `v_alerta`), D07e
  (`oversaight.revision.listar_alertas`), D06b (web de la demo) y D08a (flujo en vivo).
- **Va después de:** 09d-D08a (puede enchufarse en `alertas.py` y `ficha_emisor.py` apenas entre `09c-D06b`, y en
  `en_vivo.py` junto con o después de `09d-D08a`).
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Unificar y elevar la presentación de alertas y resultados del monitoreo en toda la interfaz Streamlit con un
componente nativo reutilizable, sin HTML/CSS frágil y sin duplicar lógica entre pantallas.

### Parte 1 · Ya implementada en el PR `feat/tarjetas-alerta`
- `frontend/componentes/tarjetas_alerta.py` (+ helpers puros en `_tarjetas_alerta_aux.py`) expone tres funciones
  públicas tolerantes a `dict`, `Mapping`, `sqlite3.Row` y modelos Pydantic (`listar_alertas`, filas de
  `v_ultimo_monitoreo` / `v_alerta` o JSON de `monitoreo/salida.py`):
  - `render_tarjeta_alerta(alerta, causas=None, *, mostrar_emisor=True)`: tarjeta (`st.container(border=True)`) con
    encabezado, bloque destacado de baja (`nota_anterior → nota_nueva` y magnitud en notches), resumen ejecutivo con
    badge de origen (`LLM verificado` vs. `Plantilla determinística`), causas verificadas con página y cita literal
    en blockquote (`>`), y expander «Trazabilidad técnica» (causas descartadas con motivo, modelo, tokens, costo,
    duración y eventos observables).
  - `render_estado_monitoreo(ejecucion, causas=None, *, mostrar_emisor=True)`: delega a `render_tarjeta_alerta` si
    `alerta` está activa (`True`/`1` o `motivo == "downgrade"`); si no, muestra tarjeta de estado normal con motivo
    legible (`sin_cambio`, `upgrade`, `sin_anterior`, etc.), calificación vigente y metadata básica.
  - `render_lista_alertas(alertas, *, mostrar_emisor=True)`: estado vacío (`st.info`) o tira superior de KPIs
    (`st.metric`: alertas activas, emisores afectados si `mostrar_emisor=True`, mayor baja en notches) + tarjetas.
- Cubierta con 5 tests `AppTest.from_function` sobre SQLite v17 en
  `backend/tests/funcionamiento/test_tarjetas_alerta.py`.

### Parte 2 · Integración pendiente post-merge de PR #41
Conectar el componente en las tres pantallas que muestran resultados del monitoreo, reemplazando el renderizado
plano actual sin cambiar las consultas ni la base.

Resultado esperado a primera vista: en **Alertas**, KPIs arriba y tarjetas completas con citas; en **Emisores**,
tarjetas compactas sin repetir el nombre del emisor; y en **En vivo**, el resultado del paso de monitoreo (haya
alerta o no) con trazabilidad verificable.

## Revisión previa

Qué consultar antes de integrar:
- `frontend/paginas/alertas.py` (`_monitoreo`), `frontend/paginas/ficha_emisor.py` (`_alertas`),
  `frontend/paginas/en_vivo.py`, `frontend/componentes/estado.py` (`leer_alertas`) y
  `backend/src/oversaight/revision/consultas.py` (`listar_alertas`).

Incongruencias a revisar al integrar:
1. `leer.alertas` (usado por `revision.listar_alertas`) devuelve solo causas aceptadas y no incluye las columnas
   técnicas (`modelo`, `tokens_*`, `costo_usd`, `duracion_ms`) ni causas descartadas; la tarjeta ya tolera su
   ausencia, pero si se quiere poblar «Trazabilidad técnica» en `Alertas` o `Emisores`, decidir si se amplía la
   lectura o se deja esa trazabilidad completa solo en `En vivo` (que lee el JSON o `v_ultimo_monitoreo`).
2. En `frontend/paginas/alertas.py` (tras `09c-D06b`), las pastillas superiores de eventos observables conviven con
   la tira de KPIs de `render_lista_alertas`: evitar duplicar el conteo de alertas del monitoreo.

## Cambios

1. **`frontend/paginas/alertas.py`:** reemplazar el bucle interno de `_monitoreo(alertas)` por
   `render_lista_alertas(alertas, mostrar_emisor=True)`, conservando debajo `_cambios(...)` para los eventos
   observables y sin repetir el contador de alertas si ya aparece en la tira de KPIs.
2. **`frontend/paginas/ficha_emisor.py`:** en `_alertas(ruta_str, cuit)`, reemplazar el `st.error(...)` plano por
   `render_tarjeta_alerta(a, mostrar_emisor=False)` por cada alerta del emisor (o `render_lista_alertas` sin KPIs
   repetidos), manteniendo la tabla de eventos observables del emisor debajo.
3. **`frontend/paginas/en_vivo.py` (al implementar o tras `09d-D08a`):** al finalizar el paso de monitoreo del
   flujo, renderizar el resultado con `render_estado_monitoreo(resultado_monitoreo, causas, mostrar_emisor=True)`
   (cubre tanto `alerta=1` como `alerta=0` con motivo legible y trazabilidad completa).
4. **`backend/tests/funcionamiento/test_ui_smoke.py`:** agregar un caso que siembre al menos una alerta en
   `monitoreo` y `monitoreo_causa` y verifique el renderizado integrado en `alertas.py` y `ficha_emisor.py` sin
   excepciones.
5. **Documentación de cierre:** actualizar la entrada de Alertas/Emisores en `SPECS.md`, agregar la fila `09e · D06c`
   como `cerrada` en `specs/CHANGELOG.md` y su resumen en `specs/historial.md`, y actualizar `CHANGELOG.md`.

## Criterios de aceptación

1. `render_lista_alertas` muestra estado vacío (`st.info`) sin alertas y, con alertas, KPIs (`Alertas activas`,
   `Emisores afectados` cuando `mostrar_emisor=True`, `Mayor baja`) y todas las tarjetas. *(Ya verificado en
   `test_tarjetas_alerta.py`.)*
2. `render_tarjeta_alerta` renderiza transición de notas, notches, resumen con badge de origen (`LLM verificado` /
   `Plantilla determinística`), causas verificadas con página y blockquote, y expander «Trazabilidad técnica»,
   aceptando `dict`/`Mapping`/`sqlite3.Row` y modelos Pydantic con `mostrar_emisor=True|False`. *(Ya verificado.)*
3. `render_estado_monitoreo` delega a `render_tarjeta_alerta` cuando `alerta=1` y muestra tarjeta de estado normal
   con motivo legible y calificación vigente cuando `alerta=0`. *(Ya verificado.)*
4. `frontend/paginas/alertas.py` renderiza las alertas del monitoreo usando `render_lista_alertas` sin excepciones
   con base vacía y con al menos una alerta real.
5. `frontend/paginas/ficha_emisor.py` renderiza las alertas del emisor elegido con `mostrar_emisor=False` sin
   duplicar el nombre del emisor y conservando los eventos observables.
6. `frontend/paginas/en_vivo.py` muestra el resultado del paso de monitoreo con `render_estado_monitoreo` tanto
   para ejecuciones con baja como sin alerta.

## Verificación

```powershell
uv run --no-sync ruff check
uv run --no-sync ruff check frontend
uv run --no-sync pytest -q backend/tests/test_docs.py backend/tests/test_repo_rules.py
uv run --no-sync pytest -q backend/tests/funcionamiento/test_tarjetas_alerta.py
uv run --no-sync pytest -q backend/tests/funcionamiento/test_ui_smoke.py
```

Comprobación visual local tras integrar:
```powershell
uv run --no-sync streamlit run frontend/app.py
```
Revisar una alerta real en **Alertas**, en la ficha del emisor en **Emisores**, y el cierre de un flujo en **En
vivo**. Revisión independiente (checklist de `specs/README.md`) antes de cerrar.

## Fuera de alcance

- Modificar el esquema SQLite (`monitoreo` / `monitoreo_causa`), el agente `oversaight.monitoreo` o nuevos
  disparadores de alertas (D12).
- Agregar CSS personalizado o componentes HTML nuevos para estas tarjetas (usan solo widgets nativos de Streamlit).
- Cambiar el flujo de ejecución en segundo plano de `oversaight flujo` (D08a).
