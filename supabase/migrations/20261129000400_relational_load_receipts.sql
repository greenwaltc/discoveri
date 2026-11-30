-- Store the ordered work plan for all three source tables before the first COPY.
-- Generation provenance in ingestion.runs binds it to the verified archive and scope.
CREATE TABLE ingestion.relational_load_groups (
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

CREATE TABLE ingestion.relational_load_receipts (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    first_id bigint NOT NULL,
    last_id bigint NOT NULL CHECK (last_id >= first_id),
    emitted bigint NOT NULL CHECK (emitted >= 0),
    PRIMARY KEY (generation_id, group_name, first_id),
    FOREIGN KEY (generation_id, group_name)
        REFERENCES ingestion.relational_load_groups ON DELETE CASCADE
);

-- Retain compatibility with older callers and prevent bypassing the tracked merge.
ALTER FUNCTION ingestion.merge_copy_batch(bigint) RENAME TO merge_untracked_copy_batch;
ALTER FUNCTION ingestion.load_batch(bigint,jsonb) RENAME TO load_untracked_batch;
ALTER FUNCTION ingestion.seal_relational(bigint,jsonb) RENAME TO seal_validated_relational;
ALTER FUNCTION ingestion.prepare(bigint,jsonb) RENAME TO prepare_untracked;
REVOKE EXECUTE ON FUNCTION ingestion.merge_untracked_copy_batch(bigint),
    ingestion.load_untracked_batch(bigint,jsonb), ingestion.seal_validated_relational(bigint,jsonb),
    ingestion.prepare_untracked(bigint,jsonb) FROM catalog_worker;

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

CREATE FUNCTION ingestion.load_batch(candidate bigint, items jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.require_untracked_load(candidate);
    PERFORM ingestion.load_untracked_batch(candidate, items);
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

CREATE OR REPLACE FUNCTION ingestion.relational_entry(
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

REVOKE ALL ON FUNCTION ingestion.require_untracked_load(bigint),
    ingestion.merge_copy_batch(bigint), ingestion.load_batch(bigint,jsonb),
    ingestion.seal_relational(bigint,jsonb), ingestion.prepare(bigint,jsonb),
    ingestion.plan_relational_load(bigint,integer,integer,jsonb),
    ingestion.merge_relational_range(bigint,text,bigint,bigint), ingestion.finish_relational_load(bigint)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.merge_copy_batch(bigint), ingestion.load_batch(bigint,jsonb),
    ingestion.seal_relational(bigint,jsonb), ingestion.prepare(bigint,jsonb),
    ingestion.plan_relational_load(bigint,integer,integer,jsonb),
    ingestion.merge_relational_range(bigint,text,bigint,bigint), ingestion.finish_relational_load(bigint)
TO catalog_worker;
