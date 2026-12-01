-- Discoveri catalog baseline for an empty or previously migrated Supabase database.
-- Leave catalog and ingestion rows, constraints, indexes, and storage in place.
CREATE SCHEMA IF NOT EXISTS catalog;
CREATE SCHEMA IF NOT EXISTS ingestion;
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_worker') THEN
        CREATE ROLE catalog_worker NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_maintenance') THEN
        CREATE ROLE catalog_maintenance NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_search_reader') THEN
        CREATE ROLE catalog_search_reader NOLOGIN;
    END IF;
    IF to_regtype('catalog.search_identity') IS NULL THEN
        CREATE TYPE catalog.search_identity AS (group_name text, mbid uuid);
    END IF;
END;
$$;

GRANT catalog_worker, catalog_search_reader, catalog_maintenance
    TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;

-- MusicBrainz entities and generation boundaries
-- A generation is an immutable catalog snapshot once published. Retention starts when it is displaced.
CREATE TABLE IF NOT EXISTS catalog.generations (
    id bigint PRIMARY KEY,
    source text NOT NULL,
    displaced_at timestamptz
);

-- The single published pointer can be absent before the seed or first import.
CREATE TABLE IF NOT EXISTS catalog.active_generation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    generation_id bigint NOT NULL REFERENCES catalog.generations (id)
);

-- The same MusicBrainz ID can recur in different generations and entity types.
CREATE TABLE IF NOT EXISTS catalog.entities (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id),
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    display_name text NOT NULL CHECK (display_name ~ '[^[:space:]]'),
    subtype text NOT NULL CHECK (subtype ~ '[^[:space:]]'),
    artist_credit text,
    aliases text[] NOT NULL DEFAULT '{}',
    -- Optional Cover Art Archive release for a recording. The recording MBID remains its identity.
    artwork_release_mbid uuid CHECK (artwork_release_mbid IS NULL OR group_name = 'songs'),
    PRIMARY KEY (generation_id, group_name, mbid),
    CHECK (
        (group_name = 'artists' AND artist_credit IS NULL)
        OR (group_name = 'songs' AND subtype = 'Recording'
            AND artist_credit IS NOT NULL AND artist_credit ~ '[^[:space:]]')
        OR (group_name = 'albums' AND subtype IN ('Album', 'EP')
            AND artist_credit IS NOT NULL AND artist_credit ~ '[^[:space:]]')
    )
);

-- Credits keep artist order and join phrases exactly as MusicBrainz supplies them.
CREATE TABLE IF NOT EXISTS catalog.artist_credits (
    generation_id bigint NOT NULL,
    group_name text NOT NULL CHECK (group_name IN ('songs', 'albums')),
    entity_mbid uuid NOT NULL,
    position integer NOT NULL CHECK (position > 0),
    artist_group text GENERATED ALWAYS AS ('artists') STORED,
    artist_mbid uuid NOT NULL,
    credited_name text NOT NULL,
    join_phrase text NOT NULL,
    PRIMARY KEY (generation_id, group_name, entity_mbid, position),
    FOREIGN KEY (generation_id, group_name, entity_mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid),
    FOREIGN KEY (generation_id, artist_group, artist_mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid)
);

-- Album and EP results refer to release groups. Individual editions supply track listings and artwork.
CREATE TABLE IF NOT EXISTS catalog.releases (
    generation_id bigint NOT NULL,
    mbid uuid NOT NULL,
    release_group_mbid uuid NOT NULL,
    group_name text GENERATED ALWAYS AS ('albums') STORED,
    title text NOT NULL,
    edition text NOT NULL,
    PRIMARY KEY (generation_id, mbid),
    FOREIGN KEY (generation_id, group_name, release_group_mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid)
);

-- One recording can appear on multiple editions or at multiple track positions.
CREATE TABLE IF NOT EXISTS catalog.release_tracks (
    generation_id bigint NOT NULL,
    release_mbid uuid NOT NULL,
    medium_position integer NOT NULL CHECK (medium_position > 0),
    track_position integer NOT NULL CHECK (track_position > 0),
    recording_group text GENERATED ALWAYS AS ('songs') STORED,
    recording_mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, release_mbid, medium_position, track_position),
    FOREIGN KEY (generation_id, release_mbid) REFERENCES catalog.releases (generation_id, mbid),
    FOREIGN KEY (generation_id, recording_group, recording_mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid)
);

-- Retained search tables and indexes
-- One prepared text document per searchable entity keeps full-text and typo matching off the source tables.
CREATE TABLE IF NOT EXISTS catalog.search_documents (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    search_text text NOT NULL,
    search_vector tsvector NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid)
);

