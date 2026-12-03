"""Tests de funcionamiento con AppTest para `frontend/componentes/tarjetas_alerta.py` sobre SQLite v19."""
import json
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import fila_catalogo, sembrar

streamlit_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = streamlit_testing.AppTest

from oversaight import base  # noqa: E402
from oversaight.base import ejecuciones, escribir  # noqa: E402

FRONTEND = str(Path(__file__).resolve().parents[3] / "frontend")
CUIT = "30500000003"
DOC_PREV = f"{CUIT}-EMISORA-FIX-20240115"
DOC_BAJA = f"{CUIT}-EMISORA-FIX-20240615"
DOC_OK = f"{CUIT}-EMISORA-FIX-20240915"
EXT_BAJA = "run-ext-baja"
EXT_OK = "run-ext-ok"


def _crear_base_monitoreo(carpeta: Path) -> Path:
    """Crea una base SQLite migrada a v19 con emisor, catálogo, ejecución, 1 alerta y 1 sin alerta."""
    db = carpeta / "monitoreo_demo.sqlite"
    sembrar(
        fila_catalogo(DOC_PREV, cuit=CUIT, fecha="2024-01-15", razon_social="Emisora Andina S.A."),
        fila_catalogo(DOC_BAJA, cuit=CUIT, fecha="2024-06-15", razon_social="Emisora Andina S.A."),
        fila_catalogo(DOC_OK, cuit=CUIT, fecha="2024-09-15", razon_social="Emisora Andina S.A."),
        ruta=db,
    )
    with closing(base.escritura(db)) as con:
        base.migrar(con)
        assert base.version(con) == 19
        con.execute(
            "INSERT OR REPLACE INTO emisor (cuit, nombre) VALUES (?, ?)",
            (CUIT, "Emisora Andina S.A."),
        )
        for run_id, comando in (
            (EXT_BAJA, "extraer"),
            (EXT_OK, "extraer"),
            ("run-mon-1", "monitorear"),
            ("run-mon-2", "monitorear"),
        ):
            escribir.ejecucion(con, run_id, comando, commit_git="abc1234", config_hash="cfg01")
            escribir.fin_ejecucion(con, run_id)
        con.execute(
            "UPDATE catalogo SET extraccion_id = ?, completado_id = ? WHERE doc_id = ?",
            (EXT_BAJA, EXT_BAJA, DOC_BAJA),
        )
        con.execute(
            "UPDATE catalogo SET extraccion_id = ?, completado_id = ? WHERE doc_id = ?",
            (EXT_OK, EXT_OK, DOC_OK),
        )

        alerta_json = {
            "doc_id": DOC_BAJA,
            "extraccion_id": EXT_BAJA,
            "alerta": True,
            "motivo": "downgrade",
            "ejecutado_en": "2024-06-16T12:00:00+00:00",
            "mlflow_run_id": "mlf-001",
            "duracion_s": 8.4,
            "nuevo": {
                "cuit": CUIT,
                "doc_id": DOC_BAJA,
                "calificadora": "FIX SCR",
                "fecha_publicacion": "2024-06-15",
                "estado": "aprobado",
                "notas": [{
                    "tipo_instrumento": "issuer_long_term",
                    "alcance_moneda": "local",
                    "instrumento": "Emisor",
                    "nota": "A(arg)",
                    "perspectiva": "negativa",
                    "notches": 2,
                }],
            },
            "previos": [{
                "doc_id": DOC_PREV,
                "calificadora": "FIX SCR",
                "fecha_publicacion": "2024-01-15",
                "estado": "aprobado",
                "notas": [{
                    "tipo_instrumento": "issuer_long_term",
                    "alcance_moneda": "local",
                    "instrumento": "Emisor",
                    "nota": "AA-(arg)",
                    "perspectiva": "estable",
                }],
            }],
            "modelo": {"modelo": "openai/gpt-6-luna"},
            "versiones": {"prompt": "v1", "skills": {"analizar_causas": "1"}},
            "causas": [
                {
                    "enunciado": "Incremento sostenido del apalancamiento neto por mayor deuda financiera.",
                    "doc_id": DOC_BAJA,
                    "pagina": 3,
                    "cita": "El ratio Deuda Neta / EBITDA ascendió a 3,8x al cierre del semestre.",
                },
                {
                    "enunciado": "Compresión de márgenes operativos por caída en los volúmenes vendidos.",
                    "doc_id": DOC_BAJA,
                    "pagina": 5,
                    "cita": "El margen EBITDA se redujo al 14,2% frente al 21,0% del período previo.",
                },
            ],
            "causas_descartadas": [{
                "id": "1-3",
                "enunciado": "Supuesto incumplimiento de covenants no verificado en el texto.",
                "doc_id": DOC_BAJA,
                "pagina": 7,
                "cita": "Incumplimiento total de covenants bancarios.",
                "error": "cita_no_encontrada_en_pagina",
            }],
            "causas_propuestas": 3,
            "rondas_de_control": 2,
            "resumen": {
                "texto": (
                    "FIX SCR bajó la calificación de AA-(arg) a A(arg) (-2 notches) "
                    "por mayor apalancamiento."
                ),
                "origen": "llm",
            },
            "uso": {
                "llamadas": 3,
                "tokens_entrada": 4200,
                "tokens_salida": 380,
                "costo_usd": "0.0042",
                "duracion_llm_s": 5.1,
            },
        }
        ejecuciones.escribir(con, "run-mon-1", alerta_json)

        sin_alerta_json = {
            "doc_id": DOC_OK,
            "extraccion_id": EXT_OK,
            "alerta": False,
            "motivo": "sin_cambio",
            "ejecutado_en": "2024-09-16T10:30:00+00:00",
            "mlflow_run_id": "mlf-002",
            "duracion_s": 0.3,
            "nuevo": {
                "cuit": CUIT,
                "doc_id": DOC_OK,
                "calificadora": "FIX SCR",
                "fecha_publicacion": "2024-09-15",
                "estado": "aprobado",
                "notas": [{
                    "tipo_instrumento": "issuer_long_term",
                    "alcance_moneda": "local",
                    "instrumento": "Emisor",
                    "nota": "A(arg)",
                    "perspectiva": "estable",
                    "notches": 0,
                }],
            },
            "previos": [{
                "doc_id": DOC_BAJA,
                "calificadora": "FIX SCR",
                "fecha_publicacion": "2024-06-15",
                "estado": "aprobado",
                "notas": [{
                    "tipo_instrumento": "issuer_long_term",
                    "alcance_moneda": "local",
                    "instrumento": "Emisor",
                    "nota": "A(arg)",
                    "perspectiva": "negativa",
                }],
            }],
            "modelo": {"modelo": "openai/gpt-6-luna"},
            "versiones": {},
        }
        ejecuciones.escribir(con, "run-mon-2", sin_alerta_json)
        con.commit()
    return db


