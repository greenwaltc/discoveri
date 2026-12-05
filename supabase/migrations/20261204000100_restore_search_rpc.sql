-- Restore the historical search baseline on the retained catalog schema.

-- Skip artist-credit-only rows in the exact and prefix title tiers.
CREATE INDEX IF NOT EXISTS search_keys_name_prefix_idx
    ON catalog.search_keys (generation_id, search_key) WHERE entity_name;

-- Support bounded, generation-local edition and discography lookups.
CREATE INDEX IF NOT EXISTS release_artwork_groups_group_idx
    ON catalog.release_artwork_groups (generation_id, release_group_mbid);
CREATE INDEX IF NOT EXISTS artist_credits_album_artist_idx
    ON catalog.artist_credits (generation_id, artist_mbid) WHERE group_name = 'albums';

GRANT SELECT (generation_id, group_name, entity_mbid, position, artist_mbid)
    ON catalog.artist_credits TO catalog_search_reader;

CREATE FUNCTION catalog.normalize_search(value text)
RETURNS text
LANGUAGE sql
STABLE
STRICT
SET search_path = ''
AS $$
    SELECT pg_catalog.lower(extensions.unaccent(
        'extensions.unaccent'::pg_catalog.regdictionary,
        normalize(value, NFC)
    ));
$$;

CREATE FUNCTION catalog.build_search_documents_v1(candidate_id bigint)
RETURNS void
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    -- Serialize the active-generation guard with any publication transaction.
    LOCK TABLE catalog.active_generation IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (SELECT 1 FROM catalog.active_generation WHERE generation_id = candidate_id) THEN
        RAISE EXCEPTION 'Cannot rebuild active search documents' USING ERRCODE = '22023';
    END IF;

    -- Deleting the documents cascades to old keys and short-prefix winners for this candidate.
    DELETE FROM catalog.search_documents WHERE generation_id = candidate_id;

    INSERT INTO catalog.search_documents
        (generation_id, group_name, mbid, search_text, search_vector)
    SELECT e.generation_id, e.group_name, e.mbid, prepared.search_text,
           pg_catalog.to_tsvector('pg_catalog.simple'::regconfig, prepared.search_text)
    FROM catalog.entities AS e
    CROSS JOIN LATERAL (
        SELECT catalog.normalize_search(
            concat_ws(' ', e.display_name, array_to_string(e.aliases, ' '), e.artist_credit)
        ) AS search_text
    ) AS prepared
    WHERE e.generation_id = candidate_id;

    -- If the same normalized key is both a name and a credit, retain the stronger name match.
    INSERT INTO catalog.search_keys (generation_id, group_name, mbid, search_key, entity_name)
    SELECT e.generation_id, e.group_name, e.mbid, catalog.normalize_search(k.value),
           bool_or(k.entity_name)
    FROM catalog.entities AS e
    CROSS JOIN LATERAL (
        SELECT e.display_name AS value, true AS entity_name
        UNION ALL SELECT a.value, true FROM unnest(e.aliases) AS a(value)
        UNION ALL SELECT e.artist_credit, false
    ) AS k
    WHERE e.generation_id = candidate_id AND k.value <> ''
    GROUP BY e.generation_id, e.group_name, e.mbid, catalog.normalize_search(k.value);

    -- Count raw keys as well as distinct identities so alias-heavy prefixes qualify.
    INSERT INTO catalog.short_prefix_winners (generation_id, prefix, position, group_name, mbid)
    WITH matches AS (
        SELECT left(k.search_key, n) AS prefix, k.group_name, k.mbid,
               count(*) AS key_count,
               min(CASE WHEN NOT k.entity_name THEN 2
                        WHEN char_length(k.search_key) = n THEN 0 ELSE 1 END) AS best_tier
        FROM catalog.search_keys AS k
        CROSS JOIN (VALUES (2), (3)) AS lengths(n)
        WHERE k.generation_id = candidate_id AND char_length(k.search_key) >= n
        GROUP BY left(k.search_key, n), k.group_name, k.mbid
    ),
    ranked AS (
        SELECT prefix, group_name, mbid,
               sum(key_count) OVER (PARTITION BY prefix) AS prefix_key_count,
               row_number() OVER (PARTITION BY prefix ORDER BY best_tier, mbid, group_name) AS position
        FROM matches
    )
    SELECT candidate_id, prefix, position, group_name, mbid
    FROM ranked
    WHERE prefix_key_count > 20 AND position <= 20;
END;
$$;

CREATE FUNCTION catalog.step_ranking_documents(candidate bigint, build_revision integer, batch_size integer)
RETURNS catalog.ranking_revisions LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    categories CONSTANT text[] := ARRAY['artists', 'albums', 'songs'];
    progress catalog.ranking_revisions;
    written bigint;
