"""Migra explícitamente el respaldo JSON al único formato activo de ground truth: CSV.

uv run --project backend python backend/scripts/migrar_gt_csv.py [--check]
Conserva los originales; no es un lector alternativo del evaluador.
"""

import argparse
import json
from pathlib import Path

from oversaight_agent.evaluation.dataset import escribir_documentos
from oversaight_agent.rutas import RAIZ
from oversaight_agent.schema import ReportExtraction


def leer_respaldo(origen: Path) -> dict[str, dict]:
    documentos = {}
    for ruta in sorted(origen.glob("*.json")):
        documento = json.loads(ruta.read_text(encoding="utf-8"))
        doc_id = documento["doc_id"]
        if doc_id in documentos:
            raise ValueError(f"{ruta.name}: doc_id duplicado: {doc_id}")
        documentos[doc_id] = documento
    if not documentos:
        raise ValueError(f"No hay documentos JSON en {origen}")
    return documentos


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=RAIZ / "data/ground_truth/reports")
    parser.add_argument("--out", type=Path, default=RAIZ / "data/ground_truth")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--local-source", type=Path,
                        help="CSV originales de Local para conservar obs_id y período original")
    parser.add_argument("--manifest", type=Path, default=RAIZ / "data/corpus/manifest.csv")
    args = parser.parse_args()
    try:
        documentos = leer_respaldo(args.source)
        if args.local_source:
            from convertir_gt_local import convertir

            importados, _, _ = convertir(args.local_source, args.manifest)
            for doc_id, importado in importados.items():
                if doc_id not in documentos:
                    raise ValueError(f"{doc_id}: documento de Local ausente del respaldo")
                anterior = documentos[doc_id]
                if (ReportExtraction.model_validate(anterior["extraction"]) !=
                        ReportExtraction.model_validate(importado["extraction"]) or
                        any(anterior[k] != importado[k] for k in ("file_name", "sha256", "annotation"))):
                    raise ValueError(f"{doc_id}: Local difiere del respaldo; revisar antes de migrar")
                anterior["identificadores"] = importado["identificadores"]
                anterior["datos_locales"] = importado["datos_locales"]
        escribir_documentos(documentos, args.out, check=args.check)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Documentos validados: {len(documentos)}. "
          + ("Comprobación sin escritura." if args.check else f"CSV publicados en {args.out}."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
