# D10 · Calculadora de ratios

- **Archivos:**
  - `backend/src/oversaight/ratios.py` (capa 4: importa solo de la capa 0);
  - el punto de la capa 5 donde se suman los derivados a la extracción, que usan `extraer`, `completar` y `cargar`
    (`extraccion/salida.py` o `completado/aplicar.py`, a decidir en el plan de la implementación: la capa 3 no
    puede importar `ratios.py`);
  - `extraccion/salida.py` (columna `origen` en `observaciones.csv`);
  - `evaluacion/` (los derivados fuera del F1 y su diagnóstico);
  - `deploy/rutas-extraccion.txt` (cambia lo que se extrae);
  - tests unitarios y de funcionamiento (y un informe falso sin margen publicado en `backend/tests/documentos_falsos.py`);
  - `ARCHITECTURE.md`, `SPECS.md`, `DISTANCIA.md` (fila «Catálogo»), los dos `CHANGELOG.md` y `docs/memoria.md`.
- **Depende de:** D01 (contrato, catálogo y reglas), D01b (`completar` y `aplicar`), D0e (`evaluar`).
- **Va después de:** 05-D04. **Fuera de orden**, por decisión de la persona (2026-12-01): empieza con 03n y 03o
  `pendiente`, porque no usa nada de ellas.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de la revisión de confianza (2026-11-30):* las tres comparaciones de esta spec son condiciones de la regla
de «cerrado candidato» de D02: un dato del LLM que no cierra con el resto del informe no se aprueba solo (D03). Por
eso cada comparación tiene que distinguir **inconsistente** de **no calculable** (falta un operando, otro período):
D02 trata «no calculable» como «sin evidencia en contra», no como falla. La comparación contra el informe anterior
del emisor necesita D11, que va después: queda fuera de la regla de partida.

## Objetivo

1. **Derivados.** Calcular con `decimal`, sin `float`, estos ratios a partir de operandos de la **misma tabla y
   columna**:

   | Derivado (id del catálogo) | Fórmula | Columnas |
   |---|---|---|
   | `margen_ebitda` | `ebitda / ventas × 100` | cualquiera |
   | `deuda_total_ebitda` | `deuda_total / ebitda` | solo de 12 meses (ejercicio o año móvil) |
   | `deuda_neta_ebitda` | `(deuda_total − caja_inversiones) / ebitda` | solo de 12 meses |
   | `cfo_deuda` | `flujo_caja_operativo / deuda_total × 100` | solo de 12 meses |

   **El informe manda:** un derivado entra en la extracción **solo si esa columna no publica ese ratio**. Si lo
   publica, queda el publicado y el cálculo sirve solo para la comparación. Así nunca hay dos datos con la misma
   clave natural (`base/claves.py`). El derivado queda marcado como calculado (`origin="derived"`) y su evidencia
   es la de sus operandos. Si no se puede calcular, no entra y la razón queda dicha.