def _textos_markdown(at) -> str:
    return "\n".join(m.value for m in at.markdown)


def _textos_caption(at) -> str:
    return "\n".join(c.value for c in at.caption)


def test_render_lista_alertas_con_alerta_real_v19(repo):
    """`render_lista_alertas` lee desde `listar_alertas` en v19 y muestra KPIs, notas, origen y citas."""
    db = _crear_base_monitoreo(repo)

    def app(ruta_db: str, ruta_frontend: str) -> None:
        import sys
        from contextlib import closing
        from pathlib import Path

        if ruta_frontend not in sys.path:
            sys.path.insert(0, ruta_frontend)
        from componentes.tarjetas_alerta import render_lista_alertas

        from oversaight import base
        from oversaight.revision import listar_alertas

        with closing(base.lectura(Path(ruta_db))) as con:
            datos = listar_alertas(con)
        render_lista_alertas(datos["alertas"], mostrar_emisor=True)

    at = AppTest.from_function(
        app, kwargs={"ruta_db": str(db), "ruta_frontend": FRONTEND}, default_timeout=20,
    )
    at.run()

    assert not at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas == {"Alertas activas": "1", "Emisores afectados": "1", "Mayor baja": "-2 notches"}
    errores = "\n".join(e.value for e in at.error)
    assert "AA-(arg) → A(arg)" in errores and "-2 notches" in errores
    md = _textos_markdown(at)
    assert "Emisora Andina S.A." in md
    assert "FIX SCR bajó la calificación" in md
    assert "Deuda Neta / EBITDA ascendió a 3,8x" in md
    assert "margen EBITDA se redujo al 14,2%" in md
    assert "> «" in md
    assert "LLM verificado" in md


