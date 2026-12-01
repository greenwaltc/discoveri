-- select count(*) from catalog.entities;

SELECT * FROM catalog.active_generation;

-- SELECT EXISTS (
--     SELECT 1
--     FROM catalog.ranking_revisions
--     WHERE generation_id = 10
--       AND revision = 1
--       AND selected
-- ) AS revision_1_selected;

-- To select release context manually, verify the active generation and publication revision first.
-- SELECT ingestion.select_active_release_context(10, 2, true);
