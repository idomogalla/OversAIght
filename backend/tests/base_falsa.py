"""Datos de prueba de la base: CUIT, `doc_id`, evidencia, ítems de Docling y una base migrada con catálogo."""
import shutil
from contextlib import closing

from oversaight import base, rutas
from oversaight.base import escribir
from oversaight.documento import Item
from oversaight.schema import Evidence

CONFIG_SECCIONES = rutas.config_secciones()
CUIT = "30500000003"
OTRO_CUIT = "30600000000"
HOLDOUT_CUIT = "30700000007"


def doc_id(fecha: str, cuit: str = CUIT) -> str:
    """`doc_id` de un informe de FIX del emisor `cuit` publicado en `fecha` (AAAA-MM-DD)."""
    return f"{cuit}-EMISOR-FIX-{fecha.replace('-', '')}"


def evidencia(pagina: int = 3, cita: str = "Ventas 101.978,5", ref: str = "#/tables/0") -> list[Evidence]:
    """Una evidencia con página, cita y bloque de Docling."""
    return [Evidence(page=pagina, quote=cita, bloque_ref=ref)]


def item(orden: int, texto: str, etiqueta: str = "text", *, capa: str = "body", pagina: int = 1,
         columna: tuple[float, float] | None = None) -> Item:
    """Un ítem de Docling; `columna` (x0, x1) le da una caja en esa columna de la página."""
    bbox = (columna[0], 700.0, columna[1], 680.0) if columna else None
    return Item(texto, etiqueta, pagina, f"#/texts/{orden}", bbox, capa, orden)


def fila_catalogo(doc: str, **campos) -> dict:
    """Una fila de prueba de FIX con la fecha del `doc_id` (si termina en AAAAMMDD); archivo y hash son únicos
    por documento."""
    fecha = f"{doc[-8:-4]}-{doc[-4:-2]}-{doc[-2:]}" if doc[-8:].isdigit() else None
    return {"doc_id": doc, "archivo": f"{doc}.pdf", "sha256": f"hash-{doc}", "split": "dev",
            "calificadora": "FIX_SCR", "fecha": fecha, **campos}


def sembrar(*filas: dict, ruta=None) -> None:
    """Crea la base de prueba, da de alta las filas y completa la migración del catálogo."""
    with closing(base.escritura(ruta)) as conexion:
        base.migrar(conexion, hasta=15)
        for fila in filas:
            escribir.alta_catalogo(conexion, fila)
        base.migrar(conexion)


def base_migrada(repo):
    """Base migrada con las secciones reales y un catálogo dev de dos fechas para dos emisores."""
    sembrar(*(fila_catalogo(doc_id(fecha, cuit), cuit=cuit)
              for fecha in ("2023-03-15", "2024-03-15") for cuit in (CUIT, OTRO_CUIT)))
    (repo / "config/sistema").mkdir(parents=True)
    shutil.copy(CONFIG_SECCIONES, repo / "config/sistema/secciones.yaml")
    return base.escritura()
