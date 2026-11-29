# Ingesta determinística: del PDF a los fragmentos de texto

Este documento explica, para una persona que no estuvo en las decisiones, cómo el sistema convierte un informe de
calificación en PDF en texto ordenado y clasificado, **sin usar un LLM**, y por qué se hizo así. Cada decisión dice
qué se eligió, qué se descartó, con qué evidencia y cuándo conviene revisarla.

- Las reglas exactas (umbrales, orden de los pasos) están en [`SPECS.md`](../../../../SPECS.md), «Sistema: ingesta
  con Docling» y «Texto narrativo». Si este documento y el código no coinciden, manda el código.
- Las tablas (notas, indicadores) siguen otro camino: las leen las reglas de extracción (`SPECS.md`, «Sistema:
  reglas de extracción»). Acá se trata solo el texto narrativo: los párrafos que explican la calificación.
- Las columnas de la base están en [`base/README.md`](../base/README.md).
- Entre paréntesis va la spec que tomó cada decisión (D0b, D07a…). Las specs se borran al cerrarse; su registro de
  cierre, con los desvíos, está en `specs/CHANGELOG.md`.

## En una mirada

```
PDF
 │  1. Docling convierte el PDF                         oversaight ingestar
 │     ítems con etiqueta (título, párrafo, lista…), capa (cuerpo o encabezado/pie),
 │     página, caja y orden de lectura; OCR de zonas si alguna página queda casi sin texto
 │  2. La tipografía mira las letras del PDF (PyMuPDF)  misma etapa de ingestar
 │     tipografia.json: qué título es sección y cuál subsección, qué títulos
 │     partió Docling en dos líneas y qué párrafos empiezan con un rótulo en negrita
 ▼
artifacts/ingesta/<doc_id>/<config_hash[:12]>/   (docling.json + tipografia.json + documento.md)
 │  3. documento.leer junta las dos cosas
 │  4. base.fragmentos arma los fragmentos              oversaight extraer o cargar
 │     descarta títulos falsos, el descargo legal, tablas y encabezados;
 │     cada texto va bajo su título, en su columna y con su sección padre
 │  5. Cada fragmento recibe una categoría              config/sistema/secciones.yaml
 ▼
tabla fragmento (+ búsqueda FTS5)  →  base.leer.buscar
```

Todo es determinístico: el mismo PDF y la misma configuración dan siempre los mismos fragmentos. Por eso se puede
medir un cambio comparando la base de antes con la de después (ver «Cómo medir un cambio»).

## Qué hace cada paso, en palabras

**1. Docling.** Convierte el PDF en un `DoclingDocument`: una lista de ítems con su tipo («section_header»,
«text», «list_item», «footnote», «caption»…), su capa («body» para el cuerpo; «furniture» para encabezados y pies
de página), su página, su caja (las coordenadas en la página) y su orden de lectura. Docling hace bien el orden de
lectura y las tablas, pero tiene tres limitaciones que el resto del recorrido corrige: marca todos los títulos en
el mismo nivel, corta en dos un título largo y no distingue el comienzo en negrita de un párrafo.

**2. Tipografía.** Abre el mismo PDF con PyMuPDF y, para cada ítem, mira las letras que caen dentro de su caja:
tamaño, negrita y color. Con eso decide:
- **sección o subsección.** En FIX las secciones van en rojo y en Moody's en azul; un título gris o negro es
  subsección, salvo que sea tan grande como el título en color más grande del informe;
- **títulos partidos.** Dos líneas seguidas con la misma letra, una debajo de la otra, que forman un solo título;
- **rótulos.** El comienzo en negrita de un párrafo que termina en «:» («Sólido perfil operativo:»).

El resultado va a `tipografia.json`, al lado del artefacto de Docling, sin tocarlo.

**3. Lectura.** `documento.leer` aplica `tipografia.json` sobre el documento de Docling y entrega cada ítem con su
nivel (1 o 2) y su rótulo.

**4. Fragmentos.** Recorre los ítems del cuerpo en orden de lectura y arma trozos de texto de hasta 2000
caracteres, cada uno bajo su sección (un párrafo solo que ya pasa de 2000 queda entero). En el camino:
- descarta los **títulos falsos**: encabezados repetidos, fechas, oraciones sueltas que Docling marcó como
  título;
