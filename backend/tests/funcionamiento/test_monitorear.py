"""Criterios 5 y 11 de D0h y 6, 8 y 10 de D0j: `oversaight monitorear` de punta a punta, con la fixture y un
LLM falso."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta

import pytest
from monitoreo_falso import CUIT, cargar, doc_id, llamada, paginas, preparar
from typer.testing import CliRunner

from oversaight import base, descarga, llm, lotes, rutas
from oversaight.base import escribir
from oversaight.cli import app
from oversaight.llm import LLMFalso
from oversaight.monitoreo import recorrido, trazas

VIEJO, ANTERIOR, NUEVO = doc_id("2022-03-15"), doc_id("2023-03-15"), doc_id("2024-03-15")
CITA = "La baja refleja el aumento del endeudamiento y la menor liquidez del emisor."
TEXTO_PRIVADO = "Párrafo del informe que no debe salir en los eventos"


@pytest.mark.parametrize("bloqueada", [False, True])
@pytest.mark.parametrize(("comando", "argumentos", "modulo", "operacion"), [
    ("descargar", [], descarga, "presentaciones"),
    ("extraer", ["--all", "--force"], lotes, "ejecutar"),
    ("monitorear", ["--doc", NUEVO], recorrido, "ejecutar"),
])
def test_la_corrida_cortada_registra_inicio_fin_y_commit(repo, monkeypatch, comando, argumentos,
                                                        modulo, operacion, bloqueada):
    preparar(repo, [NUEVO])
    if comando == "monitorear":
        cargar(repo, NUEVO, "AA(arg)", paginas("Emisor AA(arg)"))
    monkeypatch.setenv("OVERSAIGHT_COMMIT", "abc123")
    consulta = "SELECT inicio, fin, commit_git FROM ejecucion WHERE comando = ?"
    durante = []
    abrir = base.escritura

    def escritura_rapida(ruta=None):
        con = abrir(ruta)
        con.execute("PRAGMA busy_timeout = 20")
        return con

    def cortar(*args, **kwargs):
        with closing(base.lectura()) as con:
            durante.extend(tuple(f) for f in con.execute(consulta, (comando,)))
        if bloqueada:
            escritor.execute("BEGIN IMMEDIATE")
        raise RuntimeError("corrida cortada")

    monkeypatch.setattr(modulo, operacion, cortar)
    monkeypatch.setattr(base, "escritura", escritura_rapida)
    with closing(base.escritura()) as escritor:
        escribir.ejecucion(escritor, "historica-sin-cierre", "completar")
        res = CliRunner().invoke(app, [comando, *argumentos])
        termino = datetime.now().isoformat(timespec="seconds")
    assert res.exit_code == 1
    # Un fin que no pudo registrarse se avisa, pero no tapa el error de la corrida.
    assert isinstance(res.exception, RuntimeError) and str(res.exception) == "corrida cortada"
    if bloqueada:
        assert "La próxima escritura aplicará los cierres pendientes" in res.output
        copia = repo / "otra.sqlite"
        base.copiar(copia)
        with closing(base.escritura(copia)) as con:
            assert con.execute(consulta, (comando,)).fetchone()["fin"] is None

        # La reparación ocurre en otro segundo y dos escritores pueden intentarla a la vez.
        time.sleep(1.01)

        def reparar():
            with closing(base.escritura()) as con:
                return con.execute(consulta, (comando,)).fetchone()["fin"]

        with ThreadPoolExecutor(2) as hilos:
            a, b = [hilos.submit(reparar) for _ in range(2)]
            assert a.result() == b.result()
        with closing(base.escritura()) as con:
            sql = "SELECT ejecucion_id FROM ejecucion WHERE comando = ?"
            run_id, = con.execute(sql, (comando,)).fetchone()
            escribir.fin_ejecucion(con, run_id)  # repetir el cierre tampoco cambia la primera hora confirmada
    with closing(base.lectura()) as con:
        [(inicio, fin, commit_git)] = con.execute(consulta, (comando,))
        historica, = con.execute("SELECT fin FROM ejecucion WHERE comando = 'completar'").fetchone()
        assert historica is None
    assert durante == [(inicio, None, "abc123")]
    assert inicio and fin and inicio <= fin <= termino and commit_git == "abc123"


@pytest.mark.parametrize(("split", "entorno", "mensaje"), [
    ("holdout", "desarrollo", "holdout"), ("holdout", "produccion", "oversaight extraer"),
    ("dev", "desarrollo", "oversaight extraer"), ("test", "desarrollo", "benchmark"),
    ("test", "produccion", "oversaight extraer"), ("produccion", "desarrollo", "oversaight extraer")])
def test_monitorear_filtra_segun_el_entorno(repo, monkeypatch, split, entorno, mensaje):
    preparar(repo, [NUEVO], split=split)
    monkeypatch.setenv("OVERSAIGHT_ENTORNO", entorno)
    resultado = CliRunner().invoke(app, ["monitorear", "--doc", NUEVO])
    assert resultado.exit_code != 0 and mensaje in resultado.output


def _respuestas() -> list:
    causa = {"enunciado": "Suba del endeudamiento", "doc_id": NUEVO, "pagina": 2, "cita": CITA}
    return [llamada("cargar_skill", 1, nombre="analizar_causas"), llamada("leer_informe", 2, doc_id=NUEVO),
            llamada("leer_informe", 3, doc_id=ANTERIOR), llamada("consultar_historial", 4),
            llamada("cargar_skill", 5, nombre="redactar_alerta"),
            llamada("entregar_analisis", 6, causas=[causa],
                    resumen="La nota bajó de AA(arg) a A+(arg), 2 notches, con un apalancamiento de 3,2x.")]


def test_monitorear_un_downgrade_deja_json_eventos_y_run_de_mlflow(repo, monkeypatch):
    """Criterio 11 de D0h y 6 de D0j (`ejecutado_en`, `mlflow_run_id` y `nuevo.cuit` en el JSON)."""
    preparar(repo, [VIEJO, ANTERIOR, NUEVO])
    cargar(repo, VIEJO, "AA(arg)", paginas("Emisor AA(arg)", TEXTO_PRIVADO))
    cargar(repo, ANTERIOR, "AA(arg)", paginas("Emisor AA(arg)", "Perspectiva estable."))
    cargar(repo, NUEVO, "A+(arg)", paginas("Emisor A+(arg)", CITA))
    falso = LLMFalso(respuestas=_respuestas())
    monkeypatch.setattr(llm, "modelo", lambda config: falso)

    resultado = CliRunner().invoke(app, ["monitorear", "--doc", NUEVO])

    assert resultado.exit_code == 0, resultado.output
    [carpeta] = (repo / "runs").iterdir()
    datos = json.loads((carpeta / "alertas" / f"{NUEVO}.json").read_text(encoding="utf-8"))
    assert (datos["alerta"], datos["motivo"], datos["nuevo"]["notas"][0]["notches"]) == (True, "downgrade", 2)
    assert not {"comparaciones", "detalle", "motivo_sin_causas"} & set(datos) and datos["duracion_s"] > 0
    assert [p["doc_id"] for p in datos["previos"]] == [ANTERIOR, VIEJO]
    assert [(c["doc_id"], c["pagina"], c["cita"]) for c in datos["causas"]] == [(NUEVO, 2, CITA)]
    assert (datos["resumen"]["origen"], datos["resumen"]["descartado"], datos["causas_descartadas"]) == (
        "llm", None, [])
    assert datos["versiones"]["skills"] == {"analizar_causas": "2", "redactar_alerta": "2"}
    assert datos["modelo"] == llm.cargar_config("monitoreo").model_dump() | {
        "endpoint": "https://openrouter.ai/api/v1", "respondio": ["openai/gpt-6-luna-20260101"]}
    uso = datos["uso"]
    assert (uso["llamadas"], uso["tokens_entrada"], uso["tokens_cache"], uso["tokens_cache_escrita"]) == (
        6, 6000, 0, 0)
    assert isinstance(uso["duracion_llm_s"], float)

    eventos = (carpeta / "eventos.jsonl").read_text(encoding="utf-8")
    assert TEXTO_PRIVADO not in eventos and CITA not in eventos
    etapas = [json.loads(linea)["etapa"] for linea in eventos.splitlines()]
    assert {"deteccion", "analisis", "llm", "salida"} <= set(etapas) and etapas.count("llm") == 6
    llamadas = [json.loads(linea) for linea in eventos.splitlines() if json.loads(linea)["etapa"] == "llm"]
    assert all(isinstance(e["tokens_entrada"], int) and isinstance(e["costo_usd"], float) for e in llamadas)
    assert all(isinstance(e["duracion_ms"], int) and e["modelo_respondio"] == "openai/gpt-6-luna-20260101"
               for e in llamadas)

    mlflow = trazas._mlflow()
    [run] = mlflow.search_runs(experiment_names=[trazas.EXPERIMENTO], output_format="list")
    parametros = {"doc_id": NUEVO, "proveedor": "openrouter", "modelo": "openai/gpt-6-luna",
                  "temperatura": "0.0", "seed": "1", "prompt": "1", "skill_analizar_causas": "2",
                  "skill_redactar_alerta": "2"}
    assert parametros.items() <= run.data.params.items()
    metricas = run.data.metrics
    assert (metricas["alerta"], metricas["notches"], metricas["causas_propuestas"]) == (1, 2, 1)
    assert (metricas["causas_aceptadas"], metricas["llamadas_llm"]) == (1, 6)
    assert metricas["tokens_entrada"] == 6000
    assert metricas["costo_usd"] > 0 and metricas["latencia_s"] == datos["duracion_s"]
    assert mlflow.search_traces(locations=[run.info.experiment_id], return_type="list")
    assert datos["mlflow_run_id"] == run.info.run_id and datos["nuevo"]["cuit"] == CUIT
    ejecutado_en = datetime.fromisoformat(datos["ejecutado_en"])
    assert ejecutado_en.isoformat(timespec="seconds") == datos["ejecutado_en"]
    assert ejecutado_en.utcoffset() == timedelta(0)  # en UTC: ordena igual entre el servidor y una notebook


def _contar(tabla: str) -> int:
    with closing(base.lectura()) as conexion:
        return conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]


def _downgrade(repo, monkeypatch) -> None:
    cargar(repo, ANTERIOR, "AA(arg)", paginas("Emisor AA(arg)", "Perspectiva estable."))
    cargar(repo, NUEVO, "A+(arg)", paginas("Emisor A+(arg)", CITA))
    falso = LLMFalso(respuestas=_respuestas())
    monkeypatch.setattr(llm, "modelo", lambda config: falso)


@pytest.mark.parametrize("fallo", ["insertar causa", "base bloqueada"])
def test_si_la_base_falla_queda_el_json_sin_filas_y_sale_con_1(repo, monkeypatch, fallo):
    """Un error en la transacción o un bloqueo que dura hasta el cierre dejan el JSON recuperable."""
    preparar(repo, [ANTERIOR, NUEVO])
    _downgrade(repo, monkeypatch)
    with closing(base.escritura()) as conexion:
        if fallo == "insertar causa":
            conexion.execute("CREATE TRIGGER falla BEFORE INSERT ON monitoreo_causa "
                             "BEGIN SELECT RAISE(ABORT, 'falla simulada'); END")
        else:
            guardar = recorrido.guardar

            def bloquear(corrida, escritura, datos):
                conexion.execute("BEGIN IMMEDIATE")
                escritura.execute("PRAGMA busy_timeout = 10")
                return guardar(corrida, escritura, datos)

            monkeypatch.setattr(recorrido, "guardar", bloquear)
        resultado = CliRunner().invoke(app, ["monitorear", "--doc", NUEVO])

    assert resultado.exit_code == 1
    [carpeta] = (repo / "runs").iterdir()
    assert (carpeta / "alertas" / f"{NUEVO}.json").is_file()
    assert f"cargar --run {carpeta.name}" in resultado.output
    assert isinstance(resultado.exception, SystemExit)
    assert (_contar("monitoreo"), _contar("monitoreo_causa")) == (0, 0)
    with closing(base.lectura()) as con:
        fin = con.execute("SELECT fin FROM ejecucion WHERE ejecucion_id = ?", (carpeta.name,)).fetchone()[0]
        assert (fin is None) == (fallo == "base bloqueada")
    if fallo == "insertar causa":
        with closing(base.escritura()) as con:
            con.execute("DROP TRIGGER falla")
    recuperado = CliRunner().invoke(app, ["cargar", "--run", carpeta.name])
    assert recuperado.exit_code == 0 and (_contar("monitoreo"), _contar("monitoreo_causa")) == (1, 1)
    with closing(base.lectura()) as con:
        assert con.execute("SELECT fin FROM ejecucion WHERE ejecucion_id = ?", (carpeta.name,)).fetchone()[0]


def test_monitorear_deja_cada_ejecucion_en_la_base_y_cargar_no_la_repite(repo, monkeypatch):
    """Criterio 10 de D0j: un downgrade y un informe sin cambio; `cargar --run` sobre cada corrida saltea,
    también con la carpeta como ruta absoluta con barra final (el `run_id` es el nombre de la carpeta)."""
    anterior_ml, nuevo_ml = doc_id("2023-05-10", "ML"), doc_id("2024-05-10", "ML")
    preparar(repo, [ANTERIOR, NUEVO, anterior_ml, nuevo_ml])
    _downgrade(repo, monkeypatch)
    for doc in (anterior_ml, nuevo_ml):
        cargar(repo, doc, "BBB.ar", paginas("Emisor BBB.ar"))
    for doc in (NUEVO, nuevo_ml):
        resultado = CliRunner().invoke(app, ["monitorear", "--doc", doc])
        assert resultado.exit_code == 0, resultado.output
    with closing(base.lectura()) as conexion:
        filas = conexion.execute("SELECT doc_id, motivo FROM v_ultimo_monitoreo ORDER BY doc_id").fetchall()
    assert [tuple(f) for f in filas] == sorted([(NUEVO, "downgrade"), (nuevo_ml, "sin_cambio")])

    for corrida in sorted(c.name for c in (repo / "runs").iterdir()):
        for escrita in (corrida, f"{rutas.carpeta_corridas() / corrida}/"):
            resultado = CliRunner().invoke(app, ["cargar", "--run", escrita])
            assert resultado.exit_code == 0, resultado.output
            assert "1 documento(s), 1 ya en la base, 0 con error" in resultado.output
    assert (_contar("monitoreo"), _contar("monitoreo_causa")) == (2, 1)
    with closing(base.lectura()) as conexion:  # cada corrida de `monitorear` queda en `ejecucion`
        ejecuciones = conexion.execute("SELECT fin IS NOT NULL FROM ejecucion WHERE comando = 'monitorear'")
        assert [f[0] for f in ejecuciones] == [1, 1]
