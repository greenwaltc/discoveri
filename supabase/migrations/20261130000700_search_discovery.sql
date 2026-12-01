-- Skip artist-credit-only rows in the exact and prefix title tiers.
CREATE INDEX search_keys_name_prefix_idx
    ON catalog.search_keys (generation_id, search_key) WHERE entity_name;

-- Support bounded, generation-local edition and discography lookups.
CREATE INDEX release_artwork_groups_group_idx
    ON catalog.release_artwork_groups (generation_id, release_group_mbid);
CREATE INDEX artist_credits_album_artist_idx
    ON catalog.artist_credits (generation_id, artist_mbid) WHERE group_name = 'albums';

GRANT SELECT (generation_id, group_name, entity_mbid, position, artist_mbid)
    ON catalog.artist_credits TO catalog_search_reader;

SELECT extensions.show_trgm('search');
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;

CREATE FUNCTION catalog.discovery_hits(query_text text, result_limit integer)
RETURNS jsonb LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = ''
SET pg_trgm.word_similarity_threshold = '0.45'
SET plan_cache_mode = force_custom_plan
AS $$
DECLARE
    whitespace CONSTANT text :=
        U&'\0009\000A\000B\000C\000D\0020\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000';
    trimmed text := btrim(query_text, whitespace);
    q text;
    artist_alternate text;
    prefix_pattern text;
    generation bigint;
    ranking_revision integer;
    query_terms tsvector;
    multiword boolean;
    text_query tsquery;
    phrase_query tsquery;
    final_token text;
    leading_text text;
    leading_terms tsvector;
    partial_query tsquery;
    partial_phrase tsquery;
    release_context boolean;
    requested_version smallint := 0;
    limit_count integer := greatest(1, least(result_limit, 20));
    winners catalog.search_identity[] := '{}';
    winner_keys jsonb[] := '{}';
    added catalog.search_identity[];
    added_keys jsonb[];
    focused_album boolean := false;
    open_slots integer;
    tier integer;
