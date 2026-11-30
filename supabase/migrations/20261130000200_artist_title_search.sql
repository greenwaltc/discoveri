-- Compare one name field with one explicit credit at a time. Count occurrences
-- so a single query word cannot be assigned to both fields.
CREATE FUNCTION catalog.has_artist_title_match(query_terms tsvector, names tsvector[], credits tsvector[])
RETURNS boolean LANGUAGE sql IMMUTABLE STRICT SET search_path = '' AS $$
    WITH query_words AS MATERIALIZED (
        SELECT lexeme, cardinality(positions) AS occurrences FROM unnest(query_terms)
    )
    SELECT cardinality(credits) > 0 AND EXISTS (
        SELECT FROM unnest(names) AS n(field) CROSS JOIN unnest(credits) AS c(field)
        CROSS JOIN LATERAL (
            SELECT sum(q.occurrences) >= 2
               AND bool_or(nw.occurrences > 0) AND bool_or(cw.occurrences > 0)
               AND bool_and(coalesce(nw.occurrences, 0) + coalesce(cw.occurrences, 0) >= q.occurrences)
               AS matches
            FROM query_words AS q
            LEFT JOIN (
                SELECT lexeme, cardinality(positions) AS occurrences FROM unnest(n.field)
            ) AS nw USING (lexeme)
            LEFT JOIN (
                SELECT lexeme, cardinality(positions) AS occurrences FROM unnest(c.field)
            ) AS cw USING (lexeme)
        ) AS evidence
        WHERE evidence.matches
    );
$$;

CREATE FUNCTION catalog.artist_title_score(
    generation bigint, build_revision integer, category text, entity uuid, query_terms tsvector
) RETURNS boolean LANGUAGE sql STABLE STRICT SET search_path = '' AS $$
    SELECT coalesce((
        SELECT catalog.has_artist_title_match(query_terms, d.name_fields, d.credit_fields)
        FROM catalog.ranking_documents AS d
        WHERE (d.generation_id, d.revision, d.group_name, d.mbid) =
              (generation, build_revision, category, entity)
    ), false);
$$;

REVOKE ALL ON FUNCTION catalog.has_artist_title_match(tsvector, tsvector[], tsvector[]),
    catalog.artist_title_score(bigint, integer, text, uuid, tsvector)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.has_artist_title_match(tsvector, tsvector[], tsvector[]),
    catalog.artist_title_score(bigint, integer, text, uuid, tsvector) TO catalog_search_reader;

SELECT extensions.show_trgm('search');
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;

