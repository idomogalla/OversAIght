# Rendimiento de la extracción por procesos

Medición del 2 de diciembre de 2026 en Windows con Python 3.13.14, SQLite 3.53.1, 6 núcleos físicos,
12 CPU lógicas y 32 GiB de RAM. Cada ejecución de `uv run --no-sync oversaight extraer --all --force`
parte de una copia idéntica de una base SQLite v16 que contiene exclusivamente los 200 informes de la muestra.
El reloj externo incluye iniciar la CLI, crear los procesos, procesar los informes y cerrar la base.

## Muestra

Se ordenaron los identificadores de `catalogo` con `split = 'dev'`, se mezclaron con
`random.Random(801).shuffle` y se tomaron los primeros 200 con la ingesta vigente. Los 200 ya tenían
extracción en la base inicial, con 1.487 propuestas LLM entre ellos. Se copiaron también los fragmentos y las filas
pendientes para medir el borrado y reemplazo en SQLite. El perfil previo utilizó los primeros 20 de ese sorteo.
SHA-256 de los 200 identificadores ordenados y unidos por un salto de línea, sin salto final:
`14ee01bb67e0312ee6437a993c62931b4f676dad79e3f9c4a5bf62c5e9232448`.

## Tiempos de extracción

| Versión | Procesos | Tiempo externo | Informes/min |
|---|---:|---:|---:|
| Anterior | 1 | 643,73 s | 18,64 |
| Nueva | 1 | 410,71 s | 29,22 |
| Nueva | 6 | 82,17 s | 146,04 |
| Nueva | 11 | 72,98 s | 164,43 |
| Nueva, verificación final | 11 | 70,14 s | 171,08 |

Con 11 procesos, la velocidad fue entre 8,82 y 9,18 veces la anterior. Frente a la versión nueva con un
proceso, el paralelismo multiplicó la velocidad por 5,63 a 5,86. Todas las ejecuciones terminaron con
200 informes escritos y cero errores.

La corrida histórica registró 249 informes en 15 min 18 s (16,27 informes/min), sobre una selección distinta.
El antes y el después de la tabla usan el mismo conjunto de trabajos. Son mediciones de pared en una máquina
de desarrollo, una corrida por configuración salvo la repetición con 11 procesos.

La recarga de las 200 predicciones con `cargar --run` y 11 procesos tardó 68,67 s. Los 200 informes
quedaron asociados a la corrida de origen. También coincidieron las tablas con la extracción paralela.

## Equivalencia y perfil

Para la extracción secuencial anterior y la paralela se compararon las tablas `emisor`, `informe`, `hecho`,
`nota`, `factor`, `pendiente`, `fragmento`, `propuesta_llm` y `decision` con multiplicidad, excluyendo ids
internos, identificadores de corrida y marcas de incorporación. Coincidieron las 800 salidas JSON por informe
byte por byte y todas las filas del CSV. El CSV agrupa informes por orden de entrega.

En los primeros 20 informes la confianza llevó 31,20 s de los 36,28 s de la etapa base. La transacción
llevó 0,21 s. Se mantuvo `synchronous=FULL`, una transacción por informe y una espera máxima de 5 s por el
bloqueo. La versión nueva reutiliza la confianza ya calculada cuando las propuestas vigentes conservan
la extracción y no agregan contexto del LLM. El resto de la mejora se mide comparando un proceso con varios.
[Detalle del perfil](../../../specs/historial.md#08e--d0n--comandos-en-paralelo-con-un-solo-escritor-en-la-base).
