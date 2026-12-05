-- Derived MusicBrainz redirects are versioned separately from core catalog facts.
CREATE TABLE catalog.canonical_revisions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    generation_id bigint NOT NULL REFERENCES catalog.generations(id) ON DELETE CASCADE,
    core_digest text NOT NULL CHECK (core_digest ~ '^[a-f0-9]{64}$'),
    archive_digest text NOT NULL CHECK (archive_digest ~ '^[a-f0-9]{64}$'),
    source text NOT NULL,
    audited_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    valid boolean NOT NULL DEFAULT false,
    audit jsonb NOT NULL DEFAULT '{}',
    UNIQUE (generation_id, archive_digest),
    UNIQUE (generation_id, id)
);

CREATE TABLE catalog.canonical_recordings (
    revision_id bigint NOT NULL REFERENCES catalog.canonical_revisions(id) ON DELETE CASCADE,
    source_mbid uuid NOT NULL,
    recording_mbid uuid NOT NULL,
    release_mbid uuid,
    PRIMARY KEY (revision_id, source_mbid)
);

CREATE TABLE catalog.canonical_releases (
    revision_id bigint NOT NULL REFERENCES catalog.canonical_revisions(id) ON DELETE CASCADE,
    release_group_mbid uuid NOT NULL,
    release_mbid uuid NOT NULL,
    PRIMARY KEY (revision_id, release_group_mbid)
);

GRANT SELECT ON catalog.canonical_revisions, catalog.canonical_recordings, catalog.canonical_releases
TO catalog_search_reader;

CREATE FUNCTION ingestion.open_canonical_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NOT pg_try_advisory_xact_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another catalog build is running';
    END IF;
    CREATE TEMP TABLE canonical_recording_input (
        source_mbid uuid NOT NULL, recording_mbid uuid NOT NULL, release_mbid uuid
    ) ON COMMIT DROP;
    CREATE TEMP TABLE canonical_release_input (
        source_mbid uuid NOT NULL, release_mbid uuid NOT NULL, release_group_mbid uuid NOT NULL
    ) ON COMMIT DROP;
    GRANT INSERT ON pg_temp.canonical_recording_input, pg_temp.canonical_release_input TO catalog_worker;
END;
$$;

CREATE FUNCTION ingestion.check_canonical_source(
    target_generation bigint, supplied_core_digest text, supplied_archive_digest text
) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    expected text;
BEGIN
    SELECT r.files #>> '{archive,sha256}' INTO expected
    FROM ingestion.runs AS r JOIN catalog.generations AS g ON g.id = r.id
    WHERE r.id = target_generation AND r.status IN ('ready', 'published');
    IF expected IS NULL OR expected IS DISTINCT FROM supplied_core_digest THEN
        RAISE EXCEPTION 'Core digest does not match a prepared catalog generation';
    END IF;
    RETURN (SELECT to_jsonb(r) FROM catalog.canonical_revisions AS r
        WHERE (r.generation_id, r.archive_digest) = (target_generation, supplied_archive_digest));
END;
$$;

