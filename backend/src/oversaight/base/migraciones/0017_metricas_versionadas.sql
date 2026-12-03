-- Métricas, calificaciones y factores versionados, con identidad propia (UUID) y su recorrido completo.
--
-- Cada dato tiene un UUID que se asigna al insertarlo y una fila por etapa: `reglas`, `llm`, `ruteo`,
-- `revision`, `reauditoria` y `calculo`. La PK es `(<dato>_id, version)`; `version` arranca en 1 y suma uno
-- por etapa. Cada fila copia el estado anterior y le agrega lo suyo; la vigente es la última sin contar las de
-- `reauditoria`. Las tablas son de solo alta.
--
-- `extraccion_id` es la ejecución de `extraer` a la que pertenece el dato (la misma en todas sus versiones);
-- `ejecucion_id`, la que escribió esa versión (`NULL` en las de una persona, que identifican `autor` y
-- `creado_en`). Reextraer crea una ejecución nueva y UUID nuevos: `catalogo.extraccion_id` dice cuál es la
-- vigente de cada informe, y las vistas solo ven sus datos.
--
-- No hay conversión: la migración borra el registro final, el staging y los fragmentos (todo se regenera desde
-- la ingesta con `extraer`). `base.migracion` se niega a aplicarla si `decision` o `propuesta_llm` tienen
-- filas. Se conservan `catalogo`, `cnv_salteada`, `emisor`, `monitoreo`, `monitoreo_causa`, `propuesta_llm`
-- y `autonomia_baja` (sin uso mientras la autonomía esté desactivada).

DROP VIEW IF EXISTS v_factor_vigente;
DROP VIEW IF EXISTS v_nota_vigente;
DROP VIEW IF EXISTS v_hecho_vigente;
DROP VIEW IF EXISTS v_pendiente_estado;
DROP VIEW IF EXISTS v_informe_vigente;
DROP VIEW IF EXISTS v_informe_estado;
DROP VIEW IF EXISTS v_historial_notas;
DROP VIEW IF EXISTS v_ultima_decision;
DROP TABLE fragmento_fts;
DROP TABLE fragmento;
DROP TABLE decision;
DROP TABLE pendiente;
DROP TABLE hecho;
DROP TABLE nota;
DROP TABLE factor;
DROP TABLE informe;

CREATE TABLE ejecucion (
    ejecucion_id TEXT PRIMARY KEY,                -- el `run_id` de la corrida (runs/<run_id>/)
    comando      TEXT NOT NULL CHECK (comando IN ('descargar', 'extraer', 'completar', 'monitorear')),
    commit_git   TEXT,
    config_hash  TEXT,                            -- configuración de la ingesta con que se leyó el PDF
    inicio       TEXT NOT NULL,
    fin          TEXT
) STRICT;

ALTER TABLE catalogo ADD COLUMN fecha_impresa TEXT;  -- la fecha que leyeron las reglas en el PDF
ALTER TABLE catalogo ADD COLUMN extraccion_id TEXT REFERENCES ejecucion (ejecucion_id);  -- la vigente

