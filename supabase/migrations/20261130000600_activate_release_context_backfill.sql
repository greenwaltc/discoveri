-- The backfill holds the import session lock through activation. Reuse the
-- maintenance checks while giving the worker only the forward switch.
CREATE FUNCTION ingestion.activate_release_context_backfill(target bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    expected_revision bigint;
BEGIN
    PERFORM ingestion.require_relational_lock();
    SELECT publication_revision INTO STRICT expected_revision
    FROM catalog.release_contexts WHERE generation_id = target;
    PERFORM ingestion.select_active_release_context(target, expected_revision, true);
    RETURN expected_revision;
END;
$$;

REVOKE ALL ON FUNCTION ingestion.activate_release_context_backfill(bigint)
    FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION ingestion.activate_release_context_backfill(bigint) TO catalog_worker;
