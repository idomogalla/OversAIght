# D06b · La web de la demo: bandeja como lista de tareas, recorte del PDF y buscador

- **Archivos:**
  - `frontend/` (`app.py`, `paginas/`, `componentes/`) y `.streamlit/config.toml` (tema);
  - `backend/src/oversaight/revision/` (consultas del buscador y recorte de la página del PDF);
  - tests unitarios y de funcionamiento (`test_ui_smoke.py`);
  - `SPECS.md` (sección de la interfaz), `ARCHITECTURE.md` y `DISTANCIA.md`.
- **Depende de:** D06 (interfaz web), D07 y D07e (datos versionados y revisión como versiones).
- **Va después de:** 09b-D07e.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

La web es para una demo: tiene que ser obvia de usar. Hoy la bandeja pide elegir un dato de un desplegable, leer
un visor de texto que no se parece al PDF y buscar informes por `doc_id` exacto. Esta spec la ordena en tres
páginas y la vuelve una lista de tareas:
- **Bandeja:** cada dato pendiente es una fila (emisor · dato · valor · motivo). Con la flechita se despliega ahí
  mismo: los campos editables del dato, el **recorte del PDF** donde está la cita, con el renglón resaltado, y dos
  botones: **✓** (sin cambios confirma; con cambios, guarda la corrección) y **✗** (no está en el informe). Arriba,
  los informes pendientes (CUIT o fecha) con la misma lógica.
- **Emisores:** un buscador; la ficha del emisor (notas, ratios, montos), la historia de cada dato, sus alertas y
  la búsqueda en el texto de sus informes. Los totales del corpus quedan arriba.
- **En vivo:** la página del flujo de un informe; la llena 09d-D08a.
- **Buscador único:** un campo con autocompletado que encuentra por parte del nombre, el CUIT (con o sin guiones)
  o el `doc_id`, en la bandeja y en Emisores.

Resultado esperado a primera vista: abrir la bandeja, desplegar un dato, ver en el recorte del PDF que el valor es
el correcto y confirmarlo con un clic; buscar «cresud» y llegar a su ficha.

## Revisión previa

Qué consultar: `frontend/paginas/bandeja_hitl.py`, `frontend/componentes/formularios.py`,
`revision/consultas.py` (`listar_pendientes`, `item`), la evidencia de cada versión (`pagina`, `bbox`) y dónde
están los PDF (`catalogo.archivo` bajo `data/corpus/pdf/`, también en el servidor, en solo lectura para la web).

Decisiones respondidas (2026-12-02):
1. **Stack:** Streamlit rediseñado (sin framework nuevo); tema claro y sobrio con un acento azul petróleo, verde
   y rojo solo para ✓, ✗ y alertas, en `.streamlit/config.toml`, sin CSS a mano.
2. **Bandeja:** lista de filas desplegables, no dos paneles ni agrupada por informe.
3. **PDF:** recorte de la zona de la cita (no un visor completo); un enlace abre el PDF entero en otra pestaña.
4. **Navegación:** tres páginas, «En vivo», «Bandeja» y «Emisores»; Resumen y Alertas pasan a secciones.
5. **Buscador:** un solo campo que busca todo, con autocompletado.
6. **Fila plegada:** emisor · dato · valor · período · motivo, con el motivo en palabras simples y un color
   («Falta el cierre», «Falta la escala», «Leída dos veces», «Completada por IA»).
7. **Recorte:** el bloque entero de la cita (la tabla con sus encabezados de período y escala, o el párrafo), con
   el renglón resaltado.
8. **Prototipo aprobado:** barra superior con el nombre, las tres páginas (la bandeja con su total) y el buscador;
   en la bandeja, los informes pendientes arriba («✓ El catálogo está bien» / «Corregir») y debajo las filas
   (emisor · dato · valor · período · motivo en color); desplegada, los campos a la izquierda y el recorte a la
   derecha, «✓ Confirmar» que pasa a «✓ Guardar corrección» al tocar un campo, «✗ No está en el informe» y un aviso
   al guardar. Emisores: los totales en una fila, el buscador con sugerencias, la ficha (nota vigente, un ratio
   por ejercicio en barras, notas por informe, alertas), la historia de un dato como fila de pasos y la búsqueda
   en el texto. Tipografía Inter, fondo gris muy claro, tarjetas blancas con borde suave.

## Cambios

1. `frontend/app.py`: navegación de tres páginas y tema en `.streamlit/config.toml`; se borran las páginas y los
   componentes que dejan de usarse (`resumen.py`, `alertas.py`, `visor_texto.py` si nada lo usa).
2. Bandeja: lista de filas desplegables (decisión 6), paginada; los campos editables de cada tipo de dato (los de
   `formularios.py`); **✓** guarda `confirmar` si nada cambió y `corregir` con lo cambiado si no; **✗** guarda
   `no_esta`. Después de guardar, un aviso (`st.toast`, que sobrevive a la recarga) y el dato sale de la lista.
3. `revision`: el recorte de la página del PDF con el bloque de la cita (la tabla o el párrafo de su `bloque_ref`,
   con la caja que guarda la ingesta) y el renglón de la evidencia resaltado, como imagen PNG (`pypdfium2`, que ya
   viene con Docling); sin caja (un dato del LLM), la página entera reducida.
4. `revision`: la búsqueda de emisores e informes por parte del nombre (sin tildes), CUIT o `doc_id`, sin holdout
   fuera de producción; la usan la bandeja (filtra) y Emisores (abre la ficha).
5. Emisores: totales del corpus, ficha, historia de un dato, alertas y búsqueda en el texto, en una página.
6. Informes pendientes como sección de la bandeja, con ✓ (confirmar el catálogo) y la corrección de CUIT y fecha.

## Criterios de aceptación

1. La bandeja lista cada dato pendiente como una fila; al desplegarla se ven los campos editables de su tipo y el
   recorte del PDF de su cita.
2. ✓ sin cambios guarda `confirmar`; ✓ con un campo cambiado guarda `corregir` solo con lo cambiado; ✗ guarda
   `no_esta`. En los tres casos aparece un aviso y el dato sale de la bandeja.
3. El recorte muestra el bloque de la cita (tabla o párrafo) de su página, con el renglón de la evidencia
   resaltado; sin caja, la página entera.
4. El buscador encuentra un emisor por parte de su nombre sin tildes, por su CUIT con o sin guiones y un informe
   por su `doc_id`, y no devuelve el holdout fuera de producción.
5. Emisores muestra los totales, la ficha, la historia de un dato y las alertas del emisor elegido.
6. Funcionamiento: la web recorre las tres páginas sin errores y confirmar un dato desde la bandeja deja su versión
   `revision`.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona abre la web sobre la copia del servidor y revisa unos datos desde la bandeja:
```powershell
$env:OVERSAIGHT_BASE = "artifacts/base/servidor/prueba.sqlite"
uv run --no-sync streamlit run frontend/app.py
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que el recorte no lea PDF del
holdout fuera de producción y en que ✓ no guarde una corrección vacía.

## Fuera de alcance

- El botón que corre el flujo y la página «En vivo» (09d-D08a).
- Cambiar qué se revisa o cómo rutea el router (D07).
- La re-auditoría a ciegas (desactivada en D07e).