- ubica cada texto bajo el título de su **columna**, para que la barra lateral de la portada no se quede con el
  texto principal;
- anota la **sección padre** de cada subsección;
- abre un fragmento nuevo en cada **rótulo**;
- saltea el **descargo legal**;
- guarda aparte el **texto anterior al primer título**.

**5. Categoría.** Cada fragmento recibe una de 17 categorías («fundamentos», «rentabilidad_flujos»,
«administrativo»…) según su título, por regex de `config/sistema/secciones.yaml`. Una subsección sin regla propia
hereda la de su sección. Dos categorías son **texto fijo** (metodología y glosario; contactos, analistas y
portada): se guardan, pero la búsqueda las saltea si no se las pide.

## Decisiones

### Docling y el artefacto

1. **Docling es el único conversor del sistema; `pdftotext` queda en experimentos** (D0b).
   - *Por qué:* conserva tablas, celdas, cajas y procedencia de cada ítem, que hacen falta para citar la página y
     la posición de cada dato.
   - *Revisar si:* aparece otro conversor que dé lo mismo más rápido, o Docling cambia su formato.
2. **El artefacto se guarda y se reutiliza por `doc_id` y hash de la configuración** (D0b y D0c).
   - *Por qué:* convertir con Docling es lo más caro del recorrido; otra configuración va a otra carpeta, así que
     nunca se lee un artefacto ajeno.
3. **OCR con disparo por página:** primero sin OCR; si alguna página tiene menos de 50 caracteres no blancos (en
   textos y celdas), se reconvierte el PDF entero con el OCR de zonas de Docling, que lee solo las regiones con
   imagen y conserva la capa de texto del resto; `paginas_ocr` dice qué páginas lo dispararon (D0b).
   - *Por qué:* casi todos los informes traen capa de texto y el OCR es lento y menos fiel.
   - *Costo:* en una página con OCR no hay tipografía (PyMuPDF no ve letras), así que queda en un solo nivel y sin
     rótulos.
   - *Revisar si:* aparecen informes escaneados, o los tres informes con texto ilegible anotados en `docs/memoria.md`.

### Fragmentos

4. **Fragmentos por sección, con código propio, hasta 2000 caracteres** (D07a).
   - *Qué da:* cada fragmento lleva su sección, sus páginas y la referencia a los ítems de Docling de donde salió;
     una sección larga se parte entre ítems, nunca a mitad de un párrafo (por eso un párrafo de más de 2000
     caracteres queda entero en su fragmento).
   - El motivo de no usar un fragmentador de librería no quedó escrito.
5. **Los fragmentos se arman también para un informe pendiente de revisión** (D07a).
   - *Por qué:* el texto no depende de que los números estén aprobados.
   - *Costo:* la búsqueda solo devuelve informes vigentes, así que el texto de un pendiente no aparece hasta que se
     confirma.
6. **Las tablas, los pies de tabla y los encabezados y pies de página no van a los fragmentos** (D07a).
   - *Por qué:* las tablas ya las leen las reglas como datos, y los encabezados se repiten en cada página.
7. **Los títulos falsos se corrigen al armar los fragmentos, no en la ingesta** (D07b).
   - *Qué es falso:* lo que reconoce una regex de `falsos`, el comienzo de un encabezado o pie del mismo informe
     (no la igualdad: Docling suele cortar el encabezado) o un título repetido en 3 páginas o más.
   - *Por qué al armar:* cambiar una regla no pide reconvertir ni volver a correr la tipografía.
8. **Cada texto va bajo el último título de su columna, en la página actual o la anterior** (D07b).
   - *Por qué:* en la portada de Moody's la barra lateral (contactos, notas) y la columna principal se intercalan
     en el orden de lectura.
   - *Evidencia:* lo encontró la revisión independiente de D07b.
9. **El descargo legal no se guarda** (D07b).
   - *Por qué:* es el mismo texto en todos los informes de una calificadora y no dice nada del emisor.
   - *Revisar si:* alguien necesita auditar el descargo vigente a una fecha.

