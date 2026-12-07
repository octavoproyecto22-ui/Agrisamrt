-- Esquema reconstruido del contrato de las APIs; solo para bases NUEVAS.
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE celdas (
    id TEXT PRIMARY KEY,
    geom geometry(Point, 4326) NOT NULL,
    ph DOUBLE PRECISION, nitrogeno DOUBLE PRECISION, carbono_organico DOUBLE PRECISION,
    arcilla DOUBLE PRECISION, arena DOUBLE PRECISION, limo DOUBLE PRECISION,
    fosforo DOUBLE PRECISION, potasio DOUBLE PRECISION, fuente_pk TEXT
);
CREATE INDEX celdas_geom_idx ON celdas USING gist (geom);

CREATE TEMP TABLE carga_celdas (
    id TEXT, lat DOUBLE PRECISION, lon DOUBLE PRECISION, ph DOUBLE PRECISION,
    nitrogeno DOUBLE PRECISION, carbono_organico DOUBLE PRECISION,
    arcilla DOUBLE PRECISION, arena DOUBLE PRECISION, limo DOUBLE PRECISION,
    fosforo DOUBLE PRECISION, potasio DOUBLE PRECISION, fuente_pk TEXT
);
COPY carga_celdas FROM '/seed/celdas.csv' WITH (FORMAT csv, HEADER true);
INSERT INTO celdas
SELECT id, ST_SetSRID(ST_MakePoint(lon, lat), 4326), ph, nitrogeno, carbono_organico,
       arcilla, arena, limo, fosforo, potasio, fuente_pk
FROM carga_celdas;
DROP TABLE carga_celdas;

CREATE TABLE lecturas (
    nodo_id TEXT NOT NULL, secuencia BIGINT NOT NULL, medido_en TIMESTAMPTZ NOT NULL,
    humedad_suelo DOUBLE PRECISION, temperatura_suelo DOUBLE PRECISION,
    temperatura_aire DOUBLE PRECISION, humedad_aire DOUBLE PRECISION,
    bateria_v DOUBLE PRECISION, rssi DOUBLE PRECISION, origen TEXT NOT NULL,
    recibido_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (nodo_id, secuencia)
);
CREATE INDEX lecturas_medido_idx ON lecturas (medido_en DESC);

CREATE TABLE trabajos (
    trabajo_id UUID PRIMARY KEY, metodo TEXT NOT NULL, k INTEGER NOT NULL,
    n_celdas INTEGER NOT NULL, tiempo_algoritmo_ms DOUBLE PRECISION,
    tiempo_total_ms DOUBLE PRECISION, metricas JSONB NOT NULL,
    arquitectura TEXT, nodo TEXT, etiqueta_experimento TEXT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE notas_campo (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    celda_id TEXT REFERENCES celdas(id), texto TEXT NOT NULL DEFAULT '', autor TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1), borrado BOOLEAN NOT NULL DEFAULT false,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    sync_ts TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX notas_sync_idx ON notas_campo (sync_ts, id);
CREATE FUNCTION sellar_sync() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.sync_ts = clock_timestamp();
    RETURN NEW;
END;
$$;
CREATE TRIGGER notas_sync_ts BEFORE INSERT OR UPDATE ON notas_campo
FOR EACH ROW EXECUTE FUNCTION sellar_sync();

CREATE TABLE sync_ops (
    op_id UUID PRIMARY KEY, device_id TEXT NOT NULL, resultado JSONB NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sync_conflictos (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    op_id UUID NOT NULL, fila_id UUID NOT NULL, device_id TEXT NOT NULL,
    datos_cliente JSONB NOT NULL, version_servidor INTEGER NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- auth.py crea usuarios, usuarios_borrados y auth_config durante el primer acceso.
