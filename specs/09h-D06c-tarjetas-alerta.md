# D06c · Trazabilidad técnica del monitoreo y alertas de la ficha en la web

- **Archivos:** `backend/src/oversaight/base/leer.py` (`descartadas`), `backend/src/oversaight/revision/consultas.py`
  (`ultimo_monitoreo`), `frontend/paginas/alertas.py` (`trazabilidad`, `renglon_alerta`), `frontend/paginas/en_vivo.py`
  (`_monitoreo`), `frontend/paginas/ficha_emisor.py` (`_alertas`), `backend/tests/funcionamiento/test_ui_smoke.py`;
  documentación: `SPECS.md`, `DISTANCIA.md`, `CHANGELOG.md`, `specs/CHANGELOG.md` y `specs/historial.md`.
- **Depende de:** D0j (`monitoreo`, `monitoreo_causa`, `v_ultimo_monitoreo`), D06b (tarjetas HTML de
  `frontend/componentes/tarjetas.py`) y D08a (página «En vivo»).
- **Va después de:** `09g-D08a`.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que quien mira una alerta pueda ver cómo se obtuvo (modelo, tokens, costo, tiempos y causas que el control de
citas descartó) y que la ficha del emisor muestre sus alertas como la página «Alertas», con el diseño de D06b.

Primero se probó un componente propio con widgets nativos de Streamlit. Se descartó: duplicaba las tarjetas HTML de
`main` (D06b) y deformaba el texto de los informes (`$` como LaTeX). De él queda lo único que sumaba: la
trazabilidad técnica.

## Revisión previa

- `revision.ultimo_monitoreo` (el que leen «Alertas» y «En vivo») traía las columnas técnicas de
  `v_ultimo_monitoreo`, pero solo las causas aceptadas: las descartadas están en `monitoreo_causa` con
  `aceptada = 0` y su `error`.
- `tarjetas.ajustes` (renglones nombre/valor) y `tarjetas.avisos` alcanzan para dibujarla: no hace falta una
  tarjeta nueva.
- La ficha del emisor mostraba cada alerta con `st.error` y el resumen sin escapar (Markdown: un `$` abría LaTeX).

## Cambios

1. **`base/leer.py`:** `descartadas(conexion, monitoreo_id)`, las causas con `aceptada = 0`, por ronda y posición.
2. **`revision.ultimo_monitoreo`:** suma `descartadas` junto a `causas`.
3. **`paginas/alertas.py`:** `trazabilidad(resultado)`, un desplegable cerrado «Trazabilidad técnica» con
   `tarjetas.ajustes` (modelo, tokens, costo en USD con 4 decimales redondeado hacia arriba, duración y la del
   LLM, rondas de control, extracción y hora local; lo que falta no se muestra) y las descartadas con `tarjetas.avisos` (enunciado, página y motivo). Va en el informe
   del monitoreo. La tarjeta roja de cada alerta pasa a `renglon_alerta(a, i, nueva)`, que devuelve si se apretó.
4. **`paginas/en_vivo.py`:** `_monitoreo` llama a `alertas.trazabilidad` después de las causas.
5. **`paginas/ficha_emisor.py`:** `_alertas` dibuja cada alerta con `alertas.renglon_alerta`; apretarla abre el
   informe del monitoreo en «Alertas» (`alertas.ir_al_informe`).

## Criterios de aceptación

1. El informe del monitoreo en «Alertas» y el final de «En vivo» muestran «Trazabilidad técnica» con los datos
   técnicos que la ejecución tiene y sus causas descartadas con su motivo; un dato faltante no aparece.
2. Todo texto de la base que entra en la trazabilidad pasa por `html.escape`.
3. La ficha del emisor muestra sus alertas con la tarjeta roja de «Alertas», y apretarla abre su informe del
   monitoreo.
4. No hay componente de tarjetas aparte de `frontend/componentes/tarjetas.py`.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```

Comprobación visual (la persona): `uv run --no-sync streamlit run frontend/app.py`, abrir una alerta real en
**Alertas** y desplegar «Trazabilidad técnica»; en **Emisores**, la ficha de un emisor con alerta y su tarjeta;
y el cierre de un flujo en **En vivo**.

## Fuera de alcance

- Cambiar el esquema SQLite, el agente `oversaight.monitoreo` o los disparadores de alertas (D12).
- Mostrar la trazabilidad en la lista de «Alertas» (`listar_alertas` no la lee): solo en el informe.
