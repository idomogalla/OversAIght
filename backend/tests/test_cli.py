"""CLI: nombres de corrida por defecto, subcomando parsear, opción --parser y parser registrado."""

import json
from types import SimpleNamespace

import pytest
from fixtures.docling_manual import construir_fix_partida, construir_moodys

from oversaight_agent import cli, ingesta
from oversaight_agent.evaluation import run
from oversaight_agent.parsing import ParsedDocument

CATALOGO = ("doc_id,file_name,sha256,issuer,agency,report_date,split\n"
            "DOC-1,informe.pdf,x,Emisor,FIX,2026-01-01,test\n")


@pytest.fixture
def catalogo(tmp_path, monkeypatch):
    """Catálogo de un documento y su PDF falso en tmp_path."""
    (tmp_path / "pdfs").mkdir()
    (tmp_path / "pdfs" / "informe.pdf").write_bytes(b"%PDF-1.4 falso")
    (tmp_path / "manifest.csv").write_text(CATALOGO, encoding="utf-8")
    monkeypatch.setitem(cli.DEFAULTS, "manifest", tmp_path / "manifest.csv")
    monkeypatch.setenv("OVERSAIGHT_DATA_DIR", str(tmp_path / "pdfs"))
    return tmp_path


def test_predict_con_semilla_suma_el_sufijo_al_nombre(monkeypatch, tmp_path):
    destinos = []
    monkeypatch.setattr(cli, "_model", lambda args: SimpleNamespace(model="gpt-5-mini"))
    monkeypatch.setattr(run, "predict", lambda *a, out_dir, **k: destinos.append(out_dir) or out_dir)

    assert cli.main(["predict", "--system", "zero_shot", "--seed", "2", "--runs", str(tmp_path)]) == 0
    assert destinos == [tmp_path / "zero_shot_gpt-5-mini_s2"]


def test_predict_con_parser_lo_suma_antes_de_la_semilla(monkeypatch, tmp_path):
    destinos = []
    modelo = SimpleNamespace(model="dots-studio/dots-3-note-preview:free")
    monkeypatch.setattr(cli, "_model", lambda args: modelo)
    monkeypatch.setattr(run, "predict", lambda *a, out_dir, **k: destinos.append(out_dir) or out_dir)

    casos = (("zero_shot", "docling"), ("zero_shot", "pdftotext"), ("zero_shot_pdf", "docling"))
    for sistema, parser in casos:
        assert cli.main(["predict", "--system", sistema, "--parser", parser, "--seed", "2",
                         "--runs", str(tmp_path)]) == 0
    assert destinos == [tmp_path / "zero_shot_dots-studio-dots-3-note-preview-free_docling_s2",
                        tmp_path / "zero_shot_dots-studio-dots-3-note-preview-free_pdftotext_s2",
                        tmp_path / "zero_shot_pdf_dots-studio-dots-3-note-preview-free_s2"]


def test_parsear_help_documenta_las_opciones(capsys):
    with pytest.raises(SystemExit):
        cli.main(["parsear", "--help"])
    ayuda = capsys.readouterr().out
    for opcion in ("--all", "--doc", "--force"):
        assert opcion in ayuda


@pytest.fixture
def docling_falso(catalogo, monkeypatch):
    """Reemplaza Docling por una conversión fija; devuelve los PDF convertidos."""
    conversiones = []

    def convertir(pdf, config):
        conversiones.append(pdf)
        return ingesta.Conversion(construir_moodys(), False, [], [], 0)

    monkeypatch.setattr(ingesta, "convertir", convertir)
    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: len(texto.split()))
    monkeypatch.setattr(ingesta, "dispositivo", lambda config: "cpu")
    monkeypatch.setattr(ingesta, "version", lambda paquete: "0.0.0")
    monkeypatch.setattr(ingesta, "CARPETA_ARTEFACTOS", catalogo / "artifacts")
    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", str(catalogo / "runs"))
    return conversiones


def _registros(catalogo) -> list[dict]:
    lineas = (catalogo / "runs" / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(linea) for linea in lineas]


def test_parsear_dos_veces_reutiliza_y_lo_registra(catalogo, docling_falso, capsys):
    assert cli.main(["parsear", "--doc", "DOC-1"]) == 0
    capsys.readouterr()
    assert cli.main(["parsear", "--doc", "DOC-1"]) == 0

    assert len(docling_falso) == 1, "la segunda corrida no reconvierte"
    assert "DOC-1: REUTILIZADO (convertido en " in capsys.readouterr().out
    registros = _registros(catalogo)
    assert [r["etapa"] for r in registros] == ["ingesta", "ingesta"]
    assert [r["extra"]["reutilizado"] for r in registros] == [False, True]
    assert registros[1]["extra"]["doc_id"] == "DOC-1"


def test_parsear_marca_los_documentos_de_una_invocacion_con_la_misma_corrida(catalogo, docling_falso):
    (catalogo / "pdfs" / "otro.pdf").write_bytes(b"%PDF-1.4 otro falso")
    with (catalogo / "manifest.csv").open("a", encoding="utf-8") as archivo:
        archivo.write("DOC-2,otro.pdf,y,Emisor,FIX,2026-02-01,test\n")

    assert cli.main(["parsear", "--all"]) == 0

    corridas = {r["extra"]["doc_id"]: r["extra"]["corrida"] for r in _registros(catalogo)}
    assert set(corridas) == {"DOC-1", "DOC-2"}
    assert corridas["DOC-1"] == corridas["DOC-2"]


