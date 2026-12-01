# D01d · Reglas: tablas que no se ubican y rótulos sin alias

- **Archivos** (paquete `backend/src/oversaight/`): `extraccion/ubicar.py`, `extraccion/tablas.py`, `perfiles.py`,
  `catalog.py`, `config/sistema/perfiles/FIX_SCR.yaml`, `config/sistema/perfiles/MOODYS_LOCAL_AR.yaml`, tests unitarios,
  `SPECS.md`, `DISTANCIA.md` y `deploy/rutas-extraccion.txt` si falta algún archivo.
- **Depende de:** D01 (las reglas: ubicar, leer las tablas y el catálogo).
- **Va después de:** 06-D10. **Fuera de orden**, por decisión de la persona (2026-12-01): 03n y 03o siguen
  `pendiente`.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que las reglas lean métricas que hoy pierden aunque estén en el informe, con cambios chicos: sin LLM y sin
complejizar las reglas. Antes de una spec en la que el LLM busque en el resto del informe, se arregla lo que las
reglas pueden resolver.

Revisión a mano de 10 informes de `dev` (2026-12-01): de 78 métricas que las reglas no obtuvieron, 54 están en el
informe, y unas 51 caen en cuatro causas:

1. **Tabla partida entre páginas** (ATANOR-FIX-20231228, ARCOR-FIX-20221005, CAPEX-FIX-20220819): el «Resumen
   Financiero» del anexo sigue en la página siguiente, con resultado neto, FCO y FFL. Esa segunda parte no tiene
   título ni fila de períodos: no se ubica, y si se ubicara no sabría a qué período va cada columna.
