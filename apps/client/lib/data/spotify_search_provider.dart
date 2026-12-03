import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/search_results.dart';
import 'search_proxy.dart';
import 'search_repository.dart';

class SpotifySearchProvider implements SearchProvider {
  SpotifySearchProvider(
    this._client, {
    required String clientId,
    required String clientSecret,
    DateTime Function()? now,
    this.timeout = const Duration(seconds: 10),
  }) : _clientId = clientId.trim(),
       _clientSecret = clientSecret.trim(),
       _now = now ?? DateTime.now;

  final http.Client _client;
  final String _clientId;
  final String _clientSecret;
  final DateTime Function() _now;
  final Duration timeout;
  _Token? _token;
  Future<_Token>? _renewal;
  SearchFailure? _throttle;

  @override
  Future<List<SearchCandidate>> fetch(String query) async {
    if (_clientId.isEmpty || _clientSecret.isEmpty) {
      throw const SearchFailure(SearchFailureKind.configuration);
    }

    final uri = Uri.https('api.spotify.com', '/v1/search', {
      'q': query,
      'type': 'album,artist,track',
      'market': 'US',
      'limit': '10',
      'offset': '0',
    });
    var token = await _accessToken();
    var response = await _search(uri, token);
    if (response.statusCode == 401) {
      if (identical(_token, token)) _token = null;
      token = await _accessToken();
      response = await _search(uri, token);
      if (response.statusCode == 401 && identical(_token, token)) {
        _token = null;
      }
    }
    return _decodeCandidates(_responseObject(response));
  }

  Future<_Token> _accessToken() {
    _checkThrottle();
    final token = _token;
    if (token != null && _now().isBefore(token.renewAt)) {
      return Future.value(token);
    }
    return _renewal ??= _requestToken().whenComplete(() => _renewal = null);
  }

  Future<_Token> _requestToken() async {
    final basicCredentials = base64Encode(
      utf8.encode('$_clientId:$_clientSecret'),
    );
    final response = await _send(
      'POST',
      Uri.https('accounts.spotify.com', '/api/token'),
      {
        'Authorization': 'Basic $basicCredentials',
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body: 'grant_type=client_credentials',
    );
    if (response.statusCode == 400) {
      throw const SearchFailure(SearchFailureKind.configuration);
    }
    final data = _responseObject(response);
    final value = _nonBlank(data['access_token']);
    final seconds = data['expires_in'];
    if (value == null || seconds is! int || seconds <= 0) {
      throw const SearchFailure(SearchFailureKind.response);
    }
    // Reserve a margin while allowing short-lived test or provider tokens.
    final margin = seconds < 300 ? seconds ~/ 10 : 30;
    return _token = _Token(
      value,
      _now().add(Duration(seconds: seconds - margin)),
    );
  }

  Future<http.Response> _search(Uri uri, _Token token) {
    _checkThrottle();
    return _send('GET', uri, {'Authorization': 'Bearer ${token.value}'});
  }

  Future<http.Response> _send(
    String method,
    Uri uri,
    Map<String, String> headers, {
    String? body,
  }) async {
    final abort = Completer<void>();
    final request =
        http.AbortableRequest(method, uri, abortTrigger: abort.future)
          ..followRedirects = false
          ..headers.addAll(headers);
    if (body != null) request.body = body;
    try {
      return await _client
          .send(request)
          .then(http.Response.fromStream)
          .timeout(
            timeout,
            onTimeout: () {
              abort.complete();
              throw const SearchFailure(SearchFailureKind.timeout);
            },
          );
    } on http.ClientException {
      throw const SearchFailure(SearchFailureKind.network);
    }
  }

  void _checkThrottle() {
    final throttle = _throttle;
    if (throttle == null) return;
    final retryAt = throttle.retryAt;
    if (retryAt == null || _now().isBefore(retryAt)) throw throttle;
    _throttle = null;
  }

  Map<String, Object?> _responseObject(http.Response response) {
    switch (response.statusCode) {
      case 200:
        final data = _jsonObject(response);
        if (data != null) return data;
        throw const SearchFailure(SearchFailureKind.response);
      case 401:
      case 403:
        throw const SearchFailure(SearchFailureKind.access);
      case 429:
        final data = _jsonObject(response);
        final reason = data?['reason'] ?? _object(data?['error'])?['reason'];
        if (_throttle?.kind == SearchFailureKind.quotaExceeded ||
            reason == 'QUOTA_EXCEEDED') {
          throw _throttle = const SearchFailure(
            SearchFailureKind.quotaExceeded,
          );
        }
        final retryAfter = response.headers.entries
            .where((header) => header.key.toLowerCase() == 'retry-after')
            .firstOrNull
            ?.value;
        final seconds = int.tryParse(retryAfter ?? '');
        var retryAt = _now().add(
          Duration(seconds: seconds == null || seconds < 0 ? 30 : seconds),
        );
        final previous = _throttle?.retryAt;
        if (previous != null && previous.isAfter(retryAt)) retryAt = previous;
        throw _throttle = SearchFailure(
          SearchFailureKind.rateLimited,
          retryAt: retryAt,
        );
      case >= 500 && < 600:
        throw const SearchFailure(SearchFailureKind.unavailable);
      default:
        throw const SearchFailure(SearchFailureKind.response);
    }
  }
}

class _Token {
  const _Token(this.value, this.renewAt);

