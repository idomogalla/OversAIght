# EXP-004b · Completado con LLM (D01b): piloto sobre los 305 informes de FIX y Moody's anotados

> Corridas del 30 de noviembre de 2026. Evaluación con el ground truth del sistema (`data/sistema/ground_truth/`)
> de ese día.

## Resumen

`oversaight completar` le pide a GPT-6 Luna, después de las reglas (D01), solo lo que ellas dejaron `null` y, a
ciegas, los datos con incidencia. Python verifica la cita y todo queda `pendiente`. Se corrió tres veces, con los
prompts 2, 3 y 4, sobre los informes de FIX y Moody's anotados. La que se mide es la del prompt 4.

- **Costo:** USD 0,0039 por informe (FIX 0,0039, Moody's 0,0040). Los 305 informes costaron USD 1,19, con 3273
  llamadas, 0 errores y 0 reintentos por límite o por conexión.
- **Tiempo:** 14 min 25 s de reloj con 15 lecturas en vuelo (2,8 s por informe). En serie, con el prompt 2, tardaba
  ~68 s por informe. La latencia de cada informe ronda los 13 s.
- **Lo que suma en `dev`** (259 informes; recall sobre todo lo anotado):
  - los `null` que completa: 583 aciertos de 1047 propuestos (precisión 55,7 %), +2,3 puntos de recall;
  - la clave (período, escala) de métricas con incidencia: 597 aciertos de 1492 completadas (40,0 %), +2,3 puntos.
    Las que no completa aciertan 27 de 2082. Lo `pendiente` que acierta pasó de 0 % en la línea de base de las
    reglas a ~25 % en montos y ratios;
  - notas: F1 de 86,5 % (prompt 2) a 88,2 % (prompt 4). Las notas `pendiente` que aciertan pasan de 28 a 36
    (de 162).
- **Atributos que no se aplican:** sobre notas sin incidencia, el LLM verifica acción, perspectiva y nota
  anterior, que hoy no entran (decisión 12). Si entraran, el recall de la acción pasaría de 4,1 % a 58,3 %, con una
  precisión de 99,9 % (666 de 667). Cuestan ~25 % de cada corrida.
- **`test`** (46 informes, solo el número): precisión del LLM sobre `null` 45,1 % (83 de 184). Reglas: precisión
  68,0 %, recall 61,5 %.
- **Recomendación (decisión 7):** completar el resto por API. Son 2504 informes de FIX y Moody's, ≈ USD 10 y ~2 h
  de reloj: el costo no frena. Antes conviene decidir qué hacer con los atributos (~25 % del costo, hoy sin efecto)
  y con la convención de período (abajo).

## Ficha técnica

| | |
|---|---|
| Fecha | 2026-11-30 |
| Código | rama `completado-llm` sobre `88f26a4`, sin commitear (los cambios de los puntos 9 a 11 de la spec) |
| Modelo | `openai/gpt-6-luna` por OpenRouter, destino `openai` fijo, sin *fallbacks*, `require_parameters`, esfuerzo `low`, sin temperatura |
| Semilla y lecturas | `seed` 1; tres lecturas de cada `null` (`seed + i`) y una de cada dato con incidencia |
| Prompt | `completado/prompt.md`, versiones 2, 3 y 4 (la 4 tiene el mismo texto que la 3) |
| Perfiles | `FIX_SCR` `ece4db1b55fb`, `MOODYS_LOCAL_AR` `39ad82e5210d` |
| Configuración | `config/sistema/agentes/completado.yaml`: tope USD 5 por corrida, concurrencia 10 (prompt 3) y 15 (prompt 4) |
| Ground truth | `data/sistema/ground_truth/`: los 250 informes de `dev` del piloto (informes, notas y métricas cotejados) más los 55 de FIX y Moody's de los 126 que no estaban (9 de `dev`, 46 de `test`). Sin factores (D04) |
| Corpus | 305 informes: 259 de `dev` (165 FIX, 94 Moody's) y 46 de `test` (31 FIX, 15 Moody's). Sin `holdout` |

| Corrida | Prompt | Informes | Concurrencia | Reloj | USD | USD por informe |
|---|---|---|---|---|---|---|
| `20261130-160418-completado-05d45c` | 2 | 115 de `dev` | 1 | 2 h 11 min | 1,30 (las dos de la fila) | 0,0052 |
| `20261130-183417-completado-b7acff` | 2 | 128 de `dev` | 10 | 12 min 35 s | (arriba) | (arriba) |
| `20261130-192741-completado-cc663d` | 3 | 305 | 10 | 21 min 47 s | 1,1578 | 0,0038 |
| `20261130-202846-completado-96c2c6` | 4 | 305 | 15 | 14 min 25 s | 1,1940 | 0,0039 |

## Glosario

- **Origen `null`:** algo que las reglas no leyeron (una métrica de una tabla ubicada, una nota, un atributo, un
  dato del informe). Se lee tres veces.
- **Origen `incidencia`:** un dato que las reglas leyeron pero quedó `pendiente` (período sin cierre, nota sin
  instrumento, clave repetida). El LLM no ve lo que leyeron las reglas. El dato conserva el valor y el método
  `regla`; si el LLM coincide en lo que las reglas leyeron, completa lo que les falta (cierre, meses, tipo, escala).
- **Marcas:** `llm_propuesta_verificada` (alguna lectura verificó), `null_confirmado` (todas dicen que no está;
  solo en un `null`), `llm_agotado` (ninguna verificó).
- **Recall sumado:** aciertos de ese método sobre todo lo anotado de la partición. Mide cuánto agrega a las reglas.

## Resultados

### 1. `dev` por método y origen (prompt 4)

| Método | Extraídos | Correctos | Precisión | Recall |
|---|---|---|---|---|
| Regla | 22540 | 16452 | 73,0 % | 64,4 % |
| LLM (todo de origen `null`) | 1047 | 583 | 55,7 % | 2,3 % |
| LLM · FIX | 149 | 97 | 65,1 % | 0,4 % |
| LLM · Moody's | 898 | 486 | 54,1 % | 1,9 % |
| Métricas con incidencia · clave completada | 1492 | 597 | 40,0 % | 2,3 % |
| Métricas con incidencia · sin completar | 2082 | 27 | 1,3 % | 0,1 % |

«LLM, origen · incidencia» da 0 por construcción: el dato sigue siendo `regla`. Lo que aporta el LLM ahí es la
fila «clave completada».

| Origen | `llm_propuesta_verificada` | `null_confirmado` | `llm_agotado` |
|---|---|---|---|
| `null` | 895 | 1442 | 0 |
| `incidencia` | 3902 | 0 | 143 |

Atributos verificados sobre notas sin incidencia, medidos como si se aplicaran:

| Atributo | Recall hoy | Recall aplicándolos | Propuestos | Correctos | Precisión |
|---|---|---|---|---|---|
| `accion` | 4,1 % | 58,3 % | 667 | 666 | 99,9 % |
| `perspectiva` | 53,5 % | 98,3 % | 496 | 460 | 92,7 % |
| `rating_anterior` | 65,0 % | 75,5 % | 54 | 54 | 100,0 % |

En Moody's los atributos salen todos `null_confirmado` (479): la acción suele estar fuera de `calificaciones`.

F1 por grupo en `dev`: montos 71,7 %, ratios en % 72,8 %, ratios en veces 76,9 %, notas 88,2 %, atributos de
nota 55,3 %, datos del informe 72,9 %. Correctos de lo `pendiente`: montos 26,6 %, ratios 25,2 % y 24,3 %, notas
22,2 %.

### 2. Evolución prompt 2 → 3 → 4 (`dev`)

| | Prompt 2 | Prompt 3 | Prompt 4 |
|---|---|---|---|
| `llm_agotado` (242 informes comunes a las tres) | 706 | 251 | — |
| `llm_agotado` (los 259) | — | 253 | 143 |
| · atributos de FIX | 271 | 0 | 0 |
| · métricas con incidencia | — | 144 | 115 |
| · notas de Moody's con incidencia | 67 | 67 | 15 |
| · notas de FIX con incidencia | 60 | 40 | 11 |
| LLM sobre `null`: correctos | 54,1 % | 580 de 1073 (54,1 %) | 583 de 1047 (55,7 %) |
| Regla: precisión / recall | — | 72,7 % / 64,2 % | 73,0 % / 64,4 % |
| F1 notas | 86,5 % | 87,6 % | 88,2 % |
| USD por informe | 0,0052 | 0,0038 | 0,0039 |

Las cifras del prompt 3 son de `evaluar` con el código actual: la corrida no tiene las claves `completadas` ni
`sin_aplicar` (las suma el prompt 4), así que ahí todas sus métricas con incidencia caen en «sin completar».

- **Prompt 3** (citas múltiples en atributos, período igual antes que contenido, notas sin pedir lo que las reglas
  no determinaron): desaparece el agotamiento de atributos de FIX (271 → 0). El reintento con el error, por
  lectura, baja en atributos de 57 % a 3 %.
- **Prompt 4** (fragmento de nota con el bloque de la cita de las reglas; respaldo por tipo y alcance con la misma
  nota): las notas de Moody's agotadas pasan de 67 a 15 (52 verificadas) y las de FIX de 40 a 11. Las 52 notas
  resueltas por el respaldo de tipo y alcance tienen la misma nota que leyeron las reglas. `aplicar` usó 13 (suma
  su cita y lo que faltaba), y en ninguna puso datos de otro instrumento, salvo donde las reglas ya habían emparejado mal
  instrumento y nota (`CGC-FIX-20221228`: instrumentos «21»…«25» leídos como emisor).

### 3. Lo que queda

- **Métricas con incidencia agotadas (115):** 91 «el LLM no lo encontró» (77 de Moody's). En el prompt 3, las de
  Moody's venían de 14 informes con encabezados mal leídos por las reglas («de 2022)», «2023)»;
  `CENTRAL-ML-20260410` tiene dos columnas «Dic-2023»): son de las reglas y van a persona. Otras 20 (16 de FIX)
  son ratios cuyo decimal el LLM escribe con punto («0.3») y la verificación no toma como número, y 4 de Moody's
  no tienen el valor entero en su cita; iguales en los prompts 3 y 4.
- **Notas agotadas (28):** 15 «no lo encontró», 5 citas de más de 400 caracteres y unas pocas citas o notas que
  no verifican: el LLM devuelve la nota con la perspectiva («AAA.ar/EST») o cita las notas de terceros que nombra
  el texto («Banco Macro S.A. (AAA.ar/Estable)»), que la verificación rechaza bien.
- **Notas verificadas en desacuerdo con las reglas (no se completan):** en 43 de las 134 notas con incidencia
  verificadas, ninguna nota del LLM coincide con la de las reglas. Las que se ven a simple vista son errores de
  las reglas: a las acciones les ponen la nota del emisor (Moody's «1.ar», FIX «Categoría 1»), al corto plazo de
  FIX la de largo plazo («AAA(arg)» contra «A1+(arg)»). Otras están sin revisar (`BOLDT-FIX-20260311`: «AA-(arg)»
  y «AA(arg)» contra «BBB(arg)»). Unas nueve son de formato del LLM: «Categoría D(arg)», «'A(arg)'»,
  «BBB+.ar/EST». El desacuerdo es una señal para D02.
- **`sin_pedido`:** con la tabla de la portada en el fragmento, el LLM lee las demás notas de Moody's (103 en
  `dev`), que no responden a ningún pedido y no cuentan.
- **Errores del LLM sobre `null` (prompt 3, 493 en `dev`):** 407 (83 %) traen el período sin cierre, meses o tipo:
  el LLM no aplica la convención de Moody's («May-2023» = ejercicio de 12 meses). Errores de valor, 2. Duplicados
  portada/anexo de Moody's, 127.

### 4. Variación entre corridas

Los prompts 3 y 4 tienen el mismo texto. Aun así, en `dev` cambian 1430 de las 3883 propuestas sobre métricas con
incidencia (37 %), en 62 informes, casi todos de Moody's: en un mismo informe el LLM completa el cierre y los
meses en una corrida y los deja vacíos en la otra (`EPEC-ML-20221216`: «2T 2022 (Últ.12 meses)» sale `2022-06`,
12 meses, en el prompt 3 y sin cierre ni meses en el 4). Por eso una diferencia de una corrida a otra, en un grupo
chico, no dice si el cambio mejoró. En `test` (46 informes), los montos del prompt 4 aciertan 42 menos que los del
3 y las notas, 8 más; en `dev`, las métricas con incidencia aciertan 46 más.

### 5. Costo y tiempo

| | Prompt 3 | Prompt 4 |
|---|---|---|
| Llamadas | 3208 | 3273 |
| Tokens de entrada (en caché) | 5,60 M (2,84 M) | 5,68 M (2,85 M) |
| Tokens de salida | 1,60 M | 1,65 M |
| USD (FIX / Moody's por informe) | 1,1578 (0,0038 / 0,0037) | 1,1940 (0,0039 / 0,0040) |
| Reloj | 21 min 47 s (10 en vuelo) | 14 min 25 s (15 en vuelo) |
| Latencia media por informe | 13,9 s | 12,4 s FIX, 13,5 s Moody's |

Con el tope de USD 5 por corrida, los 2504 informes que faltan llevan al menos dos corridas.

## Lectura

- El LLM suma poco sobre lo que las reglas dejan `null` (+2,3 puntos de recall, 55,7 % de precisión). Su aporte
  principal está en las incidencias: completa la clave de métricas que las reglas leyeron sin período y confirma
  o discute sus notas.
- El 83 % de sus errores sobre `null` es de período, y su manera de escribir el período cambia de una corrida a otra.
  Aplicar en Python la convención de período de las reglas a lo que propone el LLM ataca las dos cosas (va a
  «Abierto»).
- Los atributos sobre notas sin incidencia tienen precisión casi perfecta en acción y nota anterior y, aplicados,
  llevarían el recall de la acción de 4 % a 58 %. Cómo entran es de D03 y D05.

## Limitaciones

- Una corrida por prompt. La variación entre corridas (sección 4) es del orden de las diferencias entre prompts.
- Los factores no se miden hasta D04.
- `test` se mira solo en sus totales, y el `holdout` no se tocó.
- La duración de `evaluar` suma las etapas, que se solapan entre informes: es latencia, no reloj (el reloj sale de
  `meta.json`).

## Reproducción

```powershell
# Tiene costo: lo corre la persona (modelo, tope y concurrencia salen de config/sistema/agentes/completado.yaml)
uv run oversaight completar --doc <doc_id> [--doc …]          # los 305 de la lista del piloto
# Sin red ni LLM: test primero, copiar, después dev (evaluar pisa reporte.md y resultado.json)
uv run oversaight evaluar --run 20261130-202846-completado-96c2c6 --split test
uv run oversaight evaluar --run 20261130-202846-completado-96c2c6 --split dev
```
