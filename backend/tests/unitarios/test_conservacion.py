"""Una base de producción en v18 conserva sus filas al atravesar cada migración posterior."""
from contextlib import closing

from base_falsa import CUIT, fila_catalogo

from oversaight import base
from oversaight.base import escribir


def test_migraciones_conservan_las_filas_de_produccion(repo):
    with closing(base.escritura()) as con:
        base.migrar(con, hasta=15)
        escribir.alta_catalogo(con, fila_catalogo("doc", cuit=CUIT))
        base.migrar(con, hasta=18)
        con.execute("INSERT INTO emisor (cuit, nombre) VALUES (?, 'Emisor')", (CUIT,))
        con.executescript("""
            INSERT INTO cnv_salteada VALUES ('presentacion','duplicada','2026-12-02');
            INSERT INTO ejecucion (ejecucion_id,comando,inicio) VALUES ('run','extraer','hoy');
            INSERT INTO metrica (metrica_id,version,doc_id,extraccion_id,etapa,ruta,concepto,tipo,creado_en)
                VALUES ('m',1,'doc','run','reglas','metrics[0]','ventas','currency','hoy');
            INSERT INTO metrica (metrica_id,version,doc_id,extraccion_id,etapa,ruta,concepto,tipo,
                                 creado_en,decision,autor)
                VALUES ('m',2,'doc','run','revision','metrics[0]','ventas','currency','hoy',
                        'confirmar','ana');
            INSERT INTO calificacion (calificacion_id,version,doc_id,extraccion_id,etapa,ruta,creado_en)
                VALUES ('c',1,'doc','run','reglas','ratings[0]','hoy');
            INSERT INTO factor (factor_id,version,doc_id,extraccion_id,etapa,ruta,creado_en)
                VALUES ('f',1,'doc','run','reglas','factors[0]','hoy');
            INSERT INTO propuesta_llm
                (doc_id,clave,huella,version,origen,tipo,campo,marca,datos,lecturas,run_id,creado_en)
                VALUES ('doc','ventas','huella','v1','null','metricas','ventas','null_confirmado',
                        '[]','[]','run','hoy');
            INSERT INTO monitoreo (run_id,doc_id,motivo,modelo) VALUES ('run','doc','sin_anterior','modelo');
            INSERT INTO monitoreo_causa (monitoreo_id,orden,aceptada,enunciado,doc_id)
                VALUES (1,1,1,'causa','doc');
            INSERT INTO fragmento (doc_id,orden,texto,bloque_refs) VALUES ('doc',1,'texto','[]');
            INSERT INTO autonomia_baja (grupo,version,alarma,motivo,fecha,run_id)
                VALUES ('grupo','v1','B','motivo','hoy','run');
        """)
        claves = {"catalogo": "doc_id", "cnv_salteada": "url", "emisor": "cuit", "ejecucion": "ejecucion_id",
                  "metrica": "metrica_id,version", "calificacion": "calificacion_id,version",
                  "factor": "factor_id,version", "propuesta_llm": "id,doc_id,huella",
                  "monitoreo": "id,run_id", "monitoreo_causa": "id,monitoreo_id",
                  "fragmento": "doc_id,orden", "autonomia_baja": "id"}
        consultas = {tabla: f"SELECT {columnas} FROM {tabla}" for tabla, columnas in claves.items()}
        esperadas = {tabla: set(map(tuple, con.execute(sql))) for tabla, sql in consultas.items()}
        assert all(esperadas.values())
        versiones = sorted(int(p.name[:4]) for p in base.MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql"))
        for numero in (v for v in versiones if v >= 18):
            assert base.migrar(con, hasta=numero) == numero
            for tabla, sql in consultas.items():
                presentes = set(map(tuple, con.execute(sql)))
                assert esperadas[tabla] <= presentes, f"v{numero} perdió filas de {tabla}"
