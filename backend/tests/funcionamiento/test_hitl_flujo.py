"""Test de funcionamiento punta a punta: ingesta + extracción -> revisión HITL -> reextracción."""
import hashlib
import shutil
from contextlib import closing
from decimal import Decimal

from documentos_falsos import fix_con_tabla, fix_integral, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, revision, rutas
from oversaight.base import catalogo
from oversaight.ingesta.conversion import Conversion
from oversaight.revision import (
    ConsultaTextoInforme,
    CorreccionMetrica,
    FiltroInformes,
    FiltroPendientes,
    ResolucionInforme,
    SolicitudRevision,
    buscar_en_informe,
    ficha_emisor,
    listar_informes,
    listar_pendientes,
    registrar_revision,
)

CONFIG_REAL = rutas.RAIZ / "config/sistema"
CUIT_A, CUIT_B = "30500000003", "30600000000"
DOC_HOLD = f"{CUIT_A}-EMISORA-FIX-20240510"
DOC_ML = f"{CUIT_A}-EMISORA-ML-20240410"
DOC_FIX = f"{CUIT_B}-EMISORA-FIX-20240315"
DOC_SIN_ESCALA = f"{CUIT_B}-TABLA-FIX-20240316"


def _fix_sin_escala():
    return fix_con_tabla([["Resumen Financiero", "dic-23"], ["Ventas", "1.000"]],
                         textos=("Margen operativo estable.",))


def _preparar_repo(repo, monkeypatch):
    (repo / "data/corpus/pdf").mkdir(parents=True)
    docs = {
        DOC_ML: ("MOODYS", moodys_portada, CUIT_A, "test"),
        DOC_FIX: ("FIX", fix_integral, "", "dev"),
        DOC_SIN_ESCALA: ("TABLA", _fix_sin_escala, CUIT_B, "produccion"),
        DOC_HOLD: ("RESERVADO", fix_integral, CUIT_A, "holdout"),
    }
    filas = ["doc_id,file_name,sha256,cuit,split"]
    for doc_id, (nombre, _, cuit, split) in docs.items():
        contenido = pdf_vacio(nombre)
        (repo / f"data/corpus/pdf/{nombre}.pdf").write_bytes(contenido)
        filas.append(f"{doc_id},{nombre}.pdf,{hashlib.sha256(contenido).hexdigest()},{cuit},{split}")
    carpeta = repo / "data/corpus"
    (carpeta / "manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    (carpeta / "cnv_salteadas.csv").write_text("url,motivo,fecha\n", encoding="utf-8")
    carga = CliRunner().invoke(cli.app, ["cargar", "--catalogo"])
    assert carga.exit_code == 0, carga.output
    (carpeta / "manifest.csv").unlink()
    (carpeta / "cnv_salteadas.csv").unlink()
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")
    shutil.copy(CONFIG_REAL / "secciones.yaml", repo / "config/sistema/secciones.yaml")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    convertidos = {nombre: convertir for nombre, convertir, _, _ in docs.values()}
    monkeypatch.setattr(
        cli, "convertir", lambda pdf, _: Conversion(convertidos[pdf.stem](), (), "cpu", "falso", ()),
    )


def test_flujo_hitl_revisar_y_reextraer(repo, monkeypatch):
    """Revisar sobre lo extraído agrega versiones; reextraer es otra extracción con UUID nuevos (D07): la
    corrección del catálogo queda, la del dato se hace de nuevo."""
    _preparar_repo(repo, monkeypatch)
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    with closing(base.lectura()) as lectora:
        assert {f["doc_id"] for f in listar_informes(lectora)} == {DOC_FIX, DOC_ML, DOC_SIN_ESCALA}
        pendientes = {i["doc_id"] for i in listar_informes(lectora, FiltroInformes(estado="pendiente"))}
        assert DOC_FIX in pendientes
        assert buscar_en_informe(lectora, ConsultaTextoInforme(doc_id=DOC_FIX, texto="mercado"))
        [ventas] = [p for p in listar_pendientes(lectora, FiltroPendientes(doc_id=DOC_SIN_ESCALA))
                    if p["dato"]["metric"] == "ventas"]

    with closing(base.escritura()) as escritora:
        registrar_revision(escritora, SolicitudRevision(
            doc_id=DOC_FIX, tipo_dato="informe", accion="corregir", revisor="revisor_demo",
            correccion=ResolucionInforme(cuit=CUIT_B, fecha_publicacion="2024-03-15")))
        if DOC_SIN_ESCALA in pendientes:  # el catálogo de la prueba no trae fechas
            registrar_revision(escritora, SolicitudRevision(
                doc_id=DOC_SIN_ESCALA, tipo_dato="informe", accion="corregir", revisor="revisor_demo",
                correccion=ResolucionInforme(fecha_publicacion="2024-03-16")))
        registrar_revision(escritora, SolicitudRevision(
            doc_id=DOC_SIN_ESCALA, tipo_dato="metrica", dato_id=ventas["dato_id"], accion="corregir",
            revisor="revisor_demo", correccion=CorreccionMetrica(escala="millones")))

    with closing(base.lectura()) as lectora:
        ficha_b = ficha_emisor(lectora, CUIT_B)
        assert {i["doc_id"] for i in ficha_b["informes"]} == {DOC_FIX, DOC_SIN_ESCALA}
        assert any(n["nota"] == "AAA(arg)" for n in ficha_b["calificaciones"])
        montos = [m for m in ficha_b["montos_por_informe"][DOC_SIN_ESCALA] if m["concepto"] == "ventas"]
        assert [(m["valor"], m["escala"]) for m in montos] == [(Decimal("1000"), "millones")]
        assert revision.historial(lectora, "metrica", ventas["dato_id"])[-1]["decision"] == "corregir"
        assert revision.resumen_corpus(lectora)["revisiones"] >= 1

    assert CliRunner().invoke(cli.app, ["extraer", "--all", "--force"]).exit_code == 0

    with closing(base.lectura()) as lectora:
        assert catalogo.fila(lectora, DOC_FIX)["cuit"] == CUIT_B
        pendientes = listar_informes(lectora, FiltroInformes(estado="pendiente"))
        assert DOC_FIX not in {i["doc_id"] for i in pendientes}
        nuevas = [p for p in listar_pendientes(lectora, FiltroPendientes(doc_id=DOC_SIN_ESCALA))
                  if p["dato"]["metric"] == "ventas"]
        assert nuevas and nuevas[0]["dato_id"] != ventas["dato_id"]