CREATE TABLE metrica (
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
    ruteo             TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear')),
    motivo            TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router', 'llm',
                                             'llm_agotado')),
    decision          TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor             TEXT,
    notas             TEXT,
    duracion_seg      REAL,
    creado_en         TEXT NOT NULL,
    PRIMARY KEY (metrica_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

CREATE TABLE calificacion (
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
    ruteo                TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear')),
    motivo               TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router',
                                                'llm', 'llm_agotado')),
    decision             TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor                TEXT,
    notas                TEXT,
    duracion_seg         REAL,
    creado_en            TEXT NOT NULL,
    PRIMARY KEY (calificacion_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

CREATE TABLE factor (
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
    ruteo             TEXT CHECK (ruteo IN ('aprobar', 'revisar', 'bloquear')),
    motivo            TEXT CHECK (motivo IN ('informe_pendiente', 'bloqueado', 'duplicado', 'duda_router', 'llm',
                                             'llm_agotado')),
    decision          TEXT CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    autor             TEXT,
    notas             TEXT,
    duracion_seg      REAL,
    creado_en         TEXT NOT NULL,
    PRIMARY KEY (factor_id, version),
    CHECK (json_valid(evidencia) AND json_valid(senales) AND json_valid(confianza)),
    CHECK (etapa != 'revision' OR (decision IS NOT NULL AND autor IS NOT NULL))
) STRICT;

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

-- Texto del informe, de su última extracción: reextraer lo reemplaza (no se versiona).
CREATE TABLE fragmento (
    id            INTEGER PRIMARY KEY,
    doc_id        TEXT NOT NULL REFERENCES catalogo (doc_id),
    orden         INTEGER NOT NULL,
    seccion       TEXT,
    seccion_padre TEXT,
    categoria     TEXT NOT NULL DEFAULT 'otra',
    rotulo        TEXT,
    pagina_desde  INTEGER,
    pagina_hasta  INTEGER,
    texto         TEXT NOT NULL,
    bloque_refs   TEXT NOT NULL,
    UNIQUE (doc_id, orden)
) STRICT;

CREATE INDEX fragmento_categoria ON fragmento (categoria);

CREATE VIRTUAL TABLE fragmento_fts USING fts5 (
    seccion, texto, content = 'fragmento', content_rowid = 'id', tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER fragmento_alta AFTER INSERT ON fragmento BEGIN
    INSERT INTO fragmento_fts (rowid, seccion, texto) VALUES (new.id, new.seccion, new.texto);
END;

CREATE TRIGGER fragmento_baja AFTER DELETE ON fragmento BEGIN
    INSERT INTO fragmento_fts (fragmento_fts, rowid, seccion, texto) VALUES ('delete', old.id, old.seccion, old.texto);
END;

CREATE TRIGGER fragmento_cambio AFTER UPDATE ON fragmento BEGIN
    INSERT INTO fragmento_fts (fragmento_fts, rowid, seccion, texto) VALUES ('delete', old.id, old.seccion, old.texto);
    INSERT INTO fragmento_fts (rowid, seccion, texto) VALUES (new.id, new.seccion, new.texto);
END;

-- Lo vigente: la última versión de cada dato (sin contar `reauditoria`) de la extracción vigente del informe,
-- con su `estado`: `revisado` (una persona confirmó o corrigió), `descartado` (`no_esta`), `aprobado` (el
-- router lo aprobó) o `pendiente`. Fecha, CUIT y calificadora salen del catálogo.
CREATE VIEW v_metrica_vigente AS
SELECT m.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN m.decision = 'no_esta' THEN 'descartado' WHEN m.decision IS NOT NULL THEN 'revisado'
            WHEN m.ruteo = 'aprobar' THEN 'aprobado' ELSE 'pendiente' END AS estado
FROM metrica m JOIN catalogo c ON c.doc_id = m.doc_id AND c.extraccion_id = m.extraccion_id
WHERE m.version = (SELECT MAX(x.version) FROM metrica x
                   WHERE x.metrica_id = m.metrica_id AND x.etapa != 'reauditoria');

CREATE VIEW v_calificacion_vigente AS
SELECT n.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN n.decision = 'no_esta' THEN 'descartado' WHEN n.decision IS NOT NULL THEN 'revisado'
            WHEN n.ruteo = 'aprobar' THEN 'aprobado' ELSE 'pendiente' END AS estado
FROM calificacion n JOIN catalogo c ON c.doc_id = n.doc_id AND c.extraccion_id = n.extraccion_id
WHERE n.version = (SELECT MAX(x.version) FROM calificacion x
                   WHERE x.calificacion_id = n.calificacion_id AND x.etapa != 'reauditoria');

CREATE VIEW v_factor_vigente AS
SELECT f.*, c.cuit, c.calificadora, c.fecha AS fecha_publicacion,
       CASE WHEN f.decision = 'no_esta' THEN 'descartado' WHEN f.decision IS NOT NULL THEN 'revisado'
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

PRAGMA user_version = 17;
