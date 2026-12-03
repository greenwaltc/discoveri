import 'dart:async';
import 'dart:convert';

import 'package:discoveri/data/search_proxy.dart';
import 'package:discoveri/data/search_repository.dart';
import 'package:discoveri/data/spotify_search_provider.dart';
import 'package:discoveri/data/text_search_ranker.dart';
import 'package:discoveri/models/search_results.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const empty =
    '{"artists":{"items":[]},"tracks":{"items":[]},"albums":{"items":[]}}';

http.Response token(String value) =>
    http.Response('{"access_token":"$value","expires_in":100}', 200);

SpotifySearchProvider provider(
  http.Client client, {
  DateTime Function()? now,
  Duration timeout = const Duration(seconds: 2),
}) => SpotifySearchProvider(
  client,
  clientId: 'test-id',
  clientSecret: 'test-secret',
  now: now,
  timeout: timeout,
);

TypeMatcher<SearchFailure> failure(SearchFailureKind kind) =>
    isA<SearchFailure>().having((error) => error.kind, 'kind', kind);

void main() {
  test('encodes the direct request and normalizes all buckets, credits, artwork and links', () async {
    final client = MockClient((request) async {
      if (request.url.host == 'accounts.spotify.com') {
        expect(request.url, Uri.https('accounts.spotify.com', '/api/token'));
        expect(request.method, 'POST');
        expect(
          request.headers['authorization'],
          'Basic ${base64Encode(utf8.encode('test-id:test-secret'))}',
        );
        expect(
          request.headers['content-type'],
          startsWith('application/x-www-form-urlencoded'),
        );
        expect(request.body, 'grant_type=client_credentials');
        return token('one');
      }
      expect(request.method, 'GET');
      expect(request.url.host, 'api.spotify.com');
      expect(request.url.path, '/v1/search');
      expect(request.url.queryParameters, {
        'q': 'Bé & ? 夜',
        'market': 'US',
        'type': 'album,artist,track',
        'offset': '0',
        'limit': '10',
      });
      expect(request.headers['authorization'], 'Bearer one');
      return http.Response.bytes(
        utf8.encode('''
        {"artists":{"items":[null,{"id":"artist1","name":"Bé 夜","images":[{"url":"http://example.test/a"}]}]},
         "albums":{"items":[{"id":"album1","name":"Album","album_type":"compilation","release_date":"1999"}]},
         "tracks":{"items":[{"id":"track1","name":"Title","artists":[{"name":"Bé 夜"}, {"name":"Peer"}],
                   "album":{"release_date":"2001-05-01","images":[{"url":"https://example.test/large","width":640},{"url":"https://example.test/small","width":160}]}}]}}
      '''),
        200,
      );
    });
    final result = await provider(client).fetch('Bé & ? 夜');
    expect(result.map((row) => row.hit.kind), [
      SearchKind.artist,
      SearchKind.album,
      SearchKind.song,
    ]);
    expect(result.first.position, 1);
    expect(result.first.hit.displayName, 'Bé 夜');
    expect(result.first.hit.artworkUri, isNull);
    expect(result.first.hit.releaseYear, isNull);
    expect(result.first.hit.entityUri.path, '/artist/artist1');
    expect(result[1].hit.subtype, 'Compilation');
    expect(result[1].hit.artistCredit, isNull);
    expect(result[1].hit.releaseYear, 1999);
    expect(result[1].hit.entityUri.path, '/album/album1');
    expect(result.last.hit.artistCredits, ['Bé 夜', 'Peer']);
    expect(result.last.hit.writerNames, isEmpty);
    expect(result.last.hit.releaseYear, 2001);
    expect(result.last.hit.artworkUri, Uri.https('example.test', '/small'));
    expect(
      result.last.hit.entityUri,
      Uri.https('open.spotify.com', '/track/track1'),
    );
  });

  test(
    'shares a renewal, reuses the token and refreshes at the expiry margin',
    () async {
      var now = DateTime.utc(2026);
      var exchanges = 0;
      final client = MockClient((request) async {
        if (request.method == 'POST') return token('token-${++exchanges}');
        expect(request.headers['authorization'], 'Bearer token-$exchanges');
        return http.Response(empty, 200);
      });
      final search = provider(client, now: () => now);
      await Future.wait([search.fetch('one'), search.fetch('two')]);
      now = now.add(const Duration(seconds: 89));
      expect(await search.fetch('three'), isEmpty);
      expect(exchanges, 1);
      now = now.add(const Duration(seconds: 1));
      await search.fetch('four');
      expect(exchanges, 2);
    },
  );

  test('renews on 401 and bounds replay', () async {
    var exchanges = 0;
    var searches = 0;
    final client = MockClient((request) async {
      if (request.method == 'POST') return token('token-${++exchanges}');
      expect(request.headers['authorization'], 'Bearer token-$exchanges');
      searches++;
      return http.Response('', 401);
    });
    await expectLater(
      provider(client).fetch('test'),
      throwsA(failure(SearchFailureKind.access)),
    );
    expect(exchanges, 2);
    expect(searches, 2);
  });

  test(
    'holds later queries during cooldown and distinguishes exhausted quota',
    () async {
      var now = DateTime.utc(2026);
      var searches = 0;
      final client = MockClient((request) async {
        if (request.method == 'POST') return token('one');
        return ++searches == 1
            ? http.Response('', 429, headers: {'Retry-After': '12'})
            : http.Response('{"reason":"QUOTA_EXCEEDED"}', 429);
      });
      final search = provider(client, now: () => now);
      final until = now.add(const Duration(seconds: 12));
      await expectLater(
        search.fetch('test'),
        throwsA(
          failure(SearchFailureKind.rateLimited)
              .having((error) => error.retryAt, 'retryAt', until),
        ),
      );
      await expectLater(
        search.fetch('another'),
        throwsA(failure(SearchFailureKind.rateLimited)),
      );
      expect(searches, 1);
      now = until;
      await expectLater(
        search.fetch('another'),
        throwsA(failure(SearchFailureKind.quotaExceeded)),
      );
      now = now.add(const Duration(days: 1));
      await expectLater(
        search.fetch('another'),
        throwsA(failure(SearchFailureKind.quotaExceeded)),
      );
      expect(searches, 2);
    },
  );

  test('distinguishes empty results from rejected response shapes and times out', () async {
    final responses = [
      empty,
      '{}',
      'not-json',
      '{"artists":{"items":[{}]},"tracks":{"items":[]},"albums":{"items":[]}}',
    ].iterator;
    final search = provider(
      MockClient((request) async {
        if (request.method == 'POST') return token('one');
        responses.moveNext();
        return http.Response(responses.current, 200);
      }),
    );
    expect(await search.fetch('test'), isEmpty);
    for (var i = 0; i < 3; i++) {
      await expectLater(
        search.fetch('test'),
        throwsA(failure(SearchFailureKind.response)),
      );
    }

    final stalled = Completer<http.Response>();
    final slow = provider(
      MockClient((_) => stalled.future),
      timeout: Duration.zero,
    );
    await expectLater(
      slow.fetch('test'),
      throwsA(failure(SearchFailureKind.timeout)),
    );
    stalled.complete(token('late'));
  });

  test(
    'logs one sanitized failure and recovers after a failed token renewal',
    () async {
      var exchanges = 0;
      final client = MockClient((request) async {
        if (request.method == 'POST') {
          if (++exchanges == 1) {
            throw http.ClientException('test-secret private-query');
          }
          return token('one');
        }
        return http.Response(empty, 200);
      });
      final events = <String>[];
      final proxy = SearchProxy(
        provider(client),
        const TextSearchRanker(),
        log: (severity, message, attributes) =>
            events.add(jsonEncode([severity, message, attributes])),
      );
      await expectLater(
        proxy.search('private-query'),
        throwsA(failure(SearchFailureKind.network)),
      );
      expect(await proxy.search('private-query'), isEmpty);
      expect(events, hasLength(2));
      expect(events.first, contains('"error.type":"network"'));
      expect(events.last, contains('"outcome":"success"'));
      expect(events.join(), isNot(contains('private-query')));
      expect(events.join(), isNot(contains('test-secret')));
    },
  );

  test('missing credentials fail without sending a request', () async {
    final search = SpotifySearchProvider(
      MockClient((_) async => throw StateError('unexpected request')),
      clientId: 'test-id',
      clientSecret: ' ',
    );
    await expectLater(
      search.fetch('test'),
      throwsA(failure(SearchFailureKind.configuration)),
    );
  });
}
