import '../models/search_results.dart';

abstract interface class SearchRepository {
  Future<List<SearchHit>> search(String query);
}

enum SearchFailureKind {
  configuration,
  access,
  network,
  timeout,
  unavailable,
  rateLimited,
  quotaExceeded,
  response,
}

class SearchFailure implements Exception {
  const SearchFailure(this.kind, {this.retryAt});

  final SearchFailureKind kind;
  final DateTime? retryAt;
}
