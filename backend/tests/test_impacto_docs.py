"""`docs/impacto.txt` asocia cada parte del código con el documento que la describe: la revisión lo usa para
saber qué documento mirar cuando cambia el código."""

from test_repo_rules import ROOT, SISTEMA, _fuentes

MAPA = ROOT / "docs/impacto.txt"
# No describen lo que hace el programa: dónde están las carpetas (`rutas`), el log de cada corrida
# (`registro`) y los puntos de entrada del paquete.
EXENTOS = {"__init__.py", "__main__.py", "rutas.py", "registro.py"}


def _mapa():
    pares = []
    for numero, linea in enumerate(MAPA.read_text(encoding="utf-8").splitlines(), 1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        prefijo, separador, documento = linea.partition(" -> ")
        assert separador, f"docs/impacto.txt:{numero}: falta « -> »; el formato es «prefijo -> documento»"
        pares.append((numero, prefijo.strip(), documento.strip()))
    return pares


def test_cada_prefijo_y_documento_del_mapa_existe():
    faltan = [f"docs/impacto.txt:{n}: `{ruta}` no existe; corregila o sacá la línea"
              for n, prefijo, documento in _mapa() for ruta in (prefijo, documento)
              if not (ROOT / ruta).exists()]
    assert not faltan, "\n".join(faltan)


def test_todo_el_sistema_tiene_su_documento():
    prefijos = [prefijo for _, prefijo, _ in _mapa()]
    fuentes = [ruta for ruta in _fuentes(SISTEMA) if not (ruta.parent == SISTEMA and ruta.name in EXENTOS)]
    relativas = [ruta.relative_to(ROOT).as_posix() for ruta in fuentes]
    sin_documento = [r for r in relativas if not any(r.startswith(p) for p in prefijos)]
    assert not sin_documento, (
        f"Sin documento en docs/impacto.txt: {sorted(sin_documento)}; sumá «prefijo -> documento» con el "
        "que lo describe")
