import 'package:discoveri/data/search_proxy.dart';
import 'package:discoveri/data/text_search_ranker.dart';
import 'package:discoveri/models/search_results.dart';
import 'package:flutter_test/flutter_test.dart';

SearchCandidate hit(
  String id,
  String name, {
  SearchKind kind = SearchKind.song,
  SearchSource source = SearchSource.spotify,
  int position = 0,
  List<String> credits = const [],
}) => (
  position: position,
  hit: SearchHit(
    source: source,
    kind: kind,
    id: id,
    displayName: name,
    artistCredits: credits,
    entityUri: Uri.https('example.test', '/$id'),
  ),
);

Iterable<String> rank(String query, List<SearchCandidate> candidates) =>
    const TextSearchRanker()
        .rank(query, candidates.reversed.toList())
        .map((hit) => hit.id);

void main() {
  test(
    'ranks exact artist, artist article variant, titles, prefixes and tails',
    () {
      expect(
        rank('Beyonce', [
          hit('a', 'Beyonce Edition', kind: SearchKind.album),
          hit('b', 'Other', credits: ['Beyoncé Ensemble']),
          hit('c', 'Beyonce'),
          hit('d', 'The Beyoncé', kind: SearchKind.artist),
          hit('e', 'Beyonce\u0301', kind: SearchKind.artist, position: 9),
          hit('f', '別の名前'),
        ]),
        ['e', 'd', 'c', 'a', 'b', 'f'],
      );
      expect(rank('夜の', [hit('a', '夜'), hit('b', '夜の歌')]), ['b', 'a']);
      expect(rank('!!', [hit('a', 'Unknown'), hit('b', '!!')]), ['b', 'a']);
      expect(rank('Be', [hit('a', 'Maybe'), hit('b', 'Bé an Artist')]), [
        'b',
        'a',
      ]);
    },
  );

  test(
    'recognizes combined credits in either order and counts repeated terms',
    () {
      for (final query in [
        'Jeff Buckley Hallelujah',
        'Hallelujah Jeff Buckley',
      ]) {
        expect(
          rank(query, [
            hit('a', 'Hallelujah', credits: ['Leonard Cohen']),
            hit('b', 'An archive of Jeff Buckley Hallelujah'),
            hit(
              'z',
              'Hallelujah',
              credits: ['Jeff Buckley', 'Other'],
              position: 9,
            ),
          ]),
          ['z', 'b', 'a'],
        );
      }
      expect(
        rank('night night', [
          hit('a', 'A night', credits: ['Echo']),
          hit('z', 'A night session', credits: ['Night']),
        ]),
        ['z', 'a'],
      );
      expect(
        rank('echo night sig', [
          hit('a', 'Night Signal', credits: ['Other']),
          hit('z', 'Night Signals', credits: ['Echo']),
        ]),
        ['z', 'a'],
      );
    },
  );

  test('prefers title phrase and proximity and sorts typo similarity', () {
    expect(
      rank('night signals', [
        hit('a', 'At Night Far from the City Signals'),
        hit('b', 'A Night Sky Signals'),
        hit('z', 'A Night Signals Session'),
      ]),
      ['z', 'b', 'a'],
    );
    expect(
      rank('radiohed', [
        hit('a', 'Radioha', position: 10),
        hit('z', 'Radiohead'),
        hit('tail', 'Else', position: 9),
      ]),
      ['z', 'a', 'tail'],
    );
    expect(
      rank('depech', [hit('z', 'The Depeche'), hit('a', 'Depèche archive')]),
      ['a', 'z'],
    );
  });

  test(
    'breaks cross-kind text ties by bucket position and then stable identity',
    () {
      expect(
        rank('no overlap', [
          hit('song', 'Something else', position: 1),
          hit('artist', 'Unknown', kind: SearchKind.artist),
          hit('album', 'Other', position: 1, kind: SearchKind.album),
        ]),
        ['artist', 'album', 'song'],
      );
    },
  );

  test('proxy uses injected provider and ranker, ranks before limit and deduplicates', () async {
    final candidates = [
      for (var i = 0; i < 15; i++) hit('id$i', 'Other $i', position: i),
      hit('shared', 'Late duplicate', position: 9),
      hit('shared', 'Earlier duplicate', position: 3),
      hit('shared', 'Same ID on Apple Music', source: SearchSource.appleMusic),
      hit('shared', 'Same ID on an album', kind: SearchKind.album),
      hit('winner', 'Exact match', position: 10),
    ];
    final result = await SearchProxy(
      _Provider(candidates),
      _ReverseRanker(),
    ).search('Exact match');
    expect(result.map((hit) => hit.displayName).take(4), [
      'Exact match',
      'Same ID on an album',
      'Same ID on Apple Music',
      'Earlier duplicate',
    ]);
    expect(result, hasLength(15));
    expect(() => result.clear(), throwsUnsupportedError);
    final ranked = await SearchProxy(
      _Provider(candidates),
      const TextSearchRanker(),
    ).search('Exact match');
    expect(ranked.first.id, 'winner');
  });
}

class _Provider implements SearchProvider {
  _Provider(this.candidates);
  final List<SearchCandidate> candidates;
  @override
  Future<List<SearchCandidate>> fetch(String query) async => candidates;
}

class _ReverseRanker implements SearchRanker {
  @override
  List<SearchHit> rank(String query, List<SearchCandidate> candidates) =>
      candidates.reversed.map((candidate) => candidate.hit).toList();
}
