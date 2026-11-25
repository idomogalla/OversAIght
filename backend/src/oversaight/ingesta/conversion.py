"""Conversión de un PDF con Docling, en CPU, CUDA o MPS (`device: auto` elige el mejor disponible).

OCR con disparo por página: la primera pasada va sin OCR; si alguna página queda con menos de
`umbral_caracteres_pagina` caracteres (por ejemplo, un balance escaneado), se reconvierte con el OCR de zonas
de Docling, que lee solo las regiones con imagen y deja intacta la capa de texto de las demás páginas.

Docling se importa dentro de las funciones: el módulo se importa sin los extras `cpu` o `cuda`.
"""
import json
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

from docling_core.types.doc import ContentLayer, DoclingDocument, TableItem


class Conversion(NamedTuple):
    """Lo que devuelve un convertidor: el documento y los datos de la conversión que van al manifest."""

    doc: DoclingDocument
    paginas_ocr: tuple[int, ...]  # las que dispararon el OCR; vacío si no hubo
    dispositivo: str
    version_docling: str
    errores: tuple[str, ...]  # errores no fatales que informó Docling


def caracteres_por_pagina(doc: DoclingDocument) -> dict[int, int]:
    """Caracteres no blancos de cada página, en textos y celdas, de todas las capas."""
    cuenta = dict.fromkeys(doc.pages, 0)
    for item, _ in doc.iterate_items(included_content_layers=set(ContentLayer)):
        texto = (" ".join(c.text for c in item.data.table_cells) if isinstance(item, TableItem)
                 else getattr(item, "text", ""))
        for prov in item.prov[:1]:
            cuenta[prov.page_no] += len("".join(texto.split()))
    return cuenta


@lru_cache
def _convertidor(config_json: str, ocr: bool):
    """`DocumentConverter` para una configuración; se cachea porque cargar los modelos es caro."""
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        OcrAutoOptions,
        PdfPipelineOptions,
        TableFormerMode,
        TableStructureOptions,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption

    config = json.loads(config_json)
    opciones = PdfPipelineOptions(
        do_ocr=ocr,
        ocr_options=OcrAutoOptions(lang=[f"iso:{lang}" for lang in config["ocr_lang"]]),
        table_structure_options=TableStructureOptions(
            mode=TableFormerMode[config["table_structure_mode"]],
            do_cell_matching=config["do_cell_matching"]),
        generate_picture_images=True,
        images_scale=config["images_scale"],
        accelerator_options=AcceleratorOptions(device=config["device"]),
    )
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opciones)})


def _pasada(pdf: Path, config: dict, ocr: bool) -> tuple[DoclingDocument, tuple[str, ...]]:
    resultado = _convertidor(json.dumps(config, sort_keys=True), ocr).convert(pdf)
    return resultado.document, tuple(str(e.error_message) for e in resultado.errors)


def convertir(pdf: Path, config: dict) -> Conversion:
    """Convierte `pdf` con la política de OCR por página. Si Docling no puede convertirlo, lanza."""
    from docling.utils.accelerator_utils import decide_device

    doc, errores = _pasada(pdf, config, ocr=False)
    umbral = config["umbral_caracteres_pagina"]
    paginas_ocr = tuple(n for n, total in sorted(caracteres_por_pagina(doc).items()) if total < umbral)
    if paginas_ocr:
        doc, errores = _pasada(pdf, config, ocr=True)
    return Conversion(doc, paginas_ocr, decide_device(config["device"]), version("docling"), errores)
