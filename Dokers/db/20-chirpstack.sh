#!/bin/bash
set -euo pipefail
# Ejecutado por el entrypoint de PostgreSQL solo al inicializar un volumen vacio.
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  --set=cs_password="$CHIRPSTACK_DB_PASSWORD" <<'SQL'
CREATE ROLE chirpstack WITH LOGIN PASSWORD :'cs_password';
CREATE DATABASE chirpstack WITH OWNER chirpstack;
SQL
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d chirpstack <<'SQL'
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS hstore;
SQL
