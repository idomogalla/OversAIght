"""Criterios 9 y 10 de D01: `oversaight extraer` de punta a punta sobre las fixtures de D0b ya ingeridas;
criterio 7 de D07c: con la tipografía, la base guarda la sección padre y el rótulo; criterios 1 y 4 de D07d:
la portada de Moody's con su jerarquía y un PDF que PyMuPDF no abre; criterio 9 de D01c: a lo sumo una nota de
emisor vigente por informe, tipo y alcance."""
import csv
import json
import os
import shutil
import signal
import sqlite3
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
from multiprocessing import get_context
from pathlib import Path
from threading import Event

import pytest
from base_falsa import CUIT, fila_catalogo, sembrar
from documentos_falsos import (
    con_tipografia,
    fix_integral,
    fix_notas,
    fix_sin_margen,
    moodys_portada,
    moodys_tipografia,
    pdf_con_tipografia,
    pdf_moodys_tipografia,
    pdf_vacio,
    untref_sin_tabla,
)
from typer.testing import CliRunner

from oversaight import base, cli, ratios, registro, revision, rutas
from oversaight.base import leer
from oversaight.ingesta.conversion import Conversion
from oversaight.schema import ReportExtraction

CONFIG_REAL = rutas.RAIZ / "config/sistema"
DOCS = {"MOODYS": moodys_portada, "FIX": fix_integral, "UNTREF": untref_sin_tabla}


