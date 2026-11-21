"""El CLI parsea sin llamar a un modelo."""

from typer.testing import CliRunner

from oversaight_agent.cli import app

runner = CliRunner()


def test_help_lista_los_tres_comandos():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in ("ingest", "predict", "score"):
        assert name in result.stdout


def test_predict_exige_system():
    result = runner.invoke(app, ["predict"])
    assert result.exit_code != 0


def test_predict_rechaza_un_sistema_desconocido():
    result = runner.invoke(app, ["predict", "--system", "otro"])
    assert result.exit_code != 0


def test_ingest_exige_al_menos_un_pdf():
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code != 0


def test_score_exige_un_directorio():
    result = runner.invoke(app, ["score"])
    assert result.exit_code != 0
