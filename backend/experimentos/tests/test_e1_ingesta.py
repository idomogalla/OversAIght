"""E1: un test por resultado de celda y por criterio de aceptación."""
import csv
import json

import pandas as pd
import pytest
from fixtures.docling_manual import MOODYS_INDICADORES, construir_fix_partida, construir_moodys

from oversaight_experimentos import ingesta
from oversaight_experimentos.evaluation import e1_ingesta as e1
from oversaight_experimentos.evaluation.dataset import TABLAS
from oversaight_experimentos.numbers import valores_posibles

ANUAL_21 = "31/12/21 12 Meses"


def _tabla(filas=MOODYS_INDICADORES) -> pd.DataFrame:
    return pd.DataFrame(filas[1:], columns=filas[0])


def _mezclada() -> pd.DataFrame:
    """Docling fusionó dos columnas en la celda de EBITDA de 2021."""
    df = _tabla()
    df.iat[1, 1] = "16.023 10.716"
    return df


@pytest.mark.parametrize("tabla,etiqueta,periodo,literal,esperado", [
    (_tabla(), "EBITDA", ANUAL_21, "16.023", e1.CELDA_OK),
    (_mezclada(), "EBITDA", ANUAL_21, "16.023", e1.CELDA_MEZCLADA),
    (_tabla(), "EBITDA", "31/12/20 12 Meses", "16.023", e1.OTRA_CELDA),
    (_tabla(), "EBITDA", ANUAL_21, "123", e1.VALOR_DISTINTO),
    (_tabla(), "Patrimonio neto", ANUAL_21, "123", e1.AUSENTE),
])
def test_resultado_de_celda(tabla, etiqueta, periodo, literal, esperado):
    assert e1.clasificar_celda([tabla], etiqueta, periodo, valores_posibles(literal)) == esperado


def test_columna_por_clave_si_no_casa_el_texto():
    """El período del ground truth no es el encabezado impreso: casa por mes de cierre y meses."""
    valores, clave = valores_posibles("16.023"), ("2021-12", 12)
    tabla = _tabla([["", "dic-21", "dic-20"], ["EBITDA", "16.023", "10.716"]])
    assert e1.clasificar_celda([tabla], "EBITDA", "2021-12 12m", valores, clave) == e1.CELDA_OK
    assert e1.encabezado_del_periodo([tabla], "2021-12 12m", clave) == e1.POR_CLAVE
    semestral = _tabla([["", "6 Meses dic-21"], ["EBITDA", "16.023"]])
    assert e1.clasificar_celda([semestral], "EBITDA", "2021-12 12m", valores, clave) == e1.OTRA_CELDA


def test_tabla_unida_se_encuentra_desde_sus_dos_paginas(tmp_path, monkeypatch):
    """Tabla unida: la continuación (página 3) ya tiene los períodos de la página 2."""
    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: 0)
    ingesta.escribir_artefactos(construir_fix_partida(), tmp_path)
    doc = e1.Documento(tmp_path)
    assert doc.tablas(2)[0].equals(doc.tablas(3)[0])
    valores, clave = valores_posibles("12.774.502"), ("2021-12", 12)
    tablas = doc.tablas(3)
    assert e1.clasificar_celda(tablas, "Flujo de Fondos Libre", "dic-21", valores, clave) == e1.CELDA_OK
    assert e1.acierto_en_tabla_unida(tablas, "Flujo de Fondos Libre", "dic-21", valores, clave)


def _csv(path, columnas, filas):
    with path.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=columnas, restval="")
        escritor.writeheader()
        escritor.writerows(filas)


def _observacion(doc_id, obs_id, etiqueta, periodo, literal, pagina):
    return {"doc_id": doc_id, "obs_id": obs_id, "indicador": "ebitda", "etiqueta_original": etiqueta,
            "valor_literal": literal, "valor": literal.replace(".", ""), "unidad": "monto", "moneda": "ARS",
            "escala": "millones", "fecha_cierre": "2021-12", "meses": "12", "tipo_periodo": "ANUAL",
            "pagina": pagina, "periodo_original": periodo, "estado_revision": "confirmado"}