CREATE FUNCTION ingestion.finish_canonical_stage(
    target_generation bigint, supplied_core_digest text, supplied_archive_digest text, archive_name text
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    prior jsonb;
    revision_id bigint;
    source_count bigint;
    release_count bigint;
    conflicts bigint;
    cycles bigint;
    missing bigint;
    missing_sample uuid[];
    release_conflicts bigint;
    mapped bigint;
    self_maps bigint;
    independent bigint;
    edition_gaps bigint;
    report jsonb;
BEGIN
    IF NOT pg_try_advisory_xact_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another catalog build is running';
    END IF;
    prior := ingestion.check_canonical_source(target_generation, supplied_core_digest, supplied_archive_digest);
    IF prior IS NOT NULL THEN
        RETURN prior;
    END IF;
    IF (SELECT count(*) FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname IN ('canonical_recording_input', 'canonical_release_input')
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't') <> 2 THEN
        RAISE EXCEPTION 'Canonical COPY stages must be initialized in this session' USING ERRCODE = '42501';
    END IF;

    SELECT count(*) INTO source_count FROM ONLY pg_temp.canonical_recording_input;
    SELECT count(*) INTO release_count FROM ONLY pg_temp.canonical_release_input;

    -- Identical rows collapse here. Distinct destinations for the same source remain auditable.
    CREATE TEMP TABLE canonical_recording_choices ON COMMIT DROP AS
    SELECT source_mbid, min(recording_mbid::text)::uuid AS recording_mbid,
        min(release_mbid::text)::uuid AS release_mbid,
        count(DISTINCT recording_mbid) AS destinations
    FROM ONLY pg_temp.canonical_recording_input GROUP BY source_mbid;
    CREATE UNIQUE INDEX ON pg_temp.canonical_recording_choices(source_mbid);
    ANALYZE pg_temp.canonical_recording_choices;

    CREATE TEMP TABLE canonical_release_choices ON COMMIT DROP AS
    SELECT release_group_mbid, min(release_mbid::text)::uuid AS release_mbid,
        count(DISTINCT release_mbid) AS destinations
    FROM ONLY pg_temp.canonical_release_input GROUP BY release_group_mbid;
    CREATE UNIQUE INDEX ON pg_temp.canonical_release_choices(release_group_mbid);
    ANALYZE pg_temp.canonical_release_choices;

    -- Follow chains only for rows whose first destination points onward. Most inputs are terminal.
    CREATE TEMP TABLE canonical_paths ON COMMIT DROP AS
    WITH RECURSIVE path(source_mbid, target, edition, visited, invalid) AS (
        SELECT c.source_mbid, c.recording_mbid, c.release_mbid,
            ARRAY[c.source_mbid], c.destinations > 1
        FROM pg_temp.canonical_recording_choices AS c
        JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) =
            (target_generation, 'songs', c.source_mbid)
        JOIN pg_temp.canonical_recording_choices AS next ON next.source_mbid = c.recording_mbid
        WHERE next.source_mbid <> next.recording_mbid
        UNION ALL
        SELECT p.source_mbid, n.recording_mbid, n.release_mbid,
            p.visited || p.target, n.destinations > 1 OR n.recording_mbid = ANY(p.visited)
        FROM path AS p JOIN pg_temp.canonical_recording_choices AS n ON n.source_mbid = p.target
        WHERE NOT p.invalid AND n.source_mbid <> n.recording_mbid
    )
    SELECT DISTINCT ON (source_mbid) source_mbid, target, edition, invalid
    FROM path ORDER BY source_mbid, cardinality(visited) DESC;
    CREATE UNIQUE INDEX ON pg_temp.canonical_paths(source_mbid);

    CREATE TEMP TABLE canonical_effective ON COMMIT DROP AS
    SELECT c.source_mbid, coalesce(p.target, c.recording_mbid) AS recording_mbid,
        coalesce(t.release_mbid, p.edition, c.release_mbid) AS release_mbid,
        c.destinations > 1 OR coalesce(t.destinations > 1, false) AS conflict,
        coalesce(p.invalid, false) AS invalid_path,
        target.mbid IS NULL AS missing_target
    FROM pg_temp.canonical_recording_choices AS c
    JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) =
        (target_generation, 'songs', c.source_mbid)
    LEFT JOIN pg_temp.canonical_paths AS p USING (source_mbid)
    LEFT JOIN pg_temp.canonical_recording_choices AS t ON t.source_mbid = coalesce(p.target, c.recording_mbid)
    LEFT JOIN catalog.entities AS target ON (target.generation_id, target.group_name, target.mbid) =
        (target_generation, 'songs', coalesce(p.target, c.recording_mbid));

    SELECT count(*), count(*) FILTER (WHERE source_mbid = recording_mbid),
        count(*) FILTER (WHERE conflict), count(*) FILTER (WHERE invalid_path),
        count(*) FILTER (WHERE missing_target), count(*) FILTER (WHERE release_mbid IS NULL)
    INTO mapped, self_maps, conflicts, cycles, missing, edition_gaps FROM pg_temp.canonical_effective;

    SELECT ARRAY(SELECT source_mbid FROM pg_temp.canonical_effective
        WHERE missing_target ORDER BY source_mbid LIMIT 20) INTO missing_sample;
    SELECT count(*) - mapped INTO independent
    FROM catalog.entities WHERE generation_id = target_generation AND group_name = 'songs';

    SELECT count(*) INTO release_conflicts
    FROM pg_temp.canonical_release_choices AS c
    JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) =
        (target_generation, 'albums', c.release_group_mbid)
    LEFT JOIN catalog.releases AS known ON (known.generation_id, known.mbid) =
        (target_generation, c.release_mbid)
    LEFT JOIN catalog.release_artwork_groups AS artwork ON (artwork.generation_id, artwork.release_mbid) =
        (target_generation, c.release_mbid)
    WHERE c.destinations > 1
       OR known.release_group_mbid <> c.release_group_mbid
       OR artwork.release_group_mbid <> c.release_group_mbid;

    report := jsonb_build_object('recording_rows', source_count, 'release_rows', release_count,
        'mapped', mapped, 'self_maps', self_maps, 'nonself_maps', mapped - self_maps,
        'unmapped', independent, 'missing_targets', missing, 'missing_source_sample', missing_sample,
        'recording_conflicts', conflicts, 'invalid_paths', cycles,
        'release_conflicts', release_conflicts, 'optional_release_gaps', edition_gaps);

    INSERT INTO catalog.canonical_revisions (generation_id, core_digest, archive_digest, source, valid, audit)
    VALUES (target_generation, supplied_core_digest, supplied_archive_digest, archive_name,
            source_count > 0 AND release_count > 0 AND conflicts = 0 AND cycles = 0
                AND missing = 0 AND release_conflicts = 0, report)
    RETURNING id INTO revision_id;

    IF (SELECT valid FROM catalog.canonical_revisions WHERE id = revision_id) THEN
        INSERT INTO catalog.canonical_recordings (revision_id, source_mbid, recording_mbid, release_mbid)
        SELECT revision_id, source_mbid, recording_mbid, release_mbid FROM pg_temp.canonical_effective;

        INSERT INTO catalog.canonical_releases (revision_id, release_group_mbid, release_mbid)
        SELECT revision_id, c.release_group_mbid, c.release_mbid
        FROM pg_temp.canonical_release_choices AS c
        JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) =
            (target_generation, 'albums', c.release_group_mbid);
    END IF;
    RETURN (SELECT to_jsonb(r) FROM catalog.canonical_revisions AS r WHERE r.id = revision_id);
END;
$$;

REVOKE ALL ON FUNCTION ingestion.open_canonical_stage(), ingestion.check_canonical_source(bigint,text,text),
    ingestion.finish_canonical_stage(bigint,text,text,text) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.open_canonical_stage(), ingestion.check_canonical_source(bigint,text,text),
    ingestion.finish_canonical_stage(bigint,text,text,text) TO catalog_worker;
