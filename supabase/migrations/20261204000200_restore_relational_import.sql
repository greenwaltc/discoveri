-- Restore the relational import routines on the retained schema and migration ledger.
-- Each candidate remains private until preparation and publication finish.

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
        WHERE status IN ('loading', 'ready') AND NOT EXISTS (
            SELECT FROM ingestion.relational_preparation AS p WHERE p.generation_id = runs.id
        ) AND NOT EXISTS (
            SELECT FROM ingestion.relational_load_groups AS g WHERE g.generation_id = runs.id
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
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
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
        DELETE FROM catalog.release_artwork_groups WHERE generation_id = expired;
        DELETE FROM catalog.generations WHERE id = expired;
        RETURN NEXT expired;
    END LOOP;
END;
$$;

CREATE FUNCTION ingestion.active_import()
RETURNS TABLE (snapshot text, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT r.snapshot, r.finished_at
    FROM catalog.active_generation AS a JOIN ingestion.runs AS r ON r.id = a.generation_id
    WHERE a.singleton AND r.status = 'published';
$$;

CREATE FUNCTION ingestion.open_copy_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    CREATE TEMPORARY TABLE discoveri_catalog_input (
        group_name text NOT NULL,
        mbid uuid NOT NULL,
        display_name text NOT NULL,
        subtype text NOT NULL,
        aliases text[] NOT NULL,
        artwork_release_mbid uuid,
        artist_mbids uuid[] NOT NULL,
        credited_names text[] NOT NULL,
        join_phrases text[] NOT NULL,
        CHECK (cardinality(artist_mbids) = cardinality(credited_names)
           AND cardinality(artist_mbids) = cardinality(join_phrases))
    ) ON COMMIT DELETE ROWS;
    GRANT INSERT ON pg_temp.discoveri_catalog_input TO catalog_worker;
END;
$$;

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
            WHERE (r.snapshot, r.mode, r.scope, r.pipeline) =
                (snapshot_id, import_mode, scope_hash, 'relational-core/1')
              AND r.status IN ('loading', 'ready')
              AND (EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = r.id)
                OR EXISTS (SELECT FROM ingestion.relational_load_groups WHERE generation_id = r.id))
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
        RETURN QUERY SELECT prior.id, CASE
            WHEN EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = prior.id)
                THEN 'resume'
            WHEN EXISTS (SELECT FROM ingestion.relational_load_groups WHERE generation_id = prior.id)
                THEN 'resume_load'
            ELSE 'reconcile'
        END;
        RETURN;
    END IF;
    SELECT b.run_id INTO STRICT candidate FROM ingestion.begin_run(
        snapshot_id, import_mode, scope_hash, 'relational-core/1', manifest
    ) AS b;
    RETURN QUERY SELECT candidate, 'load'::text;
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