CREATE INDEX IF NOT EXISTS search_documents_fts_idx ON catalog.search_documents USING gin (search_vector);
CREATE INDEX IF NOT EXISTS search_documents_trgm_idx ON catalog.search_documents
    USING gin (search_text extensions.gin_trgm_ops);

-- An entity can have several title, alias and credit keys. The flag separates title matches from credit-only matches.
-- The C collation lets the B-tree bound literal prefix searches by byte order.
CREATE TABLE IF NOT EXISTS catalog.search_keys (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    search_key text COLLATE "C" NOT NULL,
    entity_name boolean NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid, search_key),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.search_documents (generation_id, group_name, mbid) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS search_keys_prefix_idx ON catalog.search_keys (generation_id, search_key);

-- Store only ordered identities. Display fields come from the same generation at read time.
CREATE TABLE IF NOT EXISTS catalog.short_prefix_winners (
    generation_id bigint NOT NULL,
    prefix text COLLATE "C" NOT NULL CHECK (char_length(prefix) BETWEEN 2 AND 3),
    position smallint NOT NULL CHECK (position BETWEEN 1 AND 20),
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, prefix, position) INCLUDE (group_name, mbid),
    -- The identity key also supports the foreign key cascade during rebuild and expiry.
    CONSTRAINT short_prefix_winners_identity_key UNIQUE (generation_id, group_name, mbid, prefix),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.search_documents (generation_id, group_name, mbid) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ingestion.runs (
    -- Reserve generation 1 for the seed and generation 2 for catalog test fixtures.
    id bigint GENERATED ALWAYS AS IDENTITY (START WITH 3) PRIMARY KEY,
    snapshot text NOT NULL CHECK (snapshot ~ '^[0-9]{8}-[0-9]{6}$'),
    mode text NOT NULL CHECK (mode IN ('full', 'subset')),
    scope text NOT NULL CHECK ((mode = 'full') = (scope = '')),
    pipeline text NOT NULL,
    files jsonb NOT NULL,
    predecessor bigint,
    revision bigint NOT NULL,
    status text NOT NULL CHECK (status IN ('loading', 'ready', 'published', 'failed')),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    report jsonb NOT NULL DEFAULT '{}'
);

CREATE UNIQUE INDEX IF NOT EXISTS published_input ON ingestion.runs (snapshot, mode, scope, pipeline)
    WHERE status = 'published';

-- Record every switch, including rollback, to catch a candidate prepared for an earlier revision.
CREATE TABLE IF NOT EXISTS ingestion.switches (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    previous_id bigint,
    active_id bigint NOT NULL,
    switched_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- A candidate stays private across commits. Only the publication transaction changes the pointer.
CREATE TABLE IF NOT EXISTS ingestion.relational_preparation (
    generation_id bigint PRIMARY KEY REFERENCES catalog.generations (id) ON DELETE CASCADE,
    version integer NOT NULL DEFAULT 1 CHECK (version = 1),
    phase text NOT NULL CHECK (phase IN ('documents', 'keys', 'prefix_shards', 'prefix_merge', 'ready')),
    counts jsonb NOT NULL,
    group_index integer NOT NULL DEFAULT 1,
    last_mbid uuid,
    shard integer NOT NULL DEFAULT 0,
    last_prefix text COLLATE "C",
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_error text
);

CREATE TABLE IF NOT EXISTS ingestion.relational_prefix_partials (
    generation_id bigint NOT NULL REFERENCES ingestion.relational_preparation ON DELETE CASCADE,
    prefix text COLLATE "C" NOT NULL,
    shard integer NOT NULL,
    position smallint NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    tier integer NOT NULL,
    key_count bigint NOT NULL,
    PRIMARY KEY (generation_id, prefix, shard, position)
);

ALTER TABLE ingestion.relational_preparation ADD COLUMN IF NOT EXISTS adoption jsonb;

-- Store the ordered work plan for all three source tables before the first COPY.
-- Generation provenance in ingestion.runs binds it to the verified archive and scope.
CREATE TABLE IF NOT EXISTS ingestion.relational_load_groups (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id) ON DELETE CASCADE,
    group_name text NOT NULL CHECK (group_name IN ('artists', 'albums', 'songs')),
    projection_version integer NOT NULL CHECK (projection_version > 0),
    range_width integer NOT NULL CHECK (range_width > 0),
    first_id bigint,
    last_id bigint,
    next_id bigint,
    input_count bigint NOT NULL CHECK (input_count >= 0),
    emitted bigint NOT NULL DEFAULT 0 CHECK (emitted >= 0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (generation_id, group_name),
    CHECK ((first_id IS NULL) = (last_id IS NULL)),
    CHECK (first_id <= last_id),
    CHECK (next_id IS NULL OR next_id BETWEEN first_id AND last_id)
);

CREATE TABLE IF NOT EXISTS ingestion.relational_load_receipts (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    first_id bigint NOT NULL,
    last_id bigint NOT NULL CHECK (last_id >= first_id),
    emitted bigint NOT NULL CHECK (emitted >= 0),
    PRIMARY KEY (generation_id, group_name, first_id),
    FOREIGN KEY (generation_id, group_name)
        REFERENCES ingestion.relational_load_groups ON DELETE CASCADE
);

-- Store one mapping per edition per snapshot. Existing generations can omit it.
CREATE TABLE IF NOT EXISTS catalog.release_artwork_groups (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id) ON DELETE CASCADE,
    release_mbid uuid NOT NULL,
    release_group_mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, release_mbid)
);

