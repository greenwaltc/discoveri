-- Older workers committed entities and credits before preparing search, but did not
-- leave a load receipt. An explicit operator adoption can validate that existing load.
ALTER TABLE ingestion.relational_preparation ADD COLUMN adoption jsonb;

CREATE FUNCTION ingestion.adopt_relational_load(
    candidate bigint, expected jsonb, archive_digest text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
SET work_mem = '16MB' SET max_parallel_workers_per_gather = 0 AS $$
DECLARE
    attempt ingestion.runs;
    category text;
    previous_id uuid;
    upper_id uuid;
    bad_id uuid;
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
        LOOP
            SELECT mbid INTO upper_id FROM (
                SELECT mbid FROM catalog.entities
                WHERE generation_id = candidate AND group_name = category AND mbid >= previous_id
                ORDER BY mbid OFFSET 100000 LIMIT 1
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
            EXIT WHEN upper_id IS NULL;
            previous_id := upper_id;
        END LOOP;
    END LOOP;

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

REVOKE ALL ON FUNCTION ingestion.adopt_relational_load(bigint,jsonb,text)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.adopt_relational_load(bigint,jsonb,text) TO catalog_worker;
