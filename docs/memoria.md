# Memoria

Lo que hay que saber antes de trabajar y no se ve en el código. Se lee en cada sesión, así que es corta:
60 líneas como máximo (lo comprueba `backend/tests/test_docs.py`). Si está llena, se poda antes de sumar.

## No repetir

Fallos reales que ya tienen solución: no los vuelvas a implementar ni a proponer. Una línea por entrada:
`**qué falló** → qué se hace en su lugar (fecha, dónde verlo)`. Si un test o una regla de lint ya lo impide,
la entrada se borra: el test es la memoria.


## Abierto

Dudas y cosas que parecen necesarias y no están en la spec: se anotan acá y no se resuelven por cuenta propia.
Una línea por entrada: `**duda** — decide: quién; bloquea: qué o nada (fecha)`. Al resolverse, se borra.
