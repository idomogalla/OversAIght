-- Catálogo de la descarga y presentaciones de la CNV que no dieron un informe.
CREATE TABLE catalogo (
    doc_id       TEXT PRIMARY KEY,
    archivo      TEXT NOT NULL UNIQUE,
    sha256       TEXT NOT NULL UNIQUE,
    razon_social TEXT,
    cuit         TEXT,
    calificadora TEXT,
    fecha        TEXT,
    split        TEXT NOT NULL CHECK (split IN ('dev', 'test', 'holdout', 'produccion')),
    fuentes      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(fuentes) AND json_type(fuentes) = 'array')
) STRICT;

CREATE INDEX catalogo_emisor_fecha ON catalogo (cuit, fecha);

CREATE TABLE cnv_salteada (
    url    TEXT PRIMARY KEY,
    motivo TEXT NOT NULL,
    fecha  TEXT NOT NULL
) STRICT;

PRAGMA user_version = 15;