def test_parsear_con_un_documento_en_error_devuelve_1(catalogo, docling_falso, monkeypatch):
    def falla(pdf, config):
        raise RuntimeError("Docling falló")

    monkeypatch.setattr(ingesta, "convertir", falla)

    assert cli.main(["parsear", "--doc", "DOC-1"]) == 1


def test_parsear_informa_y_registra_las_tablas_unidas(catalogo, docling_falso, monkeypatch, capsys):
    monkeypatch.setattr(ingesta, "convertir",
                        lambda pdf, config: ingesta.Conversion(construir_fix_partida(), False, [], [], 0))

    assert cli.main(["parsear", "--doc", "DOC-1"]) == 0

    salida = capsys.readouterr().out
    assert "DOC-1: OK" in salida and "- 1 tablas unidas" in salida
    assert "1 tablas unidas en 1 documento(s), 0 con la unión fallida" in salida
    registro = _registros(catalogo)[0]["extra"]
    assert (registro["tablas"], registro["tablas_unidas"]) == (2, 1)


def test_predict_con_parser_docling_lee_con_ese_backend(catalogo, monkeypatch):
    backends = []

    def parse_pdf(path, backend=None):
        backends.append(backend)
        return ParsedDocument(path=path, sha256="x", pages=["texto"], backend=backend, config_hash="abc")

    monkeypatch.setattr(run, "parse_pdf", parse_pdf)
    args = ["predict", "--system", "deterministic", "--parser", "docling", "--corpus", str(catalogo / "pdfs"),
            "--manifest", str(catalogo / "manifest.csv"), "--runs", str(catalogo / "runs")]

    assert cli.main(args) == 0
    assert backends == ["docling"]
    corrida = catalogo / "runs" / "deterministic_docling"
    meta = json.loads((corrida / "meta.json").read_text(encoding="utf-8"))
    prediccion = json.loads((corrida / "predictions" / "DOC-1.json").read_text(encoding="utf-8"))
    assert (meta["parser"], meta["config_hash"]) == ("docling", "abc")
    assert (prediccion["parser"], prediccion["config_hash"]) == ("docling", "abc")


@pytest.mark.parametrize("previo", [{"parser": "pdftotext"}, {}], ids=["otro parser", "sin parser"])
def test_predict_resume_con_otro_parser_falla_sin_procesar(catalogo, monkeypatch, previo):
    monkeypatch.setattr(run, "parse_pdf", lambda *a, **k: pytest.fail("no tenía que parsear"))
    predicciones = catalogo / "corrida" / "predictions"
    predicciones.mkdir(parents=True)
    (predicciones / "DOC-1.json").write_text(json.dumps({"doc_id": "DOC-1", **previo}), encoding="utf-8")

    with pytest.raises(run.ParserDistinto):
        run.predict("deterministic", corpus_dir=catalogo / "pdfs", manifest_path=catalogo / "manifest.csv",
                    out_dir=catalogo / "corrida", resume=True, parser="docling")
    assert not (catalogo / "corrida" / "meta.json").exists()


def test_predict_deterministic_registra_el_error_y_sigue(monkeypatch, tmp_path):
    (tmp_path / "manifest.csv").write_text(
        CATALOGO + "DOC-2,otro.pdf,y,Emisor,FIX,2026-02-01,test\n", encoding="utf-8")
    vistos = []

    def parse_pdf(pdf, backend=None):
        vistos.append(pdf.name)
        if pdf.name == "informe.pdf":
            raise ValueError("cita corta")
        return SimpleNamespace(config_hash=None)

    monkeypatch.setattr(run, "parse_pdf", parse_pdf)
    extraccion = SimpleNamespace(model_dump_json=lambda: "{}")
    monkeypatch.setattr(run, "extract_deterministic", lambda doc: extraccion)
    out = run.predict("deterministic", corpus_dir=tmp_path, manifest_path=tmp_path / "manifest.csv",
                      out_dir=tmp_path / "corrida")

    fallido = json.loads((out / "predictions" / "DOC-1.json").read_text(encoding="utf-8"))
    assert fallido["extraction"] is None and fallido["error"] == "ValueError: cita corta"
    assert vistos == ["informe.pdf", "otro.pdf"]
    assert (out / "meta.json").is_file()


def test_predict_cortado_deja_log_con_informe_y_traceback(monkeypatch, tmp_path):
    (tmp_path / "manifest.csv").write_text(
        CATALOGO + "DOC-2,otro.pdf,y,Emisor,FIX,2026-02-01,test\n", encoding="utf-8")

    def parse_pdf(pdf, backend=None):
        if pdf.name == "otro.pdf":
            raise KeyboardInterrupt  # no es Exception: el try de deterministic no lo atrapa
        return SimpleNamespace(config_hash=None)

    monkeypatch.setattr(run, "parse_pdf", parse_pdf)
    extraccion = SimpleNamespace(model_dump_json=lambda: "{}")
    monkeypatch.setattr(run, "extract_deterministic", lambda doc: extraccion)
    with pytest.raises(KeyboardInterrupt):
        cli.main(["predict", "--system", "deterministic", "--parser", "pdftotext", "--split", "all",
                  "--corpus", str(tmp_path), "--manifest", str(tmp_path / "manifest.csv"),
                  "--runs", str(tmp_path)])

    [log] = tmp_path.glob("predict_*.log")
    texto = log.read_text(encoding="utf-8")
    assert texto.rstrip().splitlines()[-1] == "KeyboardInterrupt"
    ultimo_inicio = [linea for linea in texto.splitlines() if linea.endswith(": empieza")][-1]
    assert "DOC-2" in ultimo_inicio and "La corrida se cortó" in texto and "Traceback" in texto