### Categorías

10. **Taxonomía propia, cerrada, de 17 categorías, igual para todas las calificadoras** (D07b).
    - *Cómo salió:* recorriendo los 1922 informes de FIX y Moody's y comparando 16 PDF contra Docling.
    - Las temáticas reusan los nombres de `FACTOR_CATEGORIES` donde el tema coincide, sin cambiar esa lista.
    - *Meta:* `otra` (lo que ninguna regla reconoce) por debajo del 5 % del texto.
    - *Revisar si:* entra otra calificadora, o la lectura de factores (D04) necesita otra partición.
11. **El texto fijo se guarda, y la búsqueda lo saltea salvo que se lo pida** (D07b).
    - *Qué es:* `metodologia_glosario` y `administrativo`.
    - *Por qué:* sirve de contexto y para auditar, pero se repite entre informes y ensucia la búsqueda. No hay una
      columna «repetido»: alcanza con la categoría.
12. **El anexo del dictamen de FIX va a `calificaciones` y no se saltea** (D07b).
    - *Por qué:* trae las definiciones de las notas asignadas.
    - *Costo:* es el 17,3 % del texto de FIX.
13. **Una subsección sin regla propia hereda la categoría de su sección** (D07c).
    - *Ejemplo:* «Perfil del Negocio › Segmento Ganadero» queda en `posicion_competitiva`.
    - Una subsección **cuya sección es texto fijo** hereda siempre, aunque una regla la reconozca (D07d): así, en
      la portada nueva de Moody's, «INFORME DE CALIFICACIÓN › CALIFICACIONES ACTUALES (*)» queda en
      `administrativo`, porque la tabla de notas ya la leen las reglas de extracción.
14. **El texto anterior al primer título toma una categoría por calificadora** (`sin_titulo` en `secciones.yaml`)
    (D07d).
    - *Por qué no una sola regla:* ese texto significa cosas distintas según la calificadora.
      - En FIX son los factores relevantes de 6 informes que no traen ese título (AESA, AGROFINA): van a
        `fundamentos`, porque esconderlos ocultaría justo lo que la lectura de factores tiene que leer.
      - En Moody's es la portada del formato viejo, hasta 2024-H1 (fecha, nota «(*)», teléfonos): va a
        `administrativo`.
    - La calificadora es la de la extracción.
    - *Costo:* 17 informes de Moody's sin extracción quedan en `otra`; 3 informes `-SD-` ilegibles que la
      extracción tomó como Moody's van a `administrativo`.
    - *Revisar:* está en «Abierto» de `docs/memoria.md`.
15. **Las oraciones que Docling toma por título no se corrigen con una regla nueva** (D07d).
    - *Ejemplos:* «AA-(arg) /Estable», «Asimismo, se confirmó la Perspectiva Estable.».
    - *Por qué:* como subsección heredan la categoría correcta de su padre; solo queda feo el texto de `seccion`.
    - *Evidencia:* en la corrida completa son 14 fragmentos, así que no se sumó nada a `falsos`.
    - *Revisar si:* crecen, o alguien muestra `seccion` a un usuario.

### Tipografía

16. **La jerarquía propia de Docling se descartó** (D07c).
    - *Evidencia:* se probó reconvirtiendo un FIX y un Moody's. El nivel cambiaba de un documento a otro, no ve el
      color ni los rótulos y tardaba ~100 s por informe.
