"""Ground truth, catálogo y predicciones hechos a mano para los tests de `oversaight evaluar`.

Las predicciones se arman con el contrato del sistema; el ground truth, como CSV con las columnas de
`data/sistema/ground_truth/`. El ground truth se cruza con el catálogo por `sha256`.
"""
import csv
import json
import shutil
from contextlib import closing

from base_falsa import fila_catalogo, sembrar
from typer.testing import CliRunner

from oversaight import base, cli, rutas
from oversaight.catalog import POR_ID
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportInfo,
    Revision,
)

PERFILES = rutas.RAIZ / "config/sistema/perfiles"
DEV, TEST = "30000000001-ACME-FIX-20250101", "30000000002-BETA-FIX-20260101"
PARTICION = {DEV: "dev", TEST: "test"}
EVIDENCIA = [Evidence(page=1, quote="cita de prueba")]
INFORME = {"emisor": "Acme S.A.", "calificadora": "FIX SCR", "fecha_informe": "2025-01-01",
           "tipo_informe": "Informe Integral", "alcance_metricas": "*", "alcance_ratings": "*",
           "alcance_factores": "*"}
ANUAL, PARCIAL = ("2023-12", 12, "ANUAL"), ("2024-06", 6, "PARCIAL")
CELDAS = [("ebitda", "16.023", "millones", ANUAL), ("margen_ebitda", "11,06", "", ANUAL),
          ("deuda_total_ebitda", "1,7x", "", ANUAL), ("ventas", "8.000", "millones", PARCIAL)]
NOTAS = [("Emisor de largo plazo", "EMISOR_LP", "local", "AA(arg)")]
ATRIBUTOS = {"perspectiva": "estable", "rating_watch": "", "accion": "MANTIENE", "rating_anterior": "AA(arg)",
             "perspectiva_anterior": "estable"}
REGION = ("Sólida posición competitiva: la compañía lidera el mercado local de envases, con una "
          "participación cercana al 40 % y contratos de largo plazo con sus principales clientes.")
FACTORES = [("factor_calificacion", "posicion_competitiva", "positiva", "Sólida posición competitiva",
             REGION)]
_TIPO = {"ANUAL": "fiscal_year", "PARCIAL": "interim", "LTM": "ltm"}


def gt_id(doc_id: str) -> str:
    """El `doc_id` del ground truth: el del catálogo sin el CUIT."""
    return doc_id.split("-", 1)[1]


def metrica(metric, valor, escala=None, periodo=ANUAL, moneda="ARS", estado=None, anualizado=None,
            origin="extracted") -> dict:
    """Una métrica del contrato, como la escribe `extraer`; en `PARCIAL`, `anualizado` falso si no se pasa."""
    kind = POR_ID[metric].kind
    if anualizado is None and periodo[2] == "PARCIAL":
        anualizado = False
    return MetricObservation(
        metric=metric, label_original=metric, value_raw=valor, kind=kind, currency=moneda,
        scale=escala if kind == "currency" else None, period_end=periodo[0], period_months=periodo[1],
        period_type=_TIPO[periodo[2]], anualizado=anualizado, origin=origin,
        revision=Revision(estado=estado) if estado else None, evidence=EVIDENCIA).model_dump(mode="json")


def nota(instrumento, tipo, ambito, calificacion, **atributos) -> dict:
    """Una nota del contrato; `atributos` son `outlook`, `action`, `previous_rating`…"""
    return RatingObservation(instrument=instrumento, instrument_type=tipo, currency_scope=ambito,
                             rating=calificacion, evidence=EVIDENCIA, **atributos).model_dump(mode="json")


def factor(kind="rating_driver", cita="Sólida posición competitiva", category="posicion_competitiva",
           polarity="positive") -> dict:
    """Un factor del contrato con una sola cita."""
    return QualitativeFactor(kind=kind, category=category, polarity=polarity, statement="factor de prueba",
                             evidence=[Evidence(page=1, quote=cita)]).model_dump(mode="json")


def extraccion(metricas=(), notas=(), factores=(), **informe) -> dict:
    """Una extracción del contrato, con los datos del informe anotados salvo los que se pasen."""
    datos = {"issuer_name": "ACME S.A.", "agency": "FIX SCR", "report_date": "2025-01-01",
             "report_type": "Informe Integral", **informe}
    reporte = ReportInfo(**datos, evidence=EVIDENCIA).model_dump(mode="json")
    return {"schema_version": "0.2", "report": reporte, "ratings": list(notas), "metrics": list(metricas),
            "factors": list(factores), "comparability_notes": []}


NOTA_IDENTICA = nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)", outlook="estable",
                     action="affirmed", previous_rating="AA(arg)", previous_outlook="estable")
IDENTICA = extraccion(
    [metrica("ebitda", "16.023", "millones"), metrica("margen_ebitda", "11,06"),
     metrica("deuda_total_ebitda", "1,7x"), metrica("ventas", "8.000", "millones", PARCIAL)],
    [NOTA_IDENTICA], [factor()])


