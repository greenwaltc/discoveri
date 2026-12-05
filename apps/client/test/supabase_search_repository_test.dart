import 'dart:convert';

import 'package:discoveri/data/search_repository.dart';
import 'package:discoveri/data/supabase_search_repository.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  const hit = {
    'type': 'song',
    'mbid': '10000000-0000-4000-8000-000000000001',
    'display_name': 'Studio Anchor',
    'subtype': 'Recording',
    'artist_credit': 'A feat. B',
  };

  test(
    'optional artwork and performer credit use resolved catalog fields',
    () async {
      final client = MockClient(
        (request) async => http.Response(
          jsonEncode({
            'results': [
              {...hit, 'artwork_release_mbid': 'invalid'},
            ],
          }),
          200,
        ),
      );
      addTearDown(client.close);
      final search = SupabaseSearchRepository(
        client: client,
        baseUrl: Uri.https('discoveri.example'),
        publishableKey: 'sb_publishable_test',
      );
      final result = (await search.search('Bridge Live')).single;
      expect(result.artistCredit, 'A feat. B');
      expect(result.artworkUri, isNull);
      expect(result.entityUri.path, '/recording/${hit['mbid']}');
    },
  );

  test(
    'invalid payloads and service errors produce typed, sanitized failures',
    () async {
      final responses = [
        http.Response(
          jsonEncode({
            'results': [hit, hit],
          }),
          200,
        ),
        http.Response('{"results":[{}]}', 200),
        http.Response('{"error":"dummy-credential"}', 503),
        http.Response('{"results":[]}', 200),
      ];
      final logs = <Map<String, Object>>[];
      final client = MockClient((request) async => responses.removeAt(0));
      addTearDown(client.close);
      final search = SupabaseSearchRepository(
        client: client,
        baseUrl: Uri.https('discoveri.example'),
        publishableKey: 'sb_publishable_dummy-credential',
        log: (_, _, attributes) => logs.add(attributes),
      );
      for (final kind in [
        SearchFailureKind.response,
        SearchFailureKind.response,
        SearchFailureKind.unavailable,
      ]) {
        await expectLater(
          search.search('private query'),
          throwsA(
            isA<SearchFailure>().having(
              (failure) => failure.kind,
              'kind',
              kind,
            ),
          ),
        );
      }
      expect(await search.search('private query'), isEmpty);
      expect(logs.map((event) => event['outcome']), [
        'failure',
        'failure',
        'failure',
        'success',
      ]);
      expect(logs.toString(), isNot(contains('dummy-credential')));
      expect(logs.toString(), isNot(contains('private query')));
    },
  );
}
