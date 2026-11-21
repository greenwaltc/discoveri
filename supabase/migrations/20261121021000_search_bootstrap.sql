CREATE SCHEMA catalog;
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

CREATE TABLE catalog.generations (
    id bigint PRIMARY KEY,
    source text NOT NULL
);

CREATE TABLE catalog.active_generation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    generation_id bigint NOT NULL REFERENCES catalog.generations (id)
);

CREATE TABLE catalog.entities (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id),
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    display_name text NOT NULL CHECK (display_name ~ '[^[:space:]]'),
    subtype text NOT NULL CHECK (subtype ~ '[^[:space:]]'),
    artist_credit text,
    aliases text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (generation_id, group_name, mbid),
    CHECK (
        (group_name = 'artists' AND artist_credit IS NULL)
        OR (group_name = 'songs' AND subtype = 'Recording'
            AND artist_credit IS NOT NULL AND artist_credit ~ '[^[:space:]]')
        OR (group_name = 'albums' AND subtype IN ('Album', 'EP')
            AND artist_credit IS NOT NULL AND artist_credit ~ '[^[:space:]]')
    )
);

CREATE TABLE catalog.artist_credits (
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

CREATE TABLE catalog.releases (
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

CREATE TABLE catalog.release_tracks (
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

-- Store the derived fields once per generation using the same normalizer as queries.
CREATE FUNCTION catalog.normalize_search(value text)
RETURNS text
LANGUAGE sql
STABLE
STRICT
SET search_path = ''
AS $$
    SELECT pg_catalog.lower(extensions.unaccent(
        'extensions.unaccent'::pg_catalog.regdictionary,
        normalize(value, NFC)
    ));
$$;

CREATE TABLE catalog.search_documents (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    search_text text NOT NULL,
    search_vector tsvector NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.entities (generation_id, group_name, mbid)
);

CREATE INDEX search_documents_fts_idx ON catalog.search_documents USING gin (search_vector);
CREATE INDEX search_documents_trgm_idx ON catalog.search_documents
    USING gin (search_text extensions.gin_trgm_ops);

CREATE TABLE catalog.search_keys (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    search_key text COLLATE "C" NOT NULL,
    entity_name boolean NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid, search_key),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.search_documents (generation_id, group_name, mbid) ON DELETE CASCADE
);

CREATE INDEX search_keys_prefix_idx ON catalog.search_keys (generation_id, search_key);

CREATE FUNCTION catalog.build_search_documents(candidate_id bigint)
RETURNS void
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    -- Serialize the active-generation guard with any publication transaction.
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM catalog.active_generation WHERE generation_id = candidate_id) THEN
        RAISE EXCEPTION 'Cannot rebuild active search documents' USING ERRCODE = '22023';
    END IF;

    DELETE FROM catalog.search_documents WHERE generation_id = candidate_id;

    INSERT INTO catalog.search_documents
        (generation_id, group_name, mbid, search_text, search_vector)
    SELECT e.generation_id, e.group_name, e.mbid, prepared.search_text,
           pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, prepared.search_text)
    FROM catalog.entities AS e
    CROSS JOIN LATERAL (
        SELECT catalog.normalize_search(
            concat_ws(' ', e.display_name, array_to_string(e.aliases, ' '), e.artist_credit)
        ) AS search_text
    ) AS prepared
    WHERE e.generation_id = candidate_id;

    INSERT INTO catalog.search_keys (generation_id, group_name, mbid, search_key, entity_name)
    SELECT e.generation_id, e.group_name, e.mbid, catalog.normalize_search(k.value),
           bool_or(k.entity_name)
    FROM catalog.entities AS e
    CROSS JOIN LATERAL (
        SELECT e.display_name AS value, true AS entity_name
        UNION ALL SELECT a.value, true FROM unnest(e.aliases) AS a(value)
        UNION ALL SELECT e.artist_credit, false
    ) AS k
    WHERE e.generation_id = candidate_id AND k.value <> ''
    GROUP BY e.generation_id, e.group_name, e.mbid, catalog.normalize_search(k.value);
END;
$$;

-- The filtered views read with the migration owner's table privileges.
-- Client roles have SELECT on these views and no grants on the underlying tables.
CREATE VIEW catalog.published_search_documents WITH (security_barrier = true) AS
SELECT d.group_name, d.mbid, e.display_name, e.subtype, e.artist_credit,
       d.search_text, d.search_vector
