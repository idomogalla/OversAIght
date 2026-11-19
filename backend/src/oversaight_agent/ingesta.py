"""Ingesta de PDFs con Docling: artefactos estables por documento en artifacts/ingesta/<doc_id>/.

Docling y docling-core se importan dentro de las funciones que los usan: el módulo se puede importar sin el
extra `docling` instalado.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import time
import traceback
from collections import Counter
from contextlib import contextmanager
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import yaml

from . import rutas
from .numbers import parse_period_label
from .parsing import sha256_file

if TYPE_CHECKING:
    from docling_core.types.doc import DoclingDocument, TableItem

CONFIG_YAML = rutas.CONFIG / "docling.yaml"
CARPETA_ARTEFACTOS = rutas.carpeta_artefactos() / "ingesta"
# Experimentos de configuración: config/experimentos/<nombre>.yaml -> artifacts/experimentos/<nombre>/.
# No tocan la corrida base (config/docling.yaml, artifacts/ingesta/).
CONFIG_EXPERIMENTOS = rutas.CONFIG / "experimentos"
ARTEFACTOS_EXPERIMENTOS = rutas.carpeta_artefactos() / "experimentos"
# Sin la clave `table_structure_model` (como config/docling.yaml) se usa TableFormer v1: el config_hash
# de la corrida base no cambia.
MODELO_TABLAS_DEFAULT = "tableformer"

# Sube cuando un cambio de código altera los artefactos o el manifest: invalida la reutilización.
VERSION_INGESTA = 4

SIN_CAPA_DE_TEXTO = "SIN_CAPA_DE_TEXTO"
CELDAS_DESCARTADAS = "CELDAS_DESCARTADAS"
# La unión de tablas partidas falló: las tablas quedan como las entregó Docling y la conversión sigue OK.
UNION_FALLIDA = "UNION_FALLIDA"
# INTERRUMPIDO: el manifest se escribe así antes de convertir; si el proceso muere sin traceback (crash
# nativo de Docling/CUDA, Ctrl+C, terminal cerrada), queda en ese estado y la próxima corrida lo detecta.
OK, ERROR, INTERRUMPIDO = "OK", "ERROR", "INTERRUMPIDO"

# TableFormer (docling-ibm-models) avisa por este logger cuando descarta celdas del PDF de una tabla.
LOGGER_TABLEFORMER = "MatchingPostProcessor"
DESCARTE = re.compile(r"(\d+) of \d+ pdf cells matched neither a row nor a column band")


# --- Configuración ---------------------------------------------------------------------------

def cargar_config(path: Path | str = CONFIG_YAML) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def rutas_experimento(nombre: str) -> tuple[Path, Path]:
    """(YAML de configuración, carpeta de artefactos) del experimento `nombre`."""
    config = CONFIG_EXPERIMENTOS / f"{nombre}.yaml"
    if not config.exists():
        disponibles = sorted(p.stem for p in CONFIG_EXPERIMENTOS.glob("*.yaml"))
        raise FileNotFoundError(f"No existe {config}. Experimentos: {', '.join(disponibles) or 'ninguno'}")
    return config, ARTEFACTOS_EXPERIMENTOS / nombre


def config_hash(config: dict) -> str:
    """SHA-256 del YAML normalizado (claves ordenadas, JSON compacto)."""
    normalizado = json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()


def _como_json(config: dict) -> str:
    return json.dumps(config, sort_keys=True)


@lru_cache
def _conversor(config_json: str, con_ocr: bool):
    """DocumentConverter para una configuración (cacheado: cargar los modelos es caro)."""
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        OcrAutoOptions,
        OcrMode,
        PdfPipelineOptions,
        TableFormerMode,
        TableStructureOptions,
        TableStructureV2Options,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption

    config = json.loads(config_json)
    modelo = config.get("table_structure_model", MODELO_TABLAS_DEFAULT)
    if modelo == "tableformer":
        tablas = TableStructureOptions(mode=TableFormerMode[config["table_structure_mode"].upper()],
                                       do_cell_matching=config["do_cell_matching"])
    elif modelo == "tableformer_v2":   # v2 no tiene modos FAST/ACCURATE
        tablas = TableStructureV2Options(do_cell_matching=config["do_cell_matching"])
    else:
        raise ValueError(f"table_structure_model desconocido: {modelo!r} (tableformer | tableformer_v2)")
    opciones = PdfPipelineOptions(
        do_ocr=con_ocr,
        ocr_options=OcrAutoOptions(mode=OcrMode.FULL_PAGE,
                                   lang=[f"iso:{lang}" for lang in config.get("ocr_lang", [])]),
        do_table_structure=config["do_table_structure"],
        table_structure_options=tablas,
        accelerator_options=AcceleratorOptions(device=config.get("device", "auto")),
    )
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opciones)})


def dispositivo(config: dict) -> str:
    """Dispositivo que usará Docling (auto -> cuda / mps / cpu según disponibilidad)."""
    from docling.utils.accelerator_utils import decide_device
    return decide_device(config.get("device", "auto"))


# --- Conversión ------------------------------------------------------------------------------

def caracteres_extraidos(doc: DoclingDocument) -> int:
    """Caracteres no blancos de todo el documento: textos (párrafos, títulos...) y celdas de tablas."""
    from docling_core.types.doc import ContentLayer, TableItem, TextItem

    total = 0
    for item, _ in doc.iterate_items(included_content_layers=set(ContentLayer)):
        if isinstance(item, TableItem):
            total += sum(len("".join(c.text.split())) for c in item.data.table_cells)
        elif isinstance(item, TextItem):
            total += len("".join(item.text.split()))
    return total


def tiene_capa_de_texto(doc: DoclingDocument, umbral: int) -> bool:
    """True si el documento entero tiene al menos `umbral` caracteres (si no, es una imagen)."""
    return caracteres_extraidos(doc) >= umbral


class _ContadorDescartes(logging.Handler):
    """Suma las celdas que TableFormer informa como descartadas."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.celdas = 0

    def emit(self, registro: logging.LogRecord) -> None:
        m = DESCARTE.search(registro.getMessage())
        if m:
            self.celdas += int(m.group(1))


