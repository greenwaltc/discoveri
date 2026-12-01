-- The worker can COPY into a session-local input table. Only the guarded merge
-- can write catalog tables. The previous JSON loader supports older images.
CREATE FUNCTION ingestion.open_copy_stage() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    CREATE TEMPORARY TABLE discoveri_catalog_input (
        group_name text NOT NULL,
        mbid uuid NOT NULL,
        display_name text NOT NULL,
        subtype text NOT NULL,
        aliases text[] NOT NULL,
        artwork_release_mbid uuid,
        artist_mbids uuid[] NOT NULL,
        credited_names text[] NOT NULL,
        join_phrases text[] NOT NULL,
        CHECK (cardinality(artist_mbids) = cardinality(credited_names)
           AND cardinality(artist_mbids) = cardinality(join_phrases))
    ) ON COMMIT DELETE ROWS;
    GRANT INSERT ON pg_temp.discoveri_catalog_input TO catalog_worker;
END;
$$;

CREATE FUNCTION ingestion.merge_copy_batch(candidate bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM FROM ingestion.runs WHERE id = candidate AND status = 'loading' FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Candidate is closed for writes'; END IF;

    -- A worker can create its own temp objects. The privileged query may read only
    -- the ordinary temp table created by the definer in this database session.
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_class
        WHERE relnamespace = pg_catalog.pg_my_temp_schema()
          AND relname = 'discoveri_catalog_input'
          AND relowner = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = CURRENT_USER)
          AND relkind = 'r' AND relpersistence = 't'
    ) THEN
        RAISE EXCEPTION 'Catalog COPY stage must be initialized in this session'
            USING ERRCODE = '42501';
    END IF;

    INSERT INTO catalog.entities
        (generation_id, group_name, mbid, display_name, subtype, aliases, artwork_release_mbid, artist_credit)
    SELECT candidate, e.group_name, e.mbid, e.display_name, e.subtype, e.aliases, e.artwork_release_mbid,
           (SELECT string_agg(c.credited_name || c.join_phrase, '' ORDER BY c.position)
            FROM ROWS FROM (pg_catalog.unnest(e.credited_names), pg_catalog.unnest(e.join_phrases))
                WITH ORDINALITY AS c(credited_name, join_phrase, position))
    FROM ONLY pg_temp.discoveri_catalog_input AS e;

    INSERT INTO catalog.artist_credits
        (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
    SELECT candidate, e.group_name, e.mbid, c.position, c.artist_mbid, c.credited_name, c.join_phrase
    FROM ONLY pg_temp.discoveri_catalog_input AS e
    CROSS JOIN LATERAL ROWS FROM (
        pg_catalog.unnest(e.artist_mbids), pg_catalog.unnest(e.credited_names),
        pg_catalog.unnest(e.join_phrases)
    ) WITH ORDINALITY AS c(artist_mbid, credited_name, join_phrase, position);
END;
$$;

REVOKE ALL ON FUNCTION ingestion.open_copy_stage(), ingestion.merge_copy_batch(bigint)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.open_copy_stage(), ingestion.merge_copy_batch(bigint)
    TO catalog_worker;
