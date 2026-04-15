BEGIN;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS artist_name TEXT;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS artist_type TEXT;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS artist_country TEXT;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS artist_disambiguation TEXT;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS metadata_source TEXT;

ALTER TABLE artists
    ADD COLUMN IF NOT EXISTS metadata_updated_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS artists_artist_name_idx
    ON artists (LOWER(artist_name));

COMMIT;
