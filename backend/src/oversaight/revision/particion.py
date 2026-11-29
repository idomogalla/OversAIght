"""Resolución del split `holdout` desde `data/corpus/manifest.csv` sin requerir `data/` en tests."""
import csv
import json
from pathlib import Path

from oversaight import rutas


def resolver_catalogo(catalogo: Path | None = None) -> Path | None:
    """Devuelve el catálogo CSV si existe (`catalogo`, `OVERSAIGHT_DATA_DIR` o `RAIZ`)."""
    if catalogo is not None:
        return catalogo if catalogo.is_file() else None
    candidatos = [
        rutas.carpeta_pdf() / "manifest.csv",
        rutas.carpeta_pdf().parent / "manifest.csv",
        rutas.RAIZ / "data/corpus/manifest.csv",
    ]
    return next((ruta for ruta in candidatos if ruta.is_file()), None)


def holdout_ids(catalogo: Path | None = None) -> frozenset[str]:
    """Conjunto de `doc_id` marcados con `split = holdout`; vacío si no hay catálogo."""
    ruta = resolver_catalogo(catalogo)
    if ruta is None:
        return frozenset()
    with ruta.open(encoding="utf-8", newline="") as archivo:
        return frozenset(
            fila["doc_id"].strip()
            for fila in csv.DictReader(archivo)
            if fila.get("doc_id") and (fila.get("split") or "").strip().lower() == "holdout"
        )


def holdout_json(catalogo: Path | None = None) -> str:
    """Serializa los `doc_id` de `holdout` para parámetros JSON (`json_each`) en SQLite."""
    return json.dumps(sorted(holdout_ids(catalogo)))


def exigir_no_holdout(doc_id: str, catalogo: Path | None = None) -> None:
    """Rechaza con error claro cualquier operación HITL sobre un informe de `holdout`."""
    if doc_id in holdout_ids(catalogo):
        raise ValueError(f"el informe {doc_id} pertenece al split holdout y está excluido de revisión HITL")
