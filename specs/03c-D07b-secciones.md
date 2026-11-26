# D07b · Secciones normalizadas de los fragmentos de texto

- **Archivos** (a confirmar en la revisión previa):
  - `config/sistema/secciones.yaml`: categorías y alias por calificadora;
  - `backend/src/oversaight/base/fragmentos.py`, y quizás un módulo de carga del YAML (capa 1, como `perfiles`);
  - `backend/src/oversaight/base/migraciones/0004_…sql`: la columna de la categoría (y la marca de texto
    repetido, si se decide así);
  - `backend/src/oversaight/base/leer.py`: filtro por categoría en `buscar`;
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md`.
- **Depende de:** D07a (tabla `fragmento`, `fragmentos.armar`, `cargar --run`), D0b (`documento.leer`).
- **Va después de:** 03b-D07a.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que cada fragmento de texto, además de su título literal (`seccion`), tenga una **categoría normalizada** igual
para todas las calificadoras, y que el texto que se repite igual en todos los informes (metodología, glosario,
analistas, contactos) quede marcado. Así la búsqueda y el RAG pueden pedir, por ejemplo, «la sensibilidad de la
calificación» de cualquier emisor sin conocer cómo la titula cada calificadora, y no devuelven el texto repetido.

**Primero se explora, después se decide.** Las categorías y los alias se arman después de recorrer los títulos de
**todos** los documentos del catálogo, no de una muestra. El punto de partida es la base que ya está llena (los
2115 informes, en `fragmento`), y donde haga falta se mira el `docling.json` de la ingesta.

Resultado esperado a primera vista:
- una tabla de cobertura por calificadora: qué parte de los fragmentos y del texto cae en cada categoría, y
  cuánto queda en `otra`;
- `buscar` con una categoría devuelve fragmentos de esa categoría en FIX y en Moody's;
- el texto repetido no aparece en la búsqueda, salvo que se lo pida.

## Revisión previa

### Lo visto (2026-11-26, base de la corrida `20261126-013706-extraccion-1bfca7`)

Cómo se arman hoy los fragmentos (`base/fragmentos.py`):
- Un ítem `title` o `section_header` de la capa body abre una sección, y su texto literal queda en `seccion`.
- Los ítems `text`, `paragraph`, `list_item` y `footnote` que siguen se juntan hasta 2000 caracteres. Una sección
  más larga se parte en el límite de un ítem.
- No hay jerarquía: un subtítulo reemplaza al título anterior.
- Quedan afuera las tablas, los `caption` y la furniture.
- En la base quedaron 56911 fragmentos de 2114 informes, de 930 caracteres en promedio, y 92 sin sección (el texto
  antes del primer título).

Problemas:
1. **Mucha variedad de títulos.** Hay 2403 títulos distintos, y 1154 aparecen en un solo informe.
2. **El mismo concepto con nombres distintos:**
   - **Mayúsculas:** «Factores de Riesgo» (258 informes) y «Factores de riesgo» (82); «Factores relevantes de la
     calificación» en tres variantes (1230, 25 y 15); «Metodología Utilizada.» (375) y «Metodología utilizada»
     (271); «RESUMEN» (375) y «Resumen» (272).
   - **Entre calificadoras:** FIX usa «Sensibilidad de la calificación» (1259) y Moody's, «Factores que pueden
     generar una mejora / un deterioro de la calificación» (313 / 366). FIX usa «Factores relevantes de la
     calificación» y Moody's, «Fortalezas crediticias» y «Debilidades crediticias» (631 / 633).
   - **Variantes de un tema:** ESG aparece como «Factores ESG» (84), «Factores ambientales, sociales y de
     gobierno corporativo (ESG)» (66) y la misma frase con otras mayúsculas (17).
3. **Texto repetido igual en todos los informes** (no aporta para RAG y tapa los resultados):
   - FIX (1275 informes): «Analistas» (1270), «Anexo II. Glosario» (1267), «Criterios Relacionados» (1260),
     «Informes Relacionados» (1199), «Fuentes» (1004), «Anexo IV. Dictamen de Calificación» (756);
   - Moody's (647 informes): «INFORME DE CALIFICACIÓN» (643), «SERVICIO AL CLIENTE» (476), «Información
     considerada para la calificación.» (376), «Definición de las calificaciones asignadas.» (376), «Metodología
     Utilizada.» (375), «CONTACTOS» (306).
4. **Títulos falsos de Docling:**
   - «La Perspectiva es Estable.» (505 informes de FIX) es una oración marcada como `section_header`;
   - «Finanzas Corporativas» (657) es el encabezado de página de FIX, pero quedó en la capa body.

   El texto que sigue a un título falso queda en una sección equivocada.
5. **Páginas de descargo legal al final.** Siguen entrando como fragmentos (anotado en «Abierto» de
   `docs/memoria.md`).

### Exploración obligatoria (antes de proponer categorías)

1. Sacar de la base todos los títulos distintos, por calificadora, con:
   - en cuántos informes aparecen y cuántos caracteres de texto tienen debajo;
   - en qué parte del informe aparecen (primeras páginas, cuerpo, anexos al final).
2. Agruparlos por forma normalizada (sin acentos, mayúsculas, puntuación final ni numeración de anexo, con
   `numbers.fold` si alcanza), y revisar a mano los grupos que cubren la mayor parte del texto.
3. Detectar lo repetido por contenido, no solo por título: fragmentos con el mismo texto (o casi) en muchos
   informes de la misma calificadora.
4. Detectar títulos falsos: los que terminan en punto, los muy largos, los que coinciden con un encabezado de
   página y los que aparecen en todas las páginas.
5. Mirar las calificadoras fuera de alcance (193 informes con `sin_extraccion`, que igual tienen fragmentos) para
   decidir si entran a las categorías o quedan en `otra`.
6. Con eso, proponer a la persona:
   - la lista cerrada de categorías;
   - los alias por calificadora;
   - el criterio de texto repetido y de título falso;
   - la cobertura que se espera.

### Decisiones de la persona (después de la exploración)

1. **Lista de categorías.** Punto de partida, para discutir:
   `fundamentos`, `sensibilidad`, `perfil_negocio`, `rentabilidad_flujos`, `liquidez_estructura`, `riesgos`,
   `esg`, `gobierno`, `calificaciones`, `anexo_financiero`, `otra`. ¿Conviene alinearlas con las categorías de
   factores de `catalog.FACTOR_CATEGORIES`?
2. **Texto repetido:** ¿una categoría más (`repetido`), una columna aparte, o no se guarda? ¿`buscar` lo saltea por
   defecto?
3. **Títulos falsos:** ¿se corrigen al armar los fragmentos (el texto pasa a la sección anterior) o solo se les da
   la categoría de la sección anterior?
4. **Jerarquía (sección › subsección):** ¿hace falta? Docling no da niveles confiables en estos PDF, así que
   depende de lo que muestre la exploración.
5. **Descargo legal:** ¿entra acá o queda aparte?
6. **Dónde vive el mapeo:** YAML en `config/sistema/` (como los perfiles), con alias exactos sobre la forma
   normalizada o con regex.
7. **Cobertura mínima** que tiene que alcanzar FIX y Moody's para cerrar la spec.

Riesgos:
- Un alias demasiado amplio mete texto en la categoría equivocada: la cobertura se revisa con ejemplos, no solo
  con el porcentaje.
- Cambiar cómo se cortan los fragmentos (por los títulos falsos) cambia `fragmento.orden`. Ninguna decisión se liga
  a un fragmento hoy, pero hay que revisarlo antes.

## Cambios

Se completan al cerrar la revisión previa. De partida:
1. La configuración de categorías y alias por calificadora, con su carga y validación.
2. La categoría (y la marca de texto repetido, si se decide) al armar cada fragmento, con una migración nueva.
3. Un filtro por categoría en `buscar`, y que lo repetido quede afuera por defecto si se decide.
4. Recargar la base con `oversaight cargar --run <run_id>` y medir la cobertura.

## Criterios de aceptación

Se completan al cerrar la revisión previa. De partida:
1. Los títulos que son variantes del mismo concepto, entre mayúsculas, acentos y calificadoras, dan la misma
   categoría.
2. Un título que no está en el mapeo queda `otra`, y nunca falla la carga.
3. `buscar` con una categoría devuelve solo fragmentos de esa categoría.
4. El texto repetido no aparece en `buscar` por defecto (si se decide así).
5. Funcionamiento: `extraer` y `cargar` sobre las fixtures dejan la categoría en cada fragmento.
6. Medición: la tabla de cobertura por calificadora queda en la ficha y alcanza lo que decidió la persona.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
uv run oversaight cargar --run <run_id>
```
La recarga no usa red ni GPU, y tarda unos minutos.

Después, la consulta de cobertura sobre la base, con su salida, y una ficha en `reports/experimentos/` si la
persona decide registrar la medición. Al final, una revisión independiente con subagentes (checklist de
`specs/README.md`).

## Fuera de alcance

- Embeddings y búsqueda vectorial (D07).
- Cambiar la ingesta de Docling (que el encabezado de FIX quede en la capa body es un tema de D0b).
- Extraer factores del texto (D04).
