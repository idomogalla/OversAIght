"""Criterios 1 y 2 de D0k: las listas de `deploy/` que deciden si un deploy reextrae
(`rutas-extraccion.txt`) o deja la base en `falta_ingestar` (`rutas-ingesta.txt`). Que cada ruta exista y que
cubran todo lo que importan la extracción y la ingesta, para que la lista no dependa de acordarse."""
from test_repo_rules import ROOT, SISTEMA, _fuentes, _importaciones_internas

DEPLOY = ROOT / "deploy"
LISTAS = ["rutas-extraccion.txt", "rutas-ingesta.txt"]
# Los importa todo, pero no cambian lo que se extrae ni lo que se ingiere: dónde están las carpetas y
# el catálogo (`rutas`), el log de cada corrida (`registro`) y el docstring del paquete (`__init__`). Si
# estuvieran en las listas, cada ruta nueva dejaría la base en `falta_ingestar`.
EXCEPCIONES = {"__init__", "rutas", "registro"}
RAICES = {
    "rutas-extraccion.txt": ["extraccion.reglas", "base.escribir"],
    "rutas-ingesta.txt": ["ingesta.__init__"],
}


def _prefijos(lista):
    lineas = (DEPLOY / lista).read_text(encoding="utf-8").splitlines()
    return [linea.strip() for linea in lineas if linea.strip()]


def _alcanzados(raices):
    """Módulos que se ejecutan al importar las raíces: imports transitivos y el `__init__` de cada paquete."""
    fuentes = {".".join(ruta.relative_to(SISTEMA).with_suffix("").parts): ruta for ruta in _fuentes(SISTEMA)}
    vistos, pendientes = set(), list(raices)
    while pendientes:
        modulo = pendientes.pop()
        if modulo in vistos:
            continue
        vistos.add(modulo)
        partes = modulo.removesuffix(".__init__").split(".")
        pendientes += [".".join([*partes[:i], "__init__"]) for i in range(len(partes))]
        texto = fuentes[modulo].read_text(encoding="utf-8")
        pendientes += [d for d, _ in _importaciones_internas(texto, modulo, fuentes, "oversaight")]
    return {modulo: fuentes[modulo] for modulo in vistos}


def test_cada_ruta_de_las_listas_existe():
    faltan = [f"{lista}: {prefijo}" for lista in LISTAS for prefijo in _prefijos(lista)
              if not (ROOT / prefijo).exists()]
    assert not faltan, f"Rutas que no existen en deploy/: {faltan}; corregilas o sacalas de la lista"


def test_las_listas_cubren_lo_que_importan_la_extraccion_y_la_ingesta():
    errores = []
    for lista, raices in RAICES.items():
        prefijos = _prefijos(lista)
        for modulo, ruta in sorted(_alcanzados(raices).items()):
            relativa = ruta.relative_to(ROOT).as_posix()
            if modulo not in EXCEPCIONES and not any(relativa.startswith(p) for p in prefijos):
                errores.append(f"sumá {relativa} a deploy/{lista}")
    assert not errores, errores