  final String value;
  final DateTime renewAt;
}

Map<String, Object?>? _object(Object? value) =>
    value is Map<String, Object?> ? value : null;

Map<String, Object?>? _jsonObject(http.Response response) {
  try {
    return _object(jsonDecode(utf8.decode(response.bodyBytes)));
  } on FormatException {
    return null;
  }
}

String? _nonBlank(Object? value) =>
    value is String && value.trim().isNotEmpty ? value : null;

List<SearchCandidate> _decodeCandidates(Map<String, Object?> data) {
  final candidates = <SearchCandidate>[];
  var suppliedRows = 0;
  for (final (key, kind, path) in const [
    ('artists', SearchKind.artist, 'artist'),
    ('albums', SearchKind.album, 'album'),
    ('tracks', SearchKind.song, 'track'),
  ]) {
    final items = _object(data[key])?['items'];
    if (items is! List<Object?>) {
      throw const SearchFailure(SearchFailureKind.response);
    }
    suppliedRows += items.length;
    for (final (position, item) in items.indexed) {
      final hit = _decodeHit(_object(item), kind, path);
      if (hit != null) candidates.add((hit: hit, position: position));
    }
  }
  if (candidates.isEmpty && suppliedRows > 0) {
    throw const SearchFailure(SearchFailureKind.response);
  }
  return candidates;
}

SearchHit? _decodeHit(
  Map<String, Object?>? item,
  SearchKind kind,
  String path,
) {
  final id = _nonBlank(item?['id']);
  final name = _nonBlank(item?['name']);
  if (item == null ||
      id == null ||
      id != id.trim() ||
      id == '.' ||
      id == '..' ||
      name == null) {
    return null;
  }
  final artists = item['artists'];
  final releaseMetadata = kind == SearchKind.song
      ? _object(item['album'])
      : item;
  return SearchHit(
    source: SearchSource.spotify,
    kind: kind,
    id: id,
    displayName: name,
    subtype: kind == SearchKind.album
        ? switch (item['album_type']) {
            'single' => 'Single',
            'compilation' => 'Compilation',
            'ep' => 'EP',
            _ => 'Album',
          }
        : null,
    artistCredits: kind != SearchKind.artist && artists is List<Object?>
        ? artists
              .map((artist) => _nonBlank(_object(artist)?['name']))
              .whereType<String>()
        : const [],
    entityUri: Uri(
      scheme: 'https',
      host: 'open.spotify.com',
      pathSegments: [path, id],
    ),
    artworkUri: _thumbnail(releaseMetadata?['images']),
    releaseYear: kind == SearchKind.artist
        ? null
        : _parseReleaseYear(releaseMetadata?['release_date']),
  );
}

final _spotifyReleaseDatePattern = RegExp(r'^(\d{4})(?:-\d{2}(?:-\d{2})?)?$');

int? _parseReleaseYear(Object? releaseDate) {
  if (releaseDate is! String) return null;
  final match = _spotifyReleaseDatePattern.firstMatch(releaseDate);
  if (match == null) return null;
  final year = int.parse(match[1]!);
  return year == 0 ? null : year;
}

Uri? _thumbnail(Object? images) {
  if (images is! List<Object?>) return null;
  Uri? thumbnail;
  var bestDistance = double.infinity;
  for (final image in images) {
    final data = _object(image);
    final url = _nonBlank(data?['url']);
    final uri = url == null ? null : Uri.tryParse(url);
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host.isEmpty ||
        uri.userInfo.isNotEmpty) {
      continue;
    }
    final width = data?['width'];
    final distance = width is int && width > 0
        ? width >= 132
              ? (width - 132).toDouble()
              : 10000.0 - width
        : double.infinity;
    if (thumbnail == null || distance < bestDistance) {
      thumbnail = uri;
      bestDistance = distance;
    }
  }
  return thumbnail;
}
