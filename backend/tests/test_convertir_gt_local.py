"""Conversión del GT con CSV sintéticos, sin corpus ni servicios externos."""

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from oversaight_agent.evaluation.dataset import load_ground_truth

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/convertir_gt_local.py"
spec = importlib.util.spec_from_file_location("convertir_gt_local", SCRIPT)
conversor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conversor)

RATING = {
    "doc_id": "EMISOR-FIX-20250101", "objeto": "EMISOR_LP", "instrumento": "", "rating": "A(arg)",
    "perspectiva": "Estable", "perspectiva_anterior": "EST", "rating_anterior": "A-(arg)",
    "anterior_inferida_por_regla": "NO", "accion": "SUBE", "pagina_rating": "2",
    "evidencia": "Emisor de Largo Plazo A(arg)", "verificado": "SI", "verificado_por": "Persona",
}
METRICA = {
    "doc_id": RATING["doc_id"], "obs_id": "O1", "indicador": "ventas_netas", "etiqueta_original": "Ventas",
    "valor_literal": "(1.234)", "valor": "-1234", "unidad": "millones_ars",
    "base_monetaria": "ARS constantes",
    "tipo_periodo": "ANUAL", "fecha_cierre": "2024-12-31", "meses": "12", "pagina": "3",
    "periodo_original": "Dic-2024", "verificado": "CORREGIDO", "verificado_por": "Revisora",
}
META = {
    "doc_id": RATING["doc_id"], "file_name": "informe.pdf", "sha256": "a" * 64,
    "issuer": "Emisor", "agency": "FIX_SCR", "report_date": "2025-01-01", "report_type": "Informe Integral",
}


def csv_sintetico(ruta, filas, campos):
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(campos))
        escritor.writeheader()
        escritor.writerows(filas)


@pytest.fixture
def entradas(tmp_path):
    origen = tmp_path / "origen"
    origen.mkdir()
    manifiesto = tmp_path / "manifest.csv"

    def crear(ratings=None, metricas=None, metadatos=None):
        csv_sintetico(origen / "gt_ratings.csv", [RATING] if ratings is None else ratings, RATING)
        csv_sintetico(origen / "gt_observaciones.csv", [METRICA] if metricas is None else metricas, METRICA)
        csv_sintetico(manifiesto, [META] if metadatos is None else metadatos, META)
        return origen, manifiesto

    return crear


def test_conversion_carga_determinismo_y_archivos_ajenos(entradas, tmp_path):
    documentos, rechazadas, conteos = conversor.convertir(*entradas())
    assert not rechazadas
    assert conteos["gt_ratings.csv", "convertidas"] == 1
    salida = tmp_path / "reports"
    salida.mkdir()
    ajeno = salida / "ajeno.txt"
    ajeno.write_text("Conservar", encoding="utf-8")
    conversor.escribir(documentos, rechazadas, salida)
    originales = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    conversor.escribir(documentos, rechazadas, salida)
    assert all(p.read_bytes() == contenido for p, contenido in originales.items())
    ficha = load_ground_truth(salida)[RATING["doc_id"]].extraction
    metrica = ficha.metrics[0]
    assert metrica.metric == "ventas"
    assert metrica.value_raw == "(1.234)"
    assert (metrica.kind, metrica.currency, metrica.scale) == ("currency", "ARS", "millones")
    assert metrica.evidence[0].quote == "Ventas"
    assert metrica.evidence[0].column == "Dic-2024"
    assert metrica.currency_basis == "ARS constantes"
    assert metrica.revision.estado == "corregido"
    assert metrica.revision.revisor == "Revisora"
    assert metrica.revision.revisado_en is None
    assert metrica.metodo_extraccion is None
    assert ficha.ratings[0].revision.estado == "confirmado"
    assert ficha.ratings[0].previous_rating == "A-(arg)"
    assert ficha.factors == []


@pytest.mark.parametrize("tipo,meses,esperado,anualizado", [
    ("ANUAL", "8", "fiscal_year", None), ("LTM", "12", "ltm", None),
    ("PARCIAL_ANUALIZADO", "3", "interim", True), ("PARCIAL_NO_ANUALIZADO", "9", "interim", False),
])
def test_periodos(tipo, meses, esperado, anualizado):
    dato = conversor.convertir_metrica(METRICA | {"tipo_periodo": tipo, "meses": meses})
    assert (dato.period_type, dato.period_months, dato.anualizado) == (esperado, int(meses), anualizado)


@pytest.mark.parametrize("local,contrato", conversor.METRICAS.items())
def test_equivalencias_metricas(local, contrato):
    unidad = {"percent": "porcentaje", "times": "veces", "currency": "miles_ars"}[
        conversor.BY_ID[contrato].kind
    ]
    dato = conversor.convertir_metrica(METRICA | {"indicador": local, "unidad": unidad})
    assert dato.metric == contrato
    assert dato.scale == ("miles" if unidad == "miles_ars" else None)


