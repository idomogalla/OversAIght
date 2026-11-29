-- Migración 7: cada ejecución de `oversaight monitorear`, con o sin alerta (`monitoreo`), y sus causas aceptadas
-- y descartadas (`monitoreo_causa`). Como `decision`, se ligan al informe por `doc_id` sin clave foránea y son de
-- solo alta: sobreviven a `extraer --force`. `cuit`, `calificadora` y las fechas son la foto de lo que vio la
-- detección. `alerta` no es columna: la calculan las vistas desde `comparaciones`.

CREATE TABLE monitoreo (
    id                INTEGER PRIMARY KEY,
    run_id            TEXT NOT NULL,
    ejecutado_en      TEXT,
    mlflow_run_id     TEXT,
    doc_id            TEXT NOT NULL,
    cuit              TEXT,
    calificadora      TEXT,
    fecha_publicacion TEXT,
    doc_id_anterior   TEXT,
    fecha_anterior    TEXT,
    motivo            TEXT NOT NULL CHECK (motivo IN (
                          'downgrade', 'upgrade', 'sin_cambio', 'nota_fuera_de_escala', 'sin_fecha', 'sin_cuit',
                          'sin_calificadora', 'sin_anterior', 'nota_nueva_sin_aprobar', 'sin_nota_de_emisor',
                          'anterior_sin_nota_aprobada')),
    comparaciones     TEXT NOT NULL DEFAULT '[]'
                          CHECK (json_valid(comparaciones) AND json_type(comparaciones) = 'array'),
    resumen           TEXT,
    resumen_origen    TEXT CHECK (resumen_origen IN ('llm', 'plantilla')),
    causas_propuestas INTEGER,
    rondas_de_control INTEGER,
    modelo            TEXT NOT NULL,
    version_prompt    TEXT,
    versiones_skills  TEXT CHECK (versiones_skills IS NULL OR json_valid(versiones_skills)),
    llamadas          INTEGER,
    tokens_entrada    INTEGER,
    tokens_salida     INTEGER,
    costo_usd         TEXT,
    duracion_ms       INTEGER CHECK (duracion_ms IS NULL OR duracion_ms >= 0),
    duracion_llm_ms   INTEGER CHECK (duracion_llm_ms IS NULL OR duracion_llm_ms >= 0),
    UNIQUE (run_id, doc_id),
    CHECK ((resumen IS NULL) = (resumen_origen IS NULL))
) STRICT;

CREATE INDEX monitoreo_informe ON monitoreo (doc_id, ejecutado_en, id);
CREATE INDEX monitoreo_emisor_fecha ON monitoreo (cuit, calificadora, fecha_publicacion);

CREATE TABLE monitoreo_causa (
    id           INTEGER PRIMARY KEY,
    monitoreo_id INTEGER NOT NULL REFERENCES monitoreo (id) ON DELETE CASCADE,
    orden        INTEGER NOT NULL,
    aceptada     INTEGER NOT NULL CHECK (aceptada IN (0, 1)),
    enunciado    TEXT NOT NULL,
    doc_id       TEXT NOT NULL,
    pagina       INTEGER,
    cita         TEXT,
    error        TEXT,
    ronda        INTEGER,
    posicion     INTEGER,
    UNIQUE (monitoreo_id, aceptada, orden),
    CHECK ((aceptada = 1) = (error IS NULL AND ronda IS NULL AND posicion IS NULL))
) STRICT;

CREATE TRIGGER monitoreo_sin_update BEFORE UPDATE ON monitoreo
BEGIN SELECT RAISE(ABORT, 'monitoreo es solo de alta: cada ejecución es una fila nueva'); END;

CREATE TRIGGER monitoreo_sin_delete BEFORE DELETE ON monitoreo
BEGIN SELECT RAISE(ABORT, 'monitoreo es solo de alta: cada ejecución es una fila nueva'); END;

CREATE TRIGGER monitoreo_causa_sin_update BEFORE UPDATE ON monitoreo_causa
BEGIN SELECT RAISE(ABORT, 'monitoreo_causa es solo de alta: las causas son de su ejecución'); END;

CREATE TRIGGER monitoreo_causa_sin_delete BEFORE DELETE ON monitoreo_causa
BEGIN SELECT RAISE(ABORT, 'monitoreo_causa es solo de alta: las causas son de su ejecución'); END;

-- La última ejecución de cada informe (por `ejecutado_en` y después por `id`), con lo que se deriva de
-- `comparaciones`: hay alerta si algún elemento bajó (`notches > 0`).
CREATE VIEW v_ultimo_monitoreo AS
SELECT m.*,
       EXISTS (SELECT 1 FROM json_each(m.comparaciones) c WHERE c.value ->> '$.notches' > 0) AS alerta,
       (SELECT MAX(c.value ->> '$.notches') FROM json_each(m.comparaciones) c) AS notches_max
FROM monitoreo m
WHERE m.id = (SELECT x.id FROM monitoreo x WHERE x.doc_id = m.doc_id
              ORDER BY x.ejecutado_en DESC, x.id DESC LIMIT 1);

-- Una fila por informe cuya última ejecución alertó.
CREATE VIEW v_alerta AS
SELECT * FROM v_ultimo_monitoreo WHERE alerta = 1;

PRAGMA user_version = 7;
