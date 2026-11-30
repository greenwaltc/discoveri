-- Store one mapping per edition per snapshot. Existing generations can omit it.
CREATE TABLE catalog.release_artwork_groups (
    generation_id bigint NOT NULL REFERENCES catalog.generations (id) ON DELETE CASCADE,
    release_mbid uuid NOT NULL,
    release_group_mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, release_mbid)
);
GRANT SELECT ON catalog.release_artwork_groups TO catalog_search_reader;

CREATE FUNCTION ingestion.open_release_artwork_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    CREATE TEMP TABLE discoveri_release_artwork_input (
        release_mbid uuid NOT NULL,
        release_group_mbid uuid NOT NULL
    ) ON COMMIT DROP;
    GRANT INSERT ON pg_temp.discoveri_release_artwork_input TO catalog_worker;
END;
$$;

CREATE FUNCTION ingestion.merge_release_artwork(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM ingestion.check_relational_candidate(candidate);
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_release_artwork_input'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't'
    ) THEN
        RAISE EXCEPTION 'Release artwork COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO catalog.release_artwork_groups (generation_id, release_mbid, release_group_mbid)
    SELECT candidate, release_mbid, release_group_mbid FROM ONLY pg_temp.discoveri_release_artwork_input
    ON CONFLICT (generation_id, release_mbid) DO NOTHING;
END;
$$;

REVOKE ALL ON FUNCTION ingestion.open_release_artwork_stage(), ingestion.merge_release_artwork(bigint)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.open_release_artwork_stage(), ingestion.merge_release_artwork(bigint)
    TO catalog_worker;

-- Register pg_trgm settings for this migration connection.
SELECT extensions.show_trgm('search');

-- Replace the function as its existing restricted owner.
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
    -- Match the client's Unicode White_Space set before counting code points.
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

RESET ROLE;
REVOKE CREATE ON SCHEMA catalog FROM catalog_search_reader;