BEGIN
    IF batch_size IS NULL OR batch_size NOT BETWEEN 1 AND 20000 THEN
        RAISE EXCEPTION 'Invalid ranking preparation batch size';
    END IF;
    INSERT INTO catalog.ranking_revisions (generation_id, revision)
    VALUES (candidate, build_revision) ON CONFLICT DO NOTHING;
    SELECT * INTO STRICT progress FROM catalog.ranking_revisions
    WHERE generation_id = candidate AND revision = build_revision FOR UPDATE;
    IF progress.group_index = 4 THEN
        RETURN progress;
    END IF;

    WITH entity_range AS MATERIALIZED (
        SELECT e.group_name, e.mbid, e.display_name, e.aliases, e.artist_credit
        FROM catalog.entities AS e
        WHERE e.generation_id = candidate AND e.group_name = categories[progress.group_index]
          AND e.mbid >= coalesce(progress.last_mbid, '00000000-0000-0000-0000-000000000000')
          AND e.mbid IS DISTINCT FROM progress.last_mbid
        ORDER BY e.mbid LIMIT batch_size
    ), written_rows AS (
        INSERT INTO catalog.ranking_documents
            (generation_id, revision, group_name, mbid, name_fields, credit_fields, candidate_terms)
        SELECT candidate, build_revision, e.group_name, e.mbid, names.fields, credits.fields,
            strip(to_tsvector('pg_catalog.simple'::regconfig, catalog.normalize_search(
                concat_ws(' ', e.display_name, array_to_string(e.aliases, ' '), e.artist_credit,
                          credits.spellings)
            )))
        FROM entity_range AS e
        CROSS JOIN LATERAL (
            SELECT ARRAY(
                SELECT to_tsvector('pg_catalog.simple'::regconfig, spelling)
                FROM unnest(ARRAY[e.display_name] || e.aliases) WITH ORDINALITY AS n(name, position)
                CROSS JOIN LATERAL (SELECT catalog.normalize_search(n.name) AS spelling) AS normalized
                WHERE spelling <> ''
                GROUP BY spelling
                ORDER BY min(n.position)
            ) AS fields
        ) AS names
        CROSS JOIN LATERAL (
            SELECT coalesce(array_agg(to_tsvector('pg_catalog.simple'::regconfig,
                       catalog.normalize_search(c.credited_name)) ORDER BY c.position), '{}') AS fields,
                   string_agg(c.credited_name, ' ' ORDER BY c.position) AS spellings
            FROM catalog.artist_credits AS c
            WHERE (c.generation_id, c.group_name, c.entity_mbid) = (candidate, e.group_name, e.mbid)
        ) AS credits
        RETURNING mbid
    )
    SELECT count(*), max(mbid::text)::uuid INTO written, progress.last_mbid FROM written_rows;
    IF written = 0 THEN
        progress.group_index := progress.group_index + 1;
    ELSE
        progress.document_counts[progress.group_index] :=
            progress.document_counts[progress.group_index] + written;
    END IF;
    UPDATE catalog.ranking_revisions
    SET group_index = progress.group_index, last_mbid = progress.last_mbid,
        document_counts = progress.document_counts
    WHERE generation_id = candidate AND revision = build_revision;
    RETURN progress;
END;
$$;

CREATE FUNCTION catalog.build_search_documents(candidate_id bigint)
RETURNS void LANGUAGE plpgsql SET search_path = '' AS $$
DECLARE
    progress catalog.ranking_revisions;
BEGIN
    -- The legacy seed/fixture builder locks publication and rejects an active generation.
    PERFORM catalog.build_search_documents_v1(candidate_id);
    IF NOT EXISTS (SELECT FROM catalog.generations WHERE id = candidate_id) THEN
        RETURN;
    END IF;
    DELETE FROM catalog.ranking_revisions WHERE generation_id = candidate_id AND revision = 1;
    LOOP
        progress := catalog.step_ranking_documents(candidate_id, 1, 20000);
        EXIT WHEN progress.group_index = 4;
    END LOOP;
    UPDATE catalog.ranking_revisions SET selected = true
    WHERE generation_id = candidate_id AND revision = 1;
END;
$$;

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

CREATE FUNCTION catalog.title_match_span(
    query_terms tsvector, text_query tsquery, phrase_query tsquery, fields tsvector[]
) RETURNS integer
LANGUAGE plpgsql IMMUTABLE STRICT SET search_path = '' AS $$
DECLARE
    term_names text[];
    required_counts integer[];
    field tsvector;
    term_ids integer[];
    locations integer[];
    window_counts integer[];
    missing_terms integer;
    left_edge integer;
    right_edge integer;
    term_id integer;
    best_span integer;