17. **La tipografía se lee con PyMuPDF** (D07c).
    - *Alternativas descartadas:* pdfplumber (~2 s por informe) y pypdfium2 (daba mal el tamaño en Moody's).
    - *Licencia:* AGPL-3.0, aceptada por la persona.
    - *Revisar si:* el sistema se distribuye con otra licencia; hay licencia comercial de Artifex.
18. **La tipografía va en un archivo aparte, `tipografia.json`, sin reconvertir** (D07c).
    - *Por qué:* no cambia el `config_hash` ni el artefacto de Docling, así que no hay que reconvertir. Rehacerla
      para los 2115 informes de la corrida del 2026-11-26 tardó ~19 min en CPU (no se volvió a medir).
    - Tiene versión propia (`VERSION_TIPOGRAFIA`, hoy 2): al subirla, la próxima `ingestar` la reescribe.
19. **Dos niveles de título más el rótulo, y nada más** (D07c).
    - No se promueven a título los párrafos enteros en negrita: los que se vieron eran todos falsos positivos.
    - *Revisar si:* hace falta un tercer nivel (hoy fuera de alcance).
20. **La regla de nivel es genérica, sin configuración por calificadora** (D07c y D07d).
    - *Regla:* si el informe tiene algún título en color, un título gris o negro es subsección, salvo que su tamaño
      iguale o supere al del título en color más grande.
    - *Qué es «en color»:* los canales RGB difieren en 64 o más.
    - *Por qué el tamaño (D07d):* «RESUMEN» de la portada nueva de Moody's va en negro de 12 pt, el tamaño de las
      secciones azules; sin la regla quedaba como subsección huérfana y sus fortalezas caían en `otra`.
    - *Evidencia:* la regla quedó porque, en la corrida completa, ninguna sección que una regla reconoce cambió de
      categoría sin explicación. El cambio de categoría que trajo fuera de FIX y Moody's fue SPAZIOS-UNT: 9 secciones pasaron de
      `otra` a `instrumentos`, porque heredan de un título grande que ahora es sección.
21. **La sección padre se busca en la misma franja horizontal** (D07c).
    - *Por qué:* la medición encontró subsecciones de la barra lateral de Moody's colgando de la columna
      principal, y 4 fortalezas de TELECOM-ML-20260428 que pasaban a `administrativo`.
22. **Un título partido pide condiciones estrictas** (D07d).
    - *Condiciones:* dos títulos seguidos de la misma página, con la misma letra, franjas horizontales que se
      superponen, el mismo bloque de PyMuPDF, a no más de un renglón, la segunda línea no más ancha
      que la primera y la primera de al menos 20 tamaños de letra (`LARGO_PARTIDO`, unas 40 letras).
    - *Evidencia:* con solo «misma letra y debajo», en una muestra de 250 informes 35 de 41 uniones eran dos títulos
      distintos apilados («Otras consideraciones» + «Consideraciones ambientales…»); con las condiciones quedaron
      4, todas verdaderas. En la corrida completa: 16 uniones, 15 verdaderas. La falsa, en ALUAR-FIX-20221005
      («EMISOR: …» + «FECHA DEL CONSEJO: …»), no tiene efecto porque ese informe no tiene fragmentos.
    - *Costo:* si Docling puso la primera línea en otro lugar del orden de lectura, no se une.
23. **Se guardan todos los rótulos, y quien los usa filtra por categoría** (opción A, D07d).
    - *Por qué:* el rótulo es un dato del PDF (negrita que termina en «:»), no depende del tema.
    - *Alternativa descartada:* no guardarlo en el texto fijo. Pedía una lista de categorías aparte y no resolvía
      «Categoría A(arg):» del dictamen.
    - *Costo:* los glosarios quedan partidos en un fragmento por término.
    - *Para la lectura de factores (D04):* los candidatos son los rótulos de `fundamentos`. En Moody's también
      desde 2026, cuando el RESUMEN empezó a abrir cada factor con un rótulo.
24. **Los rótulos se comparan en NFKC** (D07d).
    - *Por qué:* PyMuPDF da la ligadura «ﬁ» como un carácter y Docling como dos letras; sin normalizar, el conteo
      cortaba el rótulo antes del «:».
    - *Evidencia:* 11 rótulos recuperados en Moody's de 2026.
    - Un `list_item` no tiene rótulo (empieza con la viñeta). Cuando una sección se parte por los 2000 caracteres,
      el fragmento que sigue tampoco lleva rótulo, aunque siga el mismo párrafo rotulado.
25. **Si PyMuPDF no abre un PDF, el informe se ingiere igual, sin tipografía** (D07d).
    - Queda un evento `error` en `eventos.jsonl`, no cuenta como fallido y no se escribe `tipografia.json`, así que
      la próxima `ingestar` lo reintenta.
    - Solo se toma así el error de archivo de PyMuPDF (`tipografia.NoAbre`); cualquier otro sigue siendo un fallido,
      para no tapar errores del código.
    - En los 2258 informes de `dev` y `test` no pasó nunca: todos tienen `tipografia.json`.

## Lo que se sabe que queda mal

Está en `SPECS.md`, «Texto narrativo › Lo que se sabe que queda mal», y lo que espera una decisión, en «Abierto» de
`docs/memoria.md`. Lo más visible:
- la portada de transición de Moody's (NEWSAN-ML-20240125) deja la tabla de notas en `calificaciones`;
- los fideicomisos de Moody's quedan casi todos en `otra`;
- los teléfonos de la barra lateral de Moody's se reparten entre secciones.

## Cómo medir un cambio

Cualquier cambio en estas reglas se mide sobre el catálogo completo, comparando la base de antes con la de después.
Así se midieron D07b, D07c y D07d:

1. Copiar la base actual (`artifacts/base/oversaight.sqlite`) a una carpeta temporal fuera de git.
2. Pedirle a la persona la corrida: `oversaight ingestar --all` si cambia la tipografía (solo reescribe
   `tipografia.json`, ~19 min en CPU), `oversaight extraer --all` y, si hace falta, `oversaight cargar --run
   <run_id>`.
3. Con un script de un solo uso, fuera del repo, que abra las dos bases en solo lectura
   (`sqlite3.connect("file:<ruta>?mode=ro", uri=True)`), comparar:
   - el porcentaje de caracteres en `otra` por calificadora. La calificadora se toma del `doc_id` (`-FIX-`,
     `-ML-`), porque `informe.calificadora` es nula en los informes sin extracción;
   - la categoría dominante de cada sección de cada informe, antes y después: **ningún cambio sin explicación en
     una sección que una regla reconoce**;
   - las subsecciones y los rótulos más frecuentes;
   - lo propio del cambio. En D07d fueron la portada de Moody's por semestre (el semestre sale de los 8 dígitos
     finales del `doc_id`), las uniones de títulos y los rótulos nuevos.
