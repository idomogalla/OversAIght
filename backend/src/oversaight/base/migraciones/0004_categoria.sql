-- Categoría normalizada de cada fragmento (config/sistema/secciones.yaml), igual para todas las calificadoras.
-- SQLite pide un valor por defecto para agregar una columna NOT NULL: las filas que ya estaban quedan en «otra»
-- hasta que se recarga la base (`oversaight cargar --run <run_id>`); `escribir` siempre la da.

ALTER TABLE fragmento ADD COLUMN categoria TEXT NOT NULL DEFAULT 'otra';

CREATE INDEX fragmento_categoria ON fragmento (categoria);

PRAGMA user_version = 4;