def test_evaluar_lista_lo_que_no_es_celda_ok(tmp_path, monkeypatch):
    """Cada observación que no es CELDA_OK queda listada: con obs_id, o por doc_id, indicador y período."""
    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: 0)
    artefactos, gt = tmp_path / "artifacts", tmp_path / "gt"
    gt.mkdir()
    ingesta.escribir_artefactos(construir_moodys(), artefactos / "D-OK")
    (artefactos / "D-OK" / "manifest.json").write_text(json.dumps(
        {"estado": "OK", "sha256": "a", "paginas": 3, "segundos": 1.0, "ocr_aplicado": False,
         "advertencias": [], "tablas": 2, "celdas_descartadas": 0}), encoding="utf-8")
    (artefactos / "D-ERR").mkdir()
    (artefactos / "D-ERR" / "manifest.json").write_text(json.dumps({"estado": "ERROR", "sha256": "b"}),
                                                         encoding="utf-8")
    informes = [{"doc_id": d, "archivo": f"{d}.pdf", "sha256": "x", "emisor": "Emisora",
                 "calificadora": "Moody's Local AR", "fecha_informe": "2022-03-01", "pagina": "1",
                 "cita": "Emisora", "estado_anotacion": "reviewed", "alcance_metricas": "*"}
                for d in ("D-OK", "D-ERR")]
    _csv(gt / "gt_informes.csv", TABLAS["gt_informes.csv"], informes)
    _csv(gt / "gt_observaciones.csv", TABLAS["gt_observaciones.csv"], [
        _observacion("D-OK", "O1", "EBITDA", ANUAL_21, "16.023", "2"),
        _observacion("D-OK", "O2", "Patrimonio neto", ANUAL_21, "999", "2"),
        _observacion("D-ERR", "", "EBITDA", "2021-12 12m", "16.023", "2"),
    ])
    for nombre in ("gt_ratings.csv", "gt_factores.csv", "gt_eventos.csv"):
        _csv(gt / nombre, TABLAS[nombre], [])
    manifest = tmp_path / "manifest.csv"
    _csv(manifest, ["doc_id", "file_name", "sha256", "issuer", "agency", "report_date", "split", "lote"],
         [{"doc_id": "D-OK", "file_name": "D-OK.pdf", "sha256": "a", "issuer": "Emisora",
           "agency": "MOODYS_LOCAL_AR", "report_date": "2022-03-01", "split": "dev", "lote": "LOTE_2"},
          {"doc_id": "D-ERR", "file_name": "D-ERR.pdf", "sha256": "b", "issuer": "Emisora",
           "agency": "Moody's Local AR", "report_date": "2022-03-01", "split": "test", "lote": "grupo"}])

    salidas = e1.evaluar(artefactos, tmp_path / "reports", carpeta_gt=gt, manifest=manifest)

    reporte = salidas["reporte"].read_text(encoding="utf-8")
    revisar = reporte.split("## Celdas que no son CELDA_OK")[1].split("\n## ")[0]
    filas = [linea for linea in revisar.splitlines() if "| D-" in linea]
    assert len(filas) == 2
    assert any(f.startswith("| O2 | D-OK | ebitda |") and e1.AUSENTE in f for f in filas)
    assert any(f.startswith("|  | D-ERR | ebitda |") and "2021-12 12m" in f and e1.ERROR_INGESTA in f
               for f in filas)
    por_doc = pd.read_csv(salidas["por_documento"], dtype=str).set_index("doc_id")
    assert por_doc.loc["D-ERR", ["lote", "split"]].tolist() == ["grupo", "test"]
    assert set(por_doc["calificadora"]) == {"Moody's Local AR"}, "una sola familia aunque el catálogo difiera"