BEGIN
    IF char_length(trimmed) NOT BETWEEN 4 AND 128 THEN
        RETURN catalog.ranked_hits(query_text, result_limit, false);
    END IF;
    SELECT a.generation_id, r.revision INTO generation, ranking_revision
    FROM catalog.active_generation AS a
    JOIN catalog.ranking_revisions AS r ON r.generation_id = a.generation_id AND r.selected
    WHERE a.singleton;
    IF ranking_revision IS NULL THEN
        RETURN catalog.ranked_hits(query_text, result_limit, false);
    END IF;

    q := catalog.normalize_search(trimmed);
    IF q = '' THEN
        RETURN '{"results":[]}'::jsonb;
    END IF;
    query_terms := to_tsvector('pg_catalog.simple', q);
    multiword := (SELECT sum(cardinality(positions)) FROM unnest(query_terms)) >= 2;
    artist_alternate := CASE WHEN starts_with(q, 'the ') THEN substr(q, 5) ELSE 'the ' || q END;
    prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
    SELECT EXISTS (SELECT FROM catalog.release_contexts WHERE generation_id = generation AND selected)
        INTO release_context;
    IF release_context THEN
        requested_version := catalog.version_flags(q);
    END IF;

    FOR tier IN 0..5 LOOP
        open_slots := limit_count - cardinality(winners);
        EXIT WHEN open_slots = 0 OR focused_album;

        IF tier = 3 THEN
            text_query := plainto_tsquery('pg_catalog.simple', q);
            phrase_query := phraseto_tsquery('pg_catalog.simple', q);
        ELSIF tier = 4 THEN
            -- A word fragment at the end of a multiword query is a weaker match.
            final_token := substring(q FROM '[[:space:]]([[:alnum:]]{3,})$');
            CONTINUE WHEN final_token IS NULL;
            leading_text := left(q, char_length(q) - char_length(final_token));
            leading_terms := to_tsvector('pg_catalog.simple', leading_text);
            CONTINUE WHEN length(leading_terms) = 0;
            partial_query := plainto_tsquery('pg_catalog.simple', leading_text)
                && (quote_literal(final_token) || ':*')::tsquery;
            partial_phrase := (phraseto_tsquery('pg_catalog.simple', q)::text || ':*')::tsquery;
        ELSIF tier = 5 THEN
            EXIT WHEN q !~ '^[[:alnum:]]+$' OR cardinality(extensions.show_trgm(q)) < 4;
        END IF;

        WITH candidates AS (
            SELECT DISTINCT k.group_name, k.mbid, NULL::tsvector[] AS names, NULL::tsvector[] AS credits,
                   NULL::real AS similarity
            FROM catalog.search_keys AS k
            WHERE tier = 0 AND k.generation_id = generation AND k.entity_name
              AND k.search_key IN (q, artist_alternate)
              AND (k.search_key = q OR k.group_name = 'artists')
            UNION ALL
            SELECT DISTINCT k.group_name, k.mbid, NULL::tsvector[], NULL::tsvector[], NULL::real
            FROM catalog.search_keys AS k
            WHERE tier IN (1, 2) AND k.generation_id = generation AND k.entity_name = (tier = 1)
              AND k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, d.name_fields, d.credit_fields, NULL
            FROM catalog.ranking_documents AS d
            WHERE tier IN (3, 4) AND d.generation_id = generation AND d.revision = ranking_revision
              AND d.candidate_terms @@ CASE WHEN tier = 3 THEN text_query ELSE partial_query END
            UNION ALL
            SELECT d.group_name, d.mbid, NULL, NULL, extensions.word_similarity(q, d.search_text)
            FROM catalog.search_documents AS d
            WHERE tier = 5 AND d.generation_id = generation AND d.search_text OPERATOR(extensions.%>) q
        ), evidence AS MATERIALIZED (
            SELECT c.group_name, c.mbid, e.subtype, c.similarity, n.title,
                CASE WHEN tier = 0 AND c.group_name = 'artists' THEN
                    CASE WHEN n.title = q THEN 3 WHEN n.title = artist_alternate THEN 2 ELSE 1 END
                    ELSE 0 END AS artist_match,
                CASE
                    WHEN tier <= 2 AND multiword THEN catalog.artist_title_score(
                        generation, ranking_revision, c.group_name, c.mbid, query_terms)
                    WHEN tier = 3 THEN catalog.has_artist_title_match(query_terms, c.names, c.credits)
                    WHEN tier = 4 THEN cardinality(c.credits) > 0 AND EXISTS (
                        SELECT FROM unnest(c.names || c.credits) AS f(field)
                        CROSS JOIN LATERAL unnest(f.field) AS word
                        WHERE starts_with(word.lexeme, final_token) AND word.lexeme ~ '^[[:alnum:]]+$'
                          AND catalog.has_artist_title_match(
                              leading_terms || (quote_literal(word.lexeme) || ':1')::tsvector, c.names, c.credits)
                    )
                    ELSE false
                END AS combined,
                CASE WHEN tier = 3 THEN catalog.title_match_span(query_terms, text_query, phrase_query, c.names)
                     WHEN tier = 4 AND EXISTS (
                         SELECT FROM unnest(c.names) AS f(field) WHERE f.field @@ partial_phrase
                     ) THEN 0 END AS span,
                CASE WHEN release_context THEN
                    catalog.release_context_score(generation, c.group_name, c.mbid, requested_version)
                    ELSE 0 END AS context_score
            FROM candidates AS c
            JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) = (generation, c.group_name, c.mbid)
            CROSS JOIN LATERAL (SELECT catalog.normalize_search(e.display_name) AS title) AS n
            WHERE NOT (ROW(c.group_name, c.mbid)::catalog.search_identity = ANY(winners))
        ), matched AS MATERIALIZED (
            SELECT e.*, credits.artist_ids,
                CASE WHEN e.artist_match > 0 THEN (
                    SELECT count(*) FROM (
                        SELECT FROM catalog.artist_credits AS a
                        WHERE a.generation_id = generation AND a.group_name = 'albums' AND a.artist_mbid = e.mbid
                        LIMIT 128
                    ) AS credited_albums
                ) ELSE 0 END AS artist_support,
                CASE WHEN (tier = 0 OR (tier IN (3, 4) AND e.combined))
                    AND e.group_name = 'albums' AND e.subtype = 'Album'
                    AND e.context_score > 0 AND (tier <> 0 OR e.title = q) THEN (
                    SELECT count(*) FROM (
                        SELECT FROM catalog.release_artwork_groups AS a
                        WHERE (a.generation_id, a.release_group_mbid) = (generation, e.mbid)
                        LIMIT 128
                    ) AS edition_sample
                ) ELSE 0 END AS editions
            FROM evidence AS e
            LEFT JOIN LATERAL (
                SELECT array_agg(a.artist_mbid ORDER BY a.position) AS artist_ids
                FROM catalog.artist_credits AS a
                WHERE e.group_name <> 'artists'
                  AND (a.generation_id, a.group_name, a.entity_mbid) = (generation, e.group_name, e.mbid)
            ) AS credits ON true
            WHERE tier NOT IN (3, 4) OR e.combined OR EXISTS (
                SELECT FROM catalog.search_documents AS d
                WHERE (d.generation_id, d.group_name, d.mbid) = (generation, e.group_name, e.mbid)
                  AND d.search_vector @@ CASE WHEN tier = 3 THEN text_query ELSE partial_query END
            )
        ), keyed AS (
            SELECT m.*,
                CASE WHEN m.artist_ids IS NULL THEN jsonb_build_array(m.group_name, m.mbid)
                     ELSE jsonb_build_array(m.group_name, m.subtype, m.title, m.artist_ids, CASE
                        WHEN release_context AND m.group_name = 'songs' THEN coalesce((
                            SELECT flags FROM catalog.recording_versions AS v
                            WHERE (v.generation_id, v.mbid) = (generation, m.mbid)
                        ), 0) ELSE 0 END)
                END AS media_key
            FROM matched AS m
        ), ordered AS (
            SELECT k.*,
                CASE WHEN tier = 0 THEN row_number() OVER (ORDER BY k.editions DESC) END AS edition_rank,
                CASE WHEN tier = 0 THEN lead(k.editions, 1, 0::bigint)
                    OVER (ORDER BY k.editions DESC) END AS next_editions,
                CASE WHEN tier = 0 THEN max(k.artist_support) OVER () END AS max_artist_support
            FROM keyed AS k
            WHERE NOT (k.media_key = ANY(winner_keys))
        ), focused AS (
            SELECT o.*,
                (tier = 0 AND o.edition_rank = 1 AND o.editions >= 16
                    AND o.editions >= 4 * o.next_editions AND o.max_artist_support < 25) AS focus
            FROM ordered AS o
        ), ranked AS (
            SELECT f.*, row_number() OVER (PARTITION BY f.media_key ORDER BY
                f.focus DESC, f.combined DESC, f.span NULLS LAST, f.similarity DESC,
                f.context_score DESC, f.editions DESC, f.mbid) AS representative
            FROM focused AS f
        ), selected AS (
            SELECT r.*, row_number() OVER (ORDER BY r.focus DESC, r.artist_match DESC, r.artist_support DESC,
                r.combined DESC, r.span NULLS LAST, r.similarity DESC, r.context_score DESC, r.editions DESC,
                r.mbid, r.group_name) AS position
            FROM ranked AS r
            WHERE r.representative = 1
            ORDER BY position LIMIT open_slots
        )
        SELECT coalesce(array_agg(ROW(s.group_name, s.mbid)::catalog.search_identity ORDER BY s.position), '{}'),
               coalesce(array_agg(s.media_key ORDER BY s.position), '{}'),
               coalesce(bool_or(s.focus), false)
        INTO added, added_keys, focused_album
        FROM selected AS s
        WHERE s.focus OR NOT EXISTS (SELECT FROM selected WHERE focus);

        winners := winners || added;
        winner_keys := winner_keys || added_keys;
    END LOOP;

    RETURN (
        SELECT jsonb_build_object('results', coalesce(jsonb_agg(
            jsonb_build_object(
                'type', CASE e.group_name WHEN 'songs' THEN 'song' WHEN 'albums' THEN 'album' ELSE 'artist' END,
                'mbid', e.mbid, 'display_name', e.display_name,
                'subtype', e.subtype, 'artist_credit', e.artist_credit
            ) || CASE WHEN e.artwork_release_mbid IS NULL THEN '{}'::jsonb
                      ELSE jsonb_build_object('artwork_release_mbid', e.artwork_release_mbid) END
            || CASE WHEN a.release_group_mbid IS NULL THEN '{}'::jsonb
                    ELSE jsonb_build_object('artwork_release_group_mbid', a.release_group_mbid) END
            ORDER BY w.position
        ), '[]'::jsonb))
        FROM unnest(winners) WITH ORDINALITY AS w(group_name, mbid, position)
        JOIN catalog.entities AS e USING (group_name, mbid)
        LEFT JOIN catalog.release_artwork_groups AS a
          ON (a.generation_id, a.release_mbid) = (generation, e.artwork_release_mbid)
        WHERE e.generation_id = generation
    );
END;
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
GRANT EXECUTE ON FUNCTION catalog.ranked_hits(text, integer, boolean) TO catalog_search_reader;
REVOKE ALL ON FUNCTION catalog.discovery_hits(text, integer) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.discovery_hits(text, integer) TO anon, authenticated;

CREATE OR REPLACE FUNCTION catalog.search_request(query_text jsonb, result_limit jsonb, rank_artist_title boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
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
    IF rank_artist_title THEN
        RETURN catalog.discovery_hits(query_text #>> '{}', requested_limit::integer);
    END IF;
    RETURN catalog.ranked_hits(query_text #>> '{}', requested_limit::integer, false);
END;
$$;

COMMENT ON FUNCTION public.search_catalog_v2(jsonb, jsonb) IS
    'Returns one ranked list with exact artist and prominent album matches, media deduplication and final-word prefixes.';
