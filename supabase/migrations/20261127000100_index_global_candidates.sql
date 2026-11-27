-- A security-barrier view cannot push the LIKE, FTS and trigram predicates
-- into the index scans. Use a fixed query owned by a read-only role instead.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'catalog_search_reader') THEN
        CREATE ROLE catalog_search_reader NOLOGIN;
    END IF;
END;
$$;
GRANT catalog_search_reader TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
GRANT USAGE ON SCHEMA catalog, extensions TO catalog_search_reader;
GRANT SELECT ON catalog.active_generation, catalog.search_keys, catalog.search_documents,
    catalog.entities TO catalog_search_reader;
GRANT EXECUTE ON FUNCTION catalog.normalize_search(text) TO catalog_search_reader;
SELECT extensions.show_trgm('search');

CREATE FUNCTION catalog.ranked_hits(query_text text, result_limit integer)
RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
-- Let the planner use the current literal prefix and generation for index bounds.
SET plan_cache_mode = force_custom_plan
AS $$
DECLARE
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    empty_result CONSTANT jsonb := '{"results":[]}'::jsonb;
    trimmed text;
    q text;
    prefix_pattern text;
    terms tsquery;
    use_fuzzy boolean;
    published_generation bigint;
BEGIN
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
    terms := plainto_tsquery('pg_catalog.simple'::regconfig, q);
    -- Start with single-token typo matching. Require a real trigram signal
    -- before expanding repetitive or punctuation-only input.
    use_fuzzy := char_length(trimmed) >= 4 AND q ~ '^[[:alnum:]]+$'
        AND cardinality(extensions.show_trgm(q)) >= 4;

    SELECT generation_id INTO published_generation FROM catalog.active_generation WHERE singleton;
    RETURN (
        WITH matches AS (
            SELECT k.group_name, k.mbid,
                   CASE WHEN k.entity_name AND k.search_key = q THEN 0
                        WHEN k.entity_name THEN 1 ELSE 2 END AS tier
            FROM catalog.search_keys AS k
            WHERE k.generation_id = published_generation AND k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, 3
            FROM catalog.search_documents AS d
            WHERE d.generation_id = published_generation AND char_length(trimmed) >= 4 AND d.search_vector @@ terms
            UNION ALL
            SELECT d.group_name, d.mbid, 4
            FROM catalog.search_documents AS d
            WHERE d.generation_id = published_generation AND use_fuzzy AND d.search_text OPERATOR(extensions.%>) q
        ),
        winners AS (
            SELECT group_name, mbid, min(tier) AS tier
            FROM matches
            GROUP BY group_name, mbid
            ORDER BY tier, mbid, group_name
            LIMIT greatest(1, least(result_limit, 20))
        )
        SELECT jsonb_build_object('results', coalesce(jsonb_agg(
            jsonb_build_object(
                'type', CASE d.group_name WHEN 'songs' THEN 'song' WHEN 'albums' THEN 'album' ELSE 'artist' END,
                'mbid', d.mbid, 'display_name', d.display_name,
                'subtype', d.subtype, 'artist_credit', d.artist_credit
            ) || CASE WHEN d.artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', d.artwork_release_mbid) END
            ORDER BY w.tier, w.mbid, w.group_name
        ), '[]'::jsonb))
        FROM winners AS w
        JOIN catalog.entities AS d USING (group_name, mbid)
        WHERE d.generation_id = published_generation
    );
END;
$$;

REVOKE ALL ON FUNCTION catalog.ranked_hits(text, integer) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.ranked_hits(text, integer) TO anon, authenticated;
COMMENT ON FUNCTION catalog.ranked_hits(text, integer) IS
    'Filters every retrieval path to the active generation. The owner only reads the prepared catalog.';
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
ALTER FUNCTION catalog.ranked_hits(text, integer) OWNER TO catalog_search_reader;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;

CREATE OR REPLACE FUNCTION public.search_catalog_v2(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    requested_limit numeric;
BEGIN
    IF jsonb_typeof(query_text) IS DISTINCT FROM 'string' THEN
        RAISE EXCEPTION 'Search query must be a string' USING ERRCODE = '22023';
    END IF;
    IF jsonb_typeof(result_limit) IS DISTINCT FROM 'number' THEN
        RAISE EXCEPTION 'Search limit must be an integer' USING ERRCODE = '22023';
    END IF;

    requested_limit := (result_limit #>> '{}')::numeric;
    IF requested_limit <> trunc(requested_limit) OR requested_limit NOT BETWEEN -2147483648 AND 2147483647 THEN
        RAISE EXCEPTION 'Search limit must be a signed 32-bit integer' USING ERRCODE = '22023';
    END IF;

    RETURN catalog.ranked_hits(query_text #>> '{}', requested_limit::integer);
END;
$$;

COMMENT ON FUNCTION public.search_catalog_v2(jsonb, jsonb) IS
    'Returns one globally ranked list from the published generation. Limit defaults to 15 and clamps to 1–20.';
