import '../models/search_results.dart';

abstract interface class SearchRepository {
  Future<List<SearchHit>> search(String query);
}
