CREATE TABLE catalog.release_contexts (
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

CREATE TABLE catalog.official_release_entities (
    generation_id bigint NOT NULL REFERENCES catalog.release_contexts ON DELETE CASCADE,
    group_name text NOT NULL CHECK (group_name IN ('albums', 'songs')),
    mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, group_name, mbid),
    FOREIGN KEY (generation_id, group_name, mbid) REFERENCES catalog.entities ON DELETE CASCADE
);

CREATE TABLE catalog.recording_versions (
    generation_id bigint NOT NULL REFERENCES catalog.release_contexts ON DELETE CASCADE,
    mbid uuid NOT NULL,
    group_name text GENERATED ALWAYS AS ('songs') STORED,
    flags smallint NOT NULL CHECK (flags BETWEEN 1 AND 3),
    PRIMARY KEY (generation_id, mbid),
    FOREIGN KEY (generation_id, group_name, mbid) REFERENCES catalog.entities ON DELETE CASCADE
);

CREATE TABLE ingestion.release_context_groups (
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

CREATE TABLE ingestion.release_context_receipts (
    generation_id bigint NOT NULL,
    group_name text NOT NULL,
    first_id bigint NOT NULL,
    last_id bigint NOT NULL CHECK (last_id >= first_id),
    written integer NOT NULL CHECK (written BETWEEN 0 AND 20000),
    identity_digest text NOT NULL,
    PRIMARY KEY (generation_id, group_name, first_id),
    FOREIGN KEY (generation_id, group_name) REFERENCES ingestion.release_context_groups ON DELETE CASCADE
);

-- Flag an explicit qualifier while preserving literal names such as Live and Let Die.
CREATE FUNCTION catalog.version_flags(value text) RETURNS smallint
LANGUAGE sql IMMUTABLE STRICT SET search_path = '' AS $$
    SELECT (
        (value ~* '([(\[][^)\]]*\mlive\M|[^[:space:]][[:space:]]+live([[:space:]]*$|[[:space:]]+(at|from|in|on)\M))')::integer
        + 2 * (value ~* '([(\[][^)\]]*\mremix\M|[^[:space:]][[:space:]]+remix[[:space:]]*$)')::integer
    )::smallint;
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

REVOKE ALL ON catalog.release_contexts, catalog.official_release_entities, catalog.recording_versions,
    ingestion.release_context_groups, ingestion.release_context_receipts
    FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
GRANT SELECT ON catalog.release_contexts, catalog.official_release_entities, catalog.recording_versions
    TO catalog_search_reader;
REVOKE ALL ON FUNCTION catalog.version_flags(text), ingestion.check_release_context(bigint),
    ingestion.open_release_context(bigint,text,text,text,text,boolean),
    ingestion.plan_release_context(bigint,jsonb), ingestion.open_release_context_stage(),
    ingestion.merge_release_context(bigint,text,bigint,bigint,text),
    ingestion.step_release_context(bigint,integer), ingestion.publish_release_context(bigint)
    FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
GRANT EXECUTE ON FUNCTION ingestion.open_release_context(bigint,text,text,text,text,boolean),
    ingestion.plan_release_context(bigint,jsonb), ingestion.open_release_context_stage(),
    ingestion.merge_release_context(bigint,text,bigint,bigint,text),
    ingestion.step_release_context(bigint,integer), ingestion.publish_release_context(bigint)
    TO catalog_worker;
GRANT EXECUTE ON FUNCTION catalog.version_flags(text) TO catalog_search_reader;
