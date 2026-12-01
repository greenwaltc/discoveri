-- select count(*) from catalog.entities;

-- SELECT EXISTS (
--     SELECT 1
--     FROM catalog.ranking_revisions
--     WHERE generation_id = 10
--       AND revision = 1
--       AND selected
-- ) AS revision_1_selected;

SELECT ingestion.select_active_release_context(10, 2, true);
