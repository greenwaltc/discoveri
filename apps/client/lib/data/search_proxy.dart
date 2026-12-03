import '../models/search_results.dart';
import 'search_repository.dart';

typedef SearchCandidate = ({SearchHit hit, int position});

abstract interface class SearchProvider {
  Future<List<SearchCandidate>> fetch(String query);
}

abstract interface class SearchRanker {
  /// Orders the candidates without mutating the input or dropping hits.
  List<SearchHit> rank(String query, List<SearchCandidate> candidates);
}

typedef SearchLog = void Function(
  String severity,
  String message,
  Map<String, Object> attributes,
);

class SearchProxy implements SearchRepository {
  const SearchProxy(this.provider, this.ranker, {this.log});

  final SearchProvider provider;
  final SearchRanker ranker;
  final SearchLog? log;

  @override
  Future<List<SearchHit>> search(String query) async {
    final elapsed = Stopwatch()..start();
    try {
      final unique = <SearchIdentity, SearchCandidate>{};
      for (final candidate in await provider.fetch(query)) {
        final identity = candidate.hit.identity;
        final previous = unique[identity];
        if (previous == null || candidate.position < previous.position) {
          unique[identity] = candidate;
        }
      }
      final hits = List<SearchHit>.unmodifiable(
        ranker
            .rank(query, List.unmodifiable(unique.values))
            .take(searchResultLimit),
      );
      log?.call('INFO', 'Search completed', {
        'outcome': 'success',
        'duration_ms': elapsed.elapsedMilliseconds,
        'result_count': hits.length,
      });
      return hits;
    } on Exception catch (error) {
      log?.call('ERROR', 'Search failed', {
        'outcome': 'failure',
        'duration_ms': elapsed.elapsedMilliseconds,
        'error.type': error is SearchFailure ? error.kind.name : 'unexpected',
      });
      rethrow;
    }
  }
}
