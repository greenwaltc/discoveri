import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/search_results.dart';
import 'search_repository.dart';

typedef SearchLog = void Function(
  String severity,
  String message,
  Map<String, Object> attributes,
);

/// Reads a ranked list from the local or hosted MusicBrainz catalog.
class SupabaseSearchRepository implements SearchRepository {
  SupabaseSearchRepository({
    required this._client,
    required Uri? baseUrl,
    required this._publishableKey,
    this.timeout = const Duration(seconds: 10),
    this.log,
  }) : _endpoint = baseUrl?.resolve('/rest/v1/rpc/search_catalog_v2');

  final Duration timeout;
  final SearchLog? log;
  final http.Client _client;
  final Uri? _endpoint;
  final String? _publishableKey;

  @override
  Future<List<SearchHit>> search(String query) async {
    final elapsed = Stopwatch()..start();
    try {
      final hits = await _request(query);
      log?.call('INFO', 'Search completed', {
        'outcome': 'success',
        'duration_ms': elapsed.elapsedMilliseconds,
        'result_count': hits.length,
      });
      return hits;
    } on SearchFailure catch (failure) {
      log?.call('WARN', 'Search failed', {
        'outcome': 'failure',
        'duration_ms': elapsed.elapsedMilliseconds,
        'error.type': failure.kind.name,
      });
      rethrow;
    }
  }

  Future<List<SearchHit>> _request(String query) async {
    final endpoint = _endpoint;
    final key = _publishableKey;
    if (endpoint == null || key == null) {
      throw const SearchFailure(SearchFailureKind.configuration);
    }

    final request = http.Request('POST', endpoint)
      ..followRedirects = false
      ..headers.addAll({
        'apikey': key,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      })
      ..body = jsonEncode({
        'query_text': query,
        'result_limit': searchResultLimit,
      });
    try {
      final response = await _client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(timeout);
      if (response.statusCode != 200) {
        throw SearchFailure(switch (response.statusCode) {
          401 || 403 => SearchFailureKind.access,
          429 => SearchFailureKind.rateLimited,
          404 || >= 500 => SearchFailureKind.unavailable,
          _ => SearchFailureKind.response,
        });
      }
      final Object? payload = jsonDecode(utf8.decode(response.bodyBytes));
      if (payload case {'results': final List<Object?> rows}
          when rows.length <= searchResultLimit) {
        final hits = List<SearchHit>.unmodifiable(rows.map(_decodeHit));
        if (hits.map((hit) => hit.identity).toSet().length != hits.length) {
          throw const FormatException('Repeated search identity');
        }
        return hits;
      }
      throw const FormatException('Invalid ranked search response');
    } on TimeoutException {
      throw const SearchFailure(SearchFailureKind.timeout);
    } on http.ClientException {
      throw const SearchFailure(SearchFailureKind.network);
    } on FormatException {
      throw const SearchFailure(SearchFailureKind.response);
    }
  }

  static final _mbid = RegExp(
    r'^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$',
  );

  SearchHit _decodeHit(Object? row) {
    if (row
        case {
          'type': final String type,
          'mbid': final String mbid,
          'display_name': final String name,
          'subtype': final String subtype,
          'artist_credit': final String? credit,
        }
        when _mbid.hasMatch(mbid) &&
            name.trim().isNotEmpty &&
            subtype.trim().isNotEmpty) {
      final (kind, path) = switch (type) {
        'song' => (SearchKind.song, 'recording'),
        'album' => (SearchKind.album, 'release-group'),
        'artist' => (SearchKind.artist, 'artist'),
        _ => throw const FormatException('Invalid result type'),
      };
      if (kind == SearchKind.artist
          ? credit != null
          : credit?.trim().isNotEmpty != true) {
        throw const FormatException('Invalid performer credit');
      }
      return SearchHit(
        source: SearchSource.musicBrainz,
        kind: kind,
        id: mbid,
        displayName: name,
        subtype: subtype,
        entityUri: Uri.https('musicbrainz.org', '/$path/$mbid'),
        artistCredits: [?credit],
        artworkUri: _artwork(kind, mbid, row),
      );
    }
    throw const FormatException('Invalid ranked search result');
  }

  Uri? _artwork(SearchKind kind, String id, Map<Object?, Object?> row) {
    if (kind == SearchKind.album) {
      return Uri.https('coverartarchive.org', '/release-group/$id/front-250');
    }
    if (kind == SearchKind.song) {
      if (row['artwork_release_group_mbid'] case final String group
          when _mbid.hasMatch(group)) {
        return Uri.https(
          'coverartarchive.org',
          '/release-group/$group/front-250',
        );
      }
      if (row['artwork_release_mbid'] case final String release
          when _mbid.hasMatch(release)) {
        return Uri.https('coverartarchive.org', '/release/$release/front-250');
      }
    }
    return null;
  }
}