@contextmanager
def contar_celdas_descartadas():
    """Mientras dura el bloque, cuenta las celdas descartadas por TableFormer (`.celdas`)."""
    contador = _ContadorDescartes()
    logger = logging.getLogger(LOGGER_TABLEFORMER)
    logger.addHandler(contador)
    try:
        yield contador
    finally:
        logger.removeHandler(contador)


class Conversion(NamedTuple):
    doc: DoclingDocument
    ocr_aplicado: bool
    advertencias: list[str]
    errores: list[str]
    celdas_descartadas: int


def _convertir_una_vez(pdf: Path, config: dict, con_ocr: bool) -> tuple[DoclingDocument, list[str], int]:
    """(doc, errores de Docling, celdas descartadas por TableFormer)."""
    with contar_celdas_descartadas() as contador:
        resultado = _conversor(_como_json(config), con_ocr).convert(pdf)
    return resultado.document, [str(e.error_message) for e in resultado.errors], contador.celdas


def convertir(pdf: Path, config: dict) -> Conversion:
    """Convierte el PDF según `do_ocr` (si se reconvierte con OCR, vale la segunda conversión)."""
    modo = str(config.get("do_ocr", "auto")).lower()
    umbral = config["umbral_caracteres_ocr"]
    ocr = modo == "true"
    doc, errores, descartadas = _convertir_una_vez(pdf, config, con_ocr=ocr)
    if modo == "auto" and not tiene_capa_de_texto(doc, umbral):
        ocr = True
        doc, errores, descartadas = _convertir_una_vez(pdf, config, con_ocr=True)
    advertencias = [] if tiene_capa_de_texto(doc, umbral) else [SIN_CAPA_DE_TEXTO]
    if descartadas:
        advertencias.append(CELDAS_DESCARTADAS)
    return Conversion(doc, ocr, advertencias, errores, descartadas)


# --- Artefactos ------------------------------------------------------------------------------

def estimar_tokens(texto: str) -> int:
    """Tokens aproximados con tiktoken o200k_base."""
    import tiktoken
    return len(tiktoken.get_encoding("o200k_base").encode(texto))


def _pagina(item) -> int | None:
    prov = getattr(item, "prov", None)
    return prov[0].page_no if prov else None


def _paginas(item) -> list[int]:
    """Páginas del ítem, sin repetir y en el orden de `prov` (un párrafo puede seguir en la otra)."""
    return list(dict.fromkeys(p.page_no for p in getattr(item, "prov", None) or []))


def _bbox(item) -> dict | None:
    prov = getattr(item, "prov", None)
    return prov[0].bbox.model_dump(mode="json") if prov else None


def _texto(item, doc: DoclingDocument) -> str | None:
    from docling_core.types.doc import TableItem

    if isinstance(item, TableItem):
        return item.export_to_html(doc=doc)
    return getattr(item, "text", None)


