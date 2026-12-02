"""Criterio 5 de D07: la tabla de decisión del router, sin autonomía por grupo. El gate (Clopper-Pearson)
sigue en el código, desactivado: se prueba su cuenta pura."""
import pytest
import yaml

from oversaight import router, rutas

AUTONOMIA_REPO = rutas.config_autonomia()  # antes de que `repo` mueva la raíz


def _entrada(**cambios) -> router.EntradaDato:
    """Una métrica limpia de las reglas: el router la aprueba."""
    datos = {"doc_id": "30500000003-EMISOR-FIX-20240315",
             "clave": "metrica|ebitda|2023-12|12|fiscal_year|ARS|",
             "tipo_dato": "metrica", "metodo": "regla", "origen_llm": None, "pendiente_extraccion": False,
             "incompleto": False, "duplicado": False, "incidencias_severidad": ()}
    return router.EntradaDato(**(datos | cambios))


@pytest.mark.parametrize(("cambios", "estado_informe", "esperado"), [
    ({}, "aprobado", ("aprobar", None)),
    ({"incidencias_severidad": ("bloquea",)}, "pendiente", ("revisar", "informe_pendiente")),
    ({"incidencias_severidad": ("bloquea",), "duplicado": True}, "aprobado", ("bloquear", "bloqueado")),
    ({"duplicado": True, "metodo": "llm"}, "aprobado", ("revisar", "duplicado")),
    ({"metodo": "llm", "origen_llm": "null"}, "aprobado", ("revisar", "llm")),
    ({"origen_llm": "incidencia"}, "aprobado", ("revisar", "llm")),
    ({"sin_cierre": True}, "aprobado", ("revisar", "duda_router")),
    ({"pendiente_extraccion": True}, "aprobado", ("revisar", "duda_router")),
    ({"incidencias_severidad": ("revision",)}, "aprobado", ("revisar", "duda_router")),
    ({"metodo": None}, "aprobado", ("revisar", "duda_router")),
    ({"tipo_dato": "factor", "incompleto": True}, "aprobado", ("revisar", "duda_router")),
])
def test_el_router_aprueba_solo_la_lectura_limpia_de_las_reglas(cambios, estado_informe, esperado):
    resultado = router.decidir(_entrada(**cambios), estado_informe)
    assert (resultado.decision, resultado.motivo) == esperado


def test_un_null_del_llm_va_siempre_a_revision():
    def motivo(marca):
        return router.decidir_null(router.EntradaNull("k", "metricas", "metrica", "metrics.ebitda", marca))

    assert motivo("null_confirmado") == router.ResultadoRouter("revisar", "llm")
    assert motivo("llm_agotado") == router.ResultadoRouter("revisar", "llm_agotado")


def test_la_autonomia_viene_desactivada_y_el_yaml_del_repo_la_desactiva(repo):
    assert router.ConfigAutonomia().activa is False
    assert router.cargar_config().activa is False  # sin yaml en el repo de prueba
    del_repo = yaml.safe_load(AUTONOMIA_REPO.read_text(encoding="utf-8"))
    assert router.ConfigAutonomia.model_validate(del_repo).activa is False


def test_el_gate_habilita_con_la_cota_de_clopper_pearson():
    assert router.habilita(150, 0)
    assert not router.habilita(149, 0)
    assert router.habilita(300, 1)
    assert not router.habilita(300, 5)
    assert router.cota_error(300, 5) > 0.03


def test_el_sorteo_es_reproducible():
    claves = [f"clave-{i}" for i in range(2000)]
    primera = [router.sorteado("semilla", "DOC", k, 0.05) for k in claves]
    assert primera == [router.sorteado("semilla", "DOC", k, 0.05) for k in claves]
    assert 60 <= sum(primera) <= 140  # ~5 % sobre 2000