FROM catalog.active_generation AS a
JOIN catalog.search_documents AS d USING (generation_id)
JOIN catalog.entities AS e USING (generation_id, group_name, mbid);

CREATE VIEW catalog.published_search_keys WITH (security_barrier = true) AS
SELECT k.group_name, k.mbid, k.search_key, k.entity_name
FROM catalog.active_generation AS a
JOIN catalog.search_keys AS k USING (generation_id);

REVOKE ALL ON SCHEMA catalog FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA catalog FROM PUBLIC, anon, authenticated, service_role;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA catalog FROM PUBLIC, anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA catalog
    REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated, service_role;
-- Function EXECUTE is granted by PostgreSQL globally by default. Explicitly
-- revoke it for each private routine as it is added, as above.

GRANT USAGE ON SCHEMA catalog TO anon, authenticated;
GRANT SELECT ON catalog.published_search_documents, catalog.published_search_keys TO anon, authenticated;
GRANT EXECUTE ON FUNCTION catalog.normalize_search(text) TO anon, authenticated;

CREATE FUNCTION public.search_catalog_v1(query_text text, per_type_limit integer DEFAULT 5)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
AS $$
DECLARE
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    empty_result CONSTANT jsonb := '{"songs":[],"albums":[],"artists":[]}'::jsonb;
    trimmed text;
    q text;
    prefix_pattern text;
    terms tsquery;
    use_fuzzy boolean;
    result_limit integer;
BEGIN
    IF query_text IS NULL OR per_type_limit IS NULL THEN
        RAISE EXCEPTION 'Search arguments cannot be null' USING ERRCODE = '22023';
    END IF;

    trimmed := btrim(query_text, whitespace);
    IF char_length(trimmed) > 128 THEN
        RAISE EXCEPTION 'Search query exceeds 128 characters' USING ERRCODE = '22023';
    END IF;
    IF char_length(trimmed) < 2 THEN
        RETURN empty_result;
    END IF;

    q := catalog.normalize_search(trimmed);
    IF q = '' THEN
        RETURN empty_result;
    END IF;
    prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
    result_limit := greatest(1, least(per_type_limit, 20));
    terms := plainto_tsquery('pg_catalog.simple'::regconfig, q);
    -- Start with single-token typo matching. Require a real trigram signal
    -- before expanding repetitive or punctuation-only input.
    use_fuzzy := char_length(trimmed) >= 4 AND q ~ '^[[:alnum:]]+$'
        AND cardinality(extensions.show_trgm(q)) >= 4;

    RETURN (
        WITH matches AS (
            SELECT k.group_name, k.mbid,
                   CASE WHEN k.search_key = q AND k.entity_name THEN 0 ELSE 1 END AS tier
            FROM catalog.published_search_keys AS k
            WHERE k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, 2
            FROM catalog.published_search_documents AS d
            WHERE char_length(trimmed) >= 4 AND d.search_vector @@ terms
            UNION ALL
            SELECT d.group_name, d.mbid, 3
            FROM catalog.published_search_documents AS d
            WHERE use_fuzzy AND d.search_text OPERATOR(extensions.%>) q
        ),
        best AS (
            SELECT group_name, mbid, min(tier) AS tier
            FROM matches
            GROUP BY group_name, mbid
        ),
        ranked AS (
            SELECT d.group_name, d.mbid, d.display_name, d.subtype, d.artist_credit,
                   row_number() OVER (
                       PARTITION BY d.group_name ORDER BY b.tier, d.mbid
                   ) AS position
            FROM best AS b
            JOIN catalog.published_search_documents AS d USING (group_name, mbid)
        ),
        grouped AS (
            SELECT group_name, jsonb_agg(jsonb_build_object(
                'mbid', mbid, 'display_name', display_name,
                'subtype', subtype, 'artist_credit', artist_credit
            ) ORDER BY position) AS hits
            FROM ranked
            WHERE position <= result_limit
            GROUP BY group_name
        )
        SELECT empty_result || coalesce(jsonb_object_agg(group_name, hits), '{}'::jsonb)
        FROM grouped
    );
END;
$$;

REVOKE EXECUTE ON FUNCTION public.search_catalog_v1(text, integer)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.search_catalog_v1(text, integer) TO anon, authenticated;
