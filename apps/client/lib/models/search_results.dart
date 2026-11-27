const searchResultsPerGroup = 5;

enum SearchKind {
  song('songs', 'recording'),
  album('albums', 'release-group'),
  artist('artists', 'artist');

  const SearchKind(this.key, this.musicBrainzPath);

  final String key;
  final String musicBrainzPath;
}

class SearchHit {
  SearchHit({
    required this.kind,
    required this.mbid,
    required this.displayName,
    required this.subtype,
    required this.artistCredit,
    this.artworkReleaseMbid,
  }) {
    if (!_uuid.hasMatch(mbid) ||
        mbid.length != 36 ||
        displayName.trim().isEmpty ||
        subtype.trim().isEmpty ||
        !_validSubtype ||
        (kind == SearchKind.artist
            ? artistCredit != null
            : artistCredit == null || artistCredit!.trim().isEmpty)) {
      throw const FormatException('Invalid search result.');
    }
  }

  static final _uuid = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  );

  final SearchKind kind;
  final String mbid;
  final String displayName;
  final String subtype;
  final String? artistCredit;

  final String? artworkReleaseMbid;

  Uri? get artworkUri {
    if (kind == SearchKind.album) {
      return Uri.https('coverartarchive.org', '/release-group/$mbid/front-250');
    }
    final release = artworkReleaseMbid;
    if (kind == SearchKind.song && release != null && _uuid.hasMatch(release)) {
      return Uri.https('coverartarchive.org', '/release/$release/front-250');
    }
    return null;
  }

  bool get _validSubtype => switch (kind) {
    SearchKind.song => subtype == 'Recording',
    SearchKind.album => subtype == 'Album' || subtype == 'EP',
    SearchKind.artist => true,
  };

  Uri get musicBrainzUri =>
      Uri.https('musicbrainz.org', '/${kind.musicBrainzPath}/$mbid');
}

class SearchGroups {
  SearchGroups(Map<SearchKind, List<SearchHit>> hits)
    : _hits = Map.unmodifiable({
        for (final entry in hits.entries)
          entry.key: List<SearchHit>.unmodifiable(
            entry.value.take(searchResultsPerGroup),
          ),
      });

  final Map<SearchKind, List<SearchHit>> _hits;

  List<SearchHit> operator [](SearchKind kind) => _hits[kind] ?? const [];
  bool get isEmpty => _hits.values.every((hits) => hits.isEmpty);
}
