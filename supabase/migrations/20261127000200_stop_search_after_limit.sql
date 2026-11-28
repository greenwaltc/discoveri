CREATE TYPE catalog.search_identity AS (group_name text, mbid uuid);
REVOKE USAGE ON TYPE catalog.search_identity FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON TYPE catalog.search_identity TO catalog_search_reader;

SELECT extensions.show_trgm('search');

-- Preserve the function owner and current grants when replacing the reader.
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;

CREATE OR REPLACE FUNCTION catalog.ranked_hits(query_text text, result_limit integer)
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
    published_generation bigint;
    limit_count integer := greatest(1, least(result_limit, 20));
    winners catalog.search_identity[] := '{}';
    added catalog.search_identity[];
    open_slots integer;
    tier integer;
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
    SELECT generation_id INTO published_generation FROM catalog.active_generation WHERE singleton;

    -- Every selected identity is already stronger than any match in a later tier.
    FOR tier IN 0..4 LOOP
        open_slots := limit_count - cardinality(winners);
        EXIT WHEN open_slots = 0;
        CASE tier
            WHEN 0 THEN
                added := ARRAY(
                    SELECT ROW(k.group_name, k.mbid)::catalog.search_identity
                    FROM catalog.search_keys AS k
                    WHERE k.generation_id = published_generation
                      AND k.search_key = q AND k.entity_name
                    ORDER BY k.mbid, k.group_name
                    LIMIT open_slots
                );
            WHEN 1, 2 THEN
                -- Deduplicate aliases before the limit and exclude by the full identity.
                added := ARRAY(
                    SELECT ROW(hit.group_name, hit.mbid)::catalog.search_identity
                    FROM (
                        SELECT DISTINCT k.group_name, k.mbid
                        FROM catalog.search_keys AS k
                        WHERE k.generation_id = published_generation
                          AND k.entity_name = (tier = 1)
                          AND k.search_key LIKE prefix_pattern ESCAPE '!'
                          AND NOT EXISTS (
                              SELECT FROM unnest(winners) AS w
                              WHERE w.group_name = k.group_name AND w.mbid = k.mbid
                          )
                        ORDER BY k.mbid, k.group_name
                        LIMIT open_slots
                    ) AS hit
                    ORDER BY hit.mbid, hit.group_name
                );
            WHEN 3 THEN
                EXIT WHEN char_length(trimmed) < 4;
                added := ARRAY(
                    SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                    FROM catalog.search_documents AS d
                    WHERE d.generation_id = published_generation
                      AND d.search_vector @@ plainto_tsquery('pg_catalog.simple'::regconfig, q)
                      AND NOT EXISTS (
                          SELECT FROM unnest(winners) AS w
                          WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                      )
                    ORDER BY d.mbid, d.group_name
                    LIMIT open_slots
                );
            WHEN 4 THEN
                EXIT WHEN q !~ '^[[:alnum:]]+$' OR cardinality(extensions.show_trgm(q)) < 4;
                added := ARRAY(
                    SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                    FROM catalog.search_documents AS d
                    WHERE d.generation_id = published_generation
                      AND d.search_text OPERATOR(extensions.%>) q
                      AND NOT EXISTS (
                          SELECT FROM unnest(winners) AS w
                          WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                      )
                    ORDER BY d.mbid, d.group_name
                    LIMIT open_slots
                );
        END CASE;
        winners := winners || added;
    END LOOP;

    RETURN (
        SELECT jsonb_build_object('results', coalesce(jsonb_agg(
            jsonb_build_object(
                'type', CASE d.group_name WHEN 'songs' THEN 'song' WHEN 'albums' THEN 'album' ELSE 'artist' END,
                'mbid', d.mbid, 'display_name', d.display_name,
                'subtype', d.subtype, 'artist_credit', d.artist_credit
            ) || CASE WHEN d.artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', d.artwork_release_mbid) END
            ORDER BY w.position
        ), '[]'::jsonb))
        FROM unnest(winners) WITH ORDINALITY AS w(group_name, mbid, position)
        JOIN catalog.entities AS d USING (group_name, mbid)
        WHERE d.generation_id = published_generation
    );
END;
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