4. Revisar a mano unos pocos informes de cada formato.

En D07d se revisaron TELECOM-ML-20260428, VISTA-ML-20260430 y VISTA-ML-20240628, NEWSAN-ML-20240125,
TECNOMYL-ML-20220719, SION-ML-20260115, CENTRALTERMICA-FIX-20220503 y CRESUD-FIX-20240105.

En la consola de Windows hace falta `PYTHONIOENCODING=utf-8` para imprimir los títulos.

## Cifras de la última corrida completa

2258 informes de `dev` y `test` (el `holdout` no se mide), 56871 fragmentos (corrida
`20261129-124648-extraccion-98058a`). Las dos primeras filas son de los 2115 informes de entonces.

| Texto en `otra`  | FIX     | Moody's |
|------------------|---------|---------|
| Antes de D07c    | 2,15 %  | 0,85 %  |
| Antes de D07d    | 0,23 %  | 1,07 %  |
| Hoy              | 0,17 %  | 0,53 %  |

Detalle en `SPECS.md`, «Texto narrativo › Cifras».

## Dónde está cada cosa

| Qué                                                        | Dónde                                          |
|------------------------------------------------------------|------------------------------------------------|
| Conversión, reutilización y OCR                            | `ingesta/__init__.py`, `ingesta/conversion.py` |
| Opciones de Docling (umbral de OCR, idioma)                | `config/sistema/docling.yaml`                  |
| Nivel, títulos partidos y rótulos (`LARGO_PARTIDO`, color) | `ingesta/tipografia.py`                        |
| Aplicar `tipografia.json` al leer                          | `documento.py`                                 |
| Armar los fragmentos (`MAXIMO`, columna, padre, descargo)  | `base/fragmentos.py`                           |
| Categorías, títulos falsos, descargo y `sin_titulo`        | `config/sistema/secciones.yaml`, `secciones.py`|
| Tabla `fragmento` y búsqueda                               | `base/README.md`, `base/leer.py`               |
