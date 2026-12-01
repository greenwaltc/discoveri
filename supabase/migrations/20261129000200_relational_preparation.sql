-- A candidate stays private across commits. Only the publication transaction changes the pointer.
CREATE TABLE ingestion.relational_preparation (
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

CREATE TABLE ingestion.relational_prefix_partials (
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

CREATE FUNCTION ingestion.require_relational_lock() RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_locks
        WHERE locktype = 'advisory' AND classid = 1835102825 AND objid = 1 AND objsubid = 2
          AND database = (SELECT oid FROM pg_catalog.pg_database WHERE datname = current_database())
          AND pid = pg_backend_pid() AND mode = 'ExclusiveLock' AND granted
    ) THEN
        RAISE EXCEPTION 'Relational preparation requires the import session lock';
    END IF;
END;
$$;

CREATE FUNCTION ingestion.check_relational_candidate(candidate bigint)
RETURNS ingestion.runs LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    attempt ingestion.runs;
BEGIN
    PERFORM ingestion.require_relational_lock();
    SELECT * INTO STRICT attempt FROM ingestion.runs WHERE id = candidate FOR UPDATE;
    IF attempt.pipeline <> 'relational-core/1' OR attempt.status NOT IN ('loading', 'ready')
        OR EXISTS (SELECT FROM catalog.active_generation WHERE generation_id = candidate)
        OR attempt.predecessor IS DISTINCT FROM (SELECT generation_id FROM catalog.active_generation)
        OR attempt.revision <> (SELECT coalesce(max(revision), 0) FROM ingestion.switches)
        OR EXISTS (SELECT FROM ingestion.runs WHERE status = 'published' AND snapshot > attempt.snapshot)
    THEN
        RAISE EXCEPTION 'Relational candidate is stale or closed';
    END IF;
    RETURN attempt;
END;
$$;

CREATE FUNCTION ingestion.relational_entry(
    snapshot_id text, import_mode text, scope_hash text, manifest jsonb, requested bigint DEFAULT NULL
) RETURNS TABLE (run_id bigint, disposition text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    prior ingestion.runs;
    candidate bigint;
BEGIN
    IF NOT pg_try_advisory_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another snapshot import is running';
    END IF;
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO prior FROM ingestion.runs
    WHERE (snapshot, mode, scope, pipeline) = (snapshot_id, import_mode, scope_hash, 'relational-core/1')
      AND status = 'published';
    IF NOT FOUND THEN
        IF requested IS NOT NULL THEN
            SELECT * INTO STRICT prior FROM ingestion.runs WHERE id = requested;
        ELSE
            SELECT r.* INTO prior FROM ingestion.runs AS r
            JOIN ingestion.relational_preparation AS p ON p.generation_id = r.id
            WHERE (r.snapshot, r.mode, r.scope, r.pipeline) =
                (snapshot_id, import_mode, scope_hash, 'relational-core/1')
              AND r.status IN ('loading', 'ready')
            ORDER BY r.id DESC LIMIT 1;
        END IF;
    END IF;
    IF prior.id IS NOT NULL THEN
        IF (requested IS NOT NULL AND prior.id <> requested)
            OR (prior.snapshot, prior.mode, prior.scope, prior.pipeline)
                IS DISTINCT FROM (snapshot_id, import_mode, scope_hash, 'relational-core/1')
            OR prior.files #>> '{archive,sha256}' IS NULL
            OR prior.files #>> '{archive,sha256}' IS DISTINCT FROM manifest #>> '{archive,sha256}'
        THEN
            RAISE EXCEPTION 'Relational candidate identity or archive digest differs';
        END IF;
        IF prior.status = 'published' THEN
            RETURN QUERY SELECT prior.id, 'published'::text;
            RETURN;
        END IF;
        PERFORM ingestion.check_relational_candidate(prior.id);
        RETURN QUERY SELECT prior.id, CASE WHEN EXISTS (
            SELECT FROM ingestion.relational_preparation WHERE generation_id = prior.id
        ) THEN 'resume' ELSE 'reconcile' END;
        RETURN;
    END IF;
    SELECT b.run_id INTO STRICT candidate FROM ingestion.begin_run(
        snapshot_id, import_mode, scope_hash, 'relational-core/1', manifest
    ) AS b;
    RETURN QUERY SELECT candidate, 'load'::text;
END;
$$;

CREATE FUNCTION ingestion.seal_relational(candidate bigint, expected jsonb)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    category text;
    actual bigint;
    emitted bigint;
BEGIN
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    PERFORM ingestion.check_relational_candidate(candidate);
    IF EXISTS (SELECT FROM catalog.search_documents WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Unsealed candidate has committed search data';
    END IF;
    FOREACH category IN ARRAY ARRAY['artists', 'albums', 'songs'] LOOP
        emitted := (expected->category->>'emitted')::bigint;
        SELECT count(*) INTO actual FROM catalog.entities
            WHERE generation_id = candidate AND group_name = category;
        IF actual = 0 OR actual IS DISTINCT FROM emitted THEN
            RAISE EXCEPTION 'Empty or unexpected document count for %: %', category, actual
                USING ERRCODE = '22000';
        END IF;
    END LOOP;
    INSERT INTO ingestion.relational_preparation (generation_id, phase, counts)
    VALUES (candidate, 'documents', expected);
END;
$$;

CREATE OR REPLACE FUNCTION ingestion.begin_run(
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
        WHERE status IN ('loading', 'ready') AND NOT EXISTS (
            SELECT FROM ingestion.relational_preparation AS p WHERE p.generation_id = runs.id
        );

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

CREATE OR REPLACE FUNCTION ingestion.load_batch(candidate bigint, items jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Candidate is closed for writes'; END IF;

    IF EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Relational candidate is sealed';
    END IF;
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

CREATE OR REPLACE FUNCTION ingestion.merge_copy_batch(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Candidate is closed for writes'; END IF;

    IF EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Relational candidate is sealed';
    END IF;
    -- A worker can create its own temp objects. The privileged query may read only
    -- the ordinary temp table created by the definer in this database session.
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_catalog_input'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't'
    ) THEN
        RAISE EXCEPTION 'Catalog COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO catalog.entities
        (generation_id, group_name, mbid, display_name, subtype, aliases, artwork_release_mbid, artist_credit)
    SELECT candidate, e.group_name, e.mbid, e.display_name, e.subtype, e.aliases, e.artwork_release_mbid,
           (SELECT string_agg(c.credited_name || c.join_phrase, '' ORDER BY c.position)
            FROM ROWS FROM (pg_catalog.unnest(e.credited_names), pg_catalog.unnest(e.join_phrases))
                WITH ORDINALITY AS c(credited_name, join_phrase, position))
    FROM ONLY pg_temp.discoveri_catalog_input AS e;

    INSERT INTO catalog.artist_credits
        (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
    SELECT candidate, e.group_name, e.mbid, c.position, c.artist_mbid, c.credited_name, c.join_phrase
    FROM ONLY pg_temp.discoveri_catalog_input AS e
    CROSS JOIN LATERAL ROWS FROM (
        pg_catalog.unnest(e.artist_mbids), pg_catalog.unnest(e.credited_names),
        pg_catalog.unnest(e.join_phrases)
    ) WITH ORDINALITY AS c(artist_mbid, credited_name, join_phrase, position);
END;
$$;

CREATE OR REPLACE FUNCTION ingestion.prepare(candidate bigint, counts jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    attempt ingestion.runs;
    previous ingestion.runs;
    group_key text;
    indexed bigint;
BEGIN
    SELECT * INTO STRICT attempt FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Relational candidate is sealed';
    END IF;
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

REVOKE ALL ON FUNCTION ingestion.require_relational_lock(), ingestion.check_relational_candidate(bigint),
    ingestion.relational_entry(text,text,text,jsonb,bigint), ingestion.seal_relational(bigint,jsonb)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.relational_entry(text,text,text,jsonb,bigint),
    ingestion.seal_relational(bigint,jsonb) TO catalog_worker;

CREATE FUNCTION ingestion.step_relational(candidate bigint, batch_size integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
SET work_mem = '8MB' SET max_parallel_workers_per_gather = 0 AS $$
DECLARE
    progress ingestion.relational_preparation;
    attempt ingestion.runs;
    predecessor ingestion.runs;
    groups constant text[] := ARRAY['artists', 'albums', 'songs'];
    category text;
    low_id uuid;
    high_id uuid;
    high_prefix text COLLATE "C";
    old_count bigint;
    new_count bigint;
BEGIN
    IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 20000 THEN
        RAISE EXCEPTION 'Invalid relational preparation batch size';
    END IF;
    attempt := ingestion.check_relational_candidate(candidate);
    SELECT * INTO STRICT progress FROM ingestion.relational_preparation
        WHERE generation_id = candidate FOR UPDATE;
    IF progress.phase = 'ready' THEN
        RETURN to_jsonb(progress);
    END IF;

    category := groups[progress.group_index];
    low_id := coalesce(progress.last_mbid, '00000000-0000-0000-0000-000000000000');
    IF progress.phase IN ('documents', 'keys', 'prefix_shards') THEN
        SELECT mbid INTO high_id FROM (
            SELECT mbid FROM catalog.entities
            WHERE generation_id = candidate AND group_name = category AND mbid >= low_id
                AND mbid IS DISTINCT FROM progress.last_mbid
            ORDER BY mbid LIMIT batch_size
        ) AS batch ORDER BY mbid DESC LIMIT 1;

        IF high_id IS NULL THEN
            progress.last_mbid := NULL;
            progress.group_index := progress.group_index + 1;
            IF progress.group_index > cardinality(groups) THEN
                progress.group_index := 1;
                progress.phase := CASE progress.phase WHEN 'documents' THEN 'keys'
                    WHEN 'keys' THEN 'prefix_shards' ELSE 'prefix_merge' END;
            END IF;
        ELSE
            IF progress.phase = 'documents' THEN
                INSERT INTO catalog.search_documents
                    (generation_id, group_name, mbid, search_text, search_vector)
                SELECT candidate, category, e.mbid, prepared.search_text,
                    to_tsvector('pg_catalog.simple'::regconfig, prepared.search_text)
                FROM catalog.entities AS e
                CROSS JOIN LATERAL (
                    SELECT catalog.normalize_search(
                        concat_ws(' ', e.display_name, array_to_string(e.aliases, ' '), e.artist_credit)
                    ) AS search_text
                ) AS prepared
                WHERE e.generation_id = candidate AND e.group_name = category
                  AND e.mbid BETWEEN low_id AND high_id AND e.mbid IS DISTINCT FROM progress.last_mbid;
            ELSIF progress.phase = 'keys' THEN
                INSERT INTO catalog.search_keys (generation_id, group_name, mbid, search_key, entity_name)
                SELECT candidate, category, e.mbid, catalog.normalize_search(k.value), bool_or(k.entity_name)
                FROM catalog.entities AS e
                CROSS JOIN LATERAL (
                    SELECT e.display_name AS value, true AS entity_name
                    UNION ALL SELECT a.value, true FROM unnest(e.aliases) AS a(value)
                    UNION ALL SELECT e.artist_credit, false
                ) AS k
                WHERE e.generation_id = candidate AND e.group_name = category
                  AND e.mbid BETWEEN low_id AND high_id AND e.mbid IS DISTINCT FROM progress.last_mbid
                  AND k.value <> ''
                GROUP BY e.mbid, catalog.normalize_search(k.value);
            ELSE
                INSERT INTO ingestion.relational_prefix_partials
                    (generation_id, prefix, shard, position, group_name, mbid, tier, key_count)
                WITH matches AS (
                    SELECT left(k.search_key, n) COLLATE "C" AS prefix, k.mbid,
                        count(*) AS key_count, min(CASE WHEN NOT k.entity_name THEN 2
                            WHEN char_length(k.search_key) = n THEN 0 ELSE 1 END) AS tier
                    FROM catalog.search_keys AS k CROSS JOIN (VALUES (2), (3)) AS lengths(n)
                    WHERE k.generation_id = candidate AND k.group_name = category
                      AND k.mbid BETWEEN low_id AND high_id AND k.mbid IS DISTINCT FROM progress.last_mbid
                      AND char_length(k.search_key) >= n
                    GROUP BY 1, k.mbid
                ), ranked AS (
                    SELECT *, sum(key_count) OVER (PARTITION BY prefix) AS prefix_count,
                        row_number() OVER (PARTITION BY prefix ORDER BY tier, mbid) AS position
                    FROM matches
                )
                SELECT candidate, prefix, progress.shard, position, category, mbid, tier,
                    CASE WHEN position = 1 THEN prefix_count ELSE 0 END
                FROM ranked WHERE position <= 20;
                progress.shard := progress.shard + 1;
            END IF;
            progress.last_mbid := high_id;
        END IF;
    ELSE
        -- Bound both the number of prefixes per commit and the local contribution per shard.
        SELECT prefix INTO high_prefix FROM (
            SELECT DISTINCT prefix FROM ingestion.relational_prefix_partials
            WHERE generation_id = candidate AND prefix > coalesce(progress.last_prefix, '')
            ORDER BY prefix LIMIT least(batch_size, 64)
        ) AS batch ORDER BY prefix DESC LIMIT 1;
        IF high_prefix IS NOT NULL THEN
            INSERT INTO catalog.short_prefix_winners (generation_id, prefix, position, group_name, mbid)
            WITH ranked AS (
                SELECT prefix, group_name, mbid, sum(key_count) OVER (PARTITION BY prefix) AS prefix_count,
                    row_number() OVER (PARTITION BY prefix ORDER BY tier, mbid, group_name) AS position
                FROM ingestion.relational_prefix_partials
                WHERE generation_id = candidate AND prefix > coalesce(progress.last_prefix, '')
                    AND prefix <= high_prefix
            )
            SELECT candidate, prefix, position, group_name, mbid FROM ranked
            WHERE prefix_count > 20 AND position <= 20;
            DELETE FROM ingestion.relational_prefix_partials
            WHERE generation_id = candidate AND prefix > coalesce(progress.last_prefix, '')
                AND prefix <= high_prefix;
            progress.last_prefix := high_prefix;
        ELSE
            SELECT * INTO predecessor FROM ingestion.runs WHERE id = attempt.predecessor;
            FOREACH category IN ARRAY groups LOOP
                SELECT count(*) INTO new_count FROM catalog.search_documents
                WHERE generation_id = candidate AND group_name = category;
                IF new_count = 0 OR new_count IS DISTINCT FROM (progress.counts->category->>'emitted')::bigint THEN
                    RAISE EXCEPTION 'Empty or unexpected document count for %: %', category, new_count;
                END IF;
                old_count := (predecessor.report->category->>'emitted')::bigint;
                IF predecessor.mode = attempt.mode AND predecessor.scope = attempt.scope
                    AND new_count < old_count * 0.80 THEN
                    RAISE EXCEPTION 'Count for % fell by more than 20 percent', category;
                END IF;
            END LOOP;
            IF (SELECT count(*) FROM pg_catalog.pg_index WHERE indisvalid AND indisready
                AND indexrelid IN (to_regclass('catalog.search_documents_fts_idx'),
                    to_regclass('catalog.search_documents_trgm_idx'),
                    to_regclass('catalog.search_keys_prefix_idx'))) <> 3 THEN
                RAISE EXCEPTION 'Search index missing or invalid';
            END IF;
            UPDATE ingestion.runs SET status = 'ready', report = progress.counts WHERE id = candidate;
            progress.phase := 'ready';
        END IF;
    END IF;
    UPDATE ingestion.relational_preparation
    SET phase = progress.phase, group_index = progress.group_index, last_mbid = progress.last_mbid,
        shard = progress.shard, last_prefix = progress.last_prefix, updated_at = clock_timestamp(),
        last_error = NULL
    WHERE generation_id = candidate RETURNING * INTO progress;
    RETURN CASE WHEN progress.phase = 'ready' THEN to_jsonb(progress)
        ELSE to_jsonb(progress) - 'counts' END;
END;
$$;

CREATE FUNCTION ingestion.relational_interrupted(candidate bigint, reason text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.require_relational_lock();
    UPDATE ingestion.relational_preparation SET last_error = left(reason, 512), updated_at = clock_timestamp()
    WHERE generation_id = candidate;
END;
$$;

REVOKE ALL ON FUNCTION ingestion.step_relational(bigint,integer), ingestion.relational_interrupted(bigint,text)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.step_relational(bigint,integer), ingestion.relational_interrupted(bigint,text)
TO catalog_worker;

CREATE FUNCTION ingestion.compare_relational_batch(candidate bigint)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_catalog_input'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't'
    ) THEN
        RAISE EXCEPTION 'Catalog COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;

    IF EXISTS (
        SELECT FROM ONLY pg_temp.discoveri_catalog_input AS src
        LEFT JOIN catalog.entities AS e
            ON (e.generation_id, e.group_name, e.mbid) = (candidate, src.group_name, src.mbid)
        LEFT JOIN LATERAL (
            SELECT array_agg(c.artist_mbid ORDER BY c.position) AS mbids,
                array_agg(c.credited_name ORDER BY c.position) AS names,
                array_agg(c.join_phrase ORDER BY c.position) AS phrases,
                string_agg(c.credited_name || c.join_phrase, '' ORDER BY c.position) AS credit
            FROM catalog.artist_credits AS c
            WHERE (c.generation_id, c.group_name, c.entity_mbid) = (candidate, src.group_name, src.mbid)
        ) AS c ON true
        WHERE e.mbid IS NULL
            OR (e.display_name, e.subtype, e.aliases, e.artwork_release_mbid, e.artist_credit)
                IS DISTINCT FROM (src.display_name, src.subtype, src.aliases, src.artwork_release_mbid, c.credit)
            OR (coalesce(c.mbids, '{}'), coalesce(c.names, '{}'), coalesce(c.phrases, '{}'))
                IS DISTINCT FROM (src.artist_mbids, src.credited_names, src.join_phrases)
    ) THEN
        RAISE EXCEPTION 'Committed catalog differs from verified projection' USING ERRCODE = '22000';
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION ingestion.compare_relational_batch(bigint) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.compare_relational_batch(bigint) TO catalog_worker;
