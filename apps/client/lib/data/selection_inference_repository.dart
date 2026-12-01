import '../models/search_results.dart';

const inferenceSelectionLimit = 20;

abstract interface class SelectionInferenceRepository {
  Future<String> infer(List<SearchHit> selection);
}

class SelectionInferenceException implements Exception {
  const SelectionInferenceException(this.message);

  final String message;
}
