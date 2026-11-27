BEGIN;
SET LOCAL search_path = extensions, public;
SELECT plan(15);
SELECT ok(NOT pg_has_role('anon', 'catalog_search_reader', 'MEMBER')
          AND NOT pg_has_role('authenticated', 'catalog_search_reader', 'MEMBER'),
          'Clients cannot assume the internal reader role');
SELECT ok(NOT has_table_privilege('catalog_search_reader', 'catalog.entities', 'UPDATE')
          AND NOT has_schema_privilege('catalog_search_reader', 'catalog', 'CREATE')
          AND NOT has_schema_privilege('catalog_search_reader', 'ingestion', 'USAGE'),
          'Search reader has only read access to the catalog');
SELECT ok(NOT (SELECT rolcanlogin OR rolsuper OR rolbypassrls FROM pg_roles
               WHERE rolname = 'catalog_search_reader'), 'Function owner cannot log in or bypass RLS');
SET LOCAL ROLE anon;

SELECT is(public.search_catalog_v2('"𠮷"'), '{"results":[]}'::jsonb, 'One Unicode scalar clears results');
SELECT is(public.search_catalog_v2('"%%__"'), '{"results":[]}'::jsonb, 'Wildcards are literal');
SELECT is(jsonb_array_length(public.search_catalog_v2('"Pink Floyd"')->'results'), 15, 'Default global limit');
SELECT is(jsonb_array_length(public.search_catalog_v2('"Pink Floyd"', '500')->'results'), 20, 'Upper limit');
SELECT is(jsonb_array_length(public.search_catalog_v2('"Pink Floyd"', '0')->'results'), 1, 'Lower limit');
SELECT is(public.search_catalog_v2('"Pink Floyd"') #>> '{results,0,type}', 'artist', 'Exact artist wins across types');
SELECT is(
    (SELECT hit->>'artwork_release_mbid' FROM jsonb_array_elements(public.search_catalog_v2('"Kid A"')->'results') AS hit
     WHERE hit->>'type' = 'song' AND hit->>'display_name' = 'Kid A'),
    '57e1d657-a38d-3de5-b33e-45b661b0d5b0', 'Recording keeps the representative release'
);
SELECT throws_ok($$SELECT public.search_catalog_v2('42')$$, '22023', NULL, 'Reject non-string queries');
SELECT throws_ok($$SELECT public.search_catalog_v2('"ab"', '1.5')$$, '22023', NULL, 'Reject fractional limits');
SELECT throws_ok($$SELECT public.search_catalog_v2(to_jsonb(repeat('𠮷',129)))$$, '22023', NULL, 'Reject overlong queries');
SELECT is(public.search_catalog_v2(to_jsonb(repeat('𠮷',128))), '{"results":[]}'::jsonb, 'Accept 128 Unicode scalars');

SET LOCAL ROLE authenticated;
SELECT is(public.search_catalog_v2('"Bjork"', '1') #>> '{results,0,display_name}', 'Björk',
          'Authenticated clients use the same normalized search');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
