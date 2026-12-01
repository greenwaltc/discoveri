-- A completed revision can be selected independently of the fields being built.
CREATE TABLE catalog.ranking_revisions (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision > 0),
    group_index integer NOT NULL DEFAULT 1 CHECK (group_index BETWEEN 1 AND 4),
    last_mbid uuid,
    document_counts bigint[] NOT NULL DEFAULT ARRAY[0, 0, 0]::bigint[],
    selected boolean NOT NULL DEFAULT false CHECK (NOT selected OR group_index = 4),
    PRIMARY KEY (generation_id, revision)
);
CREATE UNIQUE INDEX ranking_revisions_selected
    ON catalog.ranking_revisions (generation_id) WHERE selected;

CREATE TABLE catalog.ranking_documents (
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
CREATE INDEX ranking_documents_entity_idx
    ON catalog.ranking_documents (generation_id, group_name, mbid);
CREATE INDEX ranking_documents_terms_idx ON catalog.ranking_documents USING gin (candidate_terms);

-- The caller supplies sealed input and holds the applicable lifecycle lock.
-- Vectors retain positions separately for each distinct spelling.
CREATE FUNCTION catalog.step_ranking_documents(candidate bigint, build_revision integer, batch_size integer)
RETURNS catalog.ranking_revisions LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    categories CONSTANT text[] := ARRAY['artists', 'albums', 'songs'];
    progress catalog.ranking_revisions;
    written bigint;
BEGIN
    IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 20000 THEN
        RAISE EXCEPTION 'Invalid ranking preparation batch size';
    END IF;
    INSERT INTO catalog.ranking_revisions (generation_id, revision)
    VALUES (candidate, build_revision) ON CONFLICT DO NOTHING;
    SELECT * INTO STRICT progress FROM catalog.ranking_revisions
    WHERE generation_id = candidate AND revision = build_revision FOR UPDATE;
    IF progress.group_index = 4 THEN
        RETURN progress;
    END IF;

    WITH entity_range AS MATERIALIZED (
        SELECT e.group_name, e.mbid, e.display_name, e.aliases, e.artist_credit
        FROM catalog.entities AS e
        WHERE e.generation_id = candidate AND e.group_name = categories[progress.group_index]
          AND e.mbid >= coalesce(progress.last_mbid, '00000000-0000-0000-0000-000000000000')
          AND e.mbid IS DISTINCT FROM progress.last_mbid
        ORDER BY e.mbid LIMIT batch_size
    ), written_rows AS (
        INSERT INTO catalog.ranking_documents
            (generation_id, revision, group_name, mbid, name_fields, credit_fields, candidate_terms)
        SELECT candidate, build_revision, e.group_name, e.mbid, names.fields, credits.fields,
            strip(to_tsvector('pg_catalog.simple'::regconfig, catalog.normalize_search(
                concat_ws(' ', e.display_name, array_to_string(e.aliases, ' '), e.artist_credit,
                          credits.spellings)
            )))
        FROM entity_range AS e
        CROSS JOIN LATERAL (
            SELECT ARRAY(
                SELECT to_tsvector('pg_catalog.simple'::regconfig, spelling)
                FROM unnest(ARRAY[e.display_name] || e.aliases) WITH ORDINALITY AS n(name, position)
                CROSS JOIN LATERAL (SELECT catalog.normalize_search(n.name) AS spelling) AS normalized
                WHERE spelling <> ''
                GROUP BY spelling
                ORDER BY min(n.position)
            ) AS fields
        ) AS names
        CROSS JOIN LATERAL (
            SELECT coalesce(array_agg(to_tsvector('pg_catalog.simple'::regconfig,
                       catalog.normalize_search(c.credited_name)) ORDER BY c.position), '{}') AS fields,
                   string_agg(c.credited_name, ' ' ORDER BY c.position) AS spellings
            FROM catalog.artist_credits AS c
            WHERE (c.generation_id, c.group_name, c.entity_mbid) = (candidate, e.group_name, e.mbid)
        ) AS credits
        RETURNING mbid
    )
    SELECT count(*), max(mbid::text)::uuid INTO written, progress.last_mbid FROM written_rows;
    IF written = 0 THEN
        progress.group_index := progress.group_index + 1;
    ELSE
        progress.document_counts[progress.group_index] :=
            progress.document_counts[progress.group_index] + written;
    END IF;
    UPDATE catalog.ranking_revisions
    SET group_index = progress.group_index, last_mbid = progress.last_mbid,
        document_counts = progress.document_counts
    WHERE generation_id = candidate AND revision = build_revision;
    RETURN progress;
END;
$$;

ALTER FUNCTION catalog.build_search_documents(bigint) RENAME TO build_search_documents_v1;
CREATE FUNCTION catalog.build_search_documents(candidate_id bigint)
RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    progress catalog.ranking_revisions;
BEGIN
    -- The legacy seed/fixture builder locks publication and rejects an active generation.
    PERFORM catalog.build_search_documents_v1(candidate_id);
    IF NOT EXISTS (SELECT FROM catalog.generations WHERE id = candidate_id) THEN
        RETURN;
    END IF;
    DELETE FROM catalog.ranking_revisions WHERE generation_id = candidate_id AND revision = 1;
    LOOP
        progress := catalog.step_ranking_documents(candidate_id, 1, 20000);
        EXIT WHEN progress.group_index = 4;
    END LOOP;
    UPDATE catalog.ranking_revisions SET selected = true
    WHERE generation_id = candidate_id AND revision = 1;
END;
$$;

ALTER FUNCTION ingestion.step_relational(bigint, integer) RENAME TO step_relational_v1;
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

REVOKE ALL ON FUNCTION catalog.step_ranking_documents(bigint, integer, integer),
    catalog.build_search_documents(bigint), catalog.build_search_documents_v1(bigint),
    ingestion.step_relational(bigint, integer), ingestion.step_relational_v1(bigint, integer)
    FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
REVOKE ALL ON catalog.ranking_revisions, catalog.ranking_documents
    FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
GRANT EXECUTE ON FUNCTION ingestion.step_relational(bigint, integer) TO catalog_worker;
GRANT SELECT ON catalog.ranking_revisions, catalog.ranking_documents TO catalog_search_reader;
