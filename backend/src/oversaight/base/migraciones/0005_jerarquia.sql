-- Jerarquía de cada fragmento, de la tipografía del PDF (backend/src/oversaight/ingesta/tipografia.py):
-- `seccion_padre` es el título de la sección de la que cuelga la subsección del fragmento (NULL si su título es
-- una sección o no hay tipografía) y `rotulo`, el rótulo en negrita que abre el fragmento («Sólido perfil
-- operativo:»), que también sigue en `texto`. Las filas que ya estaban quedan en NULL hasta que se recarga la
-- base (`oversaight cargar --run <run_id>`).

ALTER TABLE fragmento ADD COLUMN seccion_padre TEXT;
ALTER TABLE fragmento ADD COLUMN rotulo TEXT;

PRAGMA user_version = 5;
