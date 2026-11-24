import '../models/search_results.dart';

abstract interface class SearchRepository {
  Future<SearchGroups> search(String query);
}
