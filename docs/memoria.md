# Memoria

Lo que hay que saber antes de trabajar y no se ve en el código. Se lee en cada sesión, así que es corta: 60 líneas
y 4 KB como máximo (lo comprueba `backend/tests/test_docs.py`). Si está llena, se poda antes de sumar. Las dudas
abiertas van a [`abierto.md`](abierto.md), que no se lee en cada sesión.

## No repetir

Fallos reales que ya tienen solución: no los vuelvas a implementar ni a proponer. Una línea por entrada: `**qué falló** → qué se hace en su lugar (fecha, dónde verlo)`. Si un test o una regla de lint ya lo impide, la entrada se borra: el test es la memoria.

- **Una revisión marcó como fuga que Producción del servidor muestre el holdout** → es lo decidido: lo ocultan solo el agente, Testing y la PC (2026-12-02, `docs/particion.md`).

- **Reemplazar físicamente una SQLite con lectores activos falló en Windows y puede mezclar diarios en Linux** → restaurar la copia con la API de backup sobre la base abierta (2026-12-02, `base/README.md`).

- **Dos descargas vieron el mismo PDF antes de confirmarse su fila y perdieron una URL** → comprobar archivo y fila bajo el mismo bloqueo de escritura, liberándolo antes de pedir el PDF a la CNV (2026-12-02, `descarga.Catalogo`).

- **410 tests que probaban a pydantic y a los propios tests** → un test por criterio de aceptación (2026-11-17, `specs/README.md`, «Tests»).
- **ruff desde la raíz marcó `I001` en 10 tests: tomaba el paquete como de terceros** → `src` con las carpetas de los dos paquetes en `[tool.ruff]` (2026-11-18, `pyproject.toml`).
- **Leer el año con punto («2.018») como período hizo que filas de montos («2.045») pasaran por filas de períodos y cambiaran el encabezado de ~4900 celdas** → no se lee; comparar cada ajuste contra la corrida anterior, celda por celda (2026-11-25, `config/sistema/perfiles/FIX_SCR.yaml`).
- **`uv run pytest` falló con «uv trampoline failed to canonicalize script path»: el `.venv` venía de otra copia del repo** → `uv sync --all-packages --extra cpu --reinstall-package pytest` (o el paquete cuyo ejecutable falle) (2026-11-25).
- **Los skills de streamlit instalados con uv entraron como symlinks a `.venv` (rotos fuera de esta máquina; en Windows, archivos de texto)** → copiarlos como carpetas, excluidos de ruff en `pyproject.toml` (2026-12-01).
