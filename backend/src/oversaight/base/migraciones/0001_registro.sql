-- Registro final: informes, emisores y los datos aprobados (hechos, notas y factores), con su fuente.
-- Los decimales van en TEXT (el Decimal canónico, nunca REAL) y las fechas en ISO. NULL no es cero.
-- Un informe se reemplaza entero al reprocesarlo: sus datos se borran por cascada.

CREATE TABLE emisor (
    cuit   TEXT PRIMARY KEY,
    nombre TEXT                                   -- nombre impreso en el último informe cargado
) STRICT;

CREATE TABLE informe (
    doc_id            TEXT PRIMARY KEY,
    sha256            TEXT NOT NULL UNIQUE,
    cuit              TEXT REFERENCES emisor (cuit),
    calificadora      TEXT,
    tipo              TEXT,
    nombre_impreso    TEXT,
    fecha_publicacion TEXT,                       -- validada: la impresa si coincide con el doc_id, si no la del doc_id
    fecha_impresa     TEXT,                       -- la que leyeron las reglas
    incorporado_en    TEXT NOT NULL,              -- cuándo entró a la base
    estado            TEXT NOT NULL CHECK (estado IN ('aprobado', 'pendiente')),
    senales           TEXT NOT NULL DEFAULT '[]', -- JSON: por qué el informe quedó pendiente
    run_id            TEXT NOT NULL,
    config_hash       TEXT NOT NULL,
    schema_version    TEXT
) STRICT;

CREATE INDEX informe_emisor_fecha ON informe (cuit, fecha_publicacion);

CREATE TABLE hecho (
    id                INTEGER PRIMARY KEY,
    doc_id            TEXT NOT NULL REFERENCES informe (doc_id) ON DELETE CASCADE,
    clave             TEXT NOT NULL,              -- clave natural estable (base/claves.py)
    concepto          TEXT NOT NULL,
    etiqueta_original TEXT NOT NULL,
    valor_literal     TEXT NOT NULL,
    valor             TEXT,
    tipo              TEXT NOT NULL CHECK (tipo IN ('currency', 'percent', 'times')),
    moneda            TEXT CHECK (moneda IN ('ARS', 'USD')),
    escala            TEXT CHECK (escala IN ('unidades', 'miles', 'millones', 'miles_de_millones')),
    base_monetaria    TEXT,
    periodo_original  TEXT,
    fecha_cierre      TEXT,                       -- YYYY-MM
    meses             INTEGER CHECK (meses BETWEEN 1 AND 12),
    tipo_periodo      TEXT CHECK (tipo_periodo IN ('fiscal_year', 'interim', 'ltm')),
    anualizado        INTEGER CHECK (anualizado IN (0, 1)),
    origen            TEXT NOT NULL CHECK (origen IN ('extracted', 'derived', 'inferred')),
    metodo_extraccion TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    estado_revision   TEXT NOT NULL,
    pagina            INTEGER NOT NULL,
    cita              TEXT NOT NULL,
    bloque_ref        TEXT,
    evidencia         TEXT NOT NULL,              -- JSON: la lista completa del contrato
    UNIQUE (doc_id, clave)
) STRICT;

CREATE TABLE nota (
    id                  INTEGER PRIMARY KEY,
    doc_id              TEXT NOT NULL REFERENCES informe (doc_id) ON DELETE CASCADE,
    clave               TEXT NOT NULL,
    instrumento         TEXT,
    tipo_instrumento    TEXT CHECK (tipo_instrumento IN
                            ('issuer_long_term', 'issuer_short_term', 'debt_instrument', 'equity', 'other')),
    alcance_moneda      TEXT NOT NULL CHECK (alcance_moneda IN ('local', 'foreign', 'unspecified')),
    nota                TEXT NOT NULL,
    perspectiva         TEXT CHECK (perspectiva IN ('estable', 'positiva', 'negativa', 'en_desarrollo')),
    rating_watch        TEXT CHECK (rating_watch IN ('positiva', 'negativa', 'en_desarrollo')),
    accion              TEXT NOT NULL CHECK (accion IN
                            ('assigned', 'affirmed', 'upgraded', 'downgraded', 'withdrawn', 'not_stated')),
    nota_anterior       TEXT,
    perspectiva_anterior TEXT CHECK (perspectiva_anterior IN ('estable', 'positiva', 'negativa', 'en_desarrollo')),
    metodo_extraccion   TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    estado_revision     TEXT NOT NULL,
    pagina              INTEGER NOT NULL,
    cita                TEXT NOT NULL,
    bloque_ref          TEXT,
    evidencia           TEXT NOT NULL,
    UNIQUE (doc_id, clave)
) STRICT;

CREATE TABLE factor (
    id                INTEGER PRIMARY KEY,
    doc_id            TEXT NOT NULL REFERENCES informe (doc_id) ON DELETE CASCADE,
    clave             TEXT NOT NULL,
    tipo              TEXT NOT NULL CHECK (tipo IN ('rating_driver', 'upgrade_trigger', 'downgrade_trigger')),
    categoria         TEXT NOT NULL,
    polaridad         TEXT NOT NULL CHECK (polaridad IN ('positive', 'negative', 'mixed')),
    enunciado         TEXT NOT NULL,
    origen            TEXT NOT NULL CHECK (origen IN ('extracted', 'derived', 'inferred')),
    metodo_extraccion TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    estado_revision   TEXT NOT NULL,
    pagina            INTEGER NOT NULL,
    cita              TEXT NOT NULL,
    bloque_ref        TEXT,
    evidencia         TEXT NOT NULL,
    UNIQUE (doc_id, clave)
) STRICT;

-- Una fila por acción de calificación: emisor, instrumento, fecha, nota y acción.
CREATE VIEW v_historial_notas AS
SELECT i.cuit, i.calificadora, i.fecha_publicacion, n.instrumento, n.tipo_instrumento, n.alcance_moneda,
       n.nota, n.perspectiva, n.rating_watch, n.accion, n.nota_anterior, n.doc_id
FROM nota n JOIN informe i USING (doc_id)
WHERE i.estado = 'aprobado';

PRAGMA user_version = 1;
