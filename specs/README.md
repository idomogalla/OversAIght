# Specs

Acá van las specs pendientes, una por archivo y una por sesión, más este proceso y su estado (`CHANGELOG.md`). El prefijo numérico del nombre da el orden de
ejecución (`01-…`, `02-…`). Cada spec se sostiene sola: no enlaza documentos fuera del repo. La única referencia de
diseño, no limitante, es `assets/OversAIght_Arquitectura_Workflows_y_Evaluacion_2026_iteracion_2.md`.

El estado de cada spec (pendiente, cerrada u omitida) vive en [`CHANGELOG.md`](CHANGELOG.md) de esta carpeta. El
`CHANGELOG.md` de la raíz sigue siendo genérico, por tema y sin ids de spec.

## Parate

Antes de leer el código, se mira la tabla de `specs/CHANGELOG.md`:
- **todas** las specs anteriores en la tabla tienen que figurar `cerrada`, u `omitida` con su motivo. La que toca
  es la primera `pendiente`; para la 01, que no tiene anterior, alcanza con eso;
- si no, **no se empieza**: se avisa a la persona y se espera. No hay excepción por urgencia ni por «es chica».

Un archivo de spec **no se borra** hasta que pasa entera su Verificación y su fila dice `cerrada`.

Omitir una spec:
- lo decide la persona, y el agente escribe la fila con fecha y motivo cuando la persona lo pide;
- antes, se revisan las specs pendientes cuyo «Depende de» la nombra, y se corrigen u omiten también.

## Secciones de cada spec, en este orden

1. **Encabezado:** archivos que toca, «Depende de» (las specs cuyo código usa), «Va después de» (la spec anterior
   del orden) y el aviso de cierre.
2. **Objetivo:** qué tiene que quedar funcionando y qué resultado se espera a primera vista.
3. **Revisión previa:** la lista de partida de incongruencias y de decisiones que son de la persona. No es cerrada:
   la revisión suma lo que encuentre.
4. **Cambios:** lista numerada de lo que hay que hacer.
5. **Criterios de aceptación:** qué tiene que ser cierto al terminar. Cada criterio lo comprueba un test o un
   comando de la Verificación. Un test que no responde a un criterio no se escribe.
6. **Verificación:** comandos con la salida esperada y la revisión independiente.
7. **Fuera de alcance:** lo que no se toca.

## Revisión previa: el plan antes de editar

La hace el agente que implementa, en modo plan, sin editar nada:
1. Leer la spec entera, `AGENTS.md`, `docs/memoria.md` y la sección del documento de diseño que corresponda.
2. Comprobar que existe lo que la spec da por hecho: módulos, firmas y archivos de las specs anteriores. Si la spec
   y el código se contradicen, manda el código, y la diferencia se anota en el plan. Si la spec usa la base, comprobar
   que la local (`OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`) tenga `PRAGMA user_version` igual al número
   de la última migración de `backend/src/oversaight/base/migraciones/`: la lectura no migra. Si está atrasada, se
   pone al día con el próximo comando que escribe (`extraer`, `cargar`), y se avisa a la persona antes de sacar
   conclusiones de la base, porque sus datos tampoco son los de `main`.
3. Buscar incongruencias (spec ↔ código ↔ diseño ↔ datos) y temas que son decisiones del sistema: umbrales,
   formatos, qué se persiste, qué se aprueba solo y qué no.
4. Para librerías y servicios (uv, Docling, SQLite, el proveedor del LLM), consultar la documentación vigente,
   no la memoria del modelo.
5. Lanzar subagentes independientes, cada uno con un foco escrito: qué se puede aprender del paquete de
   experimentos y cómo lo resolvió; seguridad y trazabilidad; qué tests hacen falta y cuáles sobran.
6. Presentar el plan: incongruencias, preguntas en lenguaje llano con un ejemplo concreto, cambios, un test por
   criterio y la verificación. Se espera el visto bueno. Antes de editar código, cada decisión de la persona se
   escribe en la sección de la spec que afecta (Cambios o Criterios), y la pregunta queda respondida en «Revisión
   previa».

