import '../models/search_results.dart';
import 'search_repository.dart';

/// Supplies deterministic examples for exercising the UI without a search service.
class MockSearchRepository implements SearchRepository {
  const MockSearchRepository();

  static final _hits = [
    _example(
      SearchKind.artist,
      '8538e728-ca0b-4321-b7e5-cff6565dd4c0',
      'Depeche Mode',
      subtype: 'Group',
    ),
    _example(
      SearchKind.artist,
      'a74b1b7f-71a5-4011-9441-d0b5e4122711',
      'Radiohead',
      subtype: 'Group',
    ),
    _example(
      SearchKind.album,
      '71f1482e-e63f-3b2c-811b-939f62708f2a',
      'Violator',
      credit: 'Depeche Mode',
    ),
    _example(
      SearchKind.album,
      'e75c0549-ad55-39e3-8025-c72c5d4a3c5d',
      'Kid A',
      credit: 'Radiohead',
    ),
    _example(
      SearchKind.song,
      '695d0c34-e5da-4f0a-b27c-67ae9ae0e8f4',
      'Personal Jesus',
      credit: 'Depeche Mode',
      artworkGroup: '71f1482e-e63f-3b2c-811b-939f62708f2a',
    ),
    _example(
      SearchKind.song,
      '60bd9d53-01ff-4562-8058-eb44b3940317',
      'Everything in Its Right Place',
      credit: 'Radiohead',
      artworkGroup: 'e75c0549-ad55-39e3-8025-c72c5d4a3c5d',
    ),
  ];

  static SearchHit _example(
    SearchKind kind,
    String id,
    String name, {
    String? subtype,
    String? credit,
    String? artworkGroup,
  }) {
    final path = switch (kind) {
      SearchKind.song => 'recording',
      SearchKind.album => 'release-group',
      SearchKind.artist => 'artist',
    };
    final group = kind == SearchKind.album ? id : artworkGroup;
    return SearchHit(
      source: SearchSource.musicBrainz,
      kind: kind,
      id: id,
      displayName: name,
      subtype: subtype,
      artistCredits: [?credit],
      entityUri: Uri.https('musicbrainz.org', '/$path/$id'),
      artworkUri: group == null
          ? null
          : Uri.https('coverartarchive.org', '/release-group/$group/front-250'),
    );
  }

  @override
  Future<List<SearchHit>> search(String query) async {
    final terms = query.toLowerCase().trim().split(RegExp(r'\s+'));
    if (terms.first.isEmpty) return const [];
    return List.unmodifiable(
      _hits
          .where((hit) {
            final text = '${hit.displayName} ${hit.artistCredit ?? ''}'
                .toLowerCase();
            return terms.every(text.contains);
          })
          .take(searchResultLimit),
    );
  }
}
