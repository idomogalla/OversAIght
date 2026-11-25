"""Ground truth en cinco tablas CSV: una fila por dato, con errores ubicables."""

import csv

import pytest

from oversaight_experimentos.evaluation.dataset import TABLAS, load_ground_truth

FILAS = {
    "gt_informes.csv": [{
        "doc_id": "ejemplo", "archivo": "ejemplo.pdf", "sha256": "a" * 64, "emisor": "Emisor",
        "calificadora": "FIX SCR", "fecha_informe": "2025-01-01", "pagina": "1", "cita": "Informe Integral",
        "estado_anotacion": "reviewed", "comparabilidad": "Nota 1 | Nota 2",
        "alcance_metricas": "ventas;margen_ebitda", "alcance_ratings": "EMISOR_LP:local;INSTRUMENTO_DEUDA",
        "alcance_factores": "*",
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


def escribir(directorio, cambios=None, tablas=None):
    """Escribe las cinco tablas; `cambios` reemplaza celdas de la primera fila de una tabla."""
    datos = FILAS | (tablas or {})
    for nombre, columnas in TABLAS.items():
        filas = [dict(fila) for fila in datos[nombre]]
        if filas:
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


def test_lee_el_alcance_traducido_al_contrato(tmp_path):
    registro = load_ground_truth(escribir(tmp_path))["ejemplo"]
    assert registro.alcance_metricas == {"ventas", "margen_ebitda"}
    assert registro.alcance_ratings == {("issuer_long_term", "local"), ("debt_instrument", None)}
    assert registro.alcance_factores is True
    vacio = {"gt_informes.csv": {"alcance_metricas": "*", "alcance_ratings": "", "alcance_factores": ""}}
    tablas = {"gt_ratings.csv": [], "gt_factores.csv": []}
    registro = load_ground_truth(escribir(tmp_path, vacio, tablas))["ejemplo"]
    assert (registro.alcance_metricas, registro.alcance_ratings, registro.alcance_factores) == (
        None, frozenset(), False)


@pytest.mark.parametrize("campo,alcance,nombre", [
    ("alcance_metricas", "margen_ebitda", "gt_observaciones.csv"),
    ("alcance_ratings", "EMISOR_CP", "gt_ratings.csv"),
    ("alcance_ratings", "EMISOR_LP:extranjera", "gt_ratings.csv"),
    ("alcance_factores", "", "gt_factores.csv"),
])
def test_rechaza_fila_fuera_del_alcance(tmp_path, campo, alcance, nombre):
    directorio = escribir(tmp_path, {"gt_informes.csv": {campo: alcance}})
    with pytest.raises(ValueError, match=rf"{nombre}:2: {campo}: .*fuera del alcance"):
        load_ground_truth(directorio)
    load_ground_truth(escribir(tmp_path, {"gt_informes.csv": {campo: "*"}}))


def test_alcance_ratings_por_objeto_incluye_todos_los_ambitos(tmp_path):
    directorio = escribir(tmp_path, {"gt_informes.csv": {"alcance_ratings": "EMISOR_LP"}})
    assert len(load_ground_truth(directorio)["ejemplo"].extraction.ratings) == 1


@pytest.mark.parametrize("nombre,cambio,mensaje", [
    ("gt_ratings.csv", {"doc_id": "ajeno"}, r"gt_ratings.csv:2: doc_id ausente"),
    ("gt_observaciones.csv", {"tipo_periodo": "OTRO"}, r"gt_observaciones.csv:2: tipo_periodo"),
    ("gt_observaciones.csv", {"estado_revision": ""}, r"gt_observaciones.csv:2: verificado_por"),
    ("gt_observaciones.csv", {"estado_revision": "", "verificado_por": ""},
     r"(?s)gt_observaciones.csv:2: .*requiere revisión"),
    ("gt_factores.csv", {"pagina": ""}, r"gt_factores.csv:2: "),
    ("gt_informes.csv", {"alcance_metricas": "ventas;ventas_netas"},
     r"gt_informes.csv:2: alcance_metricas: indicador desconocido 'ventas_netas'"),
    ("gt_informes.csv", {"alcance_ratings": "EMISOR_LP_ML"}, r"gt_informes.csv:2: alcance_ratings: objeto"),
])
def test_error_indica_archivo_y_linea(tmp_path, nombre, cambio, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        load_ground_truth(escribir(tmp_path, {nombre: cambio}))


def test_encabezado_distinto_es_rechazado(tmp_path):
    escribir(tmp_path)
    (tmp_path / "gt_eventos.csv").write_text("doc_id,otra_columna\n", encoding="utf-8")
    with pytest.raises(ValueError, match="gt_eventos.csv: encabezado"):
        load_ground_truth(tmp_path)
