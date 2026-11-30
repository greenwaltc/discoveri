import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/search_results.dart';
import 'search_repository.dart';

/// Runs the read-only search RPC with the public project key.
class SupabaseSearchRepository implements SearchRepository {
  SupabaseSearchRepository({
    required this._client,
    this.timeout = const Duration(seconds: 10),
    required Uri baseUrl,
    required this._publishableKey,
  }) : _endpoint = baseUrl.resolve('/rest/v1/rpc/search_catalog_v1');

  final Duration timeout;
  final http.Client _client;
  final Uri _endpoint;
  final String _publishableKey;

  @override
  Future<List<SearchHit>> search(String query) async {
    final request = http.Request('POST', _endpoint)
      ..followRedirects = false
      ..headers.addAll({
        'apikey': _publishableKey,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      })
      ..body = jsonEncode({
        'query_text': query,
        'result_limit': searchResultLimit,
      });

    final response = await _client
        .send(request)
        .then(http.Response.fromStream)
        .timeout(timeout);
    if (response.statusCode != 200) {
      throw http.ClientException(
        'Search returned HTTP ${response.statusCode}.',
      );
    }
    final Object? payload = jsonDecode(utf8.decode(response.bodyBytes));
    if (payload case {'results': final List<Object?> rows}
        when rows.length <= searchResultLimit) {
      return List.unmodifiable(rows.map(_decodeHit));
    }
    throw const FormatException('Expected a bounded array of ranked results.');
  }

  SearchHit _decodeHit(Object? row) {
    if (row case {
      'type': final String type,
      'mbid': final String mbid,
      'display_name': final String name,
      'subtype': final String subtype,
      'artist_credit': final String? credit,
    }) {
      return SearchHit(
        kind: switch (type) {
          'song' => SearchKind.song,
          'album' => SearchKind.album,
          'artist' => SearchKind.artist,
          _ => throw FormatException('Unknown search result type: $type'),
        },
        mbid: mbid,
        displayName: name,
        subtype: subtype,
        artistCredit: credit,
        artworkReleaseMbid: switch (row['artwork_release_mbid']) {
          final String id => id,
          _ => null,
        },
        artworkReleaseGroupMbid: switch (row['artwork_release_group_mbid']) {
          final String id => id,
          _ => null,
        },
      );
    }
    throw const FormatException('Invalid ranked search result.');
  }
}
