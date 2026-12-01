BEGIN;

SET LOCAL search_path = extensions, public;
SELECT plan(15);

SELECT is(
    (SELECT count(*) FROM catalog.releases WHERE generation_id = 1),
    34::bigint, 'Seed has one official edition for every requested album and related pick'
);
SELECT is(
    (SELECT count(*) FROM catalog.release_tracks
     WHERE generation_id = 1 AND release_mbid = 'd9d0b2f4-323b-4324-89c6-9690e68356fb'),
    15::bigint, 'Violator uses the deluxe tracklist'
);
SELECT is(
    public.search_catalog_v1('"Violator (Deluxe)"') #>> '{results,0,mbid}',
    '71f1482e-e63f-3b2c-811b-939f62708f2a',
    'The deluxe alias returns the release-group MBID'
);

INSERT INTO catalog.generations (id, source) VALUES (2, 'contract_test_fixture');
INSERT INTO catalog.entities
    (generation_id, group_name, mbid, display_name, subtype, artist_credit, aliases)
VALUES
    (2, 'songs', 'da110000-1111-4111-8111-000000000001', 'Night Signals',
     'Recording', 'Écho 夜', '{}'),
    (2, 'songs', 'da110000-1111-4111-8111-000000000002', 'Night Signals (live)',
     'Recording', 'Écho 夜', '{}'),
    (2, 'albums', 'da110000-1111-4111-8111-000000000003', 'Night Signals',
     'EP', 'Écho 夜', '{}'),
    (2, 'artists', 'da110000-1111-4111-8111-000000000004', 'Écho 夜',
     'Group', NULL, ARRAY['𠮷夜']);

SELECT catalog.build_search_documents(2);

SET LOCAL ROLE anon;
SELECT is(
    public.search_catalog_v1('"Night Signals"'),
    '{"results":[]}'::jsonb,
    'Anonymous search cannot see the candidate generation'
);
SELECT throws_ok(
    'SELECT count(*) FROM catalog.entities', '42501', NULL,
    'Anonymous role cannot read base metadata'
);
SELECT throws_ok(
    'SELECT count(*) FROM catalog.active_generation', '42501', NULL,
    'Anonymous role cannot read the publication pointer'
);
SELECT throws_ok(
    'UPDATE catalog.active_generation SET generation_id = 2', '42501', NULL,
    'Anonymous role cannot publish'
);

RESET ROLE;
UPDATE catalog.active_generation SET generation_id = 2;

SET LOCAL ROLE anon;
SELECT is(
    public.search_catalog_v1('"Night Signals"'),
    '{
      "results":[
        {"type":"song","mbid":"da110000-1111-4111-8111-000000000001","display_name":"Night Signals","subtype":"Recording","artist_credit":"Écho 夜"},
        {"type":"album","mbid":"da110000-1111-4111-8111-000000000003","display_name":"Night Signals","subtype":"EP","artist_credit":"Écho 夜"},
        {"type":"song","mbid":"da110000-1111-4111-8111-000000000002","display_name":"Night Signals (live)","subtype":"Recording","artist_credit":"Écho 夜"}
      ]
    }'::jsonb, 'Both exact titles precede the prefix match in the global list'
);
SELECT is(
    public.search_catalog_v1('"Ni"', '0') #>> '{results,0,display_name}',
    'Night Signals', 'Short prefixes use the same stable tie order'
);
SELECT is(
    public.search_catalog_v1('"Signls"') #>> '{results,1,display_name}',
    'Night Signals (live)', 'A single-token typo matches a word in a longer title'
);
SELECT is(
    public.search_catalog_v1('"Écho 夜 Night Signals"') #>> '{results,2,subtype}',
    'EP', 'Combined title and artist credit works through full-text search'
);
SELECT is(
    public.search_catalog_v1(to_jsonb(U&'\00A0\+020BB7\591C\3000'::text))
        #> '{results,0,artist_credit}',
    'null'::jsonb, 'A supplementary Unicode alias matches after trimming and keeps null credit'
);
SELECT throws_ok(
    $$SELECT public.search_catalog_v1('"Night Signals"', 'null')$$, '22023', NULL,
    'An explicit JSON null limit is rejected'
);
SELECT throws_ok(
    $$SELECT public.search_catalog_v1('"Night Signals"', '2147483648')$$, '22023', NULL,
    'The limit must fit in a signed 32-bit integer'
);

SET LOCAL ROLE authenticated;
SELECT is(
    public.search_catalog_v1('"Écho 夜"') #>> '{results,0,type}',
    'artist', 'Authenticated search also ranks the artist ahead of credit-only matches'
);

RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
