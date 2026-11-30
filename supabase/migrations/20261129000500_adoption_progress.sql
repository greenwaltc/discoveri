-- Emit progress from the running transaction so it stays visible before sealing.
CREATE OR REPLACE FUNCTION ingestion.adopt_relational_load(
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
