-- Matchups Master+ compartidos: una sola vez sobre la D1 que ya existe y ANTES del deploy (schema.sql ya lo trae para bases nuevas).
CREATE TABLE IF NOT EXISTS matchups (
  clave TEXT PRIMARY KEY,        -- «Campeón|POSICIÓN|Rival» (como matchups.json) o «_parches»
  datos TEXT NOT NULL,
  ts    INTEGER
);