2. **Comparaciones.** Tres funciones puras que reciben las métricas de una extracción y devuelven, por cada caso,
   `consistente`, `inconsistente` o `no_calculable` (con su razón), las dos cifras, la tolerancia y los datos
   involucrados. D02 las convierte en señales:
   - **margen:** el margen publicado contra `ebitda / ventas × 100` de la misma columna;
   - **deuda neta contra bruta:** `deuda_neta_ebitda` contra `deuda_total_ebitda` publicados en la misma columna;
   - **mismo dato en dos tablas:** dos métricas con la misma clave natural y distinto `bloque_ref` (portada y tabla
     completa de FIX; portada y anexo de Moody's).

   No deciden si los datos están aprobados: el filtro de aprobados lo pone quien llama (D11, D12, D08 y D09).
3. **`evaluar`** deja los derivados fuera de precisión, recall y F1, y los reporta aparte.

Resultado esperado a primera vista: en un informe que publica ventas y EBITDA pero no el margen, la extracción trae
el margen con `origin="derived"` y la evidencia de las dos filas. En uno que sí lo publica, queda solo el publicado,
y la comparación dice si coincide con el calculado, con las dos cifras.

## Revisión previa

Qué consultar en experimentos: `validation.py` (`margin_inconsistent`, con tolerancia de 1,0 punto porcentual, y
`net_above_gross`), `catalog.py` y `alerts.py` (`_tol`, holgura por decimales).

Incongruencias de partida (revisión del 2026-12-01):
1. **El catálogo no define derivados.** Tiene 14 ids, sin fórmula ni marca de «calculable». No tiene intereses (la
   cobertura no se puede derivar) ni el monto de la deuda neta. `origin="derived"` existe en el contrato y en la
   base (`hecho.origen`), pero nada lo produce.
2. **Choque con la clave natural.** La clave de una métrica (indicador, período, meses, tipo, moneda y base) no
   incluye el origen: un margen calculado de 18,96 y el publicado de 19,0 en la misma columna serían el mismo dato
   con otro valor, y los dos irían a `pendiente` con `clave_repetida`. Por eso el derivado entra solo si la columna
   no publica el ratio.
3. **Interinos.** En `dev` (base local, solo lo aprobado de las reglas, misma tabla y columna), el ratio de deuda
   publicado en un interino usa un EBITDA de 12 meses, y el CFO / deuda de Moody's anualiza el CFO: con la columna
   del interino el cálculo da 4, 2 o 1,33 veces el publicado (3, 6 o 9 meses). El margen no tiene ese problema.

   | Derivado contra el publicado | FIX, 12 meses | Moody's, 12 meses | Interinos |
   |---|---|---|---|
   | margen (dentro de 1 pp) | 97,9 % (n = 2809) | 99,9 % (1334) | 96–100 % |
   | deuda total / EBITDA (dentro de 0,1x) | 95,9 % (3323) | 80,0 % (441) | 0–13 % |
   | deuda neta / EBITDA (dentro de 0,1x) | 97,9 % (2542) | 88,8 % (197) | 0–13 % |
   | CFO / deuda (dentro de 1 pp) | — | 78,4 % (624) | 0–7 % |

   Moody's publica deuda «ajustada»: falla más, pero se deriva igual (decisión 1).
4. **`net_above_gross` compara ratios, no montos.** Con montos no prueba nada (deuda neta = deuda total − caja,
   siempre menor). Con ratios, el signo de `deuda_total_ebitda` es el del EBITDA (la deuda total no es negativa): si
   es ≤ 0 la desigualdad se invierte y la comparación es «no calculable». En `dev`: 6 casos de neta mayor que bruta
   en FIX y 0 en Moody's, iguales con tolerancia 0, +0,05x o intervalo por decimales; 587 columnas no calculables.
5. **«Resumen contra anexo» no es solo de Moody's.** FIX también tiene una tabla resumen (pág. 1, en millones) y la
   tabla completa (pág. 3, en miles). Ningún dato dice cuál es cuál: se reconocen como el mismo dato en dos tablas
   (misma clave natural, distinto `bloque_ref`). Hoy la base manda los dos a `pendiente` con `clave_repetida` si
   difieren en valor o escala: en `dev`, de 4206 grupos con `clave_repetida`, 2126 son el mismo número en otra
   escala (BOLDT-FIX-20241105, `total_activos`: 67.363 millones y 67.363.141 miles), 917 difieren de verdad entre
   tablas y 957 dentro de una misma tabla. Esta spec **no cambia la base**: guardar uno solo lo revisa D02 (aviso
   en `07`).
6. **`agency_specific` no existe en el sistema** (solo en el catálogo de experimentos). Y D10 trabaja dentro de un
   informe, de una sola calificadora: no mezcla definiciones de calificadoras distintas. El riesgo real era
   derivar con otra definición que la publicada, y lo cubre la tabla del punto 3.
7. **EBITDA negativo.** `catalog.py` de experimentos dice que los ratios de deuda con EBITDA negativo «no son
   interpretables». Acá no se calculan (`ebitda_no_positivo`). Qué alerta dispara un apalancamiento publicado
   negativo sigue siendo la decisión 1 de D12.
8. **Deltas entre períodos** (caída del margen, suba del apalancamiento; D12 y D09): no son de esta spec. D12 los
   suma a `ratios.py` (aviso en `13`).

Decisiones de la persona (respondidas el 2026-12-01):
1. **Qué derivados y con qué fórmula.** *Respondida:* los cuatro de la tabla del Objetivo, los tres de deuda y CFO
   solo en columnas de 12 meses. No se suman ids al catálogo.
2. **Tolerancias.** *Respondida:* margen 1 pp fijo, como experimentos (en `dev` marca 69 casos en FIX y 2 en
   Moody's, entre ellos errores reales de las reglas, como TECPETROL-FIX-20231207, que leyó un monto como margen).
   Se descartó el intervalo por decimales de XBRL (Calculations 1.1 y la regla DQC_0227 de XBRL US): da falsos
   positivos cuando el informe trunca en lugar de redondear (BOLDT: −48,561 calculado contra −48,5 publicado).
   Deuda neta contra bruta: +0,05x, como experimentos. Mismo dato en dos tablas: una unidad del último dígito de
   la cifra menos precisa, en la escala de esa cifra (67.363 millones admite ±1 millón): cubre el redondeo y el
   truncado.
3. **Denominador cero o negativo.** *Respondida:* no se calcula, y el resultado dice la razón; nunca un valor
   marcado como no interpretable. Ventas ≤ 0: sin margen (un EBITDA negativo da un margen negativo válido). EBITDA ≤
   0: sin ratios de deuda. Deuda total ≤ 0: sin CFO / deuda.
4. **Se guardan o no.** *Respondida:* se guardan marcados como calculados, y el informe manda (solo si la columna
   no publica el ratio).
5. **Estado del derivado.** *Respondida:* hereda el de sus operandos: `automatico` solo si todos lo son; si no,
   `pendiente` con la señal `operando_pendiente`. Se recalcula cada vez que se arma la extracción (`extraer`,
   `completar`, `cargar`). Una corrección humana posterior de un operando lo deja desactualizado hasta reextraer
   (en «Abierto» de `docs/memoria.md`).
6. **`evaluar`.** *Respondida:* los derivados no entran en precisión, recall ni F1, porque el ground truth anota
   solo lo publicado. Sin ground truth de derivados (medirlos contra una anotación volvería a medir sus operandos).
   Diagnóstico aparte: `evaluar` aplica las mismas funciones de `ratios.py` a las celdas anotadas y reporta cuántos
   derivados hubo y cuántos coinciden con ese cálculo.

Decisiones del agente, aprobadas con el plan (2026-12-01):
- **Mismo período** = misma tabla y columna (`bloque_ref` y `evidence.column`). En la comparación de dos tablas,
  la clave natural.
- **Operando inservible:** `value` nulo (literal ambiguo, «n/d») o con cota («>1000x») → «no calculable».
- **Contrato sin cambios:** `metric` y `kind` del catálogo; `label_original` = nombre estándar del catálogo
  («Margen EBITDA»); `value_raw` = el valor en convención argentina y `value` su lectura con `numbers.parse_value`;
  período, moneda y base de los operandos; sin escala; `anualizado` `null`; `origin="derived"`;
  `metodo_extraccion="regla"` (lo calcula Python); `evidence` = la evidencia de cada operando (página, cita, fila y
  `bloque_ref`): son los «ids» de los operandos.
- **Decimal:** el contexto por defecto, sin redondear el resultado. Una división no siempre termina
  (16.023 / 84.512): «exacto» quiere decir sin `float` y sin redondeo propio.

## Cambios

1. `ratios.py`: la tabla de derivados (fórmula, operandos, columnas permitidas) en un solo lugar, con nombres que se
   expliquen solos, y una función por derivado que devuelve el valor o la razón de no calcular.
2. Las tres comparaciones, cada una con su resultado (estado, razón, las dos cifras, tolerancia y los datos
   involucrados, identificados por clave natural y `bloque_ref`).
3. Sumar a la extracción los derivados de las columnas que no publican el ratio, con su estado heredado, en el punto
   de la capa 5 que comparten `extraer`, `completar` y `cargar`. `observaciones.csv` suma la columna `origen`.
4. `evaluar`: excluir `origin="derived"` del emparejamiento y de las métricas, y sumar al reporte el diagnóstico de
   derivados.
5. `ratios.py` y el módulo que lo llama en `deploy/rutas-extraccion.txt`: el primer deploy reextrae el servidor.

## Criterios de aceptación

1. **Derivado:** con ventas y EBITDA en una columna sin margen publicado, la extracción trae `margen_ebitda` con
   `origin="derived"`, `metodo_extraccion="regla"`, la evidencia de las dos filas y el valor de la división en
   `Decimal`. Ningún cálculo de `ratios.py` usa `float`.
2. **El informe manda:** si la columna publica el ratio, no se agrega el derivado y la extracción tiene un solo dato
   con esa clave.
3. **Operandos:** si falta un operando, el operando no tiene valor o está en otra columna, no se agrega nada y la
   función dice la razón (nunca cero).
4. **12 meses:** en una columna de 6 meses con deuda, caja y EBITDA, los ratios de deuda y CFO no se calculan
   (razón: período no anual) y el margen sí.
5. **Denominador:** ventas ≤ 0, EBITDA ≤ 0 y deuda ≤ 0 dan «no calculable» con su razón; un EBITDA negativo con
   ventas positivas da un margen negativo.
6. **Estado:** con un operando `pendiente`, el derivado queda `pendiente` con `operando_pendiente`; con todos
   automáticos, `automatico`.
7. **Comparaciones:** cada una marca inconsistente un caso fuera de la tolerancia, acepta uno dentro y devuelve
   «no calculable» con su razón si falta un dato (y, en deuda, si `deuda_total_ebitda ≤ 0`). Mismo dato en dos
   tablas: 67.363 millones contra 67.363.141 miles es consistente, y contra 70.000.000 miles, inconsistente.
8. **`evaluar`:** una corrida con un derivado da las mismas cifras de precisión, recall y F1 que sin él, y el reporte
   cuenta el derivado y si coincide con el cálculo sobre las celdas anotadas.
9. **Funcionamiento:** `extraer` sobre un informe falso con ventas y EBITDA sin margen publicado deja el margen
   derivado en `predictions/`, en `observaciones.csv` con `origen = derived` y en la base con `origen = 'derived'`.
   Sobre el informe falso con margen publicado (`backend/tests/documentos_falsos.py`: 84.512 / 16.023 / 19,0 %), no
   lo deja, y la comparación de margen da consistente.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que no se use `float` en ningún
cálculo, en que un derivado nunca choque con un publicado y en que `evaluar` no cambie sus cifras.

## Fuera de alcance

- Señales y puntaje (D02).
- Guardar un solo dato cuando dos tablas coinciden (D02, aviso en `07`).
- Deltas entre períodos y alertas (D12).
- Filtrar por aprobados: lo hace quien llama.
- Recalcular un derivado cuando una persona corrige un operando («Abierto» de `docs/memoria.md`).
