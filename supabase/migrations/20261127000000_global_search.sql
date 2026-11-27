-- Register the pg_trgm settings in a fresh migration session.
SELECT extensions.show_trgm('search');

CREATE FUNCTION public.search_catalog_v2(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY INVOKER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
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

    trimmed := btrim(query_text #>> '{}', whitespace);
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

    RETURN (
        WITH matches AS (
            SELECT k.group_name, k.mbid,
                   CASE WHEN k.entity_name AND k.search_key = q THEN 0
                        WHEN k.entity_name THEN 1 ELSE 2 END AS tier
            FROM catalog.published_search_keys AS k
            WHERE k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, 3
            FROM catalog.published_search_documents AS d
            WHERE char_length(trimmed) >= 4 AND d.search_vector @@ terms
            UNION ALL
            SELECT d.group_name, d.mbid, 4
            FROM catalog.published_search_documents AS d
            WHERE use_fuzzy AND d.search_text OPERATOR(extensions.%>) q
        ),
        winners AS (
            SELECT group_name, mbid, min(tier) AS tier
            FROM matches
            GROUP BY group_name, mbid
            ORDER BY tier, mbid, group_name
            LIMIT greatest(1, least(requested_limit::integer, 20))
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
        JOIN catalog.published_search_documents AS d USING (group_name, mbid)
    );
END;
$$;

REVOKE ALL ON FUNCTION public.search_catalog_v2(jsonb, jsonb) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION public.search_catalog_v2(jsonb, jsonb) TO anon, authenticated;
NOTIFY pgrst, 'reload schema';