def _ingerir(repo, monkeypatch, docs: dict, pdfs: dict) -> None:
    """Catálogo con `docs` (y el PDF de cada uno), la configuración del sistema y la ingesta ya hecha."""
    (repo / "data/corpus/pdf").mkdir(parents=True)
    for doc_id in docs:
        (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(pdfs[doc_id])
    sembrar(*(fila_catalogo(d, cuit=d.split("-")[0] if "-" in d else None) for d in docs))
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")
    shutil.copy(CONFIG_REAL / "secciones.yaml", repo / "config/sistema/secciones.yaml")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    monkeypatch.setattr(cli, "convertir",
                        lambda pdf, config: Conversion(docs[pdf.stem](), (), "cpu", "falso", ()))
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0


@pytest.fixture
def ingerido(repo, monkeypatch):
    """Un informe por calificadora, con PDF sin texto, ya ingeridos."""
    _ingerir(repo, monkeypatch, DOCS, {doc_id: pdf_vacio(doc_id) for doc_id in DOCS})
    return repo


def _leer(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def test_extraer_deja_la_salida_los_null_y_el_log(ingerido):
    resultado = CliRunner().invoke(cli.app, ["extraer", "--all"])

    assert resultado.exit_code == 0, resultado.output
    corrida = max(ingerido.glob("runs/*-extraccion-*"))
    meta = _leer(corrida / "meta.json")
    assert (meta["system"], meta["schema_version"], meta["documents"]) == ("reglas", "0.2", 3)
    predicciones = {d: _leer(corrida / f"predictions/{d}.json") for d in DOCS}
    reglas = {d: _leer(corrida / f"reglas/{d}.json") for d in DOCS}
    assert predicciones["MOODYS"]["extraction"]["metrics"]
    assert predicciones["FIX"]["extraction"]["ratings"][0]["rating"] == "AAA(arg)"
    assert any(n["campo"] == "metrics.resultado_neto" and n["fragmento"] for n in reglas["MOODYS"]["nulos"])

    # UNTREF queda fuera del alcance (solo FIX y Moody's): sin perfil, sale null, sin métricas y sin error.
    assert predicciones["UNTREF"]["extraction"] is None
    assert reglas["UNTREF"]["perfil"] is None and reglas["UNTREF"]["registros"] == []

    log = (corrida / "eventos.jsonl").read_text(encoding="utf-8")
    eventos = [json.loads(linea) for linea in log.splitlines()]
    fines = {e["doc_id"]: e for e in eventos if e["evento"] == "fin" and e["etapa"] == "reglas"}
    assert set(fines) == set(DOCS) and not [e for e in eventos if e["evento"] == "error"]
    assert fines["MOODYS"]["variante"] == "portada"
    textos = [item.text for doc in DOCS.values() for item in doc().texts]
    assert not [texto for texto in textos if len(texto) > 15 and texto in log]


def _eventos_reglas(corrida) -> dict[str, str]:
    lineas = (corrida / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    return {e["doc_id"]: e["evento"] for e in map(json.loads, lineas) if e["etapa"] == "reglas"}


def _extraer(repo, *argumentos: str):
    """Corre `extraer` y devuelve su salida y la carpeta de la corrida nueva (dos pueden caer en el mismo
    segundo, y entonces `max` no las ordena)."""
    antes = set(repo.glob("runs/*-extraccion-*"))
    resultado = CliRunner().invoke(cli.app, ["extraer", *argumentos])
    assert resultado.exit_code == 0, resultado.output
    (corrida,) = set(repo.glob("runs/*-extraccion-*")) - antes
    return resultado.output, corrida


def test_extraer_saltea_los_informes_que_ya_estan_en_la_base(ingerido):
    _extraer(ingerido, "--doc", "FIX")

    salida, corrida = _extraer(ingerido, "--all")

    assert "1 ya en la base" in salida
    assert _eventos_reglas(corrida) == {"FIX": "saltado", "MOODYS": "fin", "UNTREF": "fin"}
    assert sorted(p.stem for p in (corrida / "predictions").glob("*.json")) == ["MOODYS", "UNTREF"]
    assert _leer(corrida / "meta.json")["documents"] == 2


def test_extraer_con_force_reextrae_los_que_ya_estan_en_la_base(ingerido):
    _extraer(ingerido, "--all")

    _, corrida = _extraer(ingerido, "--all", "--force")

    assert set(_eventos_reglas(corrida).values()) == {"fin"}
    with closing(sqlite3.connect(rutas.base())) as conexion:
        extracciones = {fila[0] for fila in conexion.execute("SELECT extraccion_id FROM catalogo")}
    assert extracciones == {corrida.name}


def test_la_corrida_deja_observaciones_csv_con_una_fila_por_valor(ingerido):
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    corrida = max(ingerido.glob("runs/*-extraccion-*"))
    with (corrida / "observaciones.csv").open(encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        filas = list(lector)
    assert lector.fieldnames == [
        "doc_id", "indicador", "etiqueta_original", "valor_literal", "valor", "unidad", "moneda", "escala",
        "base_monetaria", "fecha_cierre", "meses", "tipo_periodo", "periodo_original", "pagina",
        "estado_revision", "senales", "origen"]
    valores = {d: len((_leer(corrida / f"predictions/{d}.json")["extraction"] or {}).get("metrics", []))
               for d in DOCS}
    assert {d: sum(f["doc_id"] == d for f in filas) for d in DOCS} == valores
    assert valores["MOODYS"] and valores["FIX"] and not valores["UNTREF"]
    ebitda = next(f for f in filas if f["doc_id"] == "MOODYS" and f["valor_literal"] == "16.023")
    assert {k: ebitda[k] for k in ("indicador", "unidad", "fecha_cierre", "meses", "tipo_periodo",
                                   "periodo_original", "pagina", "estado_revision", "senales")} == {
        "indicador": "ebitda", "unidad": "monto", "fecha_cierre": "2023-12", "meses": "12",
        "tipo_periodo": "ANUAL", "periodo_original": "31/12/23 12 Meses", "pagina": "1",
        "estado_revision": "pendiente", "senales": "monto_sin_escala"}


def test_con_tipografia_la_base_guarda_la_seccion_padre_y_el_rotulo(repo, monkeypatch):
    _ingerir(repo, monkeypatch, {"TIPO": con_tipografia}, {"TIPO": pdf_con_tipografia()})

    assert CliRunner().invoke(cli.app, ["extraer", "--doc", "TIPO"]).exit_code == 0

    with closing(sqlite3.connect(rutas.base())) as conexion:
        consulta = "SELECT seccion_padre, seccion, rotulo FROM fragmento ORDER BY orden"
        filas = conexion.execute(consulta).fetchall()
    assert filas == [("Perfil del Negocio", "Segmento Ganadero", "Sólido perfil operativo:"),
                     ("Perfil Financiero", "Rentabilidad", None)]


def _fragmentos(*columnas: str) -> list[tuple]:
    with closing(sqlite3.connect(rutas.base())) as conexion:
        return conexion.execute(f"SELECT {', '.join(columnas)} FROM fragmento ORDER BY orden").fetchall()


def test_los_titulos_negros_mas_chicos_cuelgan_del_negro_grande_y_heredan_su_categoria(repo, monkeypatch):
    """Criterio 1 de D07d (y, de punta a punta, el título unido y el rótulo con ligadura)."""
    _ingerir(repo, monkeypatch, {"MOODYS": moodys_tipografia}, {"MOODYS": pdf_moodys_tipografia()})

    assert CliRunner().invoke(cli.app, ["extraer", "--doc", "MOODYS"]).exit_code == 0

    assert _fragmentos("seccion_padre", "seccion", "categoria", "rotulo") == [
        (None, "RESUMEN", "fundamentos", None),
        ("RESUMEN", "Sólidos márgenes de rentabilidad", "fundamentos", "Diversificación moderada:"),
        ("RESUMEN", "Obligaciones Negociables Clase XIII hasta USD 15 millones)", "instrumentos", None),
        (None, "Fortalezas crediticias", "fundamentos", None)]


def test_un_pdf_que_pymupdf_no_abre_se_ingiere_sin_tipografia_en_un_solo_nivel(repo, monkeypatch):
    """Criterio 4 de D07d: `_ingerir` ya comprueba que `ingestar` termina sin fallidos."""
    _ingerir(repo, monkeypatch, {"ROTO": con_tipografia}, {"ROTO": b"esto no es un PDF"})

    corrida = max(repo.glob("runs/*-ingesta-*"))
    lineas = (corrida / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    errores = [(e["etapa"], e["tipo"]) for e in map(json.loads, lineas) if e["evento"] == "error"]
    assert errores == [("tipografia", "FileDataError")]
    assert not list(repo.glob("artifacts/ingesta/ROTO/*/tipografia.json"))
    assert CliRunner().invoke(cli.app, ["extraer", "--doc", "ROTO"]).exit_code == 0
    filas = _fragmentos("seccion_padre", "rotulo")
    assert filas and set(filas) == {(None, None)}


# Lo que cambia de una corrida a otra aunque el contenido sea el mismo: UUID, ejecuciones y fechas.
_VARIABLES = {"id", "run_id", "creado_en", "metrica_id", "calificacion_id", "factor_id", "extraccion_id",
              "ejecucion_id"}


_EXTRAIDOS = "SELECT doc_id FROM catalogo WHERE extraccion_id IS NOT NULL"


def _estado_base():
    tablas = {}
    with closing(base.lectura()) as con:
        nombres = ("emisor", "metrica", "calificacion", "factor", "fragmento", "propuesta_llm")
        for tabla in nombres:
            campos = [c[1] for c in con.execute(f"PRAGMA table_info({tabla})") if c[1] not in _VARIABLES]
            tablas[tabla] = Counter(map(tuple, con.execute(f"SELECT {', '.join(campos)} FROM {tabla}")))
    return tablas


@pytest.mark.parametrize("comando", ["extraer", "cargar"])
def test_d0n_equivalencia(repo, monkeypatch, comando):
    docs = {f"{CUIT}-EMISOR-FIX-20240315": fix_integral, f"{CUIT}-EMISOR-ML-20240410": moodys_portada,
            f"{CUIT}-EMISOR-UNTREF-20240315": untref_sin_tabla}
    _ingerir(repo, monkeypatch, docs, {doc: pdf_vacio(doc) for doc in docs})
    sin_extraer = repo / "sin-extraer.sqlite"  # `cargar` escribe en una base sin la extracción
    base.copiar(sin_extraer, rutas.base())
    _, origen = _extraer(repo, "--all", "--procesos", "1")
    inicial = rutas.base() if comando == "extraer" else sin_extraer
    resultados = []
    for n in (1, 3):
        copia = repo / f"copia-{n}.sqlite"
        base.copiar(copia, inicial)
        monkeypatch.setenv("OVERSAIGHT_BASE", str(copia))
        argumentos = ["--all", "--force"] if comando == "extraer" else ["--run", origen.name]
        antes = set((repo / "runs").iterdir())
        res = CliRunner().invoke(cli.app, [comando, *argumentos, "--procesos", str(n)])
        assert res.exit_code == 0, (res.output, res.exception)
        corrida, = set((repo / "runs").iterdir()) - antes
        archivos = {p.relative_to(corrida): _leer(p) for p in corrida.glob("*/*.json")}
        assert len(list((corrida / "router").glob("*.json"))) == len(DOCS)
        if comando == "extraer":
            with (corrida / "observaciones.csv").open(encoding="utf-8", newline="") as archivo:
                archivos["observaciones"] = Counter(map(tuple, csv.reader(archivo)))
        tablas = _estado_base()
        assert tablas["calificacion"] and tablas["metrica"] and tablas["fragmento"]
        resultados.append((tablas, archivos))
    assert resultados[0] == resultados[1]


def test_d0n_fallo_del_proceso(ingerido):
    next((ingerido / "artifacts/ingesta/FIX").glob("*/manifest.json")).unlink()
    res = CliRunner().invoke(cli.app, ["extraer", "--all", "--procesos", "3"])
    assert res.exit_code == 1
    corrida, = ingerido.glob("runs/*-extraccion-*")
    eventos = list(map(json.loads, (corrida / "eventos.jsonl").read_text(encoding="utf-8").splitlines()))
    error, = [e for e in eventos if e["evento"] == "error"]
    assert error["doc_id"] == "FIX" and "FileNotFoundError" in error["traceback"]
    with closing(base.lectura()) as con:
        assert {r[0] for r in con.execute(_EXTRAIDOS)} == DOCS.keys() - {"FIX"}
    estado, = [c for c in registro.corridas() if c["run_id"] == corrida.name]
    assert (estado["estado"], estado["errores"], estado["procesados"]) == ("completa", 1, len(DOCS))


def test_d0n_interrupcion_confirma_el_informe_recibido(ingerido, monkeypatch):
    evento = cli.Corrida.evento
    recibido = []

    def interrumpir(corrida, doc_id, etapa, tipo, *args, **kwargs):
        evento(corrida, doc_id, etapa, tipo, *args, **kwargs)
        if etapa == "base" and tipo == "inicio" and not recibido:
            recibido.append(doc_id)
            signal.raise_signal(signal.SIGINT)

    monkeypatch.setattr(cli.Corrida, "evento", interrumpir)
    res = CliRunner().invoke(cli.app, ["extraer", "--all", "--procesos", "2"])
    assert res.exit_code != 0 and recibido
    with closing(base.lectura()) as con:
        escritos = {fila[0] for fila in con.execute(_EXTRAIDOS)}
    corrida, = ingerido.glob("runs/*-extraccion-*")
    assert recibido[0] in escritos
    assert escritos == {p.stem for p in (corrida / "predictions").glob("*.json")}
    assert escritos == {p.stem for p in (corrida / "router").glob("*.json")}
    assert _leer(corrida / "meta.json")["documents"] == len(escritos)
    estado, = [c for c in registro.corridas() if c["run_id"] == corrida.name]
    assert (estado["estado"], estado["motivo"], estado["procesados"]) == ("cortada", "Ctrl+C", len(escritos))


def test_d0n_escritura_solo_principal(ingerido):
    with closing(base.escritura()) as con:
        assert con.execute("SELECT 1").fetchone()[0] == 1
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as procesos:
        with pytest.raises(RuntimeError, match="principal"):
            procesos.submit(base.escritura, rutas.base()).result()


def test_d0n_checkpoint_al_cerrar(ingerido):
    with closing(base.escritura()) as otra_conexion:
        _extraer(ingerido, "--all", "--procesos", "2")
        assert not otra_conexion.in_transaction
        assert Path(str(rutas.base()) + "-wal").stat().st_size == 0


@pytest.mark.parametrize(("opcion", "entorno", "esperado"), [(1, "2", 1), (None, "2", 2), (None, None, 3)])
def test_d0n_precedencia_y_meta(ingerido, monkeypatch, opcion, entorno, esperado):
    monkeypatch.setattr(os, "process_cpu_count", lambda: 4)
    if entorno:
        monkeypatch.setenv("OVERSAIGHT_PROCESOS", entorno)
    else:
        monkeypatch.delenv("OVERSAIGHT_PROCESOS", raising=False)
    argumentos = ["--procesos", str(opcion)] if opcion else []
    _, corrida = _extraer(ingerido, "--all", *argumentos)
    assert _leer(corrida / "meta.json")["procesos"] == esperado


def test_d0n_revision_durante_reextraccion(ingerido, monkeypatch):
    """La web revisa un dato mientras `extraer` escribe en paralelo: los dos escriben sin chocar."""
    _extraer(ingerido, "--all", "--procesos", "1")
    with closing(base.escritura()) as con:
        revision.registrar_revision(con, revision.SolicitudRevision(
            doc_id="FIX", tipo_dato="informe", accion="corregir", revisor="prueba",
            correccion=revision.ResolucionInforme(cuit=CUIT, fecha_publicacion="2024-03-15")))
        nota = con.execute("SELECT calificacion_id FROM v_calificacion_vigente WHERE doc_id = 'FIX' "
                           "AND nota IS NOT NULL LIMIT 1").fetchone()[0]
    trabajos_en_vuelo = Event()
    esperar = cli.lotes.wait

    def revisar():
        assert trabajos_en_vuelo.wait(timeout=20)
        with closing(base.escritura()) as web:
            return revision.registrar_revision(web, revision.SolicitudRevision(
                doc_id="FIX", tipo_dato="nota", dato_id=nota, accion="confirmar", revisor="prueba"))

    with ThreadPoolExecutor(1) as hilo:
        guardada = hilo.submit(revisar)

        def esperar_con_web(*args, **kwargs):
            trabajos_en_vuelo.set()
            guardada.result(timeout=10)
            return esperar(*args, **kwargs)

        monkeypatch.setattr(cli.lotes, "wait", esperar_con_web)
        _extraer(ingerido, "--all", "--force", "--procesos", "3")
    with closing(base.lectura()) as con:
        decision = con.execute("SELECT decision FROM calificacion WHERE calificacion_id = ? "
                               "AND etapa = 'revision'", (nota,)).fetchone()[0]
    assert decision == "confirmar"


CON_TABLA, SIN_TABLA = "30500000003-EMISOR-FIX-20240315", "30500000003-OTRO-FIX-20240315"
NOTAS_DOBLES = {
    CON_TABLA: lambda: fix_notas(
        ["FIX confirmó la calificación de Emisor de Largo Plazo en A(arg).",
         "Bajó la calificación de Emisor de Largo Plazo a Categoría BBB(arg) desde Categoría A(arg)."],
        [["Calificación", "Actual"], ["Emisor de Largo Plazo", "A-(arg)"]]),
    SIN_TABLA: lambda: fix_notas(["FIX asignó en AA(arg) la calificación de emisor de largo plazo.",
                                  "Sus accionistas están calificados por FIX en 'AAA(arg)'."]),
}
VIGENTES = """SELECT doc_id, tipo_instrumento, alcance_moneda, nota FROM v_calificacion_vigente
    WHERE estado IN ('aprobado', 'revisado') AND tipo_instrumento LIKE 'issuer%' ORDER BY 1, 4"""


def test_extraer_y_cargar_dejan_a_lo_sumo_una_nota_de_emisor_vigente_por_tipo_y_alcance(repo, monkeypatch):
    _ingerir(repo, monkeypatch, NOTAS_DOBLES, {doc_id: pdf_vacio(doc_id) for doc_id in NOTAS_DOBLES})

    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    with closing(sqlite3.connect(rutas.base())) as conexion:
        conexion.row_factory = sqlite3.Row
        estados = {doc_id: leer.informe(conexion, doc_id)["estado"] for doc_id in NOTAS_DOBLES}
        vigentes = [tuple(fila) for fila in conexion.execute(VIGENTES)]
    assert estados == {CON_TABLA: "aprobado", SIN_TABLA: "aprobado"}
    assert vigentes == [(CON_TABLA, "issuer_long_term", "unspecified", "A-(arg)")]

    corrida = max(repo.glob("runs/*-extraccion-*")).name
    assert CliRunner().invoke(cli.app, ["cargar", "--run", corrida]).exit_code == 0
    with closing(sqlite3.connect(rutas.base())) as conexion:
        assert [tuple(fila) for fila in conexion.execute(VIGENTES)] == vigentes


def test_9_extraer_y_cargar_dejan_derivado_sin_margen_y_no_con_margen_publicado(repo, monkeypatch):
    """Criterio 9 de D10: `extraer` y `cargar` dejan el margen derivado en `predictions/`, `observaciones.csv`
    y SQLite solo cuando el informe no lo publica."""
    sin_m = "30600000000-SINMARGEN-FIX-20240315"
    con_m = "30500000003-CONMARGEN-ML-20240410"
    docs = {sin_m: fix_sin_margen, con_m: moodys_portada}
    _ingerir(repo, monkeypatch, docs, {d: pdf_vacio(d) for d in docs})

    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    corrida = max(repo.glob("runs/*-extraccion-*"))
    pred_sin = _leer(corrida / f"predictions/{sin_m}.json")["extraction"]
    derivados_sin = [m for m in pred_sin["metrics"] if m["origin"] == "derived"]
    assert len(derivados_sin) == 1 and derivados_sin[0]["metric"] == "margen_ebitda"
    assert derivados_sin[0]["metodo_extraccion"] == "regla"
    assert len(derivados_sin[0]["evidence"]) == 2
    assert derivados_sin[0]["value"] == str(Decimal(16023) / Decimal(84512) * Decimal(100))

    pred_con = _leer(corrida / f"predictions/{con_m}.json")["extraction"]
    assert [m for m in pred_con["metrics"] if m["origin"] == "derived"] == []
    comps = ratios.comparar_margen(ReportExtraction.model_validate(pred_con).metrics)
    # Solo «Ventas (millones de ARS)» trae moneda: con el EBITDA sin moneda, el margen no se contrasta.
    assert comps and all((c.estado, c.razon) == ("no_calculable", "moneda_distinta") for c in comps)

    with (corrida / "observaciones.csv").open(encoding="utf-8", newline="") as archivo:
        obs = list(csv.DictReader(archivo))
    origenes = [f["origen"] for f in obs if f["doc_id"] == sin_m and f["indicador"] == "margen_ebitda"]
    assert origenes == ["derived"]
    assert all(f["origen"] == "extracted" for f in obs if f["doc_id"] == con_m)

    sql = ("SELECT origen FROM v_metrica_vigente WHERE doc_id = ? AND concepto = 'margen_ebitda' "
           "AND estado = 'aprobado'")
    with closing(sqlite3.connect(rutas.base())) as conexion:
        assert conexion.execute(sql, (sin_m,)).fetchall() == [("derived",)]

    assert CliRunner().invoke(cli.app, ["cargar", "--run", corrida.name]).exit_code == 0
    with closing(sqlite3.connect(rutas.base())) as conexion:
        assert conexion.execute(sql, (sin_m,)).fetchall() == [("derived",)]
