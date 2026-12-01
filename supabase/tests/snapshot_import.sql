BEGIN;
SET LOCAL search_path = extensions, public;
SELECT plan(18);

SELECT ok(NOT has_schema_privilege('anon', 'ingestion', 'USAGE')
      AND NOT has_schema_privilege('authenticated', 'ingestion', 'USAGE'),
      'Client roles cannot enter the ingestion schema');
SELECT ok(NOT has_table_privilege('catalog_worker', 'catalog.active_generation', 'UPDATE')
      AND NOT has_table_privilege('catalog_worker', 'catalog.entities', 'INSERT')
      AND NOT has_function_privilege('catalog_worker', 'ingestion.expire()', 'EXECUTE'),
      'Worker writes must go through candidate operations');
SELECT ok(has_function_privilege('catalog_worker', 'ingestion.open_copy_stage()', 'EXECUTE')
      AND NOT has_function_privilege('anon', 'ingestion.merge_copy_batch(bigint)', 'EXECUTE')
      AND NOT has_function_privilege('catalog_maintenance', 'ingestion.open_copy_stage()', 'EXECUTE'),
      'Only the import role can use the COPY staging functions');

SELECT ok(has_function_privilege('catalog_maintenance', 'ingestion.expire()', 'EXECUTE')
      AND has_function_privilege('catalog_maintenance', 'ingestion.active_import()', 'EXECUTE')
      AND NOT has_function_privilege('catalog_maintenance', 'ingestion.publish(bigint)', 'EXECUTE')
      AND NOT has_table_privilege('catalog_maintenance', 'catalog.generations', 'DELETE'),
      'Maintenance can inspect freshness and expire generations only through guarded operations');
SELECT ok(NOT has_function_privilege('anon', 'ingestion.expire()', 'EXECUTE')
      AND NOT has_function_privilege('authenticated', 'ingestion.active_import()', 'EXECUTE'),
      'Public identities cannot execute maintenance operations');

CREATE TEMP TABLE candidate AS
    SELECT run_id FROM ingestion.begin_run('20260101-000000', 'full', '', 'test', '{}');
SELECT throws_ok(format('SELECT ingestion.publish(%s)', run_id), 'P0002', NULL,
                 'A loading candidate cannot publish') FROM candidate;
SELECT throws_ok(format('SELECT ingestion.prepare(%s, %L)', run_id, '{}'), 'P0001', NULL,
                 'Empty candidates fail validation') FROM candidate;

GRANT SELECT ON pg_temp.candidate TO catalog_worker;
-- Let the restricted role call pgTAP assertions within this rolled-back test.
GRANT USAGE ON SCHEMA extensions TO catalog_worker;
SET LOCAL ROLE catalog_worker;
CREATE TEMPORARY TABLE discoveri_catalog_input (ignored text);
SELECT throws_ok(format('SELECT ingestion.merge_copy_batch(%s)', run_id), '42501',
                 'Catalog COPY stage must be initialized in this session',
                 'The guarded merge rejects a caller-owned staging table') FROM candidate;
DROP TABLE pg_temp.discoveri_catalog_input;
SELECT ingestion.open_copy_stage();
SELECT throws_ok('SELECT * FROM pg_temp.discoveri_catalog_input', '42501', NULL,
                 'The worker has INSERT-only access to the typed input');
INSERT INTO pg_temp.discoveri_catalog_input
    (group_name, mbid, display_name, subtype, aliases, artist_mbids, credited_names, join_phrases)
VALUES ('songs', '00000000-0000-4000-8000-000000000010', 'Broken credit', 'Recording', '{}',
        ARRAY['00000000-0000-4000-8000-000000000011'::uuid], ARRAY['Missing'], ARRAY['']);
SELECT throws_ok(format('SELECT ingestion.merge_copy_batch(%s)', run_id), '23503', NULL,
                 'A COPY batch must resolve its artist credits') FROM candidate;
RESET ROLE;
SELECT is((SELECT count(*) FROM catalog.entities WHERE generation_id = (SELECT run_id FROM candidate)),
          0::bigint, 'A failed credit merge rolls back the whole catalog batch');

-- Copy the seeded generation to exercise lifecycle guards with valid entities and indexes.
INSERT INTO catalog.entities (generation_id, group_name, mbid, display_name, subtype, artist_credit, aliases)
SELECT c.run_id, e.group_name, e.mbid, e.display_name, e.subtype, e.artist_credit, e.aliases
FROM catalog.entities AS e CROSS JOIN candidate AS c WHERE e.generation_id = 1;
INSERT INTO catalog.artist_credits (generation_id, group_name, entity_mbid, position, artist_mbid, credited_name, join_phrase)
SELECT c.run_id, a.group_name, a.entity_mbid, a.position, a.artist_mbid, a.credited_name, a.join_phrase
FROM catalog.artist_credits AS a CROSS JOIN candidate AS c WHERE a.generation_id = 1;

SELECT ingestion.prepare(run_id, '{"artists":{"emitted":56},"songs":{"emitted":436},"albums":{"emitted":34}}') FROM candidate;
SELECT ok(to_regprocedure('ingestion.load_batch(bigint,jsonb)') IS NULL
      AND to_regprocedure('ingestion.load_untracked_batch(bigint,jsonb)') IS NULL,
      'Catalog writes use the typed staging interface');
SELECT throws_ok(format('SELECT ingestion.merge_copy_batch(%s)', run_id), 'P0001',
                 'Candidate is closed for writes', 'COPY rejects a ready candidate') FROM candidate;
SELECT ingestion.publish(run_id) FROM candidate;

CREATE TEMP TABLE next_run AS
    SELECT run_id FROM ingestion.begin_run('20260108-000000', 'full', '', 'test', '{}');
INSERT INTO catalog.entities (generation_id, group_name, mbid, display_name, subtype, artist_credit, aliases)
SELECT n.run_id, e.group_name, e.mbid, e.display_name, e.subtype, e.artist_credit, e.aliases
FROM catalog.entities AS e CROSS JOIN next_run AS n WHERE e.generation_id = 1 AND e.group_name = 'artists' LIMIT 1;
SELECT throws_ok(format('SELECT ingestion.prepare(%s, %L)', run_id, '{"artists":{"emitted":1}}'),
                 'P0001', 'Count for artists fell by more than 20 percent',
                 'A comparable catalog cannot silently lose most artists') FROM next_run;

-- Simulate completion and an intervening rollback, including a return to the same pointer.
UPDATE ingestion.runs SET status = 'ready' WHERE id = (SELECT run_id FROM next_run);
SELECT ingestion.rollback(run_id, 1) FROM candidate;
SELECT ingestion.rollback(1, run_id) FROM candidate;
SELECT throws_ok(format('SELECT ingestion.publish(%s)', run_id), 'P0001',
                 'Active catalog changed during import', 'A stale revision cannot republish') FROM next_run;
SELECT throws_ok($$SELECT ingestion.begin_run('20250101-000000','full','','test','{}')$$,
                 'P0001', 'Snapshot predates an already published input', 'Older snapshots cannot supersede a publication');

UPDATE catalog.generations SET displaced_at = now() - interval '49 hours' WHERE id = 1;
SELECT throws_ok(format('SELECT ingestion.rollback(%s, 1)', run_id), 'P0001', NULL,
                 'Rollback rejects an expired target') FROM candidate;
SELECT is((SELECT generation_id FROM catalog.active_generation), (SELECT run_id FROM candidate),
          'Rejected transitions preserve the pointer');
SELECT * FROM finish();
ROLLBACK;
