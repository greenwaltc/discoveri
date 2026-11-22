COMMENT ON FUNCTION ingestion.begin_run(text, text, text, text, jsonb) IS
    'Holds the import lock until the session closes. A replay returns the original published generation ID, even after rollback.';

COMMENT ON FUNCTION ingestion.prepare(bigint, jsonb) IS
    'Checks indexed counts against emitted entities. When the active predecessor has the same mode and allowlist digest, a drop greater than 20 percent in any group blocks publication.';

COMMENT ON FUNCTION ingestion.publish(bigint) IS
    'Atomically activates a ready generation. The captured switch revision detects an intervening rollback even if it restores the same predecessor.';

COMMENT ON FUNCTION ingestion.rollback(bigint, bigint) IS
    'Requires the expected active generation and a target displaced less than 48 hours ago. A successful switch starts a new retention window for the generation it displaces.';

COMMENT ON FUNCTION ingestion.expire() IS
    'Deletes inactive failed or expired generations under the publication lock. Returns the IDs removed and preserves the import history.';
