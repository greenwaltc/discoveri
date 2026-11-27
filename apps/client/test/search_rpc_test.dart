import 'dart:convert';

import 'package:discoveri/data/supabase_search_repository.dart';
import 'package:discoveri/models/search_results.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  const albumId = 'da110000-1111-4111-8111-000000000003';
  const artistId = 'da110000-1111-4111-8111-000000000004';
  const payload = {
    'results': [
      {
        'type': 'artist',
        'mbid': artistId,
        'display_name': 'Écho 夜',
        'subtype': 'Group',
        'artist_credit': null,
      },
      {
        'type': 'song',
        'mbid': 'da110000-1111-4111-8111-000000000001',
        'display_name': 'Night Signals',
        'subtype': 'Recording',
        'artist_credit': 'Écho 夜',
        'artwork_release_mbid': 'da110000-1111-4111-8111-000000000002',
      },
      {
        'type': 'album',
        'mbid': albumId,
        'display_name': 'Night Signals',
        'subtype': 'EP',
        'artist_credit': 'Écho 夜',
        'extra_field': 'forward-compatible',
      },
    ],
  };

  SupabaseSearchRepository repository(MockClient client) {
    addTearDown(client.close);
    return SupabaseSearchRepository(
      client: client,
      baseUrl: Uri.parse('https://supabase.example'),
      publishableKey: 'sb_publishable_test',
    );
  }

  test('calls the v2 RPC and decodes ordered MusicBrainz hits', () async {
    final search = repository(
      MockClient((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/rest/v1/rpc/search_catalog_v2');
        expect(request.headers['apikey'], 'sb_publishable_test');
        expect(request.headers['authorization'], isNull);
        expect(jsonDecode(request.body), {
          'query_text': 'Écho 夜',
          'result_limit': 15,
        });
        return http.Response.bytes(utf8.encode(jsonEncode(payload)), 200);
      }),
    );
    final result = await search.search('Écho 夜');

    expect(result.map((hit) => hit.kind), [
      SearchKind.artist,
      SearchKind.song,
      SearchKind.album,
    ]);
    final song = result[1];
    expect(
      song.artworkUri?.path,
      '/release/da110000-1111-4111-8111-000000000002/front-250',
    );
    expect(song.musicBrainzUri.path, '/recording/${song.mbid}');
    expect(result[0].artworkUri, isNull);
    final album = result[2];
    expect(album.artistCredit, 'Écho 夜');
    expect(album.subtype, 'EP');
    expect(
      album.artworkUri.toString(),
      'https://coverartarchive.org/release-group/$albumId/front-250',
    );
    expect(
      album.musicBrainzUri.toString(),
      'https://musicbrainz.org/release-group/$albumId',
    );
    expect(result[0].musicBrainzUri.path, '/artist/$artistId');
  });

  test('a missing results array is a contract failure', () async {
    final search = repository(
      MockClient((_) async => http.Response('{"songs":[]}', 200)),
    );
    await expectLater(search.search('Night'), throwsFormatException);
  });

  test(
    'an RPC failure stays distinct from a successful empty result',
    () async {
      final search = repository(
        MockClient((_) async => http.Response('{}', 503)),
      );
      await expectLater(
        search.search('Night'),
        throwsA(isA<http.ClientException>()),
      );
    },
  );
}
