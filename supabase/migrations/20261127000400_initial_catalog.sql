-- Discoveri's initial schema for an empty Supabase project.
-- catalog holds MusicBrainz generations and search data, ingestion controls publication,
-- and public exposes the search RPC. supabase/seed.sql supplies optional development data.

-- 1. Schemas, extensions and service roles
CREATE SCHEMA catalog;
CREATE SCHEMA ingestion;
CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

-- Supabase can preserve cluster roles across local database resets.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_worker') THEN
        CREATE ROLE catalog_worker NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_search_reader') THEN
        CREATE ROLE catalog_search_reader NOLOGIN;
    END IF;
END;
$$;

-- The migration owner can assume these roles explicitly. It does not inherit their grants.
GRANT catalog_worker, catalog_search_reader TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;

-- 2. MusicBrainz entities and generation boundaries
-- A generation is an immutable catalog snapshot once published. Retention starts when it is displaced.
CREATE TABLE catalog.generations (
    id bigint PRIMARY KEY,
    source text NOT NULL,
    displaced_at timestamptz
);

-- The single published pointer can be absent before the seed or first import.
CREATE TABLE catalog.active_generation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    generation_id bigint NOT NULL REFERENCES catalog.generations (id)
);

-- The same MusicBrainz ID can recur in different generations and entity types.
CREATE TABLE catalog.entities (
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

-- Album and EP results refer to release groups. Individual editions supply track listings and artwork.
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

-- One recording can appear on multiple editions or at multiple track positions.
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

-- 3. Search indexes and candidate preparation
-- One prepared text document per searchable entity keeps full-text and typo matching off the source tables.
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

-- An entity can have several title, alias and credit keys. The flag separates title matches from credit-only matches.
-- The C collation lets the B-tree bound literal prefix searches by byte order.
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

-- Store only ordered identities. Display fields come from the same generation at read time.
CREATE TABLE catalog.short_prefix_winners (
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

    -- Deleting the documents cascades to old keys and short-prefix winners for this candidate.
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

    -- If the same normalized key is both a name and a credit, retain the stronger name match.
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

    -- Count raw keys as well as distinct identities so alias-heavy prefixes qualify.
    INSERT INTO catalog.short_prefix_winners (generation_id, prefix, position, group_name, mbid)
    WITH matches AS (
        SELECT left(k.search_key, n) AS prefix, k.group_name, k.mbid,
               count(*) AS key_count,
               min(CASE WHEN NOT k.entity_name THEN 2
                        WHEN char_length(k.search_key) = n THEN 0 ELSE 1 END) AS best_tier
        FROM catalog.search_keys AS k
        CROSS JOIN (VALUES (2), (3)) AS lengths(n)
        WHERE k.generation_id = candidate_id AND char_length(k.search_key) >= n
        GROUP BY left(k.search_key, n), k.group_name, k.mbid
    ),
    ranked AS (
        SELECT prefix, group_name, mbid,
               sum(key_count) OVER (PARTITION BY prefix) AS prefix_key_count,
               row_number() OVER (PARTITION BY prefix ORDER BY best_tier, mbid, group_name) AS position
        FROM matches
    )
    SELECT candidate_id, prefix, position, group_name, mbid
    FROM ranked
    WHERE prefix_key_count > 20 AND position <= 20;
END;
$$;

-- 4. Ranked search
-- The private reader resolves the published generation once. STABLE keeps all its reads
-- on one snapshot even if an import publishes a different generation during the request.
CREATE TYPE catalog.search_identity AS (group_name text, mbid uuid);

-- Register pg_trgm's session settings before attaching the similarity threshold to the reader.
SELECT extensions.show_trgm('search');

CREATE FUNCTION catalog.ranked_hits(query_text text, result_limit integer)
RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
-- Let the planner use the current literal prefix and generation for index bounds.
SET plan_cache_mode = force_custom_plan
AS $$
DECLARE
    -- Match the client's Unicode White_Space set before counting code points.
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    empty_result CONSTANT jsonb := '{"results":[]}'::jsonb;
    trimmed text;
    q text;
    prefix_pattern text;
    published_generation bigint;
    limit_count integer := greatest(1, least(result_limit, 20));
    winners catalog.search_identity[] := '{}';
    added catalog.search_identity[];
    open_slots integer;
    tier integer;
BEGIN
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
    SELECT generation_id INTO published_generation FROM catalog.active_generation WHERE singleton;

    -- Unaccent can change length. A longer input can qualify for full-text search even if its
    -- normalized form matches a stored short prefix.
    IF char_length(trimmed) BETWEEN 2 AND 3 AND char_length(q) BETWEEN 2 AND 3 THEN
        winners := ARRAY(
            SELECT ROW(p.group_name, p.mbid)::catalog.search_identity
            FROM catalog.short_prefix_winners AS p
            WHERE p.generation_id = published_generation AND p.prefix = q
              AND p.position <= limit_count
            ORDER BY p.position
        );
    END IF;

    IF cardinality(winners) = 0 THEN
        -- Escape %, _ and the escape marker so user input stays literal.
        prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
        -- Every selected identity is already stronger than any match in a later tier.
        FOR tier IN 0..4 LOOP
            open_slots := limit_count - cardinality(winners);
            EXIT WHEN open_slots = 0;
            CASE tier
                WHEN 0 THEN
                    -- The exact key is unique for this generation and identity.
                    added := ARRAY(
                        SELECT ROW(k.group_name, k.mbid)::catalog.search_identity
                        FROM catalog.search_keys AS k
                        WHERE k.generation_id = published_generation
                          AND k.search_key = q AND k.entity_name
                        ORDER BY k.mbid, k.group_name
                        LIMIT open_slots
                    );
                WHEN 1, 2 THEN
                    -- Deduplicate aliases before the limit and exclude by the full identity.
                    added := ARRAY(
                        SELECT ROW(hit.group_name, hit.mbid)::catalog.search_identity
                        FROM (
                            SELECT DISTINCT k.group_name, k.mbid
                            FROM catalog.search_keys AS k
                            WHERE k.generation_id = published_generation
                              AND k.entity_name = (tier = 1)
                              AND k.search_key LIKE prefix_pattern ESCAPE '!'
                              AND NOT EXISTS (
                                  SELECT FROM unnest(winners) AS w
                                  WHERE w.group_name = k.group_name AND w.mbid = k.mbid
                              )
                            ORDER BY k.mbid, k.group_name
                            LIMIT open_slots
                        ) AS hit
                        ORDER BY hit.mbid, hit.group_name
                    );
                WHEN 3 THEN
                    EXIT WHEN char_length(trimmed) < 4;
                    added := ARRAY(
                        SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                        FROM catalog.search_documents AS d
                        WHERE d.generation_id = published_generation
                          AND d.search_vector @@ plainto_tsquery('pg_catalog.simple'::regconfig, q)
                          AND NOT EXISTS (
                              SELECT FROM unnest(winners) AS w
                              WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                          )
                        ORDER BY d.mbid, d.group_name
                        LIMIT open_slots
                    );
                WHEN 4 THEN
                    -- Require a single alphanumeric token with enough distinct trigrams.
                    EXIT WHEN q !~ '^[[:alnum:]]+$' OR cardinality(extensions.show_trgm(q)) < 4;
                    added := ARRAY(
                        SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                        FROM catalog.search_documents AS d
                        WHERE d.generation_id = published_generation
                          AND d.search_text OPERATOR(extensions.%>) q
                          AND NOT EXISTS (
                              SELECT FROM unnest(winners) AS w
                              WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                          )
                        ORDER BY d.mbid, d.group_name
                        LIMIT open_slots
                    );
            END CASE;
            winners := winners || added;
        END LOOP;
    END IF;

    -- Hydrate only the winning identities and keep their tier order in the JSON array.
    RETURN (
        SELECT jsonb_build_object('results', coalesce(jsonb_agg(
            jsonb_build_object(
                'type', CASE d.group_name WHEN 'songs' THEN 'song' WHEN 'albums' THEN 'album' ELSE 'artist' END,
                'mbid', d.mbid, 'display_name', d.display_name,
                'subtype', d.subtype, 'artist_credit', d.artist_credit
            ) || CASE WHEN d.artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', d.artwork_release_mbid) END
            ORDER BY w.position
        ), '[]'::jsonb))
        FROM unnest(winners) WITH ORDINALITY AS w(group_name, mbid, position)
        JOIN catalog.entities AS d USING (group_name, mbid)
        WHERE d.generation_id = published_generation
    );
END;
$$;

-- Accept JSON scalars here so the Data API cannot coerce malformed arguments before validation.
-- The wrapper runs as the caller and delegates catalog reads to the restricted reader.
CREATE FUNCTION public.search_catalog_v1(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    requested_limit numeric;
BEGIN
    IF jsonb_typeof(query_text) IS DISTINCT FROM 'string' THEN
        RAISE EXCEPTION 'Search query must be a string' USING ERRCODE = '22023';
    END IF;
    IF jsonb_typeof(result_limit) IS DISTINCT FROM 'number' THEN
        RAISE EXCEPTION 'Search limit must be an integer' USING ERRCODE = '22023';
    END IF;

    requested_limit := (result_limit #>> '{}')::numeric;
    IF requested_limit <> trunc(requested_limit) OR requested_limit NOT BETWEEN -2147483648 AND 2147483647 THEN
        RAISE EXCEPTION 'Search limit must be a signed 32-bit integer' USING ERRCODE = '22023';
    END IF;

    RETURN catalog.ranked_hits(query_text #>> '{}', requested_limit::integer);
END;
$$;

COMMENT ON FUNCTION public.search_catalog_v1(jsonb, jsonb) IS
    'Returns one globally ranked list from the published generation. Limit defaults to 15 and clamps to 1–20.';

-- 5. Import, atomic publication and retention
-- Runs survive expiry of their catalog rows. Each attempt owns one generation.
CREATE TABLE ingestion.runs (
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

CREATE UNIQUE INDEX published_input ON ingestion.runs (snapshot, mode, scope, pipeline)
    WHERE status = 'published';

-- Record every switch, including rollback, to catch a candidate prepared for an earlier revision.
CREATE TABLE ingestion.switches (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    previous_id bigint,
    active_id bigint NOT NULL,
    switched_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION ingestion.begin_run(
    snapshot_id text, import_mode text, scope_hash text, version text, manifest jsonb
) RETURNS TABLE (run_id bigint, replay boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    prior ingestion.runs;
BEGIN
    -- A direct/session connection holds this lock until the CLI disconnects.
    IF NOT pg_try_advisory_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another snapshot import is running';
    END IF;
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    UPDATE ingestion.runs SET status = 'failed', finished_at = clock_timestamp(),
        report = report || '{"error":"worker disconnected before publication"}'
        WHERE status IN ('loading', 'ready');

    SELECT * INTO prior FROM ingestion.runs
        WHERE (snapshot, mode, scope, pipeline) = (snapshot_id, import_mode, scope_hash, version)
          AND status = 'published';
    IF FOUND THEN
        IF EXISTS (
            SELECT FROM jsonb_each(prior.files) AS old
            FULL JOIN jsonb_each(manifest) AS new USING (key)
            WHERE (old.value->>'sha256') IS DISTINCT FROM (new.value->>'sha256')
        ) THEN
            RAISE EXCEPTION 'Published input has a different file manifest';
        END IF;
        RETURN QUERY SELECT prior.id, true;
        RETURN;
    END IF;
    IF EXISTS (SELECT FROM ingestion.runs WHERE status = 'published' AND snapshot > snapshot_id) THEN
        RAISE EXCEPTION 'Snapshot predates an already published input';
    END IF;

    INSERT INTO ingestion.runs (snapshot, mode, scope, pipeline, files, predecessor, revision, status)
    VALUES (snapshot_id, import_mode, scope_hash, version, manifest,
        (SELECT generation_id FROM catalog.active_generation),
        (SELECT coalesce(max(revision), 0) FROM ingestion.switches), 'loading')
    RETURNING id INTO run_id;
    INSERT INTO catalog.generations (id, source) VALUES (run_id, snapshot_id);
    RETURN QUERY SELECT run_id, false;
END;
$$;

CREATE FUNCTION ingestion.load_batch(candidate bigint, items jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Candidate is closed for writes'; END IF;

    -- Persist the display credit from the same ordered parts used to store the credit relationships.
    INSERT INTO catalog.entities
        (generation_id, group_name, mbid, display_name, subtype, aliases, artwork_release_mbid, artist_credit)
    SELECT candidate, e.group_name, e.mbid, e.display_name, e.subtype, e.aliases, e.artwork_release_mbid,
           (SELECT string_agg(c.value->>'name' || (c.value->>'joinphrase'), '' ORDER BY c.position)
            FROM jsonb_array_elements(e.credits) WITH ORDINALITY AS c(value, position))
    FROM jsonb_to_recordset(items) AS e(group_name text, mbid uuid, display_name text,
                                         subtype text, aliases text[], artwork_release_mbid uuid, credits jsonb);

    INSERT INTO catalog.artist_credits
        (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
    SELECT candidate, e.group_name, e.mbid, c.position, (c.value->>'mbid')::uuid,
           c.value->>'name', c.value->>'joinphrase'
    FROM jsonb_to_recordset(items) AS e(group_name text, mbid uuid, credits jsonb)
    CROSS JOIN LATERAL jsonb_array_elements(e.credits) WITH ORDINALITY AS c(value, position);
END;
$$;

CREATE FUNCTION ingestion.prepare(candidate bigint, counts jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    attempt ingestion.runs;
    previous ingestion.runs;
    group_key text;
    indexed bigint;
BEGIN
    SELECT * INTO STRICT attempt FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    SELECT * INTO previous FROM ingestion.runs WHERE id = attempt.predecessor;
    -- Derived rows and validation share a transaction. Failed preparation leaves the active catalog visible.
    PERFORM catalog.build_search_documents(candidate);
    FOREACH group_key IN ARRAY ARRAY['artists', 'songs', 'albums'] LOOP
        SELECT count(*) INTO indexed FROM catalog.search_documents
            WHERE generation_id = candidate AND group_name = group_key;
        IF indexed = 0 OR indexed IS DISTINCT FROM (counts->group_key->>'emitted')::bigint THEN
            RAISE EXCEPTION 'Empty or unexpected document count for %: %', group_key, indexed;
        END IF;
        IF previous.mode = attempt.mode AND previous.scope = attempt.scope
           AND indexed < (previous.report->group_key->>'emitted')::bigint * 0.80 THEN
            RAISE EXCEPTION 'Count for % fell by more than 20 percent', group_key;
        END IF;
    END LOOP;
    IF (SELECT count(*) FROM pg_catalog.pg_index WHERE indisvalid AND indisready
        AND indexrelid IN (to_regclass('catalog.search_documents_fts_idx'),
                           to_regclass('catalog.search_documents_trgm_idx'),
                           to_regclass('catalog.search_keys_prefix_idx'))) <> 3 THEN
        RAISE EXCEPTION 'Search index missing or invalid';
    END IF;
    UPDATE ingestion.runs SET status = 'ready', report = counts WHERE id = candidate;
END;
$$;

-- All pointer changes take the same lock, including the empty-catalog bootstrap.
CREATE FUNCTION ingestion.switch_active(target bigint) RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    old_id bigint := (SELECT generation_id FROM catalog.active_generation);
BEGIN
    UPDATE catalog.generations SET displaced_at = clock_timestamp() WHERE id = old_id;
    UPDATE catalog.generations SET displaced_at = NULL WHERE id = target;
    INSERT INTO catalog.active_generation (singleton, generation_id) VALUES (true, target)
        ON CONFLICT (singleton) DO UPDATE SET generation_id = EXCLUDED.generation_id;
    INSERT INTO ingestion.switches (previous_id, active_id) VALUES (old_id, target);
END;
$$;

CREATE FUNCTION ingestion.publish(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    attempt ingestion.runs;
BEGIN
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO STRICT attempt FROM ingestion.runs WHERE id = candidate AND status = 'ready' FOR UPDATE;
    IF attempt.revision <> (SELECT coalesce(max(revision), 0) FROM ingestion.switches)
       OR attempt.predecessor IS DISTINCT FROM (SELECT generation_id FROM catalog.active_generation) THEN
        RAISE EXCEPTION 'Active catalog changed during import';
    END IF;
    PERFORM ingestion.switch_active(candidate);
    UPDATE ingestion.runs SET status = 'published', finished_at = clock_timestamp() WHERE id = candidate;
END;
$$;

CREATE FUNCTION ingestion.fail_run(candidate bigint, details jsonb) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
    UPDATE ingestion.runs SET status = 'failed', report = report || details, finished_at = clock_timestamp()
    WHERE id = candidate AND status IN ('loading', 'ready');
$$;

-- Operator operations. The importer cannot roll back or delete a catalog.
CREATE FUNCTION ingestion.rollback(expected_active bigint, target bigint) RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    IF expected_active IS DISTINCT FROM (SELECT generation_id FROM catalog.active_generation)
       OR NOT EXISTS (SELECT FROM catalog.generations WHERE id = target
                      AND displaced_at > clock_timestamp() - interval '48 hours') THEN
        RAISE EXCEPTION 'Active generation changed or rollback target is outside retention';
    END IF;
    PERFORM ingestion.switch_active(target);
END;
$$;

CREATE FUNCTION ingestion.expire() RETURNS SETOF bigint
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    expired bigint;
BEGIN
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    FOR expired IN
        SELECT g.id FROM catalog.generations AS g LEFT JOIN ingestion.runs AS r ON r.id = g.id
        WHERE (g.displaced_at <= clock_timestamp() - interval '48 hours' OR r.status = 'failed')
          AND NOT EXISTS (SELECT FROM catalog.active_generation WHERE generation_id = g.id)
    LOOP
        DELETE FROM catalog.release_tracks WHERE generation_id = expired;
        DELETE FROM catalog.releases WHERE generation_id = expired;
        DELETE FROM catalog.artist_credits WHERE generation_id = expired;
        -- Search keys and prefix winners cascade with their documents.
        DELETE FROM catalog.search_documents WHERE generation_id = expired;
        DELETE FROM catalog.entities WHERE generation_id = expired;
        DELETE FROM catalog.generations WHERE id = expired;
        RETURN NEXT expired;
    END LOOP;
END;
$$;

COMMENT ON FUNCTION ingestion.begin_run(text, text, text, text, jsonb) IS
    'Holds the import lock until the session closes. A replay returns the original published generation ID, even after rollback.';

COMMENT ON FUNCTION ingestion.prepare(bigint, jsonb) IS
    'Checks indexed counts against emitted entities. When the active predecessor has the same mode and allowlist digest, a drop greater than 20 percent in any group blocks publication.';

COMMENT ON FUNCTION ingestion.publish(bigint) IS
    'Atomically activates a ready generation. The captured switch revision detects an intervening rollback even if it restores the same predecessor.';

COMMENT ON FUNCTION ingestion.rollback(bigint, bigint) IS
    'Requires the expected active generation and a target displaced less than 48 hours ago. A successful switch starts a new retention window for the generation it displaces.';

COMMENT ON FUNCTION ingestion.expire() IS
    'Deletes inactive failed or expired generations under the publication lock. Returns the IDs removed and preserves the import history.';

-- 6. Privileges and API discovery
-- Readers can only call the ranked function. The worker can only invoke its ingestion procedures.
-- Keep staging and retained generations out of the Data API. Only the reader may read the base
-- search relations, and it filters every query to the published generation.
REVOKE ALL ON SCHEMA catalog, ingestion FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA catalog, ingestion FROM PUBLIC, anon, authenticated, service_role;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA catalog, ingestion FROM PUBLIC, anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA catalog, ingestion
    REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated, service_role;

REVOKE USAGE ON TYPE catalog.search_identity FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA catalog, extensions TO catalog_search_reader;
GRANT USAGE ON TYPE catalog.search_identity TO catalog_search_reader;
GRANT SELECT ON catalog.active_generation, catalog.entities, catalog.search_documents,
    catalog.search_keys, catalog.short_prefix_winners TO catalog_search_reader;
GRANT EXECUTE ON FUNCTION catalog.normalize_search(text) TO catalog_search_reader;

-- Set the invocation grants while the migration role still owns the function.
GRANT EXECUTE ON FUNCTION catalog.ranked_hits(text, integer) TO anon, authenticated;
-- PostgreSQL requires CREATE on the schema for the receiving function owner.
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
ALTER FUNCTION catalog.ranked_hits(text, integer) OWNER TO catalog_search_reader;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;

GRANT USAGE ON SCHEMA catalog TO anon, authenticated;
REVOKE ALL ON FUNCTION public.search_catalog_v1(jsonb, jsonb) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.search_catalog_v1(jsonb, jsonb) TO anon, authenticated;

GRANT USAGE ON SCHEMA ingestion TO catalog_worker;
GRANT EXECUTE ON FUNCTION ingestion.begin_run(text, text, text, text, jsonb),
    ingestion.load_batch(bigint, jsonb), ingestion.prepare(bigint, jsonb),
    ingestion.publish(bigint), ingestion.fail_run(bigint, jsonb) TO catalog_worker;

NOTIFY pgrst, 'reload schema';