Durante la revisión previa, las dudas son preguntas del plan. Durante la implementación, lo que aparezca y no esté en
la spec va a un issue con la etiqueta `abierto`, como dice `AGENTS.md`.

## Durante la implementación

- Lo nuevo va al sistema; experimentos no cambia (`backend/experimentos/AGENTS.md`).
- Si una corrida falla, el cambio siguiente agrega solo lo que esa falla pide.
- Un script de un solo uso (migración, importación) no entra al repo: se corre desde una carpeta temporal y se anota
  en `CHANGELOG.md` qué hizo.
- Si cambia lo que el programa hace, en el mismo cambio se actualizan `SPECS.md` y la fila de `DISTANCIA.md`. La
  arquitectura de `assets/` es la propuesta: no se reescribe para que describa el código.

## Tests

- Uno por criterio de aceptación, y cada uno justificado por el comportamiento que comprueba.
- Prohibido:
  - un test que pase sin ejercitar el comportamiento: un mock que devuelve la respuesta esperada, `skip` o
    `xfail` para tapar una falla, o un assert debilitado hasta que pase;
  - código con ramas o casos especiales para que un test pase;
  - probar la librería (pydantic, csv, logging), los valores por defecto o los propios tests.
- El sistema tiene dos tramos de suite: unitarios (uno por criterio) y de funcionamiento (el recorrido de punta a
  punta que la spec construye, sobre fixtures armadas a mano y un LLM falso, sin red). Los tests de los
  experimentos prueban solo que los experimentos se reproducen, y no se extienden.

## Verificación

- Siempre: `uv run ruff check` y `uv run pytest -q`, más los comandos propios de la spec, con su salida.
- Si la spec toca `pyproject.toml`, `uv.lock` o `config/`, también `uv run pytest -q backend/experimentos/tests`:
  los experimentos congelados tienen que seguir pasando.
- Revisión independiente: uno o más subagentes que no implementaron revisan el resultado con este checklist:
  - cada criterio tiene su test, y cada test, su criterio;
  - ningún test hace trampa (ver «Tests») y ningún código esquiva un test;
  - sin parches: un fallo se arregla en su causa, no con un caso especial;
  - se cumplen las reglas del paquete nuevo: topes de tamaño, seguridad, log de corrida y ningún import de
    experimentos;
  - la documentación quedó al día: `backend/tests/test_impacto_docs.py` pasa sin excepciones nuevas, y lo que ese
    mapa no cubre (`ARCHITECTURE.md`, `DISTANCIA.md`, `AGENTS.md`) se revisó a mano. `AGENTS.md` es un índice con
    tope de tamaño (`backend/tests/test_docs.py`): lo nuevo reemplaza texto o va a un documento enlazado.

  Lo que encuentren se corrige o se anota como desvío antes de cerrar.
- Una medición sobre el corpus (los EXP de cada spec) es opcional: se decide en la revisión previa. Si se hace,
  deja su ficha en `reports/experimentos/`.

## Al cerrar

1. La fila de la spec en `specs/CHANGELOG.md`: `cerrada`, la fecha y los desvíos. La marca el agente, y si la
   Verificación tiene comandos de la persona (Docker, LLM, GPU), recién cuando ella pegó la salida.
2. Las specs pendientes que pueden haber quedado viejas: las que nombran el id de esta spec o alguno de los archivos
   que tocó. Se buscan, por ejemplo, con `Select-String -Path specs/*.md -Pattern '<id>|<archivo>'`. Cada una se lee
   y, si un desvío o una decisión cambia lo que supone, se corrige; las que siguen bien se nombran en el desvío
   («revisadas, sin cambios»).
3. La entrada genérica en el `CHANGELOG.md` de la raíz, por tema y sin ids de spec ni cifras de corridas: si el tema
   ya tiene entrada, se edita esa entrada.
4. Si algo falló de verdad y se encontró la solución, una línea en «No repetir» de `docs/memoria.md`.
5. Recién entonces se borra el archivo de la spec. El commit lo pide la persona.
