"""Ingesta: convierte un PDF con Docling y deja un artefacto reutilizable en `artifacts/ingesta/`.

Cada artefacto va en `<doc_id>/<config_hash[:12]>/`; el hash de la configuración incluye `VERSION_INGESTA`:
otra configuración u otra versión dan otra subcarpeta, así que nunca se lee un artefacto de otra
configuración. Se reutiliza si su manifest existe y coincide en el `sha256` del PDF y en el `config_hash`
completos; si el PDF de un `doc_id` cambió, se reconvierte en la misma carpeta.

Después, convertido o reutilizado, la etapa `tipografia` deja `tipografia.json` (`ingesta.tipografia`) si
falta, si es de otra `VERSION_TIPOGRAFIA` o si se fuerza: no reconvierte ni cambia `docling.json` ni el
`config_hash`.
"""
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import yaml
from docling_core.types.doc import DoclingDocument

from oversaight import documento as lectura
from oversaight import rutas
from oversaight.ingesta import artefactos, tipografia
from oversaight.ingesta.conversion import Conversion
from oversaight.ingesta.tablas import agrupar_tablas_partidas
from oversaight.registro import Corrida

# Sube cuando un cambio de código altera los artefactos: invalida los anteriores.
VERSION_INGESTA = 1
_DOC_ID = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_RESERVADOS_WINDOWS = {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10))}


def cargar_config() -> dict:
    """Configuración de Docling del sistema (`config/sistema/docling.yaml`)."""
    return yaml.safe_load(rutas.config_docling().read_text(encoding="utf-8"))


def hash_config(config: dict) -> str:
    """SHA-256 de la configuración normalizada junto con `VERSION_INGESTA`."""
    normalizada = json.dumps({"config": config, "version_ingesta": VERSION_INGESTA}, sort_keys=True)
    return hashlib.sha256(normalizada.encode("utf-8")).hexdigest()


def sha256_archivo(ruta: Path) -> str:
    """SHA-256 del contenido del archivo."""
    with ruta.open("rb") as archivo:
        return hashlib.file_digest(archivo, "sha256").hexdigest()


def carpeta(doc_id: str, config_hash: str) -> Path:
    """Carpeta del artefacto de `doc_id` con una configuración.

    El `doc_id` es el nombre de una carpeta, así que solo se acepta una forma que sea la misma carpeta en
    Windows y en Linux: letras, dígitos y `-` o `_` entre ellos, sin los nombres reservados de Windows. Sin
    punto, espacio, barra ni `:`, no sale de `artifacts/ingesta/` y Windows no lo recorta (`DOC.` es `DOC`).
    """
    if not _DOC_ID.fullmatch(doc_id) or doc_id.upper() in _RESERVADOS_WINDOWS:
        raise ValueError(f"doc_id {doc_id!r} inválido: solo letras, dígitos y - o _ entre ellos, y no un "
                         "nombre reservado de Windows; la carpeta tiene que quedar en "
                         f"{rutas.carpeta_ingesta()}")
    return rutas.carpeta_ingesta() / doc_id / config_hash[:12]


def _al_dia(carpeta: Path, sha256: str, config_hash: str) -> bool:
    """El manifest existe, se lee y coincide; uno ilegible (escritura cortada) cuenta como no al día."""
    try:
        datos = json.loads((carpeta / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (datos.get("sha256"), datos.get("config_hash")) == (sha256, config_hash)


def _manifest(doc_id: str, pdf: Path, conversion: Conversion, claves: dict) -> dict:
    return {"doc_id": doc_id, "archivo": pdf.name, **claves, "version_ingesta": VERSION_INGESTA,
            "version_docling": conversion.version_docling, "version_docling_core": version("docling-core"),
            "dispositivo": conversion.dispositivo, "paginas": len(conversion.doc.pages),
            "paginas_ocr": list(conversion.paginas_ocr), "errores_docling": list(conversion.errores),
            "tablas": agrupar_tablas_partidas(conversion.doc)}


def _version_tipografia(carpeta: Path) -> int | None:
    """La versión de `tipografia.json`; `None` si falta o no se lee."""
    try:
        datos = json.loads((carpeta / lectura.TIPOGRAFIA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return datos.get("version") if isinstance(datos, dict) else None


@dataclass
class Ingesta:
    """Ingesta con una configuración y un convertidor (Docling, o uno falso en los tests) en una corrida."""

    config: dict
    corrida: Corrida
    convertir: Callable[[Path, dict], Conversion]
    leer_tipografia: Callable[[Path, DoclingDocument], dict] = tipografia.leer

    def documento(self, doc_id: str, pdf: Path, forzar: bool = False) -> Path:
        """Deja el artefacto de `pdf` y devuelve su carpeta; si está al día y no se fuerza, no reconvierte."""
        with self.corrida.etapa(doc_id, "hash"):
            pdf = rutas.ruta_de_entrada(pdf)
            claves = {"sha256": sha256_archivo(pdf), "config": self.config,
                      "config_hash": hash_config(self.config)}
            destino = carpeta(doc_id, claves["config_hash"])
            al_dia = _al_dia(destino, claves["sha256"], claves["config_hash"])
        relativa = destino.relative_to(rutas.RAIZ).as_posix()
        if al_dia and not forzar:
            self.corrida.evento(doc_id, "conversion", "saltado", carpeta=relativa)
        else:
            with self.corrida.etapa(doc_id, "conversion"):
                conversion = self.convertir(pdf, self.config)
            with self.corrida.etapa(doc_id, "escritura", carpeta=relativa):
                artefactos.escribir(conversion.doc, destino, _manifest(doc_id, pdf, conversion, claves))
        self._tipografia(doc_id, pdf, destino, forzar)
        return destino

    def _tipografia(self, doc_id: str, pdf: Path, carpeta: Path, forzar: bool) -> None:
        """Deja `tipografia.json` en el artefacto si falta, si es de otra versión o si se fuerza.

        Si PyMuPDF no abre el PDF, el error queda en el log y el documento sigue sin tipografía (en un solo
        nivel); como no se escribe `tipografia.json`, la próxima ingesta lo reintenta.
        """
        if not forzar and _version_tipografia(carpeta) == tipografia.VERSION_TIPOGRAFIA:
            self.corrida.evento(doc_id, "tipografia", "saltado")
            return
        try:
            with self.corrida.etapa(doc_id, "tipografia") as fin:
                datos = self.leer_tipografia(pdf, DoclingDocument.load_from_json(carpeta / "docling.json"))
                artefactos.escribir_tipografia(carpeta, datos)
                fin.update(niveles=len(datos["niveles"]), continuaciones=len(datos["continuaciones"]),
                           rotulos=len(datos["rotulos"]))
        except tipografia.NoAbre:
            return  # el evento `error` de la etapa ya quedó en eventos.jsonl
