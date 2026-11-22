CREATE SCHEMA ingestion;
-- Database resets can preserve cluster roles.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_worker') THEN
        CREATE ROLE catalog_worker NOLOGIN;
    END IF;
END;
$$;
GRANT catalog_worker TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
GRANT USAGE ON SCHEMA ingestion TO catalog_worker;

ALTER TABLE catalog.generations ADD COLUMN displaced_at timestamptz;

-- Runs survive expiry of their catalog rows. Each attempt owns one generation.
CREATE TABLE ingestion.runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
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
SELECT setval(pg_get_serial_sequence('ingestion.runs', 'id'),
              greatest(2, coalesce(max(id), 0))) FROM catalog.generations;

CREATE UNIQUE INDEX published_input ON ingestion.runs (snapshot, mode, scope, pipeline)
    WHERE status = 'published';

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

    INSERT INTO catalog.entities
        (generation_id, group_name, mbid, display_name, subtype, aliases, artist_credit)
    SELECT candidate, e.group_name, e.mbid, e.display_name, e.subtype, e.aliases,
           (SELECT string_agg(c.value->>'name' || (c.value->>'joinphrase'), '' ORDER BY c.position)
            FROM jsonb_array_elements(e.credits) WITH ORDINALITY AS c(value, position))
    FROM jsonb_to_recordset(items) AS e(group_name text, mbid uuid, display_name text,
                                         subtype text, aliases text[], credits jsonb);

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
        DELETE FROM catalog.search_documents WHERE generation_id = expired;
        DELETE FROM catalog.entities WHERE generation_id = expired;
        DELETE FROM catalog.generations WHERE id = expired;
        RETURN NEXT expired;
    END LOOP;
END;
$$;

REVOKE ALL ON SCHEMA ingestion FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA ingestion FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA ingestion FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.begin_run(text, text, text, text, jsonb),
    ingestion.load_batch(bigint, jsonb), ingestion.prepare(bigint, jsonb),
    ingestion.publish(bigint), ingestion.fail_run(bigint, jsonb) TO catalog_worker;
