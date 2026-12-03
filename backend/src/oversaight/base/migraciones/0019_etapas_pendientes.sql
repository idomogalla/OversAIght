-- La identidad es la extracción que se procesó. Un resultado histórico sin esa identidad se conserva.
ALTER TABLE catalogo ADD COLUMN completado_id TEXT REFERENCES ejecucion (ejecucion_id);
ALTER TABLE monitoreo ADD COLUMN extraccion_id TEXT;
CREATE INDEX monitoreo_extraccion ON monitoreo (doc_id, extraccion_id);
PRAGMA user_version = 19;
