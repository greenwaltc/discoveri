BEGIN;

SET LOCAL search_path = extensions, public;
SELECT plan(24);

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
    (SELECT catalog.search_catalog('Violator (Deluxe)') #>> '{albums,0,mbid}'),
    '71f1482e-e63f-3b2c-811b-939f62708f2a',
    'The deluxe alias returns the release-group MBID'
);
SELECT is(
    (SELECT catalog.search_catalog('Björk') #>> '{artists,0,display_name}'),
    'Björk', 'Search preserves original accents in the result'
);
SELECT is(
    (SELECT catalog.search_catalog('Bjork') #>> '{artists,0,display_name}'),
    'Björk', 'Accent-insensitive search uses the same normalization as the seed'
);

SELECT is(
    public.search_catalog_v1('"Kid A"'::jsonb) #>> '{songs,0,artwork_release_mbid}',
    '57e1d657-a38d-3de5-b33e-45b661b0d5b0',
    'Seeded recording exposes the release containing its track'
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
    catalog.search_catalog('Night Signals'),
    '{"songs":[],"albums":[],"artists":[]}'::jsonb,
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
    'SELECT catalog.build_search_documents(2)', '42501', NULL,
    'Anonymous role cannot rebuild search documents'
);
SELECT throws_ok(
    'UPDATE catalog.active_generation SET generation_id = 2', '42501', NULL,
    'Anonymous role cannot publish'
);

RESET ROLE;
UPDATE catalog.active_generation SET generation_id = 2;

SET LOCAL ROLE anon;
SELECT is(
    catalog.search_catalog('Night Signals'),
    '{
      "songs":[
        {"mbid":"da110000-1111-4111-8111-000000000001","display_name":"Night Signals","subtype":"Recording","artist_credit":"Écho 夜"},
        {"mbid":"da110000-1111-4111-8111-000000000002","display_name":"Night Signals (live)","subtype":"Recording","artist_credit":"Écho 夜"}
      ],
      "albums":[{"mbid":"da110000-1111-4111-8111-000000000003","display_name":"Night Signals","subtype":"EP","artist_credit":"Écho 夜"}],
      "artists":[]
    }'::jsonb, 'Exact ranks first and every group has the contract shape'
);
SELECT is(
    jsonb_array_length(catalog.search_catalog('Ni', 0)->'songs'),
    1, 'Short prefixes work and the limit is clamped to one'
);
SELECT is(
    catalog.search_catalog('Signls'),
    catalog.search_catalog('Night Signals'),
    'A typo in an eligible token matches a word in a longer title'
);
SELECT is(
    catalog.search_catalog('Écho 夜 Night Signals', 1) #>> '{albums,0,subtype}',
    'EP', 'Combined title and artist credit works through full-text search'
);
SELECT is(
    catalog.search_catalog(U&'\00A0\+020BB7\591C\3000') #> '{artists,0,artist_credit}',
    'null'::jsonb, 'A supplementary Unicode alias matches after trimming and keeps null credit'
);
SELECT is(
    catalog.search_catalog('𠮷'),
    '{"songs":[],"albums":[],"artists":[]}'::jsonb,
    'One supplementary Unicode scalar is too short'
);
SELECT is(
    catalog.search_catalog('%%__'),
    '{"songs":[],"albums":[],"artists":[]}'::jsonb,
    'SQL wildcard characters are literal search text'
);
SELECT lives_ok(
    $$SELECT catalog.search_catalog(repeat('𠮷', 128))$$,
    '128 Unicode scalars are accepted'
);
SELECT throws_ok(
    $$SELECT catalog.search_catalog(repeat('𠮷', 129))$$, '22023', NULL,
    '129 Unicode scalars are rejected'
);
SELECT throws_ok(
    $$SELECT catalog.search_catalog('Night Signals', NULL)$$, '22023', NULL,
    'An explicit null limit is rejected'
);

SELECT throws_ok(
    $$SELECT public.search_catalog_v1('42'::jsonb)$$, '22023', NULL,
    'A JSON number is not a search string'
);
SELECT throws_ok(
    $$SELECT public.search_catalog_v1('"Night Signals"'::jsonb, '2.5'::jsonb)$$, '22023', NULL,
    'A fractional JSON limit is rejected'
);

SET LOCAL ROLE authenticated;
SELECT is(
    public.search_catalog_v1('"Écho 夜"'::jsonb) #>> '{artists,0,display_name}',
    'Écho 夜', 'The authenticated role also has search access'
);

RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
