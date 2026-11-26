# D07c · Tipografía: jerarquía de títulos y negritas de inicio de párrafo

- **Archivos** (a confirmar en la revisión previa):
  - un módulo de lectura de la tipografía del PDF (tamaño, peso y color de cada línea), en la capa de entrada;
  - `backend/src/oversaight/base/fragmentos.py`: sección › subsección;
  - quizás una migración nueva (`fragmento` con su sección padre) y `config/sistema/secciones.yaml`;
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`.
- **Depende de:** D07b (categorías de sección, títulos falsos y barra lateral), D0b (`documento.leer`, `bbox`).
- **Va después de:** 03c-D07b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Recuperar lo que Docling no da: la **jerarquía** de los títulos (sección › subsección) y los **rótulos en negrita al
comienzo de un párrafo** («Suba de calificación:», «Caída del margen:»), sin reconvertir los PDF. Así un fragmento
puede decir, por ejemplo, «Perfil del negocio › Segmento Upstream», y la categoría de una subsección sin regla propia
sale de su sección padre.

Resultado esperado a primera vista: en un informe de FIX y en uno de Moody's, cada título con su nivel, y los rótulos
de inicio de párrafo separados del texto que los sigue.

## Revisión previa

### Lo visto en la exploración de D07b (2026-11-26)

- Docling 2.150 marca todos los títulos como `section_header` de nivel 1, en FIX y en Moody's.
- En el PDF se ven tres niveles. FIX: secciones en rojo, subsecciones en negrita negra y rótulos en negrita al
  comienzo del párrafo. Moody's: azul en mayúsculas (RESUMEN, CONTACTOS), azul en negrita (Fortalezas crediticias) y
  negrita negra (Estabilidad del sector, Escala).
- Los marcadores del PDF solo están en Moody's (26 de 30 en una muestra) y son parciales. El árbol de etiquetas del
  PDF (`StructTreeRoot`) es casi todo `/P`: los H1-H3 aparecen en pocos informes.
- La única fuente completa es la tipografía de cada línea (pdfplumber o PyMuPDF), cruzada con el `bbox` de los ítems de
  Docling.
- Los títulos de gráfico tienen la misma tipografía que las subsecciones (D07b los descarta por texto).

### Decisiones de la persona

1. **Librería:** pdfplumber (ya es dependencia) o PyMuPDF (licencia AGPL).
2. **Dónde vive la tipografía:** se lee al extraer, desde el PDF (pide el PDF, que hoy `extraer` no necesita), o se
   guarda en la ingesta (cambia el `config_hash` y pide reconvertir o un paso nuevo).
3. **Cuántos niveles** y cómo se guarda la sección padre en la base.
4. **Rótulos de inicio de párrafo:** ¿se guardan como subtítulo del fragmento o se dejan en el texto?
5. **Medición:** cobertura de la categoría antes y después, con las mismas reglas de D07b.

## Cambios

Se completan al cerrar la revisión previa.

## Criterios de aceptación

Se completan al cerrar la revisión previa.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
uv run oversaight cargar --run <run_id>
```

Después, la medición de la cobertura y una revisión independiente con subagentes (checklist de `specs/README.md`).

## Fuera de alcance

- Cambiar el modelo de layout de Docling o reconvertir el corpus.
- Embeddings y búsqueda vectorial (D07).
