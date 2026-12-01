# D10 · Calculadora de ratios

- **Archivos:** `backend/src/oversaight/ratios.py`, el catálogo del paquete nuevo si hay que agregar definiciones de
  derivados, tests unitarios y de funcionamiento, `ARCHITECTURE.md` y `SPECS.md`.
- **Depende de:** D01 (contrato y catálogo).
- **Va después de:** 05-D04.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

*Aviso de la revisión de confianza (2026-11-30):* las tres comparaciones de esta spec son condiciones de la regla
de «cerrado candidato» de D02: un dato del LLM que no cierra con el resto del informe no se aprueba solo (D03). Por
eso cada comparación tiene que distinguir **inconsistente** de **no calculable** (falta un operando, otro período):
D02 trata «no calculable» como «sin evidencia en contra», no como falla. La comparación contra el informe anterior
del emisor necesita D11, que va después: queda fuera de la regla de partida.

## Objetivo

Calcular con `decimal` los derivados del catálogo (márgenes, deuda neta, coberturas) a partir de operandos del mismo
período. Cada resultado sale con:
- `origin = "derived"`;
- los ids de sus operandos como evidencia;
- ningún valor inventado: si falta un operando, el derivado no se calcula y la razón queda dicha.

Además hace tres comparaciones. Cada una devuelve su resultado, y D02 lo convierte en señal:
- **margen:** el margen EBITDA publicado contra EBITDA / ventas;
- **deuda neta contra bruta:** que la deuda neta no supere a la bruta;
- **resumen contra anexo:** el mismo dato en las dos tablas, si D01 las lee.

Son funciones puras: reciben los operandos y no deciden si están aprobados. El filtro de aprobados lo pone quien
llama: D11, D12, D08 y D09.

Resultado esperado a primera vista: para un período con ventas y EBITDA, el margen calculado coincide con el
publicado dentro de la tolerancia. Si no coincide, la comparación lo dice con las dos cifras.

## Revisión previa

Qué consultar en experimentos:
- `validation.py`: `margin_inconsistent`, con tolerancia de 1,0 punto porcentual, y `net_above_gross`;
- `alerts.py` (deltas);
- `catalog.py`.

Incongruencias de partida:
1. **El catálogo no define derivados.** Tiene 14 ids, sin fórmula ni marca de «calculable». Tampoco tiene el monto
   de la deuda neta: solo `deuda_neta_ebitda`. `origin="derived"` existe en el contrato, pero nada lo produce.
2. **`net_above_gross` compara ratios, no montos.** Compara deuda neta / EBITDA contra deuda total / EBITDA, y solo
   si el EBITDA es positivo. El documento de diseño lo da como «a construir».
3. **EBITDA negativo.** `catalog.py` dice que los ratios con EBITDA negativo «no son interpretables». Hoy el motor
   de alertas los toma como números (ver D12).

Decisiones de la persona:
1. Qué derivados se calculan y con qué fórmula, y si se suman ids al catálogo. Un id nuevo es una decisión humana.
2. Tolerancias de cada comparación: ¿se mantiene 1 pp para el margen?
3. Qué devuelve un ratio con denominador cero o negativo: ¿`null` con una razón, o un valor marcado como no
   interpretable?
4. Cómo se tratan las definiciones propias de cada calificadora (`agency_specific`).

## Cambios

1. Definir los derivados elegidos (fórmula, operandos, unidad) en un solo lugar, con nombres que se expliquen solos.
2. Funciones de cálculo con `decimal`, sin `float`. Los operandos tienen que ser del mismo período: cierre, meses y
   tipo.
3. Funciones de comparación (margen, deuda neta contra bruta, resumen contra anexo). Cada una devuelve el
   resultado con las dos cifras y la tolerancia usada. Antes hay que decidir si la de deuda compara montos o ratios
   (punto 2 de la revisión previa).

## Criterios de aceptación

1. Un derivado calculado lleva `origin="derived"` y como evidencia los ids de sus operandos. Su valor es exacto en
   `decimal`.
2. Con operandos de períodos distintos, no se calcula y se dice por qué.
3. Si falta un operando, el resultado es `null` con su razón, nunca cero.
4. Un denominador cero o negativo da el resultado decidido en la revisión previa.
5. Cada comparación marca como inconsistente un caso fuera de la tolerancia y acepta uno dentro: margen, deuda neta
   contra bruta, y resumen contra anexo si se decidió. Si falta un operando, devuelve «no calculable» con su razón,
   distinto de «inconsistente».
6. Un derivado propio de una calificadora (`agency_specific`) se calcula o no según lo decidido, y nunca se mezcla
   con la definición de otra calificadora.
7. Funcionamiento: sobre la extracción de la fixture (D01), los derivados del período se calculan y cada uno nombra
   sus operandos. La comparación con lo publicado queda en la salida de la corrida.

## Verificación

```powershell
uv run ruff check
uv run pytest -q
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en que no se use `float` en ningún
cálculo.

## Fuera de alcance

- Señales y puntaje (D02).
- Alertas (D12).
- Filtrar por aprobados: lo hace quien llama.
