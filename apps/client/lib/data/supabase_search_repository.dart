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
  Future<SearchGroups> search(String query) async {
    final request = http.Request('POST', _endpoint)
      ..followRedirects = false
      ..headers.addAll({
        'apikey': _publishableKey,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      })
      ..body = jsonEncode({
        'query_text': query,
        'per_type_limit': searchResultsPerGroup,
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
    if (payload is! Map<String, Object?>) {
      throw const FormatException('Expected grouped search results.');
    }
    return SearchGroups({
      for (final kind in SearchKind.values)
        kind: _decodeGroup(kind, payload[kind.key]),
    });
  }

  List<SearchHit> _decodeGroup(SearchKind kind, Object? group) {
    if (group is! List<Object?>) {
      throw FormatException('Expected a search results array for ${kind.key}.');
    }

    return [
      for (final row in group)
        switch (row) {
          {
            'mbid': final String mbid,
            'display_name': final String name,
            'subtype': final String subtype,
            'artist_credit': final String? credit,
          } =>
            SearchHit(
              kind: kind,
              mbid: mbid,
              displayName: name,
              subtype: subtype,
              artistCredit: credit,
              artworkReleaseMbid: switch (row['artwork_release_mbid']) {
                final String id => id,
                _ => null,
              },
            ),
          _ => throw FormatException('Invalid search result for ${kind.key}.'),
        },
    ];
  }
}