BEGIN
    IF EXISTS (SELECT FROM unnest(fields) AS name(field) WHERE name.field @@ phrase_query) THEN
        RETURN 0;
    END IF;
    SELECT array_agg(lexeme ORDER BY lexeme), array_agg(cardinality(positions) ORDER BY lexeme)
    INTO term_names, required_counts FROM unnest(query_terms);

    FOREACH field IN ARRAY fields LOOP
        IF NOT field @@ text_query THEN
            CONTINUE;
        END IF;
        SELECT array_agg(q.term_id::integer ORDER BY p.location, q.term_id),
               array_agg(p.location::integer ORDER BY p.location, q.term_id)
        INTO term_ids, locations
        FROM unnest(term_names) WITH ORDINALITY AS q(lexeme, term_id)
        JOIN unnest(field) AS doc USING (lexeme)
        CROSS JOIN LATERAL unnest(doc.positions) AS p(location);

        -- Each relevant position enters and leaves the window at most once.
        window_counts := array_fill(0, ARRAY[cardinality(term_names)]);
        missing_terms := cardinality(term_names);
        left_edge := 1;
        FOR right_edge IN 1..coalesce(cardinality(locations), 0) LOOP
            term_id := term_ids[right_edge];
            window_counts[term_id] := window_counts[term_id] + 1;
            IF window_counts[term_id] = required_counts[term_id] THEN
                missing_terms := missing_terms - 1;
            END IF;
            WHILE missing_terms = 0 LOOP
                best_span := least(best_span, locations[right_edge] - locations[left_edge] + 1);
                term_id := term_ids[left_edge];
                IF window_counts[term_id] = required_counts[term_id] THEN
                    missing_terms := missing_terms + 1;
                END IF;
                window_counts[term_id] := window_counts[term_id] - 1;
                left_edge := left_edge + 1;
            END LOOP;
        END LOOP;
    END LOOP;
    RETURN best_span;
END;
$$;

CREATE FUNCTION catalog.version_flags(value text) RETURNS smallint
LANGUAGE sql IMMUTABLE STRICT SET search_path = '' AS $$
    SELECT (
        (value ~* '([(\[][^)\]]*\mlive\M|[^[:space:]][[:space:]]+live([[:space:]]*$|[[:space:]]+(at|from|in|on)\M))')::integer
        + 2 * (value ~* '([(\[][^)\]]*\mremix\M|[^[:space:]][[:space:]]+remix[[:space:]]*$)')::integer
    )::smallint;
$$;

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

REVOKE EXECUTE ON FUNCTION
    catalog.build_search_documents_v1(bigint),
    catalog.build_search_documents(bigint),
    catalog.step_ranking_documents(bigint, integer, integer),
    catalog.normalize_search(text),
    catalog.has_artist_title_match(tsvector, tsvector[], tsvector[]),
    catalog.artist_title_score(bigint, integer, text, uuid, tsvector),
    catalog.title_match_span(tsvector, tsquery, tsquery, tsvector[]),
    catalog.version_flags(text),
    catalog.release_context_score(bigint, text, uuid, smallint)
FROM PUBLIC, anon, authenticated, service_role;

GRANT EXECUTE ON FUNCTION
    catalog.normalize_search(text),
    catalog.has_artist_title_match(tsvector, tsvector[], tsvector[]),
    catalog.artist_title_score(bigint, integer, text, uuid, tsvector),
    catalog.title_match_span(tsvector, tsquery, tsquery, tsvector[]),
    catalog.version_flags(text),
    catalog.release_context_score(bigint, text, uuid, smallint)
TO catalog_search_reader;

-- Register pg_trgm's settings before defining the search functions.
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

REVOKE EXECUTE ON FUNCTION catalog.ranked_hits(text, integer, boolean),
    catalog.discovery_hits(text, integer) FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.ranked_hits(text, integer, boolean),
    catalog.discovery_hits(text, integer) TO anon, authenticated;

CREATE FUNCTION catalog.search_request(query_text jsonb, result_limit jsonb, rank_artist_title boolean)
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

CREATE FUNCTION public.search_catalog_v1(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT catalog.search_request(query_text, result_limit, false);
$$;

CREATE FUNCTION public.search_catalog_v2(query_text jsonb, result_limit jsonb DEFAULT '15'::jsonb)
RETURNS jsonb LANGUAGE sql STABLE SECURITY INVOKER SET search_path = '' AS $$
    SELECT catalog.search_request(query_text, result_limit, true);
$$;

REVOKE EXECUTE ON FUNCTION catalog.search_request(jsonb, jsonb, boolean),
    public.search_catalog_v1(jsonb, jsonb), public.search_catalog_v2(jsonb, jsonb)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION catalog.search_request(jsonb, jsonb, boolean),
    public.search_catalog_v1(jsonb, jsonb), public.search_catalog_v2(jsonb, jsonb)
TO anon, authenticated;

COMMENT ON FUNCTION public.search_catalog_v2(jsonb, jsonb) IS
    'Returns one ranked list with exact artist and prominent album matches, media deduplication and final-word prefixes.';

NOTIFY pgrst, 'reload schema';
