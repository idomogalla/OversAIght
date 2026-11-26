-- Texto narrativo de Docling (capa body, sin tablas ni furniture), en fragmentos por sección, con búsqueda
-- de texto completo. `fragmento_fts` indexa `fragmento` sin copiar el texto (contenido externo); los
-- triggers lo mantienen al día. El tokenizador quita acentos: «calificacion» encuentra «calificación».

CREATE TABLE fragmento (
    id           INTEGER PRIMARY KEY,
    doc_id       TEXT NOT NULL REFERENCES informe (doc_id) ON DELETE CASCADE,
    orden        INTEGER NOT NULL,
    seccion      TEXT,                            -- título original de la sección; NULL antes del primero
    pagina_desde INTEGER,
    pagina_hasta INTEGER,
    texto        TEXT NOT NULL,
    bloque_refs  TEXT NOT NULL,                   -- JSON: self_ref de Docling de cada ítem
    UNIQUE (doc_id, orden)
) STRICT;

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

PRAGMA user_version = 3;