def _csv(ruta, columnas: list[str], filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows(filas)


def _observaciones(doc_id: str, celdas: list) -> list[dict]:
    return [{"doc_id": gt_id(doc_id), "indicador": i, "valor_literal": literal, "valor": "".join(valor),
             "moneda": "ARS", "escala": escala, "fecha_cierre": p[0], "meses": p[1], "tipo_periodo": p[2],
             "anualizado": "false" if p[2] == "PARCIAL" else ""}
            for i, literal, escala, p, *valor in celdas]


def ground_truth(repo, informes=None, celdas=None, notas=None, factores=None, particion=None) -> None:
    """Escribe el ground truth, el catálogo y los perfiles del sistema; cada argumento va por `doc_id` del
    catálogo y reemplaza lo de por defecto de ese informe. Una nota puede traer un 5.º elemento con sus
    atributos."""
    particion = particion or PARTICION
    informes, celdas, notas, factores = informes or {}, celdas or {}, notas or {}, factores or {}
    gt = repo / "data/sistema/ground_truth"
    filas = [{"doc_id": gt_id(d), "sha256": f"hash-{d}", **INFORME, **informes.get(d, {})} for d in particion]
    _csv(gt / "gt_informes.csv", list(filas[0]), filas)
    _csv(gt / "gt_observaciones.csv", ["doc_id", "indicador", "valor_literal", "valor", "moneda", "escala",
                                       "fecha_cierre", "meses", "tipo_periodo", "anualizado"],
         [fila for d in particion for fila in _observaciones(d, celdas.get(d, CELDAS))])
    _csv(gt / "gt_ratings.csv", ["doc_id", "instrumento", "objeto", "ambito_moneda", "rating", *ATRIBUTOS], [
        {"doc_id": gt_id(d), "instrumento": i, "objeto": o, "ambito_moneda": a, "rating": r,
         **ATRIBUTOS, **(extra[0] if extra else {})}
        for d in particion for i, o, a, r, *extra in notas.get(d, NOTAS)])
    _csv(gt / "gt_factores.csv", ["doc_id", "clase", "categoria", "polaridad", "pagina", "cita", "region"], [
        {"doc_id": gt_id(d), "clase": c, "categoria": cat, "polaridad": p,
         "pagina": extra[0] if extra else "1", "cita": cita, "region": region}
        for d in particion for c, cat, p, cita, region, *extra in factores.get(d, FACTORES)])
    with closing(base.escritura()) as conexion:
        base.migrar(conexion, hasta=15)
        conexion.executemany("DELETE FROM catalogo WHERE doc_id = ?", [(d,) for d in particion])
    sembrar(*(fila_catalogo(d, split=s) for d, s in particion.items()))
    if not (repo / "config/sistema/perfiles").exists():
        shutil.copytree(PERFILES, repo / "config/sistema/perfiles")


def evaluar(repo, predicciones: dict, eventos=(), split="all", completados=None, confianza=None, **gt):
    """Escribe ground truth, catálogo y corrida (con `completado/<doc_id>.json` y `confianza/<doc_id>.json`,
    si se pasan), corre `oversaight evaluar` y devuelve `resultado.json`."""
    ground_truth(repo, **gt)
    corrida = repo / "runs/corrida-de-prueba"
    shutil.rmtree(corrida, ignore_errors=True)  # un test puede evaluar varias corridas seguidas
    (corrida / "predictions").mkdir(parents=True)
    for doc_id, extraida in predicciones.items():
        texto = json.dumps({"doc_id": doc_id, "extraction": extraida})
        (corrida / f"predictions/{doc_id}.json").write_text(texto, encoding="utf-8")
    for doc_id, salida in (completados or {}).items():
        (corrida / "completado").mkdir(exist_ok=True)
        (corrida / f"completado/{doc_id}.json").write_text(json.dumps(salida), encoding="utf-8")
    for doc_id, datos_conf in (confianza or {}).items():
        (corrida / "confianza").mkdir(exist_ok=True)
        (corrida / f"confianza/{doc_id}.json").write_text(
            json.dumps({"doc_id": doc_id, "datos": datos_conf}), encoding="utf-8",
        )
    (corrida / "eventos.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eventos), encoding="utf-8")
    resultado = CliRunner().invoke(cli.app, ["evaluar", "--run", "corrida-de-prueba", "--split", split])
    assert resultado.exit_code == 0, resultado.output
    assert (corrida / "evaluacion/reporte.md").is_file()
    return json.loads((corrida / "evaluacion/resultado.json").read_text(encoding="utf-8"))


def variable(resultado: dict, nombre: str) -> dict:
    """Las cuentas de una variable en la partición pedida."""
    return resultado["por_variable"][nombre]
