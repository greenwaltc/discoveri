ALTER TABLE catalog.entities ADD COLUMN artwork_release_mbid uuid
    CHECK (artwork_release_mbid IS NULL OR group_name = 'songs');

-- Local seed editions are official and have no date field. Break ties by release MBID.
UPDATE catalog.entities AS e SET artwork_release_mbid = t.release_mbid
FROM (SELECT DISTINCT ON (generation_id, recording_mbid)
             generation_id, recording_mbid, release_mbid
      FROM catalog.release_tracks ORDER BY generation_id, recording_mbid, release_mbid) AS t
WHERE e.generation_id = t.generation_id AND e.group_name = 'songs' AND e.mbid = t.recording_mbid;

CREATE OR REPLACE FUNCTION ingestion.load_batch(candidate bigint, items jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Candidate is closed for writes'; END IF;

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

CREATE OR REPLACE VIEW catalog.published_search_documents WITH (security_barrier = true) AS
SELECT d.group_name, d.mbid, e.display_name, e.subtype, e.artist_credit,
       d.search_text, d.search_vector, e.artwork_release_mbid
FROM catalog.active_generation AS a
JOIN catalog.search_documents AS d USING (generation_id)
JOIN catalog.entities AS e USING (generation_id, group_name, mbid);

-- Load pg_trgm in fresh migration sessions so PostgreSQL recognizes its user-settable GUC.
SELECT extensions.show_trgm('art');

CREATE OR REPLACE FUNCTION catalog.search_catalog(query_text text, per_type_limit integer DEFAULT 5)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
AS $$
DECLARE
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    empty_result CONSTANT jsonb := '{"songs":[],"albums":[],"artists":[]}'::jsonb;
    trimmed text;
    q text;
    prefix_pattern text;
    terms tsquery;
    use_fuzzy boolean;
    result_limit integer;
BEGIN
    IF query_text IS NULL OR per_type_limit IS NULL THEN
        RAISE EXCEPTION 'Search arguments cannot be null' USING ERRCODE = '22023';
    END IF;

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
    prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
    result_limit := greatest(1, least(per_type_limit, 20));
    terms := plainto_tsquery('pg_catalog.simple'::regconfig, q);
    -- Start with single-token typo matching. Require a real trigram signal
    -- before expanding repetitive or punctuation-only input.
    use_fuzzy := char_length(trimmed) >= 4 AND q ~ '^[[:alnum:]]+$'
        AND cardinality(extensions.show_trgm(q)) >= 4;

    RETURN (
        WITH matches AS (
            SELECT k.group_name, k.mbid,
                   CASE WHEN k.search_key = q AND k.entity_name THEN 0 ELSE 1 END AS tier
            FROM catalog.published_search_keys AS k
            WHERE k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, 2
            FROM catalog.published_search_documents AS d
            WHERE char_length(trimmed) >= 4 AND d.search_vector @@ terms
            UNION ALL
            SELECT d.group_name, d.mbid, 3
            FROM catalog.published_search_documents AS d
            WHERE use_fuzzy AND d.search_text OPERATOR(extensions.%>) q
        ),
        best AS (
            SELECT group_name, mbid, min(tier) AS tier
            FROM matches
            GROUP BY group_name, mbid
        ),
        ranked AS (
            SELECT d.group_name, d.mbid, d.display_name, d.subtype, d.artist_credit, d.artwork_release_mbid,
                   row_number() OVER (
                       PARTITION BY d.group_name ORDER BY b.tier, d.mbid
                   ) AS position
            FROM best AS b
            JOIN catalog.published_search_documents AS d USING (group_name, mbid)
        ),
        grouped AS (
            SELECT group_name, jsonb_agg(jsonb_build_object(
                'mbid', mbid, 'display_name', display_name,
                'subtype', subtype, 'artist_credit', artist_credit
            ) || CASE WHEN artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', artwork_release_mbid)
                 END ORDER BY position) AS hits
            FROM ranked
            WHERE position <= result_limit
            GROUP BY group_name
        )
        SELECT empty_result || coalesce(jsonb_object_agg(group_name, hits), '{}'::jsonb)
        FROM grouped
    );
END;
$$;
