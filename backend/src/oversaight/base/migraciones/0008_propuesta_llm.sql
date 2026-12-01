-- Propuestas del completado con LLM (`oversaight completar`): una fila por pedido y corrida, de solo alta.
-- No tiene clave foránea a `informe` (como `decision`): reprocesar un informe no las borra. `extraer` y
-- `cargar` vuelven a poner en `pendiente` la última propuesta de cada pedido cuya huella coincide con la de un
-- pedido actual, sin llamar al LLM; `completar` pide solo lo que no tiene respuesta con la misma huella y
-- versión. `datos` es la lista de datos propuestos (vacía en `null_confirmado` y `llm_agotado`) y `lecturas`,
-- las respuestas crudas de cada lectura, para que D02 calcule la coincidencia. Los tokens y el costo son la
-- parte de la llamada (o llamadas) del grupo que le toca a este pedido.

CREATE TABLE propuesta_llm (
    id             INTEGER PRIMARY KEY,
    doc_id         TEXT NOT NULL,
    clave          TEXT NOT NULL,                 -- clave del pedido: origen, tipo, campo y período o nota
    huella         TEXT NOT NULL,                 -- hash de lo que vio el LLM (tipo, campo, período, fragmento)
    version        TEXT NOT NULL,                 -- modelo, destino, esfuerzo, semilla, lecturas y prompt
    perfil_hash    TEXT,                          -- hash del perfil de la calificadora usado por las reglas
    origen         TEXT NOT NULL CHECK (origen IN ('null', 'incidencia')),
    tipo           TEXT NOT NULL CHECK (tipo IN ('metricas', 'notas', 'atributos', 'informe')),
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

CREATE INDEX propuesta_llm_pedido ON propuesta_llm (doc_id, clave, huella, id);

CREATE TRIGGER propuesta_llm_sin_update BEFORE UPDATE ON propuesta_llm
BEGIN SELECT RAISE(ABORT, 'propuesta_llm es solo de alta: se agrega una propuesta nueva'); END;

CREATE TRIGGER propuesta_llm_sin_delete BEFORE DELETE ON propuesta_llm
BEGIN SELECT RAISE(ABORT, 'propuesta_llm es solo de alta: se agrega una propuesta nueva'); END;

PRAGMA user_version = 8;
