"""Carga del ground truth y del manifiesto del corpus (con partición fija)."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from oversaight_agent.schema import QualitativeFactor, ReportExtraction


def rutas_evaluacion(raiz: Path) -> dict[str, Path]:
    """Rutas predeterminadas de las anotaciones y del registro de revisión."""
    return {
        "gt": raiz / "data/ground_truth/reports",
        "review_log": raiz / "data/ground_truth/review_log.csv",
    }


@dataclass
class GTRecord:
    doc_id: str
    file_name: str
    sha256: str
    status: str
    extraction: ReportExtraction
    factor_regions: list[str]
    key_events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def factors(self) -> list[QualitativeFactor]:
        return self.extraction.factors


@dataclass
class ManifestRow:
    doc_id: str
    file_name: str
    sha256: str
    issuer: str
    agency: str
    report_date: str
    split: str
    lote: str = ""
    paginas: int | None = None
    capa_texto: str | None = None


def load_ground_truth(directory: str | Path) -> dict[str, GTRecord]:
    out: dict[str, GTRecord] = {}
    for path in sorted(Path(directory).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out[data["doc_id"]] = GTRecord(
            doc_id=data["doc_id"],
            file_name=data["file_name"],
            sha256=data["sha256"],
            status=data["annotation"]["status"],
            extraction=ReportExtraction.model_validate(data["extraction"]),
            factor_regions=data["factor_regions"],
            key_events=data.get("key_events", []),
        )
    return out


def load_manifest(path: str | Path) -> list[ManifestRow]:
    with open(path, encoding="utf-8") as fh:
        rows = []
        for r in csv.DictReader(fh):
            campos = {k: r[k] for k in ManifestRow.__dataclass_fields__
                      if k not in {"lote", "paginas", "capa_texto"}}
            rows.append(ManifestRow(
                **campos,
                lote=r.get("lote") or "",
                paginas=int(r["paginas"]) if r.get("paginas") else None,
                capa_texto=r.get("capa_texto") or None,
            ))
    return sorted(rows, key=lambda r: (r.report_date, r.doc_id))


def select(manifest: list[ManifestRow], split: str) -> list[ManifestRow]:
    return manifest if split == "all" else [r for r in manifest if r.split == split]
