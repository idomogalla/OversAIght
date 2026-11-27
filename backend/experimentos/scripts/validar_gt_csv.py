"""Valida las tablas editables del ground truth, sin escribir ni consultar los respaldos JSON."""

import argparse
from pathlib import Path

from oversaight_experimentos.evaluation.dataset import load_ground_truth
from oversaight_experimentos.rutas import RAIZ


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=RAIZ / "data/experimentos/ground_truth")
    args = parser.parse_args()
    try:
        registros = load_ground_truth(args.source)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Informes validados: {len(registros)}")
    for seccion in ("ratings", "metrics", "factors"):
        print(f"{seccion}: {sum(len(getattr(r.extraction, seccion)) for r in registros.values())}")
    print("Validación sin escritura.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
