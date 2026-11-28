-- The independent expiry Job gets two narrow operations. Its login cannot import or roll back.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'catalog_maintenance') THEN
        CREATE ROLE catalog_maintenance NOLOGIN;
    END IF;
END;
$$;
GRANT catalog_maintenance TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
GRANT USAGE ON SCHEMA ingestion TO catalog_maintenance;

-- The existing operation fixes its search path and rechecks the active pointer under lock.
ALTER FUNCTION ingestion.expire() SECURITY DEFINER;
GRANT EXECUTE ON FUNCTION ingestion.expire() TO catalog_maintenance;

CREATE FUNCTION ingestion.active_import()
RETURNS TABLE (snapshot text, published_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT r.snapshot, r.finished_at
    FROM catalog.active_generation AS a JOIN ingestion.runs AS r ON r.id = a.generation_id
    WHERE a.singleton AND r.status = 'published';
$$;
REVOKE ALL ON FUNCTION ingestion.active_import() FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.active_import() TO catalog_maintenance;

COMMENT ON FUNCTION ingestion.active_import() IS
    'The maintenance job reports the snapshot and original publication time currently visible to search. An empty or seed-only catalog has no row.';
