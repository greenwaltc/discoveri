const searchResultLimit = 15;

enum SearchKind { song, album, artist }

enum SearchSource {
  spotify('Spotify'),
  appleMusic('Apple Music'),
  musicBrainz('MusicBrainz');

  const SearchSource(this.label);

  final String label;
}

typedef SearchIdentity = (SearchSource, SearchKind, String);

class SearchHit {
  SearchHit({
    required this.source,
    required this.kind,
    required this.id,
    required this.displayName,
    required this.entityUri,
    this.subtype,
    this.releaseYear,
    Iterable<String> writerNames = const [],
    Iterable<String> artistCredits = const [],
    this.artworkUri,
  }) : artistCredits = List.unmodifiable(artistCredits),
       writerNames = List.unmodifiable(writerNames);

  final SearchSource source;
  final SearchKind kind;
  final String id;
  final String displayName;
  final String? subtype;
  final int? releaseYear;

  /// Explicit songwriting or composition credits for the work.
  final List<String> writerNames;
  final List<String> artistCredits;
  final Uri entityUri;
  final Uri? artworkUri;

  SearchIdentity get identity => (source, kind, id);

  String? get artistCredit =>
      artistCredits.isEmpty ? null : artistCredits.join(', ');
}
