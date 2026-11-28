CREATE TABLE catalog.short_prefix_winners (
    generation_id bigint NOT NULL,
    prefix text COLLATE "C" NOT NULL CHECK (char_length(prefix) BETWEEN 2 AND 3),
    position smallint NOT NULL CHECK (position BETWEEN 1 AND 20),
    group_name text NOT NULL,
    mbid uuid NOT NULL,
    PRIMARY KEY (generation_id, prefix, position) INCLUDE (group_name, mbid),
    -- The identity key also supports the foreign key cascade during rebuild and expiry.
    CONSTRAINT short_prefix_winners_identity_key UNIQUE (generation_id, group_name, mbid, prefix),
    FOREIGN KEY (generation_id, group_name, mbid)
        REFERENCES catalog.search_documents (generation_id, group_name, mbid) ON DELETE CASCADE
);

REVOKE ALL ON catalog.short_prefix_winners FROM PUBLIC, anon, authenticated, service_role, catalog_worker;
GRANT SELECT ON catalog.short_prefix_winners TO catalog_search_reader;

CREATE OR REPLACE FUNCTION catalog.build_search_documents(candidate_id bigint)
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
    SELECT generation_id INTO published_generation FROM catalog.active_generation WHERE singleton;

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
        prefix_pattern := replace(replace(replace(q, '!', '!!'), '%', '!%'), '_', '!_') || '%';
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
    END IF;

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
