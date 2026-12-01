import '../models/search_results.dart';
import 'search_repository.dart';

/// Supplies deterministic examples for exercising the UI without a search service.
class MockSearchRepository implements SearchRepository {
  const MockSearchRepository();

  static final _hits = [
    SearchHit(
      kind: SearchKind.artist,
      mbid: '8538e728-ca0b-4321-b7e5-cff6565dd4c0',
      displayName: 'Depeche Mode',
      subtype: 'Group',
      artistCredit: null,
    ),
    SearchHit(
      kind: SearchKind.artist,
      mbid: 'a74b1b7f-71a5-4011-9441-d0b5e4122711',
      displayName: 'Radiohead',
      subtype: 'Group',
      artistCredit: null,
    ),
    SearchHit(
      kind: SearchKind.album,
      mbid: '71f1482e-e63f-3b2c-811b-939f62708f2a',
      displayName: 'Violator',
      subtype: 'Album',
      artistCredit: 'Depeche Mode',
    ),
    SearchHit(
      kind: SearchKind.album,
      mbid: 'e75c0549-ad55-39e3-8025-c72c5d4a3c5d',
      displayName: 'Kid A',
      subtype: 'Album',
      artistCredit: 'Radiohead',
    ),
    SearchHit(
      kind: SearchKind.song,
      mbid: '695d0c34-e5da-4f0a-b27c-67ae9ae0e8f4',
      displayName: 'Personal Jesus',
      subtype: 'Recording',
      artistCredit: 'Depeche Mode',
      artworkReleaseGroupMbid: '71f1482e-e63f-3b2c-811b-939f62708f2a',
    ),
    SearchHit(
      kind: SearchKind.song,
      mbid: '60bd9d53-01ff-4562-8058-eb44b3940317',
      displayName: 'Everything in Its Right Place',
      subtype: 'Recording',
      artistCredit: 'Radiohead',
      artworkReleaseGroupMbid: 'e75c0549-ad55-39e3-8025-c72c5d4a3c5d',
    ),
  ];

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
