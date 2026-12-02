"""Salida de la extracción en la carpeta de la corrida, `runs/<run_id>/`, junto a su log.

- `predictions/<doc_id>.json`: la extracción en el contrato del sistema (o `null` si el informe no se pudo
  armar, con el motivo);
- `reglas/<doc_id>.json`: los registros crudos (construidos, con la ruta del dato, o pendientes, con su error)
  y los campos `null` con el fragmento donde se buscaron;
- `observaciones.csv`: una fila por valor de las métricas de todos los informes, con las columnas del ground
  truth de experimentos más el período como figura, el estado de revisión y sus señales; lo que después se
  carga en la base y en staging. Se escribe por informe: una corrida cortada deja lo hecho;
- `meta.json`: qué sistema, parser y contrato produjeron la corrida.

Estos archivos traen texto del informe (citas y fragmentos): por eso van acá y nunca en `eventos.jsonl`.
"""
import csv
import json
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from oversaight import ratios
from oversaight.extraccion.crudos import Resultado
from oversaight.registro import Corrida
from oversaight.schema import SCHEMA_VERSION, ReportExtraction

SISTEMA = "reglas"
COLUMNAS = ("doc_id", "indicador", "etiqueta_original", "valor_literal", "valor", "unidad", "moneda",
            "escala", "base_monetaria", "fecha_cierre", "meses", "tipo_periodo", "periodo_original", "pagina",
            "estado_revision", "senales", "origen")
_UNIDAD = {"currency": "monto", "percent": "porcentaje", "times": "veces"}
_TIPO = {"fiscal_year": "ANUAL", "ltm": "LTM", "interim": "PARCIAL"}


def _escribir(ruta, datos: dict) -> None:
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def _fila(doc_id: str, metrica: dict) -> dict:
    """Una métrica del contrato como fila de `observaciones.csv`."""
    revision = metrica["revision"] or {}
    return dict(zip(COLUMNAS, (
        doc_id, metrica["metric"], metrica["label_original"], metrica["value_raw"], metrica["value"],
        _UNIDAD[metrica["kind"]], metrica["currency"], metrica["scale"], metrica["currency_basis"],
        metrica["period_end"], metrica["period_months"], _TIPO.get(metrica["period_type"]),
        metrica["period_raw"], metrica["evidence"][0]["page"], revision.get("estado", "automatico"),
        " ".join(revision.get("senales", [])), metrica.get("origin", "extracted"),
    ), strict=True))


def _observaciones(corrida: Corrida, doc_id: str, extraccion: dict | None) -> None:
    ruta = corrida.carpeta / "observaciones.csv"
    nueva = not ruta.exists()
    with ruta.open("a", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=COLUMNAS)
        if nueva:
            escritor.writeheader()
        escritor.writerows(_fila(doc_id, m) for m in (extraccion or {}).get("metrics", []))


def documento(corrida: Corrida, doc_id: str, resultado: Resultado, config_hash: str) -> None:
    """Escribe la predicción, los registros y las filas de `observaciones.csv` de un informe."""
    con_derivados = ratios.agregar_derivados(resultado.extraccion) if resultado.extraccion else None
    extraccion = con_derivados.model_dump(mode="json") if con_derivados else None
    prediccion = {"doc_id": doc_id, "system": SISTEMA, "parser": "docling", "config_hash": config_hash,
                  "extraction": extraccion}
    if extraccion is None:
        prediccion["error"] = "informe pendiente de revisión: sin perfil, variante o datos del informe"
    _escribir(corrida.carpeta / "predictions" / f"{doc_id}.json", prediccion)
    _observaciones(corrida, doc_id, extraccion)
    registros = resultado.model_dump(mode="json", exclude={"extraccion"})
    _escribir(corrida.carpeta / "reglas" / f"{doc_id}.json", {"doc_id": doc_id, **registros})


def escribir_confianza(corrida: Corrida, doc_id: str, datos: dict) -> None:
    """Escribe `runs/<run_id>/confianza/<doc_id>.json` fuera del contrato."""
    _escribir(corrida.carpeta / "confianza" / f"{doc_id}.json", {"doc_id": doc_id, "datos": datos})


def ruta_router(corrida: Corrida, doc_id: str) -> Path:
    """Ruta de salida del router para un informe (`runs/<run_id>/router/<doc_id>.json`)."""
    return corrida.carpeta / "router" / f"{doc_id}.json"


def meta(corrida: Corrida, config_hash: str, documentos: int, inicio: datetime) -> None:
    """Escribe `meta.json` al cerrar la corrida."""
    _escribir(corrida.carpeta / "meta.json", {
        "system": SISTEMA, "parser": "docling", "schema_version": SCHEMA_VERSION, "run_id": corrida.run_id,
        "config_hash": config_hash, "documents": documentos, "started_at": inicio.isoformat(),
        "finished_at": datetime.now().isoformat()})


def conteos(resultado: Resultado) -> dict:
    """Lo que la etapa deja en su evento de fin: nombres y conteos, sin texto del informe."""
    estados = [registro.estado for registro in resultado.registros]
    return {"perfil": resultado.perfil, "variante": resultado.variante,
            "construidos": estados.count("construido"), "pendientes": estados.count("pendiente"),
            "nulos": len(resultado.nulos), "con_extraccion": resultado.extraccion is not None}


def validar(extraccion: dict | None) -> ReportExtraction | None:
    """Valida una extracción guardada; el error dice solo qué campos fallaron, sin el texto del informe."""
    try:
        return extraccion and ReportExtraction.model_validate(extraccion)
    except ValidationError as error:
        campos = [".".join(map(str, detalle["loc"])) for detalle in error.errors()]
        raise ValueError(f"la predicción no cumple el contrato en {campos}") from None


def resultado(reglas: Path, extraccion: ReportExtraction | None) -> Resultado:
    """El resultado de las reglas de un informe, desde `reglas/<doc_id>.json` y su extracción ya validada. Un
    archivo de un esquema anterior es un `ValueError` que dice solo qué campos fallaron."""
    datos = json.loads(reglas.read_text(encoding="utf-8"))
    try:
        return Resultado.model_validate({**{k: v for k, v in datos.items() if k != "doc_id"},
                                         "extraccion": extraccion})
    except ValidationError as error:
        campos = sorted({".".join(map(str, detalle["loc"])) for detalle in error.errors()})
        raise ValueError(f"reglas/ no cumple el esquema vigente en {campos}") from None
