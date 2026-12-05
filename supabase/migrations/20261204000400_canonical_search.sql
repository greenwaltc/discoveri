-- Select a validated mapping for a core generation. The core pointer and
-- revision row are read in the same SQL statement snapshot by both RPCs.
CREATE TABLE catalog.published_canonical (
    generation_id bigint PRIMARY KEY,
    revision_id bigint NOT NULL,
    FOREIGN KEY (generation_id, revision_id)
        REFERENCES catalog.canonical_revisions(generation_id, id) ON DELETE CASCADE
);
GRANT SELECT ON catalog.published_canonical TO catalog_search_reader;

CREATE FUNCTION ingestion.select_canonical(
    target_generation bigint, expected_revision bigint, next_revision bigint
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    current_revision bigint;
BEGIN
    IF NOT pg_try_advisory_xact_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another catalog build is running';
    END IF;
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    SELECT revision_id INTO current_revision FROM catalog.published_canonical AS p
        WHERE p.generation_id = target_generation;
    IF current_revision IS DISTINCT FROM expected_revision THEN
        RAISE EXCEPTION 'Canonical revision changed during publication';
    END IF;
    IF NOT EXISTS (SELECT FROM catalog.canonical_revisions AS c
        WHERE (c.generation_id, c.id) = (target_generation, next_revision) AND c.valid) THEN
        RAISE EXCEPTION 'A validated canonical revision is required';
    END IF;
    IF NOT EXISTS (SELECT FROM catalog.search_documents AS d WHERE d.generation_id = target_generation) THEN
        RAISE EXCEPTION 'Search documents must be prepared before canonical publication';
    END IF;
    INSERT INTO catalog.published_canonical(generation_id, revision_id)
        VALUES (target_generation, next_revision)
        ON CONFLICT (generation_id) DO UPDATE SET revision_id = EXCLUDED.revision_id;
END;
$$;

REVOKE ALL ON FUNCTION ingestion.select_canonical(bigint,bigint,bigint)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.select_canonical(bigint,bigint,bigint) TO catalog_worker;

CREATE OR REPLACE FUNCTION ingestion.switch_active(target bigint) RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    old_id bigint := (SELECT generation_id FROM catalog.active_generation);
BEGIN
    IF EXISTS (SELECT FROM catalog.published_canonical WHERE generation_id = old_id)
       AND NOT EXISTS (SELECT FROM catalog.published_canonical WHERE generation_id = target) THEN
        RAISE EXCEPTION 'Canonical search requires a validated revision for the target generation';
    END IF;
    UPDATE catalog.generations SET displaced_at = clock_timestamp() WHERE id = old_id;
    UPDATE catalog.generations SET displaced_at = NULL WHERE id = target;
    INSERT INTO catalog.active_generation (singleton, generation_id) VALUES (true, target)
        ON CONFLICT (singleton) DO UPDATE SET generation_id = EXCLUDED.generation_id;
    INSERT INTO ingestion.switches (previous_id, active_id) VALUES (old_id, target);
END;
$$;

SELECT extensions.show_trgm('search');
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;

-- Existing generation search keys and documents retain coherent source evidence.
-- The tier winners are resolved before truncation. Short queries use that same
-- rule directly, so any previously built identity-only prefix cache is bypassed.
CREATE FUNCTION catalog.canonical_hits(
    query_text text, result_limit integer, use_v2 boolean, wanted_group text
)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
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
    redirect_revision bigint;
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
    limit_count integer := result_limit;
    winners catalog.search_identity[] := '{}';
    added catalog.search_identity[];
    open_slots integer;
    tier integer;
BEGIN
    IF char_length(trimmed) > 128 THEN
        RAISE EXCEPTION 'Search query exceeds 128 characters' USING ERRCODE = '22023';
    END IF;
    IF char_length(trimmed) < 2 THEN
        RETURN '{"results":[]}'::jsonb;
    END IF;
    SELECT a.generation_id, c.revision_id, r.revision
    INTO STRICT generation, redirect_revision, ranking_revision
    FROM catalog.active_generation AS a
    JOIN catalog.published_canonical AS c USING (generation_id)
    LEFT JOIN catalog.ranking_revisions AS r ON r.generation_id = a.generation_id AND r.selected
    WHERE a.singleton;
    use_v2 := use_v2 AND ranking_revision IS NOT NULL AND char_length(trimmed) >= 4;

    q := catalog.normalize_search(trimmed);
    IF q = '' THEN
        RETURN '{"results":[]}'::jsonb;
    END IF;
    query_terms := to_tsvector('pg_catalog.simple', q);
    multiword := (SELECT sum(cardinality(positions)) FROM unnest(query_terms)) >= 2;
    artist_alternate := CASE WHEN NOT use_v2 THEN q WHEN starts_with(q, 'the ') THEN substr(q, 5) ELSE 'the ' || q END;
    prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
    SELECT EXISTS (SELECT FROM catalog.release_contexts WHERE generation_id = generation AND selected)
        INTO release_context;
    IF use_v2 AND release_context THEN
        requested_version := catalog.version_flags(q);
    END IF;

    FOR tier IN 0..5 LOOP
        open_slots := limit_count - cardinality(winners);
        EXIT WHEN open_slots = 0;

        EXIT WHEN tier >= 3 AND char_length(trimmed) < 4;
        IF tier = 3 THEN
            text_query := plainto_tsquery('pg_catalog.simple', q);
            phrase_query := phraseto_tsquery('pg_catalog.simple', q);
        ELSIF tier = 4 THEN
            CONTINUE WHEN NOT use_v2;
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
              AND (wanted_group IS NULL OR k.group_name = wanted_group)
              AND k.search_key IN (q, artist_alternate)
              AND (k.search_key = q OR k.group_name = 'artists')
            UNION ALL
            SELECT DISTINCT k.group_name, k.mbid, NULL::tsvector[], NULL::tsvector[], NULL::real
            FROM catalog.search_keys AS k
            WHERE tier IN (1, 2) AND k.generation_id = generation AND k.entity_name = (tier = 1)
              AND (wanted_group IS NULL OR k.group_name = wanted_group)
              AND k.search_key LIKE prefix_pattern ESCAPE '!'
            UNION ALL
            SELECT d.group_name, d.mbid, d.name_fields, d.credit_fields, NULL
            FROM catalog.ranking_documents AS d
            WHERE use_v2 AND tier IN (3, 4) AND d.generation_id = generation
              AND (wanted_group IS NULL OR d.group_name = wanted_group) AND d.revision = ranking_revision
              AND d.candidate_terms @@ CASE WHEN tier = 3 THEN text_query ELSE partial_query END
            UNION ALL
            SELECT d.group_name, d.mbid, NULL, NULL, NULL
            FROM catalog.search_documents AS d
            WHERE NOT use_v2 AND tier = 3 AND d.generation_id = generation
              AND (wanted_group IS NULL OR d.group_name = wanted_group) AND d.search_vector @@ text_query
            UNION ALL
            SELECT d.group_name, d.mbid, NULL, NULL,
                   CASE WHEN use_v2 THEN extensions.word_similarity(q, d.search_text) END
            FROM catalog.search_documents AS d
            WHERE tier = 5 AND d.generation_id = generation AND d.search_text OPERATOR(extensions.%>) q
              AND (wanted_group IS NULL OR d.group_name = wanted_group)
        ), evidence AS MATERIALIZED (
            SELECT c.group_name, c.mbid AS source_mbid, canonical.mbid, c.similarity,
                CASE WHEN use_v2 AND tier = 0 AND c.group_name = 'artists' THEN
                    CASE WHEN n.title = q THEN 3 WHEN n.title = artist_alternate THEN 2 ELSE 1 END
                    ELSE 0 END AS artist_match,
                CASE
                    WHEN use_v2 AND tier <= 2 AND multiword THEN catalog.artist_title_score(
                        generation, ranking_revision, c.group_name, c.mbid, query_terms)
                    WHEN use_v2 AND tier = 3 THEN catalog.has_artist_title_match(query_terms, c.names, c.credits)
                    WHEN tier = 4 THEN cardinality(c.credits) > 0 AND EXISTS (
                        SELECT FROM unnest(c.names || c.credits) AS f(field)
                        CROSS JOIN LATERAL unnest(f.field) AS word
                        WHERE starts_with(word.lexeme, final_token) AND word.lexeme ~ '^[[:alnum:]]+$'
                          AND catalog.has_artist_title_match(
                              leading_terms || (quote_literal(word.lexeme) || ':1')::tsvector, c.names, c.credits)
                    )
                    ELSE false
                END AS combined,
                CASE WHEN use_v2 AND tier = 3 THEN catalog.title_match_span(query_terms, text_query, phrase_query, c.names)
                     WHEN tier = 4 AND EXISTS (
                         SELECT FROM unnest(c.names) AS f(field) WHERE f.field @@ partial_phrase
                     ) THEN 0 END AS span,
                CASE WHEN use_v2 AND release_context THEN
                    catalog.release_context_score(generation, c.group_name, c.mbid, requested_version)
                    ELSE 0 END AS context_score
            FROM candidates AS c
            JOIN catalog.entities AS e ON (e.generation_id, e.group_name, e.mbid) = (generation, c.group_name, c.mbid)
            LEFT JOIN catalog.canonical_recordings AS redirect
              ON (redirect.revision_id, redirect.source_mbid) = (redirect_revision, c.mbid)
              AND c.group_name = 'songs'
            CROSS JOIN LATERAL (SELECT coalesce(redirect.recording_mbid, c.mbid) AS mbid) AS canonical
            CROSS JOIN LATERAL (SELECT catalog.normalize_search(e.display_name) AS title) AS n
            WHERE NOT (ROW(c.group_name, canonical.mbid)::catalog.search_identity = ANY(winners))
        ), ranked AS (
            SELECT e.*, row_number() OVER (
                PARTITION BY e.group_name, e.mbid
                ORDER BY e.artist_match DESC, e.combined DESC, e.span NULLS LAST,
                    e.similarity DESC NULLS LAST, e.context_score DESC, e.source_mbid
            ) AS representative
            FROM evidence AS e
            WHERE NOT use_v2 OR tier NOT IN (3, 4) OR e.combined OR EXISTS (
                SELECT FROM catalog.search_documents AS d
                WHERE (d.generation_id, d.group_name, d.mbid) = (generation, e.group_name, e.source_mbid)
                  AND d.search_vector @@ CASE WHEN tier = 3 THEN text_query ELSE partial_query END
            )
        )
        SELECT ARRAY(
            SELECT ROW(r.group_name, r.mbid)::catalog.search_identity
            FROM ranked AS r WHERE r.representative = 1
            ORDER BY r.artist_match DESC, r.combined DESC, r.span NULLS LAST,
                r.similarity DESC NULLS LAST, r.context_score DESC, r.mbid, r.group_name
            LIMIT open_slots
        ) INTO added;
        winners := winners || added;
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
            || CASE WHEN cr.release_mbid IS NULL THEN '{}'::jsonb
                    ELSE jsonb_build_object('canonical_release_mbid', cr.release_mbid) END
            ORDER BY w.position
        ), '[]'::jsonb))
        FROM unnest(winners) WITH ORDINALITY AS w(group_name, mbid, position)
        JOIN catalog.entities AS e USING (group_name, mbid)
        LEFT JOIN catalog.release_artwork_groups AS a
          ON (a.generation_id, a.release_mbid) = (generation, e.artwork_release_mbid)
        LEFT JOIN catalog.canonical_releases AS cr
          ON (cr.revision_id, cr.release_group_mbid) = (redirect_revision, e.mbid)
          AND e.group_name = 'albums'
        WHERE e.generation_id = generation
    );
END;
$$;

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
REVOKE ALL ON FUNCTION catalog.canonical_hits(text,integer,boolean,text)
    FROM PUBLIC, anon, authenticated, service_role;

-- Keep this dispatcher private. Anonymous callers can only use the bounded RPCs.
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;
CREATE FUNCTION catalog.search_published(query_text text, take integer, use_v2 boolean)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF EXISTS (SELECT FROM catalog.active_generation AS a
               JOIN catalog.published_canonical AS c USING (generation_id) WHERE a.singleton) THEN
        RETURN catalog.canonical_hits(query_text, greatest(1, least(take, 20)), use_v2, NULL);
    END IF;
    IF use_v2 THEN
        RETURN catalog.discovery_hits(query_text, take);
    END IF;
    RETURN catalog.ranked_hits(query_text, take, false);
END;
$$;
RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
REVOKE ALL ON FUNCTION catalog.search_published(text,integer,boolean)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.search_published(text,integer,boolean) TO anon, authenticated;
GRANT EXECUTE ON FUNCTION catalog.discovery_hits(text,integer) TO catalog_search_reader;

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
    RETURN catalog.search_published(query_text #>> '{}', requested_limit::integer, rank_artist_title);
END;
$$;
