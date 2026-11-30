-- Typed COPY is the catalog import interface. Keep previously published generations
-- and their provenance available for search, rollback, and retention.
DROP FUNCTION ingestion.load_batch(bigint, jsonb);
DROP FUNCTION ingestion.load_untracked_batch(bigint, jsonb);
