"""Criterio 11 de D07a y 8 de D07b: `extraer` escribe cada informe en la base, con la categoría de cada
fragmento, y `cargar --run` de la misma corrida la deja igual."""
import json
import shutil
from contextlib import closing
from datetime import datetime

import pytest
from base_falsa import fila_catalogo, sembrar
from documentos_falsos import fix_integral, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, rutas, secciones
from oversaight.base import leer
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
MOODYS, FIX = "30500000003-EMISORA-ML-20240410", "30600000000-EMISORA-FIX-20240315"
DOCS = {MOODYS: ("MOODYS", moodys_portada), FIX: ("FIX", fix_integral)}


@pytest.mark.parametrize("estado", ["ausente", "v14", "sin filas"])
def test_los_comandos_indican_como_cargar_el_catalogo(repo, estado):
    if estado == "v14":
        with closing(base.escritura()) as conexion:
            base.migrar(conexion, hasta=14)
    elif estado == "sin filas":
        sembrar(fila_catalogo("DOC"))
        with closing(base.escritura()) as conexion:
            conexion.execute("DELETE FROM catalogo")
    (repo / "runs/corrida/predictions").mkdir(parents=True)
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    for comando in (["ingestar", "--all"], ["extraer", "--all"], ["monitorear", "--doc", "DOC"],
                    ["evaluar", "--run", "corrida"], ["descargar"]):  # `autonomia`, desactivada, no la lee
        resultado = CliRunner().invoke(cli.app, comando)
        assert resultado.exit_code != 0, comando
        mensaje = resultado.output
        assert "cargar --catalogo" in mensaje, mensaje

# Lo que tiene que ser igual después de recargar la misma corrida (sin la fecha de cada versión).
TABLAS = {
    "catalogo": "SELECT doc_id, cuit, calificadora, fecha, fecha_impresa, extraccion_id FROM catalogo",
    "metrica": "SELECT doc_id, metrica_id, version, etapa, concepto, valor, pagina, cita, bloque_ref, ruteo, "
               "motivo FROM metrica",
    "nota": "SELECT doc_id, calificacion_id, version, etapa, nota, pagina, cita, ruteo FROM calificacion",
    "fragmento": "SELECT doc_id, orden, seccion, pagina_desde, texto, bloque_refs, categoria FROM fragmento",
}


def _convertir(pdf, config):
    """Convertidor falso que devuelve el informe de cada PDF según su nombre."""
    return Conversion({nombre: doc for nombre, doc in DOCS.values()}[pdf.stem](), (), "cpu", "falso", ())


@pytest.fixture
def ingerido(repo, monkeypatch):
    """Catálogo con CUIT y fecha en el `doc_id`, la configuración del sistema y la ingesta ya hecha."""
    (repo / "data/corpus/pdf").mkdir(parents=True)
    filas = []
    for doc_id, (nombre, _) in DOCS.items():
        (repo / f"data/corpus/pdf/{nombre}.pdf").write_bytes(pdf_vacio(nombre))
        filas.append(fila_catalogo(doc_id, archivo=f"{nombre}.pdf", cuit=doc_id.split("-")[0]))
    sembrar(*filas)
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    shutil.copy(CONFIG_REAL / "escalas.yaml", repo / "config/sistema/escalas.yaml")
    shutil.copy(CONFIG_REAL / "secciones.yaml", repo / "config/sistema/secciones.yaml")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    monkeypatch.setattr(cli, "convertir", _convertir)
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    return repo


def _volcado() -> dict[str, list[tuple]]:
    conexion = base.lectura()
    volcado = {tabla: sorted(tuple(fila) for fila in conexion.execute(sql)) for tabla, sql in TABLAS.items()}
    conexion.close()
    return volcado


def test_extraer_escribe_en_la_base_y_cargar_la_reconstruye_igual(ingerido):
    resultado = CliRunner().invoke(cli.app, ["extraer", "--all"])
    assert resultado.exit_code == 0, resultado.output

    volcado = _volcado()
    with closing(base.lectura()) as conexion:
        assert {leer.informe(conexion, doc_id)["estado"] for doc_id in DOCS} == {"aprobado"}
        assert {doc_id for doc_id in DOCS if leer.hechos_de(conexion, doc_id)} == {MOODYS}
    assert all(pagina and cita for *_, pagina, cita, _, _, _ in volcado["metrica"])
    assert ("AAA(arg)" in {nota for doc_id, *_, nota, _, _, _ in volcado["nota"] if doc_id == FIX})
    titulos = {(doc_id, seccion) for doc_id, _, seccion, *_ in volcado["fragmento"]}
    assert (MOODYS, "Fundamentos de la calificación") in titulos
    assert not [f for f in volcado["fragmento"] if "Página" in f[4] or "CORPORATIVOS" in f[4]]  # furniture
    reglas, calificadoras = secciones.cargar(), {MOODYS: "Moody's Local AR", FIX: "FIX SCR"}
    # cada fragmento lleva la categoría de su título, no la que la migración pone por defecto
    assert all(categoria == reglas.categoria(calificadoras[doc_id], seccion)
               for doc_id, _, seccion, *_, categoria in volcado["fragmento"])
    categorias = {(doc_id, seccion): categoria for doc_id, _, seccion, *_, categoria in volcado["fragmento"]}
    assert categorias[(MOODYS, "Fundamentos de la calificación")] == "fundamentos"
    assert categorias[(MOODYS, "Factores que podrían generar una baja")] == "sensibilidad"
    assert categorias[(FIX, "Factores relevantes de la calificación")] == "fundamentos"

    corrida = max(ingerido.glob("runs/*-extraccion-*")).name
    resultado = CliRunner().invoke(cli.app, ["cargar", "--run", corrida])
    assert resultado.exit_code == 0, resultado.output
    assert _volcado() == volcado


def test_cargar_en_otra_base_conserva_el_reloj_y_el_commit_de_la_extraccion(ingerido, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_COMMIT", "abc123")
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    corrida = max(ingerido.glob("runs/*-extraccion-*"))
    monkeypatch.setenv("OVERSAIGHT_BASE", str(ingerido / "otra.sqlite"))
    monkeypatch.setenv("OVERSAIGHT_COMMIT", "otro")
    sembrar(*(fila_catalogo(doc_id, archivo=f"{nombre}.pdf", cuit=doc_id.split("-")[0])
              for doc_id, (nombre, _) in DOCS.items()))

    for _ in range(2):  # la segunda es una recarga idéntica
        resultado = CliRunner().invoke(cli.app, ["cargar", "--run", corrida.name])
        assert resultado.exit_code == 0, resultado.output

    meta = json.loads((corrida / "meta.json").read_text(encoding="utf-8"))
    segundos = [datetime.fromisoformat(meta[c]).isoformat(timespec="seconds")
                for c in ("started_at", "finished_at")]
    with closing(base.lectura()) as conexion:
        fila = conexion.execute("SELECT inicio, fin, commit_git FROM ejecucion WHERE ejecucion_id = ?",
                                (corrida.name,)).fetchone()
    assert tuple(fila) == (*segundos, "abc123")
    # Solo la primera carga publica decisiones del router: la recarga idéntica no aplicó ninguna.
    routers = [list((c / "router").glob("*.json")) for c in ingerido.glob("runs/*-carga-*")]
    assert sorted(map(len, routers)) == [0, len(DOCS)]