def test_render_lista_alertas_vacia():
    """`render_lista_alertas([])` muestra un estado vacío limpio sin excepciones."""

    def app(ruta_frontend: str) -> None:
        import sys

        if ruta_frontend not in sys.path:
            sys.path.insert(0, ruta_frontend)
        from componentes.tarjetas_alerta import render_lista_alertas

        render_lista_alertas([])

    at = AppTest.from_function(app, kwargs={"ruta_frontend": FRONTEND}, default_timeout=15)
    at.run()

    assert not at.exception
    assert not at.metric
    assert len(at.info) == 1
    assert "No hay alertas" in at.info[0].value


def test_render_tarjeta_alerta_mostrar_emisor_y_modelos_pydantic(repo):
    """Respeta `mostrar_emisor`, muestra `extraccion_id`/descartes y acepta modelos Pydantic."""
    db = _crear_base_monitoreo(repo)

    def app(ruta_db: str, ruta_frontend: str, con_emisor: bool, como_pydantic: bool) -> None:
        import sys
        from contextlib import closing
        from pathlib import Path

        from pydantic import BaseModel

        if ruta_frontend not in sys.path:
            sys.path.insert(0, ruta_frontend)
        from componentes.tarjetas_alerta import render_tarjeta_alerta

        from oversaight import base

        with closing(base.lectura(Path(ruta_db))) as con:
            fila = dict(con.execute("SELECT * FROM v_alerta").fetchone())
            fila["nombre"] = "Emisora Andina S.A."
            causas = [dict(r) for r in con.execute(
                "SELECT * FROM monitoreo_causa WHERE monitoreo_id = ? ORDER BY aceptada DESC, orden",
                (fila["id"],),
            )]

        if como_pydantic:
            class CausaModelo(BaseModel):
                orden: int
                aceptada: int
                enunciado: str
                doc_id: str
                pagina: int | None
                cita: str | None
                error: str | None = None

            class AlertaModelo(BaseModel):
                doc_id: str
                extraccion_id: str | None = None
                cuit: str | None
                nombre: str | None
                calificadora: str | None
                fecha_publicacion: str | None
                fecha_anterior: str | None
                comparaciones: str
                notches_max: int | None
                resumen: str | None
                resumen_origen: str | None
                modelo: str | None
                tokens_entrada: int | None
                tokens_salida: int | None
                costo_usd: str | None
                duracion_ms: int | None

            render_tarjeta_alerta(
                AlertaModelo(**{k: fila[k] for k in AlertaModelo.model_fields}),
                [CausaModelo(**{k: c[k] for k in CausaModelo.model_fields}) for c in causas],
                mostrar_emisor=con_emisor,
            )
        else:
            render_tarjeta_alerta(fila, causas, mostrar_emisor=con_emisor)

    at_con = AppTest.from_function(
        app,
        kwargs={"ruta_db": str(db), "ruta_frontend": FRONTEND, "con_emisor": True, "como_pydantic": False},
        default_timeout=20,
    )
    at_con.run()
    assert not at_con.exception
    md_con = _textos_markdown(at_con)
    assert "Emisora Andina S.A." in md_con
    assert "cita_no_encontrada_en_pagina" in md_con
    assert "openai/gpt-6-luna" in md_con
    assert "USD 0.0042" in md_con
    assert EXT_BAJA in md_con

    at_sin = AppTest.from_function(
        app,
        kwargs={"ruta_db": str(db), "ruta_frontend": FRONTEND, "con_emisor": False, "como_pydantic": True},
        default_timeout=20,
    )
    at_sin.run()
    assert not at_sin.exception
    md_sin = _textos_markdown(at_sin)
    assert "Emisora Andina S.A." not in md_sin
    assert "Deuda Neta / EBITDA ascendió a 3,8x" in md_sin
    assert "cita_no_encontrada_en_pagina" in md_sin
    assert EXT_BAJA in md_sin


