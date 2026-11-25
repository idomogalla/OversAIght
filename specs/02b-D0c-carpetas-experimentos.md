# D0c · Experimentos en su propia carpeta: configuración y artefactos

- **Archivos:**
  - `config/docling.yaml`, `config/escalas.yaml`, `config/precios.yaml` y `config/perfiles/` pasan a
    `config/experimentos/`, sin cambiar su contenido;
  - `artifacts/ingesta/` (los 126 de experimentos, local y fuera de git) pasa a `artifacts/experimentos/ingesta/`;
  - experimentos, `rutas.py`: `CONFIG` apunta a `config/experimentos` y `carpeta_artefactos()` a
    `artifacts/experimentos`. Además, los textos que nombran esas rutas en `cli.py`, `parsing.py`, `ingesta.py` y
    `llm.py` (ayudas, docstrings y mensajes de error), sin otro cambio de código;
  - sistema: `rutas.carpeta_ingesta()` pasa a `artifacts/ingesta/`, y `ingesta.carpeta()` nombra la carpeta
    `<doc_id>/<config_hash[:12]>/` en lugar de `<sha256[:16]>-<config_hash[:12]>/`; `documento.leer` ajusta su
    comprobación de carpeta;
  - tests del sistema: el señuelo de experimentos de `funcionamiento/test_ingestar.py` y las rutas que esperan;
  - documentación: `README.md`, `SPECS.md`, `ARCHITECTURE.md`, `backend/experimentos/README.md` y las specs
    pendientes que nombren una ruta movida (`03-D01`, `04-D01b`);
  - la ficha de cada experimento que nombre una ruta movida, con una línea que anote el cambio.
- **Depende de:** D0b.
- **Va después de:** 02-D0b.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

## Objetivo

Que se vea a simple vista de quién es cada cosa, y que los artefactos del sistema se encuentren por `doc_id`:
- `config/` queda con `experimentos/` y `sistema/`;
- `artifacts/` queda con `experimentos/ingesta/` (los 126 que reproducen EXP-002 y EXP-003) e `ingesta/` (los del
  sistema);
- un artefacto del sistema vive en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/`, por ejemplo
  `artifacts/ingesta/ARCOR-ML-20221104/dfb2999491fd/`. Otra configuración es otra subcarpeta al lado.

Lo pidió la persona el 2026-11-25. Con D0b, los artefactos quedaban en `artifacts/sistema/ingesta/<sha256>-<hash>/`,
y no había forma de saber cuál era el de ARCOR sin abrir los manifests.

## Revisión previa

1. **Excepción al congelamiento.** Experimentos cambia solo para corregir un fallo que impida reproducir una ficha.
   Esto no lo es: lo decidió la persona. Se tocan dos líneas de código (`CONFIG` y `carpeta_artefactos()`) y los
   textos que nombran esas rutas. Se anota en `specs/CHANGELOG.md` y en las fichas afectadas.
2. **Orden.** El sistema no puede escribir en `artifacts/ingesta/` mientras ahí estén los de experimentos: el
   código de experimentos, la mudanza de `artifacts/ingesta/` y el cambio de carpeta del sistema van en el mismo
   cambio, en ese orden.
3. **`config_hash`.** Se calcula sobre el contenido del YAML, no sobre su ruta: mover los archivos no invalida los
   126 ni cambia resultados. Hay que comprobarlo (Verificación).
4. **Identidad del artefacto.** Sigue valiendo la decisión de D0b: nunca se lee un artefacto de otra configuración.
   La configuración está en la ruta (`<config_hash[:12]>`) y el manifest guarda `sha256` y `config_hash` completos.
   Se reutiliza solo si los dos coinciden. Si el PDF de un `doc_id` cambia, se reconvierte en la misma carpeta.
5. **`doc_id` en la ruta.** Viene del catálogo. La carpeta resultante tiene que quedar directamente bajo
   `artifacts/ingesta/<doc_id>/`: un `doc_id` con `..` o `/` se rechaza.
6. **Los artefactos que ya dejó el sistema** (tres, en `artifacts/sistema/ingesta/`) se mueven a la carpeta nueva
   con un script de un solo uso (el `doc_id` sale de cada manifest), corrido desde una carpeta temporal y anotado
   en `CHANGELOG.md`. Si no, se reconvierten.
7. **Imágenes Docker.** La de experimentos copia `config` entera y monta `artifacts/`: no cambia. La del sistema
   copia solo `config/sistema`.
8. **Otras rutas.** Buscar con `grep -rn "config/\|artifacts/"` cualquier mención que falte en código, tests,
   scripts y documentos (los `assets/` no se reescriben).

## Cambios

1. Experimentos: `rutas.py` y los textos que nombran las rutas movidas.
2. Mover la configuración con `git mv` y `artifacts/ingesta/` con un movimiento local (no está en git).
3. Sistema: `carpeta_ingesta()`, `ingesta.carpeta(doc_id, config_hash)` y la comprobación de `documento.leer`.
4. Mover los tres artefactos del sistema (punto 6).
5. Documentación, specs pendientes y fichas.

## Criterios de aceptación

1. En `config/` quedan solo `experimentos/` y `sistema/`, y en `artifacts/`, `experimentos/` e `ingesta/`.
2. Los tests de experimentos pasan sin cambios en sus aserciones, salvo rutas.
3. El `config_hash` de `config/experimentos/docling.yaml` es el de los manifests de
   `artifacts/experimentos/ingesta/` (`41803b8a…`).
4. El sistema deja el artefacto en `artifacts/ingesta/<doc_id>/<config_hash[:12]>/`. Con otra configuración, el
   mismo `doc_id` queda con dos subcarpetas, y la primera no cambia.
5. Con el mismo `doc_id` y otro PDF, se reconvierte.
6. Un `doc_id` que haría salir la carpeta de `artifacts/ingesta/` se rechaza con un error claro.
7. La ingesta del sistema no crea ni modifica nada bajo `artifacts/experimentos/` ni `config/experimentos/`
   (reemplaza al criterio 4 de D0b).
8. `backend/tests/test_docs.py` pasa: ningún documento nombra una ruta movida.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
uv run pytest -q backend/experimentos/tests
uv run --no-sync python -c "from oversaight_experimentos import ingesta; print(ingesta.config_hash(ingesta.cargar_config()))"
uv run --no-sync oversaight ingestar --doc ARCOR-ML-20221104   # reutiliza el artefacto movido: «saltado»
```
La cuarta línea tiene que dar el mismo `config_hash` que `artifacts/experimentos/ingesta/*/manifest.json`.

La persona corre:
```powershell
docker build -f backend/experimentos/Dockerfile -t oversaight-exp .
docker build --target prod -t oversaight .
```

## Fuera de alcance

- Cambiar el contenido de algún YAML o de algún artefacto.
- Crear copias para el sistema (`config/sistema/perfiles/`, precios): las hace la spec que las necesite (D01, D01b).
