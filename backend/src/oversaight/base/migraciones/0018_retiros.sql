-- Los nuevos motivos de retiro amplían los CHECK de v17. Se copian las mismas columnas, en el mismo orden.
-- Ninguna clave foránea de v17 apunta a estas tres tablas. La migración mantiene activas las FK salientes.
ALTER TABLE emisor ADD COLUMN nombre_corregido INTEGER NOT NULL DEFAULT 0 CHECK (nombre_corregido IN (0, 1));
ALTER TABLE catalogo ADD COLUMN huella_prediccion TEXT;

DROP VIEW v_bandeja;
DROP VIEW v_metrica_vigente;
DROP VIEW v_calificacion_vigente;
DROP VIEW v_factor_vigente;

CREATE TABLE metrica_nueva (
    metrica_id        TEXT NOT NULL,
    version           INTEGER NOT NULL CHECK (version >= 1),
    doc_id            TEXT NOT NULL REFERENCES catalogo (doc_id),
    extraccion_id     TEXT NOT NULL REFERENCES ejecucion (ejecucion_id),
    ejecucion_id      TEXT REFERENCES ejecucion (ejecucion_id),
    etapa             TEXT NOT NULL CHECK (etapa IN ('reglas', 'llm', 'ruteo', 'revision', 'reauditoria', 'calculo')),
    ruta              TEXT NOT NULL,              -- dónde está: metrics[3], o tipo y clave si no lo leyeron las reglas
    concepto          TEXT NOT NULL,
    etiqueta_original TEXT,
    valor_literal     TEXT,
    valor             TEXT,                       -- NULL: el dato no está (lo confirmó o no lo encontró el LLM)
    tipo              TEXT NOT NULL CHECK (tipo IN ('currency', 'percent', 'times')),
    moneda            TEXT CHECK (moneda IN ('ARS', 'USD')),
    escala            TEXT CHECK (escala IN ('unidades', 'miles', 'millones', 'miles_de_millones')),
    base_monetaria    TEXT,
    periodo_original  TEXT,
    fecha_cierre      TEXT,                       -- YYYY-MM
    meses             INTEGER CHECK (meses BETWEEN 1 AND 12),
    tipo_periodo      TEXT CHECK (tipo_periodo IN ('fiscal_year', 'interim', 'ltm')),
    anualizado        INTEGER CHECK (anualizado IN (0, 1)),
    origen            TEXT CHECK (origen IN ('extracted', 'derived', 'inferred')),
    metodo_extraccion TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    pagina            INTEGER,
    cita              TEXT,
    bloque_ref        TEXT,
    evidencia         TEXT NOT NULL DEFAULT '[]',
    senales           TEXT NOT NULL DEFAULT '[]',
    marca             TEXT CHECK (marca IN ('llm_propuesta_verificada', 'null_confirmado', 'llm_agotado')),
    propuesta_id      INTEGER REFERENCES propuesta_llm (id),
    confianza         TEXT NOT NULL DEFAULT '{}',
    cerrado_candidato INTEGER CHECK (cerrado_candidato IN (0, 1)),
    puntaje           REAL CHECK (puntaje BETWEEN 0.0 AND 1.0),
    ruteo             TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear', 'retirar')),
    motivo            TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router', 'llm',
                                             'llm_agotado', 'repetido', 'sin_propuesta', 'conflicto_humano',
                                             'conflicto_resuelto')),
    decision          TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor             TEXT,
    notas             TEXT,
    duracion_seg      REAL,
    creado_en         TEXT NOT NULL,
    PRIMARY KEY (metrica_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

CREATE TABLE calificacion_nueva (
    calificacion_id      TEXT NOT NULL,
    version              INTEGER NOT NULL CHECK (version >= 1),
    doc_id               TEXT NOT NULL REFERENCES catalogo (doc_id),
    extraccion_id        TEXT NOT NULL REFERENCES ejecucion (ejecucion_id),
    ejecucion_id         TEXT REFERENCES ejecucion (ejecucion_id),
    etapa                TEXT NOT NULL CHECK (etapa IN ('reglas', 'llm', 'ruteo', 'revision', 'reauditoria', 'calculo')),
    ruta                 TEXT NOT NULL,
    instrumento          TEXT,
    tipo_instrumento     TEXT CHECK (tipo_instrumento IN
                             ('issuer_long_term', 'issuer_short_term', 'debt_instrument', 'equity', 'other')),
    alcance_moneda       TEXT CHECK (alcance_moneda IN ('local', 'foreign', 'unspecified')),
    nota                 TEXT,                    -- NULL: no hay nota (lo confirmó o no la encontró el LLM)
    perspectiva          TEXT CHECK (perspectiva IN ('estable', 'positiva', 'negativa', 'en_desarrollo')),
    rating_watch         TEXT CHECK (rating_watch IN ('positiva', 'negativa', 'en_desarrollo')),
    accion               TEXT CHECK (accion IN
                             ('assigned', 'affirmed', 'upgraded', 'downgraded', 'withdrawn', 'not_stated')),
    nota_anterior        TEXT,
    perspectiva_anterior TEXT CHECK (perspectiva_anterior IN ('estable', 'positiva', 'negativa', 'en_desarrollo')),
    metodo_extraccion    TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    pagina               INTEGER,
    cita                 TEXT,
    bloque_ref           TEXT,
    evidencia            TEXT NOT NULL DEFAULT '[]',
    senales              TEXT NOT NULL DEFAULT '[]',
    marca                TEXT CHECK (marca IN ('llm_propuesta_verificada', 'null_confirmado', 'llm_agotado')),
    propuesta_id         INTEGER REFERENCES propuesta_llm (id),
    confianza            TEXT NOT NULL DEFAULT '{}',
    cerrado_candidato    INTEGER CHECK (cerrado_candidato IN (0, 1)),
    puntaje              REAL CHECK (puntaje BETWEEN 0.0 AND 1.0),
    ruteo                TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear', 'retirar')),
    motivo               TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router',
                                                'llm', 'llm_agotado', 'repetido', 'sin_propuesta', 'conflicto_humano',
                                             'conflicto_resuelto')),
    decision             TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor                TEXT,
    notas                TEXT,
    duracion_seg         REAL,
    creado_en            TEXT NOT NULL,
    PRIMARY KEY (calificacion_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

CREATE TABLE factor_nueva (
    factor_id         TEXT NOT NULL,
    version           INTEGER NOT NULL CHECK (version >= 1),
    doc_id            TEXT NOT NULL REFERENCES catalogo (doc_id),
    extraccion_id     TEXT NOT NULL REFERENCES ejecucion (ejecucion_id),
    ejecucion_id      TEXT REFERENCES ejecucion (ejecucion_id),
    etapa             TEXT NOT NULL CHECK (etapa IN ('reglas', 'llm', 'ruteo', 'revision', 'reauditoria', 'calculo')),
    ruta              TEXT NOT NULL,
    tipo              TEXT CHECK (tipo IN ('rating_driver', 'upgrade_trigger', 'downgrade_trigger')),
    categoria         TEXT,
    polaridad         TEXT CHECK (polaridad IN ('positive', 'negative', 'mixed')),
    enunciado         TEXT,                       -- NULL: no hay factores (lo confirmó o no los encontró el LLM)
    origen            TEXT CHECK (origen IN ('extracted', 'derived', 'inferred')),
    metodo_extraccion TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    pagina            INTEGER,
    cita              TEXT,
    bloque_ref        TEXT,
    evidencia         TEXT NOT NULL DEFAULT '[]',
    senales           TEXT NOT NULL DEFAULT '[]',
    marca             TEXT CHECK (marca IN ('llm_propuesta_verificada', 'null_confirmado', 'llm_agotado')),
    propuesta_id      INTEGER REFERENCES propuesta_llm (id),
    confianza         TEXT NOT NULL DEFAULT '{}',
    cerrado_candidato INTEGER CHECK (cerrado_candidato IN (0, 1)),
    puntaje           REAL CHECK (puntaje BETWEEN 0.0 AND 1.0),
    ruteo             TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear', 'retirar')),
    motivo            TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router', 'llm',
                                             'llm_agotado', 'repetido', 'sin_propuesta', 'conflicto_humano',
                                             'conflicto_resuelto')),
    decision          TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor             TEXT,
    notas             TEXT,
    duracion_seg      REAL,
    creado_en         TEXT NOT NULL,
    PRIMARY KEY (factor_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

INSERT INTO metrica_nueva SELECT * FROM metrica;
DROP TABLE metrica;
ALTER TABLE metrica_nueva RENAME TO metrica;

INSERT INTO calificacion_nueva SELECT * FROM calificacion;
DROP TABLE calificacion;
ALTER TABLE calificacion_nueva RENAME TO calificacion;

INSERT INTO factor_nueva SELECT * FROM factor;
DROP TABLE factor;
ALTER TABLE factor_nueva RENAME TO factor;

CREATE INDEX metrica_informe ON metrica (doc_id, extraccion_id);
CREATE INDEX calificacion_informe ON calificacion (doc_id, extraccion_id);
CREATE INDEX factor_informe ON factor (doc_id, extraccion_id);

CREATE TRIGGER metrica_sin_update BEFORE UPDATE ON metrica
BEGIN SELECT RAISE(ABORT, 'metrica es solo de alta: se agrega una versión nueva'); END;
CREATE TRIGGER metrica_sin_delete BEFORE DELETE ON metrica
BEGIN SELECT RAISE(ABORT, 'metrica es solo de alta: se agrega una versión nueva'); END;
CREATE TRIGGER calificacion_sin_update BEFORE UPDATE ON calificacion
BEGIN SELECT RAISE(ABORT, 'calificacion es solo de alta: se agrega una versión nueva'); END;
CREATE TRIGGER calificacion_sin_delete BEFORE DELETE ON calificacion
BEGIN SELECT RAISE(ABORT, 'calificacion es solo de alta: se agrega una versión nueva'); END;
CREATE TRIGGER factor_sin_update BEFORE UPDATE ON factor
BEGIN SELECT RAISE(ABORT, 'factor es solo de alta: se agrega una versión nueva'); END;
CREATE TRIGGER factor_sin_delete BEFORE DELETE ON factor
BEGIN SELECT RAISE(ABORT, 'factor es solo de alta: se agrega una versión nueva'); END;

CREATE VIEW v_metrica_vigente AS
SELECT m.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN m.etapa = 'ruteo' AND m.ruteo = 'retirar' THEN 'retirado'
            WHEN m.etapa = 'ruteo' AND m.motivo = 'conflicto_humano' THEN 'pendiente'
            WHEN m.decision = 'no_esta' THEN 'descartado' WHEN m.decision IS NOT NULL THEN 'revisado'
            WHEN m.ruteo = 'aprobar' THEN 'aprobado' ELSE 'pendiente' END AS estado
FROM metrica m JOIN catalogo c ON c.doc_id = m.doc_id AND c.extraccion_id = m.extraccion_id
WHERE m.version = (SELECT MAX(x.version) FROM metrica x
                   WHERE x.metrica_id = m.metrica_id AND x.etapa != 'reauditoria');

CREATE VIEW v_calificacion_vigente AS
SELECT n.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN n.etapa = 'ruteo' AND n.ruteo = 'retirar' THEN 'retirado'
            WHEN n.etapa = 'ruteo' AND n.motivo = 'conflicto_humano' THEN 'pendiente'
            WHEN n.decision = 'no_esta' THEN 'descartado' WHEN n.decision IS NOT NULL THEN 'revisado'
            WHEN n.ruteo = 'aprobar' THEN 'aprobado' ELSE 'pendiente' END AS estado
FROM calificacion n JOIN catalogo c ON c.doc_id = n.doc_id AND c.extraccion_id = n.extraccion_id
WHERE n.version = (SELECT MAX(x.version) FROM calificacion x
                   WHERE x.calificacion_id = n.calificacion_id AND x.etapa != 'reauditoria');

CREATE VIEW v_factor_vigente AS
SELECT f.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN f.etapa = 'ruteo' AND f.ruteo = 'retirar' THEN 'retirado'
            WHEN f.etapa = 'ruteo' AND f.motivo = 'conflicto_humano' THEN 'pendiente'
            WHEN f.decision = 'no_esta' THEN 'descartado' WHEN f.decision IS NOT NULL THEN 'revisado'
            WHEN f.ruteo = 'aprobar' THEN 'aprobado' ELSE 'pendiente' END AS estado
FROM factor f JOIN catalogo c ON c.doc_id = f.doc_id AND c.extraccion_id = f.extraccion_id
WHERE f.version = (SELECT MAX(x.version) FROM factor x
                   WHERE x.factor_id = f.factor_id AND x.etapa != 'reauditoria');

-- La bandeja: lo vigente que espera a una persona.
CREATE VIEW v_bandeja AS
SELECT 'metrica' AS tipo_dato, metrica_id AS dato_id, version, doc_id, cuit, calificadora, fecha_publicacion,
       ruta, ruteo, motivo, senales, confianza, cerrado_candidato, puntaje, metodo_extraccion, pagina, bloque_ref
FROM v_metrica_vigente WHERE estado = 'pendiente'
UNION ALL
SELECT 'nota', calificacion_id, version, doc_id, cuit, calificadora, fecha_publicacion, ruta, ruteo,
       motivo, senales, confianza, cerrado_candidato, puntaje, metodo_extraccion, pagina, bloque_ref
FROM v_calificacion_vigente WHERE estado = 'pendiente'
UNION ALL
SELECT 'factor', factor_id, version, doc_id, cuit, calificadora, fecha_publicacion, ruta, ruteo, motivo,
       senales, confianza, cerrado_candidato, puntaje, metodo_extraccion, pagina, bloque_ref
FROM v_factor_vigente WHERE estado = 'pendiente';

PRAGMA user_version = 18;
