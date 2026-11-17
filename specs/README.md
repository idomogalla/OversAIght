# Specs

Acá van solo las specs pendientes: una por archivo, una por sesión. Al cerrar una spec **se borra su archivo**;
lo hecho queda en `CHANGELOG.md` y en la historia de git. Así esta carpeta no acumula texto viejo.

Cada spec nombra archivos concretos y trae estas secciones, en este orden:

1. Encabezado: archivo que toca y de qué otras specs depende.
2. **Objetivo:** una o dos oraciones.
3. **Cambios:** lista numerada de lo que hay que hacer.
4. **Criterios de aceptación:** qué tiene que ser cierto al terminar. Son la lista de tests: lo que no
   figura acá no se testea.
5. **Verificación:** comandos con la salida esperada.
6. **Fuera de alcance:** lo que no se toca.

Si la spec y el código se contradicen, manda el código: se anota la diferencia al cerrar.
