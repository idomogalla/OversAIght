-- Migración 12: tabla `autonomia_baja` de solo alta para registrar bajadas automáticas de D03b.
-- Sin clave foránea a `informe`: sobrevive al reproceso y manda sobre `autonomia.yaml` hasta una fecha
-- posterior en el yaml.

CREATE TABLE autonomia_baja (
    id      INTEGER PRIMARY KEY,
    grupo   TEXT NOT NULL,
    version TEXT NOT NULL,
    alarma  TEXT NOT NULL CHECK (alarma IN ('B', 'C')),
    motivo  TEXT NOT NULL,
    fecha   TEXT NOT NULL,
    run_id  TEXT NOT NULL
) STRICT;

CREATE INDEX autonomia_baja_grupo_version ON autonomia_baja (grupo, version, fecha, id);

CREATE TRIGGER autonomia_baja_sin_update BEFORE UPDATE ON autonomia_baja
BEGIN SELECT RAISE(ABORT, 'autonomia_baja es solo de alta: se agrega una bajada nueva'); END;

CREATE TRIGGER autonomia_baja_sin_delete BEFORE DELETE ON autonomia_baja
BEGIN SELECT RAISE(ABORT, 'autonomia_baja es solo de alta: se agrega una bajada nueva'); END;

PRAGMA user_version = 12;
