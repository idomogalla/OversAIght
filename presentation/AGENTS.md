# Presentación del TP

La presentación de OversAIght, hecha con Quarto: una sola fuente (`index.qmd`) que genera HTML (reveal.js, se abre
local sin red) y, desde el HTML, el PDF. Sin PPTX: Quarto lo arma con pandoc sin el CSS y no se parece al PDF.
Dura unos 15 minutos con demo en vivo (7 a 8 de exposición y el resto, demo), como pide la consigna de la materia
(problema y usuarios, hipótesis contra un baseline, arquitectura, áreas de profundización, evaluación sobre test,
costos, cómo se desarrolló, aprendizajes y próximos pasos): 10 slides más la demo, una idea por slide, y después de
la demo las slides de respaldo para preguntas (su eyebrow dice «Respaldo»). Lo que ya salió mal y no hay que
repetir: [`memoria.md`](memoria.md).

## Archivos
| Ruta | Qué es |
|---|---|
| `index.qmd` | Las slides, las notas del orador y las celdas Python de los gráficos |
| `_quarto.yml` | Formato `revealjs` y salida en `_salida/` |
| `estilos.scss` | Tema del HTML: paleta, tipografía y los componentes de cada slide, por sección |
| `fuentes/` | Inter y Source Serif 4 (OFL, licencias al lado) y su `fuentes.css`; los `.ttf` son para matplotlib |
| `datos/*.csv` | Cada cifra de las slides, con la columna `fuente` que dice de dónde salió |
| `memoria.md` | Correcciones de la persona y fallos técnicos, para no repetirlos |
| `_salida/` | `oversaight.html` se versiona para quien no tenga Quarto; `oversaight.pdf` **no** se versiona (`.gitignore` y `test_repo_rules.py` prohíben `.pdf` en git) y sale del artifact `presentacion` de CI o con `decktape` en local |

## Estilo
- **Idea visual: cada dato con su cita.** La portada es una página con una cifra resaltada y su cita verificada; en
  cada título, la palabra que lleva el mensaje va con resaltador (`[palabra]{.resaltar}`, una o dos por título).
- **Paleta** (la de `estilos.scss`): azul noche `#092A43` (títulos, paneles oscuros, portada y demo), fondo
  `#F4F6F9`, tarjetas blancas con borde `#DCE4EB`, turquesa `#16B8C4` (lo del sistema y el LLM; `#0B8792` para texto
  sobre fondo claro), resaltador `#FFD96A` (solo citas y títulos), texto `#4D6072`, niebla `#9CB6C5`. Ámbar
  `#E9A23B` es la persona y revisar; rojo `#D95D5D`, bloquear y lo que falta. En los gráficos el turquesa marca lo
  del sistema y el gris la referencia; no se suman colores.
- **Tipografía:** Source Serif 4 para títulos y cifras grandes; Inter para el resto. Las cifras que importan van
  grandes en serif, con una línea que dice qué miden.
- **Título = afirmación, escrita por una persona:** dice la conclusión de la slide en una línea («Las reglas
  aciertan; el LLM encuentra casi todo»), no un rótulo («Resultados») ni una frase de folleto («Las áreas de la
  materia, en el núcleo del diseño»). Arriba va la etiqueta `eyebrow` con la sección.
- **Poco texto:** una idea por slide, frases cortas, sin mayúsculas sostenidas ni puntuación de más. Lo que se dice
  va en `::: notes`, no en la slide; cada slide tiene notas.
- **Movimiento con sentido:** sin transiciones entre slides. Los builds (`.fragment`) solo cuando el orden cuenta
  algo (lo que sumamos después de lo que había; el recorrido de un informe en la arquitectura) y aparecen en su
  lugar, de arriba o de la izquierda. La de trazabilidad es la excepción a propósito: el recorrido de un dato en
  cuatro clics, con transiciones largas (resaltador sobre la cita, señales una tras otra, decisión del router).
  Las animaciones no afirman nada que no pasó: en un ejemplo real, solo se tilda lo que aplica a ese dato.
- **Se entiende sin el orador:** cada cifra dice en palabras qué mide («de los números que leen las reglas son
  correctos»), cada gráfico tiene un título que dice qué se compara y una línea que dice qué concluir, y un rótulo
  técnico (categoría, polaridad) va con un ejemplo real. Sin jerga interna en la slide («router», «publicar»,
  «el resto»): se dice qué hace. Si algo necesita disculpa o aclaración, se rehace o se saca.
