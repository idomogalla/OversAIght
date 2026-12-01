-- Migración 9: admite el tipo `factores` en `propuesta_llm` (D04).
-- Rehace la tabla conservando todas las filas (y sus `id`), el índice y los dos triggers de solo alta.

CREATE TABLE propuesta_llm_nueva (
    id             INTEGER PRIMARY KEY,
    doc_id         TEXT NOT NULL,
    clave          TEXT NOT NULL,                 -- clave del pedido: origen, tipo, campo y período o nota
    huella         TEXT NOT NULL,                 -- hash de lo que vio el LLM (tipo, campo, período, fragmento)
    version        TEXT NOT NULL,                 -- modelo, destino, esfuerzo, semilla, lecturas y prompt
    perfil_hash    TEXT,                          -- hash del perfil de la calificadora usado por las reglas
    origen         TEXT NOT NULL CHECK (origen IN ('null', 'incidencia')),
    tipo           TEXT NOT NULL CHECK (tipo IN ('metricas', 'notas', 'atributos', 'informe', 'factores')),
    campo          TEXT NOT NULL,
    marca          TEXT NOT NULL
                   CHECK (marca IN ('llm_propuesta_verificada', 'null_confirmado', 'llm_agotado')),
    datos          TEXT NOT NULL,                 -- JSON: lista de datos propuestos
    lecturas       TEXT NOT NULL,                 -- JSON: lecturas crudas
    motivo         TEXT,                          -- por qué se agotó
    tokens_entrada INTEGER,
    tokens_salida  INTEGER,
    costo_usd      TEXT,
    duracion_ms    INTEGER,
    run_id         TEXT NOT NULL,
    creado_en      TEXT NOT NULL,
    CHECK (json_valid(datos) AND json_valid(lecturas)),
    CHECK ((marca = 'llm_propuesta_verificada') = (datos != '[]'))
) STRICT;

INSERT INTO propuesta_llm_nueva
    (id, doc_id, clave, huella, version, perfil_hash, origen, tipo, campo, marca, datos, lecturas, motivo,
     tokens_entrada, tokens_salida, costo_usd, duracion_ms, run_id, creado_en)
SELECT id, doc_id, clave, huella, version, perfil_hash, origen, tipo, campo, marca, datos, lecturas, motivo,
       tokens_entrada, tokens_salida, costo_usd, duracion_ms, run_id, creado_en
FROM propuesta_llm;

DROP TABLE propuesta_llm;
ALTER TABLE propuesta_llm_nueva RENAME TO propuesta_llm;

CREATE INDEX propuesta_llm_pedido ON propuesta_llm (doc_id, clave, huella, id);

CREATE TRIGGER propuesta_llm_sin_update BEFORE UPDATE ON propuesta_llm
BEGIN SELECT RAISE(ABORT, 'propuesta_llm es solo de alta: se agrega una propuesta nueva'); END;

CREATE TRIGGER propuesta_llm_sin_delete BEFORE DELETE ON propuesta_llm
BEGIN SELECT RAISE(ABORT, 'propuesta_llm es solo de alta: se agrega una propuesta nueva'); END;

PRAGMA user_version = 9;
