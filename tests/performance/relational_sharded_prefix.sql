-- Run only in the benchmark session. Keys must have an index by candidate, group, and MBID.
CREATE FUNCTION pg_temp.sharded_prefixes(candidate bigint, keys regclass, winners regclass)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    entity_group text;
    shard integer;
    lower_id uuid;
    upper_id uuid;
BEGIN
    CREATE TEMP TABLE prefix_shard_hits (
        prefix text COLLATE "C", mbid uuid, group_name text, best_tier integer, key_count bigint
    ) ON COMMIT DROP;

    FOREACH entity_group IN ARRAY ARRAY['artists', 'albums', 'songs'] LOOP
        FOR shard IN 0..15 LOOP
            lower_id := (to_hex(shard) || '0000000-0000-0000-0000-000000000000')::uuid;
            upper_id := (to_hex(shard) || 'fffffff-ffff-ffff-ffff-ffffffffffff')::uuid;
            EXECUTE format($query$
                INSERT INTO pg_temp.prefix_shard_hits
                WITH matches AS (
                    SELECT left(k.search_key, n) AS prefix, k.mbid, count(*) AS key_count,
                           min(CASE WHEN NOT k.entity_name THEN 2
                                    WHEN char_length(k.search_key) = n THEN 0 ELSE 1 END) AS best_tier
                    FROM %s AS k CROSS JOIN (VALUES (2), (3)) AS lengths(n)
                    WHERE k.generation_id = $1 AND k.group_name = $2
                        AND k.mbid BETWEEN $3 AND $4 AND char_length(k.search_key) >= n
                    GROUP BY left(k.search_key, n), k.mbid
                ),
                ranked AS (
                    SELECT *, sum(key_count) OVER (PARTITION BY prefix) AS shard_keys,
                        row_number() OVER (PARTITION BY prefix ORDER BY best_tier, mbid) AS position
                    FROM matches
                )
                SELECT prefix, mbid, $2, best_tier, CASE WHEN position = 1 THEN shard_keys ELSE 0 END
                FROM ranked WHERE position <= 20
            $query$, keys) USING candidate, entity_group, lower_id, upper_id;
        END LOOP;
    END LOOP;

    EXECUTE format($query$
        INSERT INTO %s (generation_id, prefix, position, group_name, mbid)
        WITH ranked AS (
            SELECT prefix, group_name, mbid, sum(key_count) OVER (PARTITION BY prefix) AS prefix_keys,
                   row_number() OVER (PARTITION BY prefix ORDER BY best_tier, mbid, group_name) AS position
            FROM pg_temp.prefix_shard_hits
        )
        SELECT $1, prefix, position, group_name, mbid FROM ranked
        WHERE prefix_keys > 20 AND position <= 20
    $query$, winners) USING candidate;
    DROP TABLE pg_temp.prefix_shard_hits;
END;
$$;
