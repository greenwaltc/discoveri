import '../models/search_results.dart';

const maxSelectionInferenceItems = 20;

abstract interface class SelectionInferenceService {
  Future<String> analyzeSelection(
    List<SearchHit> selectedHits, {
    String? direction,
  });
}

class SelectionInferenceException implements Exception {
  const SelectionInferenceException(this.message);

  final String message;
}
