CREATE FUNCTION catalog.release_context_score(
    generation bigint, category text, entity uuid, requested_version smallint
) RETURNS integer LANGUAGE sql STABLE STRICT SET search_path = '' AS $$
    SELECT
        2 * (category = 'songs' AND requested_version <> 0 AND EXISTS (
            SELECT FROM catalog.recording_versions AS v
            WHERE (v.generation_id, v.mbid) = (generation, entity)
              AND (v.flags & requested_version) = requested_version
        ))::integer
        + (category <> 'artists' AND EXISTS (
            SELECT FROM catalog.official_release_entities AS o
            WHERE (o.generation_id, o.group_name, o.mbid) = (generation, category, entity)
        ))::integer;
$$;

REVOKE ALL ON FUNCTION catalog.release_context_score(bigint,text,uuid,smallint)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.release_context_score(bigint,text,uuid,smallint)
    TO catalog_search_reader;

-- Activation is separate from staging. Use the same lock as publication and
-- require the exact generation switch revision captured when the backfill began.
CREATE FUNCTION ingestion.select_active_release_context(
    target bigint, expected_revision bigint, enable boolean
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    build catalog.release_contexts;
    fields catalog.ranking_revisions;
    counts jsonb;
BEGIN
    IF NOT pg_try_advisory_xact_lock(1835102825, 1) THEN
        RAISE EXCEPTION 'Another snapshot import or release-context build is running';
    END IF;
    build := ingestion.check_release_context(target);
    IF NOT build.backfill OR build.phase <> 'ready'
       OR expected_revision IS DISTINCT FROM build.publication_revision OR enable IS NULL
    THEN
        RAISE EXCEPTION 'Expected a completed release-context backfill for this publication revision';
    END IF;
    SELECT * INTO STRICT fields FROM catalog.ranking_revisions
    WHERE generation_id = target AND revision = 1;
    SELECT report INTO STRICT counts FROM ingestion.runs WHERE id = target AND status = 'published';
    IF fields.group_index <> 4 OR fields.document_counts IS DISTINCT FROM ARRAY[
        (counts->'artists'->>'emitted')::bigint,
        (counts->'albums'->>'emitted')::bigint,
        (counts->'songs'->>'emitted')::bigint
    ] THEN
        RAISE EXCEPTION 'Backfilled ranking documents differ from the published counts';
    END IF;
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_index WHERE indisvalid AND indisready
          AND indexrelid = 'catalog.ranking_documents_terms_idx'::regclass
    ) THEN
        RAISE EXCEPTION 'Ranking terms index missing or invalid';
    END IF;
    UPDATE catalog.ranking_revisions SET selected = false
    WHERE generation_id = target AND selected;
    UPDATE catalog.ranking_revisions SET selected = true
    WHERE generation_id = target AND revision = CASE WHEN enable THEN 1 ELSE build.prior_ranking_revision END;
    UPDATE catalog.release_contexts SET selected = enable WHERE generation_id = target;
END;
$$;

REVOKE ALL ON FUNCTION ingestion.select_active_release_context(bigint,bigint,boolean)
    FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
GRANT EXECUTE ON FUNCTION ingestion.select_active_release_context(bigint,bigint,boolean)
    TO catalog_maintenance;

SELECT extensions.show_trgm('search');
GRANT CREATE ON SCHEMA catalog TO catalog_search_reader;
SET LOCAL ROLE catalog_search_reader;

CREATE OR REPLACE FUNCTION catalog.ranked_hits(query_text text, result_limit integer, rank_artist_title boolean)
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
    phrase_query tsquery;
    rank_typo boolean;
    rank_release_context boolean := false;
    requested_version smallint := 0;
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
            SELECT EXISTS (
                SELECT FROM catalog.release_contexts
                WHERE generation_id = published_generation AND selected
            ) INTO rank_release_context;
            IF rank_release_context THEN
                requested_version := catalog.version_flags(q);
            END IF;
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
                            CASE WHEN rank_release_context THEN
                                catalog.release_context_score(published_generation, k.group_name, k.mbid,
                                                              requested_version) ELSE 0 END DESC,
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
                            CASE WHEN rank_release_context THEN
                                catalog.release_context_score(published_generation, hit.group_name, hit.mbid,
                                                              requested_version) ELSE 0 END DESC,
                            hit.mbid, hit.group_name
                        LIMIT open_slots
                    );
                WHEN 3 THEN
                    EXIT WHEN char_length(trimmed) < 4;
                    text_query := plainto_tsquery('pg_catalog.simple'::regconfig, q);
                    IF ranking_revision IS NOT NULL THEN
                        phrase_query := phraseto_tsquery('pg_catalog.simple'::regconfig, q);
                        added := ARRAY(
                            WITH scored AS MATERIALIZED (
                                SELECT d.group_name, d.mbid, d.name_fields, catalog.has_artist_title_match(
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
                            ORDER BY s.combined DESC,
                                catalog.title_match_span(query_terms, text_query, phrase_query, s.name_fields)
                                    NULLS LAST,
                                CASE WHEN rank_release_context THEN
                                    catalog.release_context_score(published_generation, s.group_name, s.mbid,
                                                                  requested_version) ELSE 0 END DESC,
                                s.mbid, s.group_name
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
                            ORDER BY CASE WHEN rank_release_context THEN
                                    catalog.release_context_score(published_generation, d.group_name, d.mbid,
                                                                  requested_version) ELSE 0 END DESC,
                                d.mbid, d.group_name
                            LIMIT open_slots
                        );
                    END IF;
                WHEN 4 THEN
                    -- Require a single alphanumeric token with enough distinct trigrams.
                    EXIT WHEN q !~ '^[[:alnum:]]+$' OR cardinality(extensions.show_trgm(q)) < 4;
                    rank_typo := rank_artist_title AND EXISTS (
                        SELECT FROM catalog.ranking_revisions
                        WHERE generation_id = published_generation AND selected
                    );
                    added := ARRAY(
                        SELECT ROW(d.group_name, d.mbid)::catalog.search_identity
                        FROM catalog.search_documents AS d
                        WHERE d.generation_id = published_generation
                          AND d.search_text OPERATOR(extensions.%>) q
                          AND NOT EXISTS (
                              SELECT FROM unnest(winners) AS w
                              WHERE w.group_name = d.group_name AND w.mbid = d.mbid
                          )
                        ORDER BY CASE WHEN rank_typo
                            THEN extensions.word_similarity(q, d.search_text) ELSE 0 END DESC,
                            CASE WHEN rank_release_context THEN
                                catalog.release_context_score(published_generation, d.group_name, d.mbid,
                                                              requested_version) ELSE 0 END DESC,
                            d.mbid, d.group_name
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

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