CREATE FUNCTION catalog.ranked_hits(query_text text, result_limit integer, rank_artist_title boolean)
RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
-- Let the planner use the current literal prefix and generation for index bounds.
SET plan_cache_mode = force_custom_plan
AS $$
DECLARE
    -- Match the client's Unicode White_Space set before counting code points.
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    empty_result CONSTANT jsonb := '{"results":[]}'::jsonb;
    trimmed text;
    q text;
    prefix_pattern text;
    published_generation bigint;
    ranking_revision integer;
    query_terms tsvector;
    text_query tsquery;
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
    SELECT generation_id INTO published_generation FROM catalog.active_generation WHERE singleton;

    -- Unaccent can change length. A longer input can qualify for full-text search even if its
    -- normalized form matches a stored short prefix.
    IF char_length(trimmed) BETWEEN 2 AND 3 AND char_length(q) BETWEEN 2 AND 3 THEN
        winners := ARRAY(
            SELECT ROW(p.group_name, p.mbid)::catalog.search_identity
            FROM catalog.short_prefix_winners AS p
            WHERE p.generation_id = published_generation AND p.prefix = q
              AND p.position <= limit_count
            ORDER BY p.position
        );
    END IF;

    IF cardinality(winners) = 0 THEN
        IF rank_artist_title AND char_length(trimmed) >= 4 THEN
            query_terms := to_tsvector('pg_catalog.simple'::regconfig, q);
            IF (SELECT sum(cardinality(positions)) FROM unnest(query_terms)) >= 2 THEN
                SELECT revision INTO ranking_revision FROM catalog.ranking_revisions
                WHERE generation_id = published_generation AND selected;
            END IF;
        END IF;
        -- Escape %, _ and the escape marker so user input stays literal.
        prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
        -- Every selected identity is already stronger than any match in a later tier.
        FOR tier IN 0..4 LOOP
            open_slots := limit_count - cardinality(winners);
            EXIT WHEN open_slots = 0;
            CASE tier
                WHEN 0 THEN
                    -- The exact key is unique for this generation and identity.
                    added := ARRAY(
                        SELECT ROW(k.group_name, k.mbid)::catalog.search_identity
                        FROM catalog.search_keys AS k
                        WHERE k.generation_id = published_generation
                          AND k.search_key = q AND k.entity_name
                        ORDER BY CASE WHEN ranking_revision IS NOT NULL THEN
                            catalog.artist_title_score(published_generation, ranking_revision,
                                k.group_name, k.mbid, query_terms) ELSE false END DESC,
                            k.mbid, k.group_name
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
                        ) AS hit
                        ORDER BY CASE WHEN ranking_revision IS NOT NULL THEN
                            catalog.artist_title_score(published_generation, ranking_revision,
                                hit.group_name, hit.mbid, query_terms) ELSE false END DESC,
                            hit.mbid, hit.group_name
                        LIMIT open_slots
                    );
                WHEN 3 THEN
                    EXIT WHEN char_length(trimmed) < 4;
                    text_query := plainto_tsquery('pg_catalog.simple'::regconfig, q);
                    IF ranking_revision IS NOT NULL THEN
                        added := ARRAY(
                            WITH scored AS MATERIALIZED (
                                SELECT d.group_name, d.mbid, catalog.has_artist_title_match(
                                    query_terms, d.name_fields, d.credit_fields
                                ) AS combined
                                FROM catalog.ranking_documents AS d
                                WHERE d.generation_id = published_generation
                                  AND d.revision = ranking_revision AND d.candidate_terms @@ text_query
                                  AND NOT EXISTS (
                                      SELECT FROM unnest(winners) AS w
                                      WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                                  )
                            )
                            SELECT ROW(s.group_name, s.mbid)::catalog.search_identity
                            FROM scored AS s
                            WHERE s.combined OR EXISTS (
                                SELECT FROM catalog.search_documents AS d
                                WHERE (d.generation_id, d.group_name, d.mbid) =
                                      (published_generation, s.group_name, s.mbid)
                                  AND d.search_vector @@ text_query
                            )
                            ORDER BY s.combined DESC, s.mbid, s.group_name
                            LIMIT open_slots
                        );
                    ELSE
                        added := ARRAY(
                            SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                            FROM catalog.search_documents AS d
                            WHERE d.generation_id = published_generation
                              AND d.search_vector @@ text_query
                              AND NOT EXISTS (
                                  SELECT FROM unnest(winners) AS w
                                  WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                              )
                            ORDER BY d.mbid, d.group_name
                            LIMIT open_slots
                        );
                    END IF;
                WHEN 4 THEN
                    -- Require a single alphanumeric token with enough distinct trigrams.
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
    END IF;

    -- Hydrate only the winning identities and keep their tier order in the JSON array.
    RETURN (
        SELECT jsonb_build_object('results', coalesce(jsonb_agg(
            jsonb_build_object(
                'type', CASE d.group_name WHEN 'songs' THEN 'song' WHEN 'albums' THEN 'album' ELSE 'artist' END,
                'mbid', d.mbid, 'display_name', d.display_name,
                'subtype', d.subtype, 'artist_credit', d.artist_credit
            ) || CASE WHEN d.artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', d.artwork_release_mbid) END
            || CASE WHEN a.release_group_mbid IS NULL THEN '{}'::jsonb
                    ELSE jsonb_build_object('artwork_release_group_mbid', a.release_group_mbid) END
            ORDER BY w.position
        ), '[]'::jsonb))
        FROM unnest(winners) WITH ORDINALITY AS w(group_name, mbid, position)
        JOIN catalog.entities AS d USING (group_name, mbid)
        LEFT JOIN catalog.release_artwork_groups AS a
          ON a.generation_id = d.generation_id AND a.release_mbid = d.artwork_release_mbid
        WHERE d.generation_id = published_generation
    );
END;
$$;

CREATE OR REPLACE FUNCTION catalog.ranked_hits(query_text text, result_limit integer)
RETURNS jsonb LANGUAGE sql STABLE STRICT SECURITY DEFINER SET search_path = '' AS $$
    SELECT catalog.ranked_hits(query_text, result_limit, false);
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;

-- JSON scalar validation and the read path are shared by the two API versions.
CREATE FUNCTION catalog.search_request(query_text jsonb, result_limit jsonb, rank_artist_title boolean)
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

    RETURN catalog.ranked_hits(query_text #>> '{}', requested_limit::integer, rank_artist_title);
END;
$$;

CREATE OR REPLACE FUNCTION public.search_catalog_v1(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT catalog.search_request(query_text, result_limit, false);
$$;

CREATE FUNCTION public.search_catalog_v2(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT catalog.search_request(query_text, result_limit, true);
$$;

REVOKE ALL ON FUNCTION catalog.ranked_hits(text, integer, boolean),
    catalog.search_request(jsonb, jsonb, boolean), public.search_catalog_v2(jsonb, jsonb)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.ranked_hits(text, integer, boolean),
    catalog.search_request(jsonb, jsonb, boolean), public.search_catalog_v2(jsonb, jsonb)
    TO anon, authenticated;

COMMENT ON FUNCTION public.search_catalog_v2(jsonb, jsonb) IS
    'Returns one globally ranked list, favoring combined title and artist evidence within each match tier.';

NOTIFY pgrst, 'reload schema';