def test_watch_y_anteriores_inferidos(entradas):
    fila = RATING | {"perspectiva": "Rating Watch Negativo", "anterior_inferida_por_regla": "SI"}
    documentos, _, _ = conversor.convertir(*entradas(ratings=[fila]))
    documento = documentos[RATING["doc_id"]]
    rating = documento["extraction"]["ratings"][0]
    assert rating["rating_watch"] == "negativa"
    assert rating["outlook"] is None
    assert rating["previous_rating"] is None
    assert rating["previous_outlook"] is None
    assert "inferido por regla" in documento["annotation"]["notes"][1]
    assert '"rating_anterior": "A-(arg)"' in documento["annotation"]["notes"][1]


@pytest.mark.parametrize("objeto,tipo,moneda", [
    ("EMISOR_LP_ML", "issuer_long_term", "local"),
    ("BONO_VERDE", "debt_instrument", "unspecified"), ("BONO_SOCIAL", "debt_instrument", "unspecified"),
])
def test_objetos(objeto, tipo, moneda):
    dato = conversor.convertir_rating(RATING | {"objeto": objeto, "instrumento": "Instrumento literal"})
    assert (dato.instrument, dato.instrument_type, dato.currency_scope) == (
        "Instrumento literal", tipo, moneda,
    )


def test_exclusiones_filtros_y_conciliacion(entradas):
    ratings = [RATING | {"objeto": "SIN_CALIFICACION_DE_EMISOR", "rating": ""},
               RATING | {"verificado": "NO"}]
    metricas = [METRICA | {"tipo_periodo": "PUNTUAL"}, METRICA | {"tipo_periodo": "INDETERMINADO"},
                METRICA | {"indicador": "ajeno"}, METRICA | {"meses": ""},
                METRICA | {"verificado": "PENDIENTE"}]
    documentos, rechazadas, conteos = conversor.convertir(*entradas(ratings=ratings, metricas=metricas))
    ficha = documentos[RATING["doc_id"]]["extraction"]
    assert ficha["ratings"] == ficha["metrics"] == []
    assert ficha["report"]["evidence"][0]["page"] == 2
    assert len(rechazadas) == 5
    assert rechazadas[0]["motivo"] == "sin_calificacion_de_emisor"
    assert json.loads(rechazadas[0]["original"]) == ratings[0]
    assert rechazadas[0]["fila"] == 2
    for nombre in ("gt_ratings.csv", "gt_observaciones.csv"):
        assert conteos[nombre, "ignoradas"] == 1
        assert conteos[nombre, "verificadas"] == (
            conteos[nombre, "convertidas"] + conteos[nombre, "no_convertidas"]
        )


@pytest.mark.parametrize("cambio", [{"doc_id": "ausente"}, {"doc_id": "../escape"}])
def test_id_ausente_o_inseguro(entradas, cambio):
    with pytest.raises(ValueError, match="doc_id"):
        conversor.convertir(*entradas(ratings=[RATING | cambio]))


def test_manifiesto_duplicado(entradas):
    with pytest.raises(ValueError, match="duplicados"):
        conversor.convertir(*entradas(metadatos=[META, META]))


@pytest.mark.parametrize("cambio", [{"unidad": "otra"}, {"unidad": "veces"},
                                  {"fecha_cierre": "2024-02-31"}, {"pagina": "0"}])
def test_metrica_invalida_conserva_fila_y_motivo(entradas, cambio):
    fila = METRICA | cambio
    documentos, rechazadas, _ = conversor.convertir(*entradas(metricas=[fila]))
    assert documentos[RATING["doc_id"]]["extraction"]["metrics"] == []
    assert json.loads(rechazadas[0]["original"]) == fila
    assert rechazadas[0]["motivo"]


@pytest.mark.parametrize("cambio", [{"sha256": "incompleto"}, {"file_name": ""},
                                  {"report_date": "2025-02-31"}, {"agency": "agencia desconocida"}])
def test_metadatos_invalidos_impiden_salida(entradas, cambio):
    with pytest.raises(ValueError):
        conversor.convertir(*entradas(metadatos=[META | cambio]))


def test_check_no_escribe_y_errores_cli(entradas, tmp_path):
    origen, manifiesto = entradas()
    salida = tmp_path / "salida" / "reports"
    comando = [sys.executable, "-X", "utf8", str(SCRIPT), "--source", str(origen),
               "--manifest", str(manifiesto), "--out", str(salida)]
    antes = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    resultado = subprocess.run([*comando, "--check"], capture_output=True, text=True, encoding="utf-8")
    assert resultado.returncode == 0, resultado.stderr
    assert "convertidas=1" in resultado.stdout
    assert not salida.parent.exists()
    assert antes == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    (origen / "gt_ratings.csv").write_text("columna_incorrecta\n", encoding="utf-8")
    resultado = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8")
    assert resultado.returncode == 1
    assert "faltan columnas" in resultado.stderr
    assert not salida.parent.exists()
