"""El split `holdout` del catálogo (`rutas.particiones`): sin catálogo, la revisión no lee ni escribe nada."""
import json

from oversaight import rutas


def holdout_ids() -> frozenset[str]:
    """`doc_id` con `split = holdout`; sin catálogo, `FileNotFoundError` (no se puede excluir el holdout)."""
    try:
        splits = rutas.particiones()
    except FileNotFoundError as error:
        raise FileNotFoundError(
            "falta el catálogo data/corpus/manifest.csv: sin él no se puede excluir el holdout de la revisión"
        ) from error
    return frozenset(doc_id for doc_id, split in splits.items() if split == "holdout")


def holdout_json() -> str:
    """Serializa los `doc_id` de `holdout` para parámetros JSON (`json_each`) en SQLite."""
    return json.dumps(sorted(holdout_ids()))


def exigir_no_holdout(doc_id: str) -> None:
    """Rechaza con error claro cualquier operación HITL sobre un informe de `holdout`."""
    if doc_id in holdout_ids():
        raise ValueError(f"el informe {doc_id} pertenece al split holdout y está excluido de revisión HITL")
