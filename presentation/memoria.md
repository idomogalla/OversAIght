# Lo que no hay que repetir en la presentación

Cada línea es algo que ya salió mal: qué pasó y qué se hace ahora. Las reglas generales están en
[`AGENTS.md`](AGENTS.md).

## Contenido (correcciones de la persona)
- Cifras que no cerraban entre sí (0,19 s por informe, «USD 15 · 3 h» del catálogo, 2.102 informes): parecían
  contradecirse. Ahora una tabla por paso con tiempo y costo, y el total del catálogo sale de multiplicarla.
- «Hoy ninguno lo logró», minutos de revisión no medidos: mostraban lo que falta. Lo pendiente va a próximos pasos.
- «Lo que propusimos / lo que construimos» como dos listas parecía un recorte. Ahora cada idea con su decisión, y
  aparte lo que sumamos.
- «Con LLM» en el gráfico de EXP-003 se leía como reglas + LLM y era el agente solo. Cada sistema se nombra y se
  dice qué hace; ningún experimento se describe como algo que no corrió.
- «Categoría», «polaridad», «3 de 3 iguales», «el resto»: rótulos sin explicar. Ahora un factor real de ejemplo, un
  título que dice qué mide el gráfico y una línea que dice qué concluir.
- La precisión de las reglas (73,0 %) en la slide de las tres lecturas confundía el mensaje: pasó a las notas.
- «Un router que decide qué se publica»: jerga. Ahora «un control en código que aprueba, manda a revisar o bloquea
  cada dato».
- «Alerta ante un cambio de calificación»: el código alerta solo la baja (`monitoreo/deteccion.py`); las subas van
  en próximos pasos.
- Títulos que sonaban a IA («Las áreas de la materia, en el núcleo del diseño»): se escriben como los diría una
  persona del grupo.
- Commits y herramientas usadas en una slide: no hacía falta; van en las notas.
- Aprendizajes escritos como dato suelto («Docling ~100 s: PyMuPDF»): cada uno dice qué vimos y qué decidimos.
- Gráfico de porcentajes sin el 100 %: parecía perfecto. Siempre la pista o la línea hasta el 100 %.
- El holdout (39 informes sin anotar, «medición final») se sacó de slides y notas: no se menciona.

- La autonomía ganada (aprobar sola un grupo del LLM tras 150 revisiones) figuraba en las slides y está desactivada
  desde la migración 17 (`config/sistema/autonomia.yaml`, `activa: false`): hoy el router aprueba solo la lectura
  limpia de las reglas. Cada afirmación de una slide se coteja con el código de `main`, no con las specs.
- Las cifras de EXP-003 (126 informes, ground truth de los experimentos, el LLM extrae todo) y las del sistema (305,
  ground truth del sistema, el LLM solo completa lo que dejan las reglas) no se comparan entre sí: cada una dice de
  qué medición sale.
- Alineación a v19 y `09f-D06b`: la re-auditoría a ciegas está desactivada en el MVP (no mencionarla como activa) y la
  página «Estado del corpus» (`resumen.py`) fue reemplazada por Bandeja con recorte PDF, Emisores con FTS5, Alertas,
  En vivo y Estado. Además `presentation/_salida/oversaight.pdf` no se versiona en git (`.gitignore` y
  `test_repo_rules.py` rechazan `.pdf`): sale del artifact de CI o de `decktape` local.
- 15 slides con notas para unos 17 minutos, y la exposición tenía que durar 7 a 8 para dejar lugar a la demo. Ahora
  10 slides más la demo: se fusionaron problema y por qué agéntico, y desarrollo con aprendizajes; factores, tres
  lecturas y decisión medida van al respaldo, después de la demo. Cada nota dice su tiempo y lo que no se dice va
  en «Defensa ante preguntas del jurado».
- El zoom al monitoreo (paso 7) no nombraba LangGraph ni el loop ReAct: el título los dice, y el grafo se arma en
  cinco clics.

## Gráficos y maquetado
- Recuadro ampliado encima del gráfico: pisaba la grilla y tenía otra letra. Se pasó a dos paneles (completo y
  ampliado), y dos paneles también confundían. Ahora un solo gráfico: F1 contra costo separa a los tres con LLM.
- Gráfico de burbujas (precisión, recall, costo como área, eje cortado y rótulos con líneas guía): no se
  entendía. Se volvió al gráfico simple con la tabla al lado. Un gráfico nuevo se muestra suelto y se aprueba antes
  de ponerlo en la slide.
- Texto que se salía de su tarjeta (Control, en la arquitectura): se acorta y se mira la captura con todos los
  clics hechos.
- Línea que unía los puntos de sistemas distintos: sugería una serie que no existe. Sin línea.
- Conector de Trazabilidad con triángulo de CSS: la línea asomaba delante de la punta. Las flechas son SVG
  como las del grafo (`.flecha-svg`, `arista` y `punta`), y en todas la línea termina en la base de la punta,
  10 px antes del vértice: si llega al vértice, su grosor lo deja romo.
- Glifos que Inter no trae en matplotlib (→) salen como cuadro: texto sin flechas en los gráficos.
- Rótulos de puntos pegados al borde o al eje: se corren con `xytext` y se mira la captura.
- Una columna cargada y la otra vacía: se reparte el contenido (cifra y ejemplo a la izquierda, gráfico a la derecha).

## Técnica
- `###` dentro de una slide crea slides verticales y decktape se traba: `[Rótulo]{.cabeza}`.
- Chrome con `--print-to-pdf` da un PDF roto: el PDF sale con decktape.
- El `img` de matplotlib venía con alto fijo y se deformaba: `auto-stretch: false` e `img { height: auto }`.
- ` ` escrito fuera de una celda Python sale literal; dentro de una expresión en línea de una tabla también se
  escapa: en la tabla, espacio común.
- Los espacios no separables del `.qmd` hacen fallar los reemplazos exactos: se edita con búsquedas que los toleran.
- PPTX: pandoc no aplica el CSS y no se parece al PDF; se sacó.
- Sin `title` en el encabezado, Quarto toma el primer `##` como título y lo saca de las slides: el `title` queda y la
  portada de Quarto se oculta con `data-visibility: hidden`; la portada es la primera slide.
- El número de sección con `counter()` de CSS se repetía: reveal oculta las slides lejanas y no las cuenta. Se
  escribe en el eyebrow (`[05]{.num}`).
- Un `+` solo en una línea es una lista de markdown: se escribe `\+`.
- Una negrita dentro de un panel oscuro salía azul noche sobre azul noche: los paneles oscuros la llevan en blanco.
