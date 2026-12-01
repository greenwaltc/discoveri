const searchResultLimit = 15;

enum SearchKind {
  song('recording'),
  album('release-group'),
  artist('artist');

  const SearchKind(this.musicBrainzPath);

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
    this.artworkReleaseGroupMbid,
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
  final String? artworkReleaseGroupMbid;

  Uri? get artworkUri {
    final group = switch (kind) {
      SearchKind.album => mbid,
      SearchKind.song => artworkReleaseGroupMbid,
      SearchKind.artist => null,
    };
    if (group != null && group.length == 36 && _uuid.hasMatch(group)) {
      return Uri.https(
        'coverartarchive.org',
        '/release-group/$group/front-250',
      );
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