def _primera_celda(tabla: TableItem) -> str | None:
    grilla = tabla.data.grid
    return grilla[0][0].text if grilla and grilla[0] else None


def _continua(anterior: TableItem, tabla: TableItem) -> bool:
    """`tabla` sigue a `anterior` (la tabla previa del documento): página siguiente, mismo ancho y ninguna
    celda que se lea como período (la continuación no repite la fila de períodos)."""
    pagina = _pagina(anterior)
    return (pagina is not None and _pagina(tabla) == pagina + 1
            and tabla.data.num_cols == anterior.data.num_cols
            and not any(parse_period_label(c.text) for c in tabla.data.table_cells))


def unir_tablas_partidas(doc: DoclingDocument) -> list[int]:
    """Une en `doc` cada tabla con su continuación en la página siguiente (`_continua`), en cadena.

    La tabla que queda suma las filas y la `prov` de sus fragmentos. Devuelve cuántos fragmentos forman
    cada tabla de `doc.tables`, en orden.
    """
    from docling_core.types.doc import TableData

    grupos: list[list[TableItem]] = []
    for tabla in doc.tables:
        if grupos and _continua(grupos[-1][-1], tabla):
            grupos[-1].append(tabla)
        else:
            grupos.append([tabla])
    for ancla, *continuaciones in grupos:
        for tabla in continuaciones:
            corrida = ancla.data.num_rows
            celdas = [c.model_copy(update={"start_row_offset_idx": c.start_row_offset_idx + corrida,
                                           "end_row_offset_idx": c.end_row_offset_idx + corrida,
                                           "column_header": False})
                      for c in tabla.data.table_cells]
            ancla.data = TableData(num_rows=corrida + tabla.data.num_rows, num_cols=ancla.data.num_cols,
                                   table_cells=ancla.data.table_cells + celdas)
            ancla.prov = ancla.prov + tabla.prov
    sobrantes = [t for _, *continuaciones in grupos for t in continuaciones]
    if sobrantes:
        doc.delete_items(node_items=sobrantes)
    return [len(g) for g in grupos]


