"""Escritura de la carpeta de un artefacto de la ingesta.

- `docling.json`: el `DoclingDocument` sin modificar, con las figuras en `imagenes/`; lo lee `documento.py`.
- `documento.md`: para leer a ojo, con `<!-- página N -->` antes de cada página y con encabezados y pies.
- `tablas/tNN.csv`: cada tabla ya unida entre páginas.
- `manifest.json`: se escribe al final, de forma atómica, y marca que la carpeta está completa.
"""
import csv
import json
import os
import shutil
from pathlib import Path

from docling_core.types.doc import ContentLayer, DoclingDocument, ImageRefMode

from oversaight import documento


def _markdown(doc: DoclingDocument) -> str:
    return "\n\n".join(
        f"<!-- página {n} -->\n\n" + doc.export_to_markdown(
            page_no=n, image_mode=ImageRefMode.REFERENCED, included_content_layers=set(ContentLayer))
        for n in sorted(doc.pages))


def _csv(tabla: documento.Tabla, ruta: Path) -> None:
    ruta.parent.mkdir(exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        csv.writer(archivo).writerows([celda.texto for celda in fila] for fila in tabla.filas)


def escribir(doc: DoclingDocument, carpeta: Path, manifest: dict) -> None:
    """Deja en `carpeta` (vacía o reemplazada) los artefactos de `doc`, y por último su manifest."""
    if carpeta.exists():
        shutil.rmtree(carpeta)
    carpeta.mkdir(parents=True)
    doc.save_as_json(carpeta / "docling.json", artifacts_dir=Path("imagenes"),
                     image_mode=ImageRefMode.REFERENCED)
    guardado = DoclingDocument.load_from_json(carpeta / "docling.json")
    (carpeta / "documento.md").write_text(_markdown(guardado), encoding="utf-8")
    for n, tabla in enumerate(documento.tablas(guardado, manifest["tablas"]), start=1):
        _csv(tabla, carpeta / "tablas" / f"t{n:02d}.csv")
    temporal = carpeta / "manifest.json.tmp"
    temporal.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporal, carpeta / "manifest.json")