- **Una slide, un mensaje:** no se mezclan en una slide cifras de otro tema (la precisión de las reglas no va en la
  de las tres lecturas). Si un número es importante pero distrae, va a las notas.
- **Comparaciones con su contexto:** cuando se comparan sistemas, se dice qué hace cada uno y se muestra el costo al
  lado de la métrica. Las cuentas tienen que cerrar a la vista (total por informe × informes = total del catálogo).
- **Se cuenta lo que hicimos y cómo:** las faltas y lo pendiente no van como «no logrado»; lo que no funcionó va
  como aprendizaje que cambió una decisión, y lo que viene, en próximos pasos. Lo propuesto frente a lo construido
  se muestra como decisión medida, no como recorte. Nunca se promete más que el código (hoy alerta solo la baja).
- **Gráficos:** matplotlib. Barras con el helper `barras` de la primera celda (valor al final, sin grilla ni
  leyenda; `tope=100` dibuja la pista hasta el 100 %). Barras agrupadas o puntos cuando la pregunta lo pide, con
  leyenda o rótulo directo. Un solo gráfico por pregunta, sin panel ampliado ni recuadro encima: si los puntos
  quedan pegados en un eje, se elige el eje que los separa (el costo, en la del método). Sin líneas que unan puntos
  que no son una serie. Tamaño con `figsize` en `plt.subplots`
  (Quarto ignora `fig-width` por celda).
- **Ritmo y Plan B:** unos 45 segundos por slide; cada nota empieza con su tiempo y lo que no se dice va en «Defensa
  ante preguntas del jurado». La slide de arquitectura sirve para contar la demo si falla.
  Se ensaya con alguien que no la vio y se mira en la pantalla donde se va a dar.
- **Números en español:** coma decimal y espacio no separable antes de `%` (`coma()` en la primera celda).

## Cifras
Solo de las fichas `reports/experimentos/*/README.md` y de `meta.json` de corridas de `dev`, copiadas a
`datos/*.csv` con su `fuente`; las slides las leen de ahí (`de_exp`, `de_sis`), nunca escritas a mano. Nada del
holdout. Excepción pedida por la persona: el tiempo y el costo (filas `carga*`) son los de la carga completa de
producción (09e), con el holdout incluido; de ella, solo totales de reloj, costo y conteos, nunca métricas de calidad.
Si una cifra no está medida, no se muestra ni se estima. Un ejemplo real (un dato, un factor) sale de
`dev` y se cita con emisor, calificadora y fecha.

## Agregar o cambiar una slide
`## Título-afirmación` (con su `.resaltar`), después `::: eyebrow` con el número de sección (`[05]{.num} Sección`:
se escribe a mano y se renumeran las siguientes), el contenido con las clases de `estilos.scss` y `::: notes`. Sin
`###` dentro de una slide: reveal toma las secciones anidadas como slides verticales (usá `[Rótulo]{.cabeza}`).
Renderizá, sacá la captura de la slide y mirala antes de dar el cambio por bueno: rótulos que se pisan, texto que
se sale, columnas desparejas.

## Comandos
Desde la raíz. Quarto necesita `QUARTO_PYTHON` apuntando al Python del entorno. En Mac o Linux:
`export QUARTO_PYTHON="$PWD/.venv/bin/python"`, `uv run --frozen --group presentacion quarto render presentation` y,
para el PDF, decktape con `--chrome-path "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"`. En Windows:

```powershell
$env:QUARTO_PYTHON = (Resolve-Path .venv\Scripts\python.exe).Path
uv run --group presentacion quarto render presentation
uv run --group presentacion quarto preview presentation/index.qmd
npx -y decktape@3 reveal --chrome-path "C:\Program Files\Google\Chrome\Application\chrome.exe" --size 1280x720 presentation/_salida/oversaight.html presentation/_salida/oversaight.pdf
```

Para mirar una sola slide: `--slides 7 --screenshots --screenshots-directory <carpeta>` y un PDF de descarte.
El render deja el HTML; el PDF sale del HTML con decktape (Node y Chrome). En GitHub, el workflow
`presentacion.yml` hace lo mismo en cada PR que toque `presentation/` y al pushear a `main` (o a mano con *Run workflow*) y deja
los dos archivos como artefacto de la corrida. Si el render falla con «os error 32» al borrar `index_files`, es un
bloqueo pasajero de Windows: esperá unos segundos, borrá la carpeta y volvé a correrlo.