def _escribir(path: Path, texto: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(texto, encoding="utf-8")


def escribir_artefactos(doc: DoclingDocument, carpeta: Path) -> dict:
    """Escribe los artefactos de `doc` en `carpeta` y devuelve los datos derivados para el manifest."""
    from docling_core.types.doc import ContentLayer

    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    doc.save_as_json(carpeta / "docling.json")
    markdown = doc.export_to_markdown()
    _escribir(carpeta / "document.md", markdown)
    for n in sorted(doc.pages):
        _escribir(carpeta / "pages" / f"p{n:02d}.md", doc.export_to_markdown(page_no=n))
    _escribir(carpeta / "document.html", doc.export_to_html())
    _escribir(carpeta / "document.doctags", doc.export_to_doctags())

    # Las tablas salen de una copia con las tablas partidas unidas; el resto, del documento sin unir: así
    # cada cita sigue en la página donde está impresa.
    # Si la unión falla, las tablas salen sin unir (de una copia nueva: la anterior pudo quedar a medio unir).
    error_union = None
    try:
        unido = doc.model_copy(deep=True)
        fragmentos = unir_tablas_partidas(unido)
    except Exception:
        error_union = traceback.format_exc()
        unido = doc.model_copy(deep=True)
        fragmentos = [1] * len(unido.tables)
    indice_tablas = []
    for i, (tabla, n) in enumerate(zip(unido.tables, fragmentos, strict=True), start=1):
        nombre = f"t{i:02d}"
        (carpeta / "tables").mkdir(exist_ok=True)
        tabla.export_to_dataframe(doc=unido).to_csv(carpeta / "tables" / f"{nombre}.csv", index=False)
        _escribir(carpeta / "tables" / f"{nombre}.html", tabla.export_to_html(doc=unido))
        indice_tablas.append({"tabla": nombre, "self_ref": tabla.self_ref, "pagina": _pagina(tabla),
                              "paginas": _paginas(tabla), "fragmentos": n,
                              "filas": tabla.data.num_rows, "columnas": tabla.data.num_cols,
                              "primera_celda": _primera_celda(tabla)})
    _escribir(carpeta / "tables_index.json", json.dumps(indice_tablas, ensure_ascii=False, indent=2))

    labels = Counter()
    with (carpeta / "items.jsonl").open("w", encoding="utf-8") as f:
        items = doc.iterate_items(included_content_layers=set(ContentLayer))
        for orden, (item, _) in enumerate(items):
            label = item.label.value
            labels[label] += 1
            fila = {"orden": orden, "self_ref": item.self_ref, "label": label,
                    "pagina": _pagina(item), "paginas": _paginas(item), "bbox": _bbox(item),
                    "texto": _texto(item, doc),
                    "content_layer": item.content_layer.value}
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")

    return {"paginas": len(doc.pages), "tablas": len(indice_tablas),
            "tablas_unidas": sum(n > 1 for n in fragmentos), "error_union": error_union,
            "conteo_por_label": dict(sorted(labels.items())),
            "tokens_estimados_md": estimar_tokens(markdown)}


# --- Ingesta de un documento -----------------------------------------------------------------

def leer_manifest(carpeta: Path | str) -> dict | None:
    """Manifest de la carpeta de un documento, o None si no se ingestó."""
    path = Path(carpeta) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def esta_al_dia(manifest: dict | None, sha256: str | None, hash_config: str) -> bool:
    """Se reutiliza un manifest OK con el mismo PDF, la misma configuración y la misma versión."""
    return (manifest is not None and sha256 is not None and manifest.get("estado") == OK
            and manifest.get("sha256") == sha256 and manifest.get("config_hash") == hash_config
            and manifest.get("version_ingesta") == VERSION_INGESTA)


def ingestar(doc_id: str, archivo: str, force: bool = False, *, config_path: Path | str = CONFIG_YAML,
             carpeta_pdfs: Path | str | None = None,
             carpeta_artefactos: Path | str = CARPETA_ARTEFACTOS) -> Path:
    """Convierte el PDF `archivo` de `doc_id` y deja sus artefactos. Devuelve la carpeta del documento.

    `archivo` es el nombre del PDF dentro de `carpeta_pdfs` (por defecto, `rutas.carpeta_pdf()`).
    Si Docling falla, el manifest queda con estado ERROR y el traceback; no lanza excepción.
    """
    config = cargar_config(config_path)
    hash_config = config_hash(config)
    carpeta_pdfs = Path(carpeta_pdfs) if carpeta_pdfs is not None else rutas.carpeta_pdf()
    pdf = carpeta_pdfs / archivo
    carpeta = Path(carpeta_artefactos) / doc_id
    sha256 = sha256_file(pdf) if pdf.exists() else None
    if not force and esta_al_dia(leer_manifest(carpeta), sha256, hash_config):
        return carpeta

    if carpeta.exists():
        shutil.rmtree(carpeta)
    carpeta.mkdir(parents=True)
    manifest = {"doc_id": doc_id, "archivo": pdf.name, "sha256": sha256, "paginas": None,
                "version_ingesta": VERSION_INGESTA,
                "version_docling": version("docling"), "version_docling_core": version("docling-core"),
                "config": config, "config_hash": hash_config, "dispositivo": None, "segundos": None,
                "estado": INTERRUMPIDO, "errores": [], "ocr_aplicado": False, "advertencias": [],
                "tablas": None, "tablas_unidas": None, "celdas_descartadas": None, "conteo_por_label": {},
                "tokens_estimados_md": None}
    manifest_path = carpeta / "manifest.json"
    _escribir(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
    inicio = time.perf_counter()
    try:
        if sha256 is None:
            raise FileNotFoundError(f"No existe el PDF {pdf}")
        manifest["dispositivo"] = dispositivo(config)
        conversion = convertir(pdf, config)
        derivados = escribir_artefactos(conversion.doc, carpeta)
        error_union = derivados.pop("error_union")
        advertencias, errores = list(conversion.advertencias), list(conversion.errores)
        if error_union:
            advertencias.append(UNION_FALLIDA)
            errores.append(error_union)
        manifest.update(derivados, estado=OK, ocr_aplicado=conversion.ocr_aplicado,
                        advertencias=advertencias, errores=errores,
                        celdas_descartadas=conversion.celdas_descartadas)
    except Exception:
        manifest.update(estado=ERROR, errores=[traceback.format_exc()])
    manifest["segundos"] = round(time.perf_counter() - inicio, 3)
    _escribir(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
    return carpeta


def interrumpidos(doc_ids: list[str], carpeta_artefactos: Path | str = CARPETA_ARTEFACTOS) -> list[str]:
    """doc_ids cuya conversión empezó y no terminó: carpeta sin manifest o manifest INTERRUMPIDO."""
    resultado = []
    for doc_id in doc_ids:
        carpeta = Path(carpeta_artefactos) / doc_id
        if carpeta.exists():
            manifest = leer_manifest(carpeta)
            if manifest is None or manifest["estado"] == INTERRUMPIDO:
                resultado.append(doc_id)
    return resultado