CREATE FUNCTION ingestion.adopt_relational_load(
    candidate bigint, expected jsonb, archive_digest text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
SET work_mem = '16MB' SET max_parallel_workers_per_gather = 0
SET client_min_messages = 'notice' AS $$
DECLARE
    attempt ingestion.runs;
    category text;
    previous_id uuid;
    upper_id uuid;
    bad_id uuid;
    batch_size constant integer := 100000;
    checked_count bigint;
    expected_count bigint;
    final_batch_size bigint;
    last_report timestamptz;
    started_at timestamptz := clock_timestamp();
    last_uuid constant uuid := 'ffffffff-ffff-ffff-ffff-ffffffffffff';
BEGIN
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    attempt := ingestion.check_relational_candidate(candidate);
    IF attempt.status <> 'loading' OR attempt.mode <> 'full'
        OR archive_digest IS NULL
        OR attempt.files #>> '{archive,sha256}' IS DISTINCT FROM archive_digest THEN
        RAISE EXCEPTION 'Legacy adoption requires a loading full candidate and its recorded archive digest';
    END IF;
    IF EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate)
        OR EXISTS (SELECT FROM catalog.search_documents WHERE generation_id = candidate)
        OR EXISTS (SELECT FROM catalog.search_keys WHERE generation_id = candidate)
        OR EXISTS (SELECT FROM catalog.short_prefix_winners WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Legacy adoption requires a candidate without committed preparation or search data';
    END IF;

    -- Validate one ordered key range at a time. The foreign keys already require
    -- every credit to refer to an entity and artist of this generation.
    FOREACH category IN ARRAY ARRAY['albums', 'songs'] LOOP
        previous_id := '00000000-0000-0000-0000-000000000000';
        expected_count := (expected->category->>'emitted')::bigint;
        checked_count := 0;
        last_report := clock_timestamp();
        RAISE NOTICE 'discoveri_adoption_progress %', jsonb_build_object(
            'phase', 'credit_integrity', 'group', category, 'checked', checked_count,
            'expected', expected_count,
            'elapsed_seconds', round(extract(epoch FROM clock_timestamp() - started_at), 3)
        );
        LOOP
            SELECT mbid INTO upper_id FROM (
                SELECT mbid FROM catalog.entities
                WHERE generation_id = candidate AND group_name = category AND mbid >= previous_id
                ORDER BY mbid OFFSET batch_size LIMIT 1
            ) AS boundary;
            SELECT e.mbid INTO bad_id
            FROM catalog.entities AS e
            LEFT JOIN (
                SELECT c.entity_mbid, count(*) AS parts, max(c.position) AS last_position,
                    string_agg(c.credited_name || c.join_phrase, '' ORDER BY c.position) AS credit
                FROM catalog.artist_credits AS c
                WHERE c.generation_id = candidate AND c.group_name = category
                  AND c.entity_mbid BETWEEN previous_id AND coalesce(upper_id, last_uuid)
                  AND c.entity_mbid IS DISTINCT FROM upper_id
                GROUP BY c.entity_mbid
            ) AS credits ON credits.entity_mbid = e.mbid
            WHERE e.generation_id = candidate AND e.group_name = category
              AND e.mbid BETWEEN previous_id AND coalesce(upper_id, last_uuid)
                  AND e.mbid IS DISTINCT FROM upper_id
              AND (credits.parts IS NULL OR credits.parts <> credits.last_position
                   OR e.artist_credit IS DISTINCT FROM credits.credit)
            LIMIT 1;
            IF FOUND THEN
                RAISE EXCEPTION 'Legacy candidate has missing or inconsistent % credits for %', category, bad_id;
            END IF;
            IF upper_id IS NULL THEN
                -- Full ranges are exactly batch_size. Count only the last partial range.
                SELECT count(*) INTO final_batch_size FROM catalog.entities
                WHERE generation_id = candidate AND group_name = category AND mbid >= previous_id;
                checked_count := checked_count + final_batch_size;
            ELSE
                checked_count := checked_count + batch_size;
            END IF;
            IF upper_id IS NULL OR clock_timestamp() - last_report >= interval '15 seconds' THEN
                RAISE NOTICE 'discoveri_adoption_progress %', jsonb_build_object(
                    'phase', 'credit_integrity', 'group', category, 'checked', checked_count,
                    'expected', expected_count,
                    'elapsed_seconds', round(extract(epoch FROM clock_timestamp() - started_at), 3)
                );
                last_report := clock_timestamp();
            END IF;
            EXIT WHEN upper_id IS NULL;
            previous_id := upper_id;
        END LOOP;
    END LOOP;

    RAISE NOTICE 'discoveri_adoption_progress %', jsonb_build_object(
        'phase', 'entity_counts',
        'elapsed_seconds', round(extract(epoch FROM clock_timestamp() - started_at), 3)
    );
    -- This validates the operator-provided totals and seals the generation atomically.
    PERFORM ingestion.seal_relational(candidate, expected);
    UPDATE ingestion.relational_preparation
    SET adoption = jsonb_build_object(
        'verification', 'operator_counts_and_database_credit_integrity',
        'archive_sha256', archive_digest, 'login', session_user, 'adopted_at', clock_timestamp()
    )
    WHERE generation_id = candidate;
END;
$$;

CREATE FUNCTION ingestion.merge_untracked_copy_batch(candidate bigint) RETURNS void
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

CREATE FUNCTION ingestion.seal_validated_relational(candidate bigint, expected jsonb)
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

CREATE FUNCTION ingestion.prepare_untracked(candidate bigint, counts jsonb) RETURNS void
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

CREATE FUNCTION ingestion.require_untracked_load(candidate bigint) RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate FOR UPDATE;
    IF EXISTS (SELECT FROM ingestion.relational_load_groups WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Candidate requires its relational load receipts';
    END IF;
END;
$$;

CREATE FUNCTION ingestion.merge_copy_batch(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.require_untracked_load(candidate);
    PERFORM ingestion.merge_untracked_copy_batch(candidate);
END;
$$;

CREATE FUNCTION ingestion.seal_relational(candidate bigint, expected jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.require_untracked_load(candidate);
    PERFORM ingestion.seal_validated_relational(candidate, expected);
END;
$$;

CREATE FUNCTION ingestion.prepare(candidate bigint, counts jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.require_untracked_load(candidate);
    PERFORM ingestion.prepare_untracked(candidate, counts);
END;
$$;

CREATE FUNCTION ingestion.plan_relational_load(
    candidate bigint, load_version integer, width integer, source_groups jsonb DEFAULT NULL
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    previous_plan jsonb;
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    IF EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate) THEN
        RAISE EXCEPTION 'Relational candidate is sealed';
    END IF;
    SELECT jsonb_object_agg(group_name, to_jsonb(g) - 'generation_id' - 'group_name')
    INTO previous_plan FROM ingestion.relational_load_groups AS g WHERE generation_id = candidate;
    IF previous_plan IS NULL THEN
        IF source_groups IS NULL THEN
            RETURN NULL;
        END IF;
        -- Never declare a plan over existing untracked rows.
        IF EXISTS (SELECT FROM catalog.entities WHERE generation_id = candidate) THEN
            RAISE EXCEPTION 'Existing candidate rows require legacy recovery';
        END IF;
        INSERT INTO ingestion.relational_load_groups (
            generation_id, group_name, projection_version, range_width, first_id, last_id, next_id, input_count
        )
        SELECT candidate, g.group_name, load_version, width, g.first_id, g.last_id, g.first_id, g.input_count
        FROM jsonb_to_recordset(source_groups) AS g(group_name text, first_id bigint, last_id bigint, input_count bigint);
        IF (SELECT count(*) FROM ingestion.relational_load_groups WHERE generation_id = candidate) <> 3 THEN
            RAISE EXCEPTION 'Relational load plan must include all three entity groups';
        END IF;
        SELECT jsonb_object_agg(group_name, to_jsonb(g) - 'generation_id' - 'group_name')
        INTO previous_plan FROM ingestion.relational_load_groups AS g WHERE generation_id = candidate;
    END IF;
    IF EXISTS (
        SELECT FROM ingestion.relational_load_groups
        WHERE generation_id = candidate AND (projection_version, range_width)
            IS DISTINCT FROM (load_version, width)
    ) THEN
        RAISE EXCEPTION 'Relational load plan needs its original projection version and range width';
    END IF;
    IF source_groups IS NOT NULL AND EXISTS (
        SELECT FROM jsonb_to_recordset(source_groups)
            AS intended(group_name text, first_id bigint, last_id bigint, input_count bigint)
        FULL JOIN (SELECT * FROM ingestion.relational_load_groups WHERE generation_id = candidate) AS saved
            USING (group_name)
        WHERE (intended.first_id, intended.last_id, intended.input_count)
            IS DISTINCT FROM (saved.first_id, saved.last_id, saved.input_count)
    ) THEN
        RAISE EXCEPTION 'Scratch projection no longer matches the committed load plan';
    END IF;
    RETURN previous_plan;
END;
$$;

CREATE FUNCTION ingestion.merge_relational_range(
    candidate bigint, category text, first_source_id bigint, last_source_id bigint
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    progress ingestion.relational_load_groups;
    loaded bigint;
    valid_group boolean;
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    SELECT * INTO STRICT progress FROM ingestion.relational_load_groups
        WHERE generation_id = candidate AND group_name = category FOR UPDATE;
    IF progress.next_id IS NULL OR first_source_id IS DISTINCT FROM progress.next_id
        OR last_source_id IS DISTINCT FROM least(first_source_id + progress.range_width - 1, progress.last_id)
        OR EXISTS (SELECT FROM ingestion.relational_preparation WHERE generation_id = candidate)
        OR (category <> 'artists' AND EXISTS (
            SELECT FROM ingestion.relational_load_groups
            WHERE generation_id = candidate AND group_name = 'artists' AND next_id IS NOT NULL
        ))
    THEN
        RAISE EXCEPTION 'COPY range does not match the next relational load checkpoint';
    END IF;

    -- The merge checks the role, temp schema, table owner and ordinary relation kind.
    -- If the subsequent check or receipt fails, PostgreSQL rolls back the merge as well.
    PERFORM ingestion.merge_untracked_copy_batch(candidate);
    SELECT count(*), coalesce(bool_and(group_name = category), true)
        INTO loaded, valid_group FROM ONLY pg_temp.discoveri_catalog_input;
    IF NOT valid_group OR loaded > last_source_id - first_source_id + 1 THEN
        RAISE EXCEPTION 'Staged rows do not match the declared COPY group or range size';
    END IF;
    INSERT INTO ingestion.relational_load_receipts (generation_id, group_name, first_id, last_id, emitted)
    VALUES (candidate, category, first_source_id, last_source_id, loaded);
    UPDATE ingestion.relational_load_groups
    SET next_id = CASE WHEN last_source_id < progress.last_id THEN last_source_id + 1 END,
        emitted = emitted + loaded, updated_at = clock_timestamp()
    WHERE generation_id = candidate AND group_name = category;
    RETURN loaded;
END;
$$;

CREATE FUNCTION ingestion.finish_relational_load(candidate bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    counts jsonb;
BEGIN
    -- Use the same table/row lock order as adoption and the publication lifecycle.
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    PERFORM ingestion.check_relational_candidate(candidate);
    SELECT jsonb_object_agg(group_name, jsonb_build_object(
        'input', input_count, 'included', emitted, 'emitted', emitted, 'rejected', 0
    )) INTO counts
    FROM ingestion.relational_load_groups WHERE generation_id = candidate
    HAVING count(*) = 3 AND bool_and(next_id IS NULL);
    IF counts IS NULL THEN
        RETURN false;
    END IF;
    PERFORM ingestion.seal_validated_relational(candidate, counts);
    RETURN true;
END;
$$;

CREATE FUNCTION ingestion.open_release_artwork_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    CREATE TEMP TABLE discoveri_release_artwork_input (
        release_mbid uuid NOT NULL,
        release_group_mbid uuid NOT NULL
    ) ON COMMIT DROP;
    GRANT INSERT ON pg_temp.discoveri_release_artwork_input TO catalog_worker;
END;
$$;

CREATE FUNCTION ingestion.merge_release_artwork(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_release_artwork_input'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't'
    ) THEN
        RAISE EXCEPTION 'Release artwork COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO catalog.release_artwork_groups (generation_id, release_mbid, release_group_mbid)
    SELECT candidate, release_mbid, release_group_mbid FROM ONLY pg_temp.discoveri_release_artwork_input
    ON CONFLICT (generation_id, release_mbid) DO NOTHING;
END;
$$;

CREATE FUNCTION ingestion.step_relational_v1(candidate bigint, batch_size integer)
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

CREATE FUNCTION ingestion.step_relational(candidate bigint, batch_size integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
SET work_mem = '8MB' SET max_parallel_workers_per_gather = 0 AS $$
DECLARE
    sealed ingestion.relational_preparation;
    progress catalog.ranking_revisions;
BEGIN
    IF NOT EXISTS (SELECT FROM catalog.ranking_revisions
                   WHERE generation_id = candidate AND revision = 1 AND selected) THEN
        PERFORM ingestion.check_relational_candidate(candidate);
        SELECT * INTO STRICT sealed FROM ingestion.relational_preparation
        WHERE generation_id = candidate FOR UPDATE;
        progress := catalog.step_ranking_documents(candidate, 1, batch_size);
        IF progress.group_index < 4 THEN
            RETURN to_jsonb(progress) || jsonb_build_object('phase', 'ranking_fields');
        END IF;
        IF progress.document_counts IS DISTINCT FROM ARRAY[
            (sealed.counts->'artists'->>'emitted')::bigint,
            (sealed.counts->'albums'->>'emitted')::bigint,
            (sealed.counts->'songs'->>'emitted')::bigint
        ] THEN
            RAISE EXCEPTION 'Ranking document counts differ from the sealed catalog';
        END IF;
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_index WHERE indisvalid AND indisready
                       AND indexrelid = 'catalog.ranking_documents_terms_idx'::regclass) THEN
            RAISE EXCEPTION 'Ranking terms index missing or invalid';
        END IF;
        -- The generation remains private until the existing publish transaction.
        UPDATE catalog.ranking_revisions SET selected = true
        WHERE generation_id = candidate AND revision = 1;
    END IF;
    RETURN ingestion.step_relational_v1(candidate, batch_size);
END;
$$;

CREATE FUNCTION ingestion.check_release_context(target bigint) RETURNS catalog.release_contexts
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    build catalog.release_contexts;
BEGIN
    PERFORM ingestion.require_relational_lock();
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO STRICT build FROM catalog.release_contexts WHERE generation_id = target FOR UPDATE;
    IF build.backfill THEN
        IF target IS DISTINCT FROM (SELECT generation_id FROM catalog.active_generation)
           OR build.publication_revision <> (SELECT coalesce(max(revision), 0) FROM ingestion.switches)
        THEN
            RAISE EXCEPTION 'Active release-context target changed';
        END IF;
    ELSE
        PERFORM ingestion.check_relational_candidate(target);
    END IF;
    RETURN build;
END;
$$;

CREATE FUNCTION ingestion.open_release_context(
    target bigint, snapshot_id text, import_mode text, scope_hash text, digest text, active_backfill boolean
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    attempt ingestion.runs;
    build catalog.release_contexts;
BEGIN
    IF active_backfill THEN
        IF NOT pg_try_advisory_lock(1835102825, 1) THEN
            RAISE EXCEPTION 'Another snapshot import or release-context build is running';
        END IF;
    ELSE
        PERFORM ingestion.check_relational_candidate(target);
    END IF;
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO STRICT attempt FROM ingestion.runs WHERE id = target;
    IF (attempt.snapshot, attempt.mode, attempt.scope) IS DISTINCT FROM (snapshot_id, import_mode, scope_hash)
       OR digest IS NULL OR attempt.files #>> '{archive,sha256}' IS DISTINCT FROM digest
       OR (active_backfill AND attempt.status <> 'published')
    THEN
        RAISE EXCEPTION 'Release-context snapshot, scope or archive does not match the catalog';
    END IF;
    INSERT INTO catalog.release_contexts
        (generation_id, derivation, archive_digest, publication_revision, backfill, prior_ranking_revision)
    VALUES (target, 1, digest, (SELECT coalesce(max(revision), 0) FROM ingestion.switches), active_backfill,
            (SELECT revision FROM catalog.ranking_revisions WHERE generation_id = target AND selected))
    ON CONFLICT DO NOTHING;
    build := ingestion.check_release_context(target);
    IF build.archive_digest <> digest OR build.backfill IS DISTINCT FROM active_backfill THEN
        RAISE EXCEPTION 'Release-context run identity changed';
    END IF;
    RETURN build.phase;
END;
$$;

CREATE FUNCTION ingestion.plan_release_context(target bigint, groups jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF (ingestion.check_release_context(target)).phase <> 'official' THEN
        RAISE EXCEPTION 'Release-context official input is already sealed';
    END IF;
    INSERT INTO ingestion.release_context_groups
        (generation_id, group_name, first_id, last_id, next_id, expected)
    SELECT target, s.group_name, s.first_id, s.last_id, s.first_id, s.expected
    FROM jsonb_to_recordset(groups) AS s(group_name text, first_id bigint, last_id bigint, expected bigint)
    ON CONFLICT DO NOTHING;
    IF jsonb_array_length(groups) <> 2 OR EXISTS (
        SELECT FROM jsonb_to_recordset(groups) AS s(group_name text, first_id bigint, last_id bigint, expected bigint)
        WHERE NOT EXISTS (
            SELECT FROM ingestion.release_context_groups AS g
            WHERE (g.generation_id, g.group_name) = (target, s.group_name)
              AND (g.first_id, g.last_id, g.expected) IS NOT DISTINCT FROM (s.first_id, s.last_id, s.expected)
        )
    ) THEN
        RAISE EXCEPTION 'Release-context range plan differs from the committed run';
    END IF;
    RETURN (
        SELECT jsonb_object_agg(group_name, jsonb_build_object('next_id', next_id, 'last_id', last_id))
        FROM ingestion.release_context_groups WHERE generation_id = target
    );
END;
$$;

CREATE FUNCTION ingestion.open_release_context_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    CREATE TEMP TABLE discoveri_official_input (mbid uuid PRIMARY KEY) ON COMMIT DROP;
    GRANT INSERT ON pg_temp.discoveri_official_input TO catalog_worker;
END;
$$;

CREATE FUNCTION ingestion.merge_release_context(
    target bigint, category text, first_source_id bigint, last_source_id bigint, expected_digest text
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    progress ingestion.release_context_groups;
    inserted bigint;
    actual_digest text;
BEGIN
    IF (ingestion.check_release_context(target)).phase <> 'official' THEN
        RAISE EXCEPTION 'Release-context official input is already sealed';
    END IF;
    SELECT * INTO STRICT progress FROM ingestion.release_context_groups
    WHERE generation_id = target AND group_name = category FOR UPDATE;
    IF progress.next_id IS NULL OR first_source_id IS DISTINCT FROM progress.next_id
       OR last_source_id IS DISTINCT FROM least(progress.last_id, first_source_id + 19999)
    THEN
        RAISE EXCEPTION 'Unexpected release-context source range';
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_official_input' AND relkind = 'r' AND relpersistence = 't'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
    ) THEN
        RAISE EXCEPTION 'Official release COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;
    WITH merged AS (
        INSERT INTO catalog.official_release_entities (generation_id, group_name, mbid)
        SELECT target, category, mbid FROM ONLY pg_temp.discoveri_official_input
        RETURNING mbid
    )
    SELECT count(*), md5(coalesce(string_agg(mbid::text, chr(10) ORDER BY mbid), ''))
    INTO inserted, actual_digest FROM merged;
    IF actual_digest IS DISTINCT FROM expected_digest THEN
        RAISE EXCEPTION 'Official release destination identities differ from the verified source range';
    END IF;
    INSERT INTO ingestion.release_context_receipts VALUES
        (target, category, first_source_id, last_source_id, inserted, actual_digest);
    UPDATE ingestion.release_context_groups
    SET next_id = CASE WHEN last_source_id < last_id THEN last_source_id + 1 END,
        written = written + inserted
    WHERE generation_id = target AND group_name = category;
    RETURN inserted;
END;
$$;

CREATE FUNCTION ingestion.step_release_context(target bigint, batch_size integer) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
SET work_mem = '8MB' SET max_parallel_workers_per_gather = 0 AS $$
DECLARE
    build catalog.release_contexts;
    fields catalog.ranking_revisions;
    written bigint;
    recorded bigint;
BEGIN
    IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 20000 THEN
        RAISE EXCEPTION 'Invalid release-context preparation batch size';
    END IF;
    build := ingestion.check_release_context(target);
    CASE build.phase
    WHEN 'official' THEN
        IF (SELECT count(*) FROM ingestion.release_context_groups AS g
            WHERE g.generation_id = target AND g.next_id IS NULL AND g.written = g.expected) <> 2
        THEN
            RAISE EXCEPTION 'Release-context source groups or receipts are incomplete';
        END IF;
        build.phase := 'versions';
    WHEN 'versions' THEN
        WITH recordings AS MATERIALIZED (
            SELECT mbid, display_name, aliases FROM catalog.entities
            WHERE generation_id = target AND group_name = 'songs'
              AND mbid >= coalesce(build.last_recording, '00000000-0000-0000-0000-000000000000')
              AND mbid IS DISTINCT FROM build.last_recording
            ORDER BY mbid LIMIT batch_size
        ), recorded_versions AS (
            INSERT INTO catalog.recording_versions (generation_id, mbid, flags)
            SELECT target, r.mbid, f.flags FROM recordings AS r
            CROSS JOIN LATERAL (
                SELECT bit_or(catalog.version_flags(name)) AS flags
                FROM unnest(ARRAY[r.display_name] || r.aliases) AS names(name)
            ) AS f WHERE f.flags <> 0
            RETURNING mbid
        )
        SELECT max(mbid::text)::uuid, count(*), (SELECT count(*) FROM recorded_versions)
        INTO build.last_recording, recorded, written FROM recordings;
        build.version_count := build.version_count + written;
        IF recorded = 0 THEN
            build.phase := CASE WHEN build.backfill THEN 'fields' ELSE 'ready' END;
        END IF;
    WHEN 'fields' THEN
        fields := catalog.step_ranking_documents(target, 1, batch_size);
        IF fields.group_index = 4 THEN
            build.phase := 'ready';
        END IF;
    WHEN 'ready' THEN
        RETURN to_jsonb(build);
    END CASE;
    UPDATE catalog.release_contexts
    SET phase = build.phase, last_recording = build.last_recording, version_count = build.version_count
    WHERE generation_id = target;
    RETURN to_jsonb(build) || jsonb_build_object('ranking_progress', to_jsonb(fields));
END;
$$;

CREATE FUNCTION ingestion.publish_release_context(target bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    build catalog.release_contexts;
BEGIN
    build := ingestion.check_release_context(target);
    IF build.backfill OR build.phase <> 'ready' OR NOT EXISTS (
        SELECT FROM catalog.ranking_revisions WHERE generation_id = target AND revision = 1 AND selected
    ) THEN
        RAISE EXCEPTION 'Release context and ranking fields must be ready before publication';
    END IF;
    UPDATE catalog.release_contexts SET selected = true WHERE generation_id = target;
    PERFORM ingestion.publish(target);
END;
$$;

CREATE FUNCTION ingestion.select_active_release_context(
    target bigint, expected_revision bigint, enable boolean
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    build catalog.release_contexts;
    fields catalog.ranking_revisions;
    counts jsonb;
BEGIN
    IF NOT pg_try_advisory_xact_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another snapshot import or release-context build is running';
    END IF;
    build := ingestion.check_release_context(target);
    IF NOT build.backfill OR build.phase <> 'ready'
       OR expected_revision IS DISTINCT FROM build.publication_revision OR enable IS NULL
    THEN
        RAISE EXCEPTION 'Expected a completed release-context backfill for this publication revision';
    END IF;
    SELECT * INTO STRICT fields FROM catalog.ranking_revisions
    WHERE generation_id = target AND revision = 1;
    SELECT report INTO STRICT counts FROM ingestion.runs WHERE id = target AND status = 'published';
    IF fields.group_index <> 4 OR fields.document_counts IS DISTINCT FROM ARRAY[
        (counts->'artists'->>'emitted')::bigint,
        (counts->'albums'->>'emitted')::bigint,
        (counts->'songs'->>'emitted')::bigint
    ] THEN
        RAISE EXCEPTION 'Backfilled ranking documents differ from the published counts';
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_index WHERE indisvalid AND indisready
          AND indexrelid = 'catalog.ranking_documents_terms_idx'::regclass
    ) THEN
        RAISE EXCEPTION 'Ranking terms index missing or invalid';
    END IF;
    UPDATE catalog.ranking_revisions SET selected = false
    WHERE generation_id = target AND selected;
    UPDATE catalog.ranking_revisions SET selected = true
    WHERE generation_id = target AND revision = CASE WHEN enable THEN 1 ELSE build.prior_ranking_revision END;
    UPDATE catalog.release_contexts SET selected = enable WHERE generation_id = target;
END;
$$;

CREATE FUNCTION ingestion.activate_release_context_backfill(target bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    expected_revision bigint;
BEGIN
    PERFORM ingestion.require_relational_lock();
    SELECT publication_revision INTO STRICT expected_revision
    FROM catalog.release_contexts WHERE generation_id = target;
    PERFORM ingestion.select_active_release_context(target, expected_revision, true);
    RETURN expected_revision;
END;
$$;

REVOKE EXECUTE ON FUNCTION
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
    ingestion.switch_active(bigint)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION
    ingestion.activate_release_context_backfill(bigint),
    ingestion.adopt_relational_load(bigint, jsonb, text),
    ingestion.begin_run(text, text, text, text, jsonb),
    ingestion.compare_relational_batch(bigint),
    ingestion.fail_run(bigint, jsonb),
    ingestion.finish_relational_load(bigint),
    ingestion.merge_copy_batch(bigint),
    ingestion.merge_relational_range(bigint, text, bigint, bigint),
    ingestion.merge_release_artwork(bigint),
    ingestion.merge_release_context(bigint, text, bigint, bigint, text),
    ingestion.open_copy_stage(),
    ingestion.open_release_artwork_stage(),
    ingestion.open_release_context(bigint, text, text, text, text, boolean),
    ingestion.open_release_context_stage(),
    ingestion.plan_relational_load(bigint, integer, integer, jsonb),
    ingestion.plan_release_context(bigint, jsonb),
    ingestion.prepare(bigint, jsonb),
    ingestion.publish(bigint),
    ingestion.publish_release_context(bigint),
    ingestion.relational_entry(text, text, text, jsonb, bigint),
    ingestion.relational_interrupted(bigint, text),
    ingestion.seal_relational(bigint, jsonb),
    ingestion.select_active_release_context(bigint, bigint, boolean),
    ingestion.step_relational(bigint, integer),
    ingestion.step_release_context(bigint, integer)
TO catalog_worker;
GRANT EXECUTE ON FUNCTION ingestion.expire(), ingestion.active_import() TO catalog_maintenance;
