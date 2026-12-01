---
name: analizar_causas
description: Cómo encontrar en los informes las causas de una baja de calificación, cada una con su cita literal y su página.
version: 2
---
# Analizar las causas de un downgrade

## Dónde buscar

1. **En el informe nuevo**, las secciones que justifican la acción: «Fundamentos de la calificación», «Factores
   relevantes de la calificación», «Sensibilidad de la calificación», «Perspectiva», «Resumen» o «Factores clave».
   Ahí la calificadora suele decir en una o dos frases por qué bajó la nota.
2. **En el informe anterior**, las «Sensibilidades» o los factores que podrían llevar a una baja: si el informe
   nuevo confirma que ocurrieron, es una causa fuerte.
3. **En las métricas** (`consultar_historial`), el cambio de los indicadores entre los dos informes: apalancamiento
   (deuda/EBITDA), cobertura de intereses, margen EBITDA, liquidez, flujo de fondos. Compará **ratios**, no montos
   en pesos: cada informe usa otra moneda constante. Una métrica con `calculada: true` la calculó el programa
   con cifras del informe: el informe no la publica, así que no la presentes como dicha por la calificadora.
4. **En el informe más viejo**, si hace falta, para ver si el deterioro venía de antes.

## Qué cuenta como causa

- Un hecho que el informe presenta como motivo o factor de la calificación: deterioro de la rentabilidad, suba del
  endeudamiento, presión de liquidez o refinanciación, caída de la demanda o de los precios, cambio regulatorio,
  riesgo del país o de la moneda, un evento puntual (incumplimiento, juicio, pérdida de un contrato o cliente).
- No cuenta una frase de metodología, una definición de la escala ni un texto legal.

## Cómo escribir cada causa

- `enunciado`: una frase propia, breve y fiel a lo que dice el informe.
- `doc_id` y `pagina`: dónde está la cita. La página es el número de la marca `<!-- página N -->` que la precede.
- `cita`: un fragmento **copiado literal y contiguo** de esa página, de al menos 4 palabras y hasta 400 caracteres, sin agregar ni quitar
  palabras. Sirve copiar una oración entera. No incluyas la marca de página.

Proponé de 1 a 5 causas, de la más importante a la menos importante. Mejor pocas y bien citadas que muchas.