def test_render_estado_monitoreo_alerta_y_sin_alerta(repo):
    """`render_estado_monitoreo` delega cuando `alerta=1` y muestra estado normal cuando `alerta=0`."""
    db = _crear_base_monitoreo(repo)

    def app(ruta_db: str, ruta_frontend: str, doc_objetivo: str) -> None:
        import sys
        from contextlib import closing
        from pathlib import Path

        if ruta_frontend not in sys.path:
            sys.path.insert(0, ruta_frontend)
        from componentes.tarjetas_alerta import render_estado_monitoreo

        from oversaight import base

        with closing(base.lectura(Path(ruta_db))) as con:
            fila = dict(con.execute(
                "SELECT * FROM v_ultimo_monitoreo WHERE doc_id = ?", (doc_objetivo,),
            ).fetchone())
            causas = [dict(r) for r in con.execute(
                "SELECT * FROM monitoreo_causa WHERE monitoreo_id = ?", (fila["id"],),
            )]
        render_estado_monitoreo(fila, causas, mostrar_emisor=True)

    at_alerta = AppTest.from_function(
        app,
        kwargs={"ruta_db": str(db), "ruta_frontend": FRONTEND, "doc_objetivo": DOC_BAJA},
        default_timeout=20,
    )
    at_alerta.run()
    assert not at_alerta.exception
    assert len(at_alerta.error) == 1
    assert "AA-(arg) → A(arg)" in at_alerta.error[0].value

    at_ok = AppTest.from_function(
        app,
        kwargs={"ruta_db": str(db), "ruta_frontend": FRONTEND, "doc_objetivo": DOC_OK},
        default_timeout=20,
    )
    at_ok.run()
    assert not at_ok.exception
    assert not at_ok.error
    assert len(at_ok.success) == 1
    assert "Sin cambio respecto del informe anterior" in at_ok.success[0].value
    md_ok = _textos_markdown(at_ok)
    assert "Calificación vigente" in md_ok and "A(arg)" in md_ok
    caps_ok = _textos_caption(at_ok)
    assert DOC_OK in caps_ok and EXT_OK in caps_ok


def test_render_tarjeta_alerta_plantilla_y_eventos_observables():
    """Verifica etiqueta `Plantilla determinística` y sección de eventos observables en trazabilidad."""
    alerta_plantilla = {
        "doc_id": DOC_BAJA,
        "cuit": CUIT,
        "nombre": "Emisora Andina S.A.",
        "calificadora": "FIX SCR",
        "fecha_publicacion": "2024-06-15",
        "bajas": [{
            "alcance_moneda": "local",
            "anterior": {"nota": "AA-(arg)"},
            "nueva": {"nota": "A+(arg)"},
            "notches": 1,
        }],
        "notches_max": 1,
        "resumen": "Baja determinística de AA-(arg) a A+(arg) (-1 notch).",
        "resumen_origen": "plantilla",
        "causas": [],
        "eventos_observables": [{
            "tipo": "downgraded",
            "severidad": "alta",
            "titulo": "downgraded · A+(arg)",
            "detalle": "Emisor: A+(arg) (downgraded)",
        }],
    }
    payload_json = json.dumps(alerta_plantilla, ensure_ascii=False)

    def app(ruta_frontend: str, datos_json: str) -> None:
        import json as _json
        import sys

        if ruta_frontend not in sys.path:
            sys.path.insert(0, ruta_frontend)
        from componentes.tarjetas_alerta import render_tarjeta_alerta

        render_tarjeta_alerta(_json.loads(datos_json))

    at = AppTest.from_function(
        app,
        kwargs={"ruta_frontend": FRONTEND, "datos_json": payload_json},
        default_timeout=15,
    )
    at.run()

    assert not at.exception
    assert "-1 notch" in at.error[0].value
    assert "Eventos observables relacionados" in _textos_markdown(at)
    assert "downgraded · A+(arg)" in _textos_markdown(at)
    assert "Plantilla determinística" in _textos_markdown(at)
