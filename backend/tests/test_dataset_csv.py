"""Ground truth en cinco tablas CSV: una fila por dato, con errores ubicables."""

import csv

import pytest

from oversaight_agent.evaluation.dataset import TABLAS, load_ground_truth

FILAS = {
    "gt_informes.csv": [{
        "doc_id": "ejemplo", "archivo": "ejemplo.pdf", "sha256": "a" * 64, "emisor": "Emisor",
        "calificadora": "FIX SCR", "fecha_informe": "2025-01-01", "pagina": "1", "cita": "Informe Integral",
        "estado_anotacion": "reviewed", "comparabilidad": "Nota 1 | Nota 2",
    }],
    "gt_ratings.csv": [{
        "doc_id": "ejemplo", "instrumento": "Emisor LP", "objeto": "EMISOR_LP", "ambito_moneda": "local",
        "rating": "A(arg)", "rating_watch": "negativa", "accion": "MANTIENE", "pagina": "2",
        "cita": "Emisor LP A(arg)",
    }],
    "gt_observaciones.csv": [
        {"doc_id": "ejemplo", "obs_id": "O1", "indicador": "ventas", "etiqueta_original": "Ventas",
         "valor_literal": "2.4885", "valor": "24885", "unidad": "monto", "moneda": "ARS",
         "escala": "millones",
         "fecha_cierre": "2024-12", "meses": "12", "tipo_periodo": "ANUAL", "pagina": "3",
         "periodo_original": "Dic-2024", "estado_revision": "corregido", "verificado_por": "Persona"},
        {"doc_id": "ejemplo", "indicador": "margen_ebitda", "etiqueta_original": "Margen EBITDA",
         "valor_literal": "12,5%", "unidad": "porcentaje", "fecha_cierre": "2024-09", "meses": "9",
         "tipo_periodo": "PARCIAL", "anualizado": "false", "pagina": "3"},
    ],
    "gt_factores.csv": [{
        "doc_id": "ejemplo", "clase": "condicion_baja", "categoria": "endeudamiento_liquidez",
        "polaridad": "negativa", "descripcion": "Deterioro de la liquidez", "pagina": "4",
        "cita": "Un deterioro de la liquidez",
        "region": "Un deterioro de la liquidez podría derivar en una baja.",
    }],
    "gt_eventos.csv": [{"doc_id": "ejemplo", "tipo": "rating_change", "objeto": "EMISOR_LP",
                        "direccion": "suba", "escalones": "1"}],
}


def escribir(directorio, cambios=None):
    """Escribe las cinco tablas; `cambios` reemplaza celdas de la primera fila de una tabla."""
    for nombre, columnas in TABLAS.items():
        filas = [dict(fila) for fila in FILAS[nombre]]
        filas[0].update((cambios or {}).get(nombre, {}))
        with (directorio / nombre).open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=columnas, restval="")
            escritor.writeheader()
            escritor.writerows(filas)
    return directorio


def test_una_fila_por_dato_con_su_evidencia(tmp_path):
    registro = load_ground_truth(escribir(tmp_path))["ejemplo"]
    ficha = registro.extraction
    assert (registro.status, ficha.report.agency) == ("reviewed", "FIX SCR")
    assert ficha.comparability_notes == ["Nota 1", "Nota 2"]
    rating = ficha.ratings[0]
    assert (rating.instrument_type, rating.action, rating.rating_watch) == (
        "issuer_long_term", "affirmed", "negativa")
    assert (rating.evidence[0].page, rating.evidence[0].quote) == (2, "Emisor LP A(arg)")
    assert rating.revision is None
    revisada, automatica = ficha.metrics
    assert (revisada.value_raw, str(revisada.value)) == ("2.4885", "24885")
    assert revisada.revision.estado == "corregido"
    assert (revisada.evidence[0].page, revisada.evidence[0].row, revisada.evidence[0].column) == (
        3, "Ventas", "Dic-2024")
    assert (str(automatica.value), automatica.period_type) == ("12.5", "interim")
    assert automatica.anualizado is False
    assert ficha.factors[0].kind == "downgrade_trigger"
    assert registro.factor_regions == [FILAS["gt_factores.csv"][0]["region"]]
    assert registro.key_events == [{"type": "rating_change", "instrument_type": "issuer_long_term",
                                    "direction": "upgrade", "notches": 1}]


@pytest.mark.parametrize("nombre,cambio,mensaje", [
    ("gt_ratings.csv", {"doc_id": "ajeno"}, r"gt_ratings.csv:2: doc_id ausente"),
    ("gt_observaciones.csv", {"tipo_periodo": "OTRO"}, r"gt_observaciones.csv:2: tipo_periodo"),
    ("gt_observaciones.csv", {"estado_revision": ""}, r"gt_observaciones.csv:2: verificado_por"),
    ("gt_observaciones.csv", {"estado_revision": "", "verificado_por": ""},
     r"(?s)gt_observaciones.csv:2: .*requiere revisión"),
    ("gt_factores.csv", {"pagina": ""}, r"gt_factores.csv:2: "),
])
def test_error_indica_archivo_y_linea(tmp_path, nombre, cambio, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        load_ground_truth(escribir(tmp_path, {nombre: cambio}))


def test_encabezado_distinto_es_rechazado(tmp_path):
    escribir(tmp_path)
    (tmp_path / "gt_eventos.csv").write_text("doc_id,otra_columna\n", encoding="utf-8")
    with pytest.raises(ValueError, match="gt_eventos.csv: encabezado"):
        load_ground_truth(tmp_path)