-- A completed revision can be selected independently of the fields being built.
CREATE TABLE IF NOT EXISTS catalog.ranking_revisions (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision > 0),
    group_index integer NOT NULL DEFAULT 1 CHECK (group_index BETWEEN 1 AND 4),
    last_mbid uuid,
    document_counts bigint[] NOT NULL DEFAULT ARRAY[0, 0, 0]::bigint[],
    selected boolean NOT NULL DEFAULT false CHECK (NOT selected OR group_index = 4),
    PRIMARY KEY (generation_id, revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS ranking_revisions_selected
    ON catalog.ranking_revisions (generation_id) WHERE selected;

CREATE TABLE IF NOT EXISTS catalog.ranking_documents (
    generation_id bigint NOT NULL,
    revision integer NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    name_fields tsvector[] NOT NULL,
    credit_fields tsvector[] NOT NULL,
    candidate_terms tsvector NOT NULL,
    PRIMARY KEY (generation_id, revision, group_name, mbid),
    FOREIGN KEY (generation_id, revision)
        REFERENCES catalog.ranking_revisions (generation_id, revision) ON DELETE CASCADE,
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ranking_documents_entity_idx
    ON catalog.ranking_documents (generation_id, group_name, mbid);
CREATE INDEX IF NOT EXISTS ranking_documents_terms_idx ON catalog.ranking_documents USING gin (candidate_terms);

CREATE TABLE IF NOT EXISTS catalog.release_contexts (
    generation_id bigint PRIMARY KEY REFERENCES catalog.generations ON DELETE CASCADE,
    derivation integer NOT NULL CHECK (derivation = 1),
    archive_digest text NOT NULL,
    publication_revision bigint NOT NULL,
    backfill boolean NOT NULL,
    prior_ranking_revision integer,
    phase text NOT NULL DEFAULT 'official' CHECK (phase IN ('official', 'versions', 'fields', 'ready')),
    last_recording uuid,
    version_count bigint NOT NULL DEFAULT 0 CHECK (version_count >= 0),
    selected boolean NOT NULL DEFAULT false CHECK (NOT selected OR phase = 'ready')
);

CREATE TABLE IF NOT EXISTS catalog.official_release_entities (
    generation_id bigint NOT NULL REFERENCES catalog.release_contexts ON DELETE CASCADE,
    group_name text NOT NULL CHECK (group_name IN ('albums', 'songs')),
    mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid),
    FOREIGN KEY (generation_id, group_name, mbid) REFERENCES catalog.entities ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS catalog.recording_versions (
    generation_id bigint NOT NULL REFERENCES catalog.release_contexts ON DELETE CASCADE,
    mbid uuid NOT NULL,
    group_name text GENERATED ALWAYS AS ('songs') STORED,
    flags smallint NOT NULL CHECK (flags BETWEEN 1 AND 3),
    PRIMARY KEY (generation_id, mbid),
    FOREIGN KEY (generation_id, group_name, mbid) REFERENCES catalog.entities ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ingestion.release_context_groups (
    generation_id bigint NOT NULL REFERENCES catalog.release_contexts ON DELETE CASCADE,
    group_name text NOT NULL CHECK (group_name IN ('albums', 'songs')),
    first_id bigint,
    last_id bigint,
    next_id bigint,
    expected bigint NOT NULL CHECK (expected >= 0),
    written bigint NOT NULL DEFAULT 0 CHECK (written BETWEEN 0 AND expected),
    PRIMARY KEY (generation_id, group_name),
    CHECK ((first_id IS NULL) = (last_id IS NULL)),
    CHECK (first_id <= last_id),
    CHECK (next_id IS NULL OR next_id BETWEEN first_id AND last_id)
);

CREATE TABLE IF NOT EXISTS ingestion.release_context_receipts (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    first_id bigint NOT NULL,
    last_id bigint NOT NULL CHECK (last_id >= first_id),
    written integer NOT NULL CHECK (written BETWEEN 0 AND 20000),
    identity_digest text NOT NULL,
    PRIMARY KEY (generation_id, group_name, first_id),
    FOREIGN KEY (generation_id, group_name) REFERENCES ingestion.release_context_groups ON DELETE CASCADE
);

-- Retire the fixed set of legacy routines. RESTRICT makes unexpected dependencies
-- abort the migration instead of deleting other database objects.
DROP FUNCTION IF EXISTS public.search_catalog_v1(jsonb, jsonb),
    public.search_catalog_v2(jsonb, jsonb),
    catalog.artist_title_score(bigint, integer, text, uuid, tsvector),
    catalog.build_search_documents(bigint),
    catalog.build_search_documents_v1(bigint),
    catalog.discovery_hits(text, integer),
    catalog.has_artist_title_match(tsvector, tsvector[], tsvector[]),
    catalog.normalize_search(text),
    catalog.ranked_hits(text, integer),
    catalog.ranked_hits(text, integer, boolean),
    catalog.release_context_score(bigint, text, uuid, smallint),
    catalog.search_request(jsonb, jsonb, boolean),
    catalog.step_ranking_documents(bigint, integer, integer),
    catalog.title_match_span(tsvector, tsquery, tsquery, tsvector[]),
    catalog.version_flags(text),
    ingestion.activate_release_context_backfill(bigint),
    ingestion.active_import(),
    ingestion.adopt_relational_load(bigint, jsonb, text),
    ingestion.begin_run(text, text, text, text, jsonb),
    ingestion.check_relational_candidate(bigint),
    ingestion.check_release_context(bigint),
    ingestion.compare_relational_batch(bigint),
    ingestion.expire(),
    ingestion.fail_run(bigint, jsonb),
    ingestion.finish_relational_load(bigint),
    ingestion.merge_copy_batch(bigint),
    ingestion.merge_relational_range(bigint, text, bigint, bigint),
    ingestion.merge_release_artwork(bigint),
    ingestion.merge_release_context(bigint, text, bigint, bigint, text),
    ingestion.merge_untracked_copy_batch(bigint),
    ingestion.open_copy_stage(),
    ingestion.open_release_artwork_stage(),
    ingestion.open_release_context(bigint, text, text, text, text, boolean),
    ingestion.open_release_context_stage(),
    ingestion.plan_relational_load(bigint, integer, integer, jsonb),
    ingestion.plan_release_context(bigint, jsonb),
    ingestion.prepare(bigint, jsonb),
    ingestion.prepare_untracked(bigint, jsonb),
    ingestion.publish(bigint),
    ingestion.publish_release_context(bigint),
    ingestion.relational_entry(text, text, text, jsonb, bigint),
    ingestion.relational_interrupted(bigint, text),
    ingestion.require_relational_lock(),
    ingestion.require_untracked_load(bigint),
    ingestion.rollback(bigint, bigint),
    ingestion.seal_relational(bigint, jsonb),
    ingestion.seal_validated_relational(bigint, jsonb),
    ingestion.select_active_release_context(bigint, bigint, boolean),
    ingestion.step_relational(bigint, integer),
    ingestion.step_relational_v1(bigint, integer),
    ingestion.step_release_context(bigint, integer),
    ingestion.switch_active(bigint) RESTRICT;

-- Preserve the table and schema privileges of the populated catalog.
REVOKE ALL ON SCHEMA catalog, ingestion FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA catalog, ingestion FROM PUBLIC, anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA catalog, ingestion
    REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated, service_role;

REVOKE USAGE ON TYPE catalog.search_identity FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON TYPE catalog.search_identity TO catalog_search_reader;
GRANT USAGE ON SCHEMA catalog, extensions TO catalog_search_reader;
GRANT USAGE ON SCHEMA catalog TO anon, authenticated;
GRANT USAGE ON SCHEMA ingestion TO catalog_worker, catalog_maintenance;
GRANT SELECT ON catalog.active_generation, catalog.entities, catalog.search_documents,
    catalog.search_keys, catalog.short_prefix_winners, catalog.release_artwork_groups,
    catalog.ranking_revisions, catalog.ranking_documents, catalog.release_contexts,
    catalog.official_release_entities, catalog.recording_versions TO catalog_search_reader;

NOTIFY pgrst, 'reload schema';
