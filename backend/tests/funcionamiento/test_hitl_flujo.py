"""Test de funcionamiento punta a punta: ingesta + extracción -> revisión HITL -> re-extracción."""
import shutil
from decimal import Decimal

from documentos_falsos import fix_con_tabla, fix_integral, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, revision, rutas
from oversaight.ingesta.conversion import Conversion
from oversaight.revision import (
    ConsultaTextoInforme,
    CorreccionMetrica,
    FiltroInformes,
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
DOC_ML = f"{CUIT_A}-EMISORA-ML-20240410"
DOC_FIX = f"{CUIT_B}-EMISORA-FIX-20240315"
DOC_SIN_ESCALA = f"{CUIT_B}-TABLA-FIX-20240316"


def _fix_sin_escala():
    return fix_con_tabla([["Resumen Financiero", "dic-23"], ["Ventas", "1.000"]],
                         textos=("Margen operativo estable.",))


def _preparar_repo(repo, monkeypatch):
    (repo / "data/corpus/pdf").mkdir(parents=True)
    docs = {
        DOC_ML: ("MOODYS", moodys_portada, CUIT_A),
        DOC_FIX: ("FIX", fix_integral, ""),
        DOC_SIN_ESCALA: ("TABLA", _fix_sin_escala, CUIT_B),
    }
    filas = ["doc_id,file_name,cuit"]
    for doc_id, (nombre, _, cuit) in docs.items():
        (repo / f"data/corpus/pdf/{nombre}.pdf").write_bytes(pdf_vacio(nombre))
        filas.append(f"{doc_id},{nombre}.pdf,{cuit}")
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")
    shutil.copy(CONFIG_REAL / "secciones.yaml", repo / "config/sistema/secciones.yaml")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    convertidos = {"MOODYS": moodys_portada, "FIX": fix_integral, "TABLA": _fix_sin_escala}
    monkeypatch.setattr(
        cli, "convertir", lambda pdf, _: Conversion(convertidos[pdf.stem](), (), "cpu", "falso", ()),
    )


def test_flujo_hitl_completo_sobrevive_a_reextraccion(repo, monkeypatch):
    _preparar_repo(repo, monkeypatch)
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    lectora = base.lectura()
    try:
        infs_pend = listar_informes(lectora, FiltroInformes(estado_efectivo="pendiente"))
        assert {i["doc_id"] for i in infs_pend} == {DOC_FIX, DOC_SIN_ESCALA}
        assert buscar_en_informe(lectora, ConsultaTextoInforme(doc_id=DOC_FIX, texto="mercado"))
        pend_tabla = listar_pendientes(lectora)
        metrica_pend = next(
            p for p in pend_tabla if p["doc_id"] == DOC_SIN_ESCALA and p["tipo_dato"] == "metrica"
        )
    finally:
        lectora.close()

    escritora = base.escritura()
    try:
        registrar_revision(escritora, SolicitudRevision(
            doc_id=DOC_FIX, clave="informe", tipo_dato="informe", accion="corregir",
            revisor="revisor_demo", correccion=ResolucionInforme(cuit=CUIT_B, fecha_publicacion="2024-03-15"),
        ))
        registrar_revision(escritora, SolicitudRevision(
            doc_id=DOC_SIN_ESCALA, clave="informe", tipo_dato="informe",
            accion="confirmar", revisor="revisor_demo",
        ))
        registrar_revision(escritora, SolicitudRevision(
            doc_id=metrica_pend["doc_id"], clave=metrica_pend["clave"], tipo_dato="metrica",
            accion="corregir", revisor="revisor_demo",
            correccion=CorreccionMetrica(escala="millones"),
        ))
    finally:
        escritora.close()

    # Re-correr extraer sobre todo el corpus conserva las resoluciones y el dato corregido.
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    lectora = base.lectura()
    try:
        ficha_b = ficha_emisor(lectora, CUIT_B)
        assert {i["doc_id"] for i in ficha_b["informes"]} == {DOC_FIX, DOC_SIN_ESCALA}
        assert any(n["nota"] == "AAA(arg)" for n in ficha_b["calificaciones"])
        ventas = [m for m in ficha_b["montos_por_informe"][DOC_SIN_ESCALA] if m["concepto"] == "ventas"]
        assert [(v["valor"], v["escala"]) for v in ventas] == [(Decimal("1000"), "millones")]
        assert revision.resumen_corpus(lectora)["informes"]["corregidos"] == 1
    finally:
        lectora.close()


def test_criterio_6_reauditoria_flujo_completo(repo, monkeypatch):
    _preparar_repo(repo, monkeypatch)
    config = repo / "config/sistema/autonomia.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("tasa_reauditoria: 1.0\n", encoding="utf-8")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    escritora = base.escritura()
    try:
        pend = next(
            p for p in listar_pendientes(escritora)
            if p["doc_id"] == DOC_SIN_ESCALA and p["tipo_dato"] == "metrica"
        )
        escritora.execute(
            "UPDATE pendiente SET motivo = 'candidato_en_calibracion', grupo = 'FIX SCR · metrica · regla', "
            "version = 'v1' WHERE doc_id = ? AND clave = ?",
            (pend["doc_id"], pend["clave"]),
        )
        escritora.commit()
        registrar_revision(escritora, SolicitudRevision(
            doc_id=DOC_SIN_ESCALA, clave="informe", tipo_dato="informe",
            accion="confirmar", revisor="ana",
        ))
        registrar_revision(escritora, SolicitudRevision(
            doc_id=pend["doc_id"], clave=pend["clave"], tipo_dato="metrica",
            accion="corregir", revisor="ana", correccion=CorreccionMetrica(escala="millones"),
        ))
        registrar_revision(escritora, SolicitudRevision(
            doc_id=pend["doc_id"], clave=pend["clave"], tipo_dato="metrica",
            accion="confirmar", revisor="bruno", ronda=2,
        ))
        filas = escritora.execute(
            "SELECT ronda, decision, revisor FROM decision WHERE doc_id = ? AND clave = ? ORDER BY id",
            (pend["doc_id"], pend["clave"]),
        ).fetchall()
        assert [(f["ronda"], f["decision"], f["revisor"]) for f in filas] == [
            (1, "corregir", "ana"), (2, "confirmar", "bruno"),
        ]
    finally:
        escritora.close()

    lectora = base.lectura()
    try:
        ficha_b = ficha_emisor(lectora, CUIT_B)
        ventas = [m for m in ficha_b["montos_por_informe"][DOC_SIN_ESCALA] if m["concepto"] == "ventas"]
        assert [(v["valor"], v["escala"]) for v in ventas] == [(Decimal("1000"), "millones")]
    finally:
        lectora.close()

    res_auto = CliRunner().invoke(cli.app, ["autonomia"])
    assert res_auto.exit_code == 0, res_auto.output
    assert "n=1 | errores=1" in res_auto.output
    assert "Re-auditoría (n=1): acción=0.0% | exacto=0.0%" in res_auto.output