2. **Título que el perfil no conoce:** «Anexo I: Principales indicadores financieros» (Moody's, TECNOVAX-ML-20250612)
   y «Anexo I. Datos Financieros» (FIX, TELECOM-FIX-20240419, que además no detecta variante y no lee nada).
3. **Título después de la tabla** (SPECIAL-ML-20240716): Docling ordena «Anexo I: Información contable e
   indicadores…» debajo de la tabla; las reglas no la ubican y ubican la de obligaciones negociables de la página
   siguiente. El encabezado de la tabla buena sí trae sus períodos («Feb-2024 (Últ. 12 meses)»).
4. **Rótulos sin alias:** «Flujo de fondos libres» (plural, Moody's), «CFO / Deuda ajustada» y «Deuda financiera
   total».

Resultado esperado a primera vista: en esos informes aparecen las métricas que faltaban, con su período y su cita,
y en el resto de `dev` no cambia ninguna celda que ya se leía.

## Revisión previa

Decisiones que tomó el agente por pedido de la persona («escribí los cambios y probalos»), para que la persona las
confirme:

1. **Continuación de una tabla:** una tabla que no ubica ninguna zona es continuación de la anterior si la anterior
   está ubicada por una zona sin páginas fijas (la de portada no sigue) o es continuación, es la tabla inmediata
   anterior en el orden de lectura, termina en la página previa, tiene la misma cantidad de columnas y no hay un
   título entre las dos. Lo que declare su propio contexto (escala, moneda) se aplica sobre lo heredado. Hereda el título, la escala, la moneda, el cierre y los períodos de las columnas; si trae
   su propia fila de períodos, manda la suya.
2. **Ubicar por el encabezado (Moody's):** una zona más en las dos variantes de Moody's, por el período del año
   móvil («Últ. 12 meses», «LTM»), buscado **solo en el encabezado** de la tabla (`Zona.encabezado`, nuevo en
   `perfiles.py`): en un párrafo previo la frase es común. El título de esas celdas queda «Últ. 12 meses».
3. **Alias:** «Flujo de fondos libres» y «Deuda financiera total» van al catálogo (comunes); «CFO / Deuda ajustada»,
   al perfil de Moody's, como ya está «Deuda ajustada / EBITDA».
4. **Queda afuera:** «Flujo generado por las operaciones» de Moody's: no se sabe si el ground truth lo anota como
   `flujo_caja_operativo` (FIX distingue FGO de FCO). Va a «Abierto».
5. **Continuación en las reglas, no en la ingesta:** la ingesta ya une tablas partidas (`ingesta/tablas.py`: página
   siguiente, mismo ancho y ninguna celda con período), pero estas continuaciones traen una nota con fecha
   («(*) Moneda constante a diciembre 2022») y no se unen. Corregirlo ahí obliga a reingerir el corpus entero; en
   las reglas alcanza con reextraer. La regla de las reglas tampoco mira los períodos de la continuación: si trae
   los suyos (el «Resumen Financiero» en USD de YPFEE-FIX-20240607, con su título dentro de la tabla), mandan.
6. **«Deuda financiera total» y «Deuda» en el mismo Moody's:** las dos van a `deuda_total` y, si difieren (la de
   Moody's es ajustada), quedan con `clave_repetida`. Cuál anota el ground truth lo dice `evaluar`.

7. **Revisión independiente** (hallazgos corregidos): la zona del año móvil miraba también los párrafos previos
   («en los últimos 12 meses» ubicaba cualquier tabla), la continuación no exigía que no hubiera un título en el
   medio y seguía a las tablas de portada (`paginas: [1]`). Un título que se repite en otras páginas («Finanzas
   Corporativas», encabezado de página que Docling deja en el cuerpo de FIX, a veces en una sola página y en
   las demás como encabezado) no corta la continuación.

Medición de la implementación (2026-12-01, reglas sobre los 2102 informes de `dev`, sin base ni LLM, celda por
celda contra las reglas anteriores): 15.661 celdas nuevas en 993 informes (1.905 métricas que un informe no
tenía); ninguna celda anterior se pierde ni cambia; todas están en el markdown, en una fila con su rótulo. En los
10 informes de la revisión a mano se recuperan 53 de las 54 métricas que estaban. Los grupos con la misma clave
natural y otro valor pasan de 1.274 a 1.420: la continuación hereda una fila de períodos incompleta cuando la
tabla anterior ya la leía mal («12 meses» sin año, CENTRAL-FIX-20221024), y Moody's con «Deuda» y «Deuda
financiera total» (decisión 6).

## Cambios

1. `extraccion/ubicar.py`: `Ubicada` suma `previa` (la ubicada de la que es continuación, o `None`); `tablas` ubica
   las continuaciones con la regla de la decisión 1.
2. `extraccion/tablas.py`: `leer` arranca con el estado con el que terminó la tabla previa (escala, moneda, cierre
   y encabezados de columna).
3. `config/sistema/perfiles/MOODYS_LOCAL_AR.yaml`: zona «Anexo I: Principales indicadores» en la variante
   `portada`, la zona del año móvil en las dos variantes y el alias de `cfo_deuda`.
4. `config/sistema/perfiles/FIX_SCR.yaml`: la variante `integral` se detecta y ubica también con «Datos
   Financieros».
5. `catalog.py`: los dos alias comunes.

## Criterios de aceptación

1. Una tabla sin título ni fila de períodos que sigue a una ubicada en la página siguiente, con las mismas
   columnas, se lee con los períodos y la escala de la ubicada; una con otra cantidad de columnas, o con un título
   en el medio, no.
2. «Anexo I: Principales indicadores financieros» (Moody's) y «Anexo I. Datos Financieros» (FIX) ubican su tabla.
3. Una tabla de Moody's con «Últ. 12 meses» en el encabezado se ubica aunque su título esté después; la frase en
   un párrafo previo, sin el encabezado, no la ubica.
4. «Flujo de fondos libres», «Deuda financiera total» y «CFO / Deuda ajustada» se reconocen como su métrica.
5. En `dev`, comparado celda por celda contra las reglas de antes: lo que cambia son celdas nuevas; ninguna celda
   que ya se leía cambia de valor, período ni página (o la diferencia se explica en `specs/CHANGELOG.md`).

## Verificación

- `uv run ruff check` y `uv run pytest -q`, y `uv run pytest -q backend/experimentos/tests` (toca `config/`).
- La comparación del criterio 5: las reglas sobre los informes de `dev`, antes y después, sin base ni LLM.
- `oversaight evaluar --split dev` de una corrida de `extraer` lo corre la persona con el ground truth del sistema.
- Revisión independiente con el checklist de `specs/README.md`.

## Fuera de alcance

- Que el LLM busque en el resto del informe (spec aparte, después de medir esta).
- Informes sin tabla financiera (comunicados de prensa como RAGHSA-ML-20230707) e indicadores que la calificadora
  no publica (`cfo_deuda` en FIX).
- Filas que Docling pega en una (MOLINOS-FIX-20241223: «Total Patrimonio Total Capital Ajustado | 373.979 450.439»).
