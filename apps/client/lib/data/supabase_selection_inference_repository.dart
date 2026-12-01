import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/search_results.dart';
import 'selection_inference_repository.dart';

class SupabaseSelectionInferenceRepository
    implements SelectionInferenceRepository {
  SupabaseSelectionInferenceRepository({
    required this._client,
    required Uri baseUrl,
    required this._publishableKey,
  }) : _endpoint = baseUrl.resolve('/functions/v1/selection-inference-v1');

  final http.Client _client;
  final String _publishableKey;
  final Uri _endpoint;

  @override
  Future<String> infer(List<SearchHit> selection) async {
    if (selection.isEmpty || selection.length > inferenceSelectionLimit) {
      throw const SelectionInferenceException(
        'Select between 1 and $inferenceSelectionLimit items.',
      );
    }
    final request = http.Request('POST', _endpoint)
      ..followRedirects = false
      ..headers.addAll({
        'apikey': _publishableKey,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      })
      ..body = jsonEncode({
        'selection': [
          for (final hit in selection)
            {
              'type': hit.kind.name,
              'mbid': hit.mbid,
              'display_name': _truncate(hit.displayName, 240),
              'subtype': _truncate(hit.subtype, 80),
              'artist_credit': switch (hit.artistCredit) {
                final String credit => _truncate(credit, 240),
                null => null,
              },
            },
        ],
      });
    final response = await _client
        .send(request)
        .then(http.Response.fromStream)
        .timeout(const Duration(seconds: 35));
    if (response.statusCode != 200) {
      throw SelectionInferenceException(switch (response.statusCode) {
        404 || 503 => 'Selection inference is unavailable in this environment.',
        429 => 'Selection inference is busy. Try again in a moment.',
        _ => 'Couldn’t analyze the selection. Try again.',
      });
    }
    final Object? data = jsonDecode(utf8.decode(response.bodyBytes));
    if (data case {'summary': final String summary}
        when summary.trim().isNotEmpty && summary.length <= 4000) {
      return summary;
    }
    throw const FormatException('Invalid selection inference response.');
  }

  String _truncate(String text, int limit) =>
      String.fromCharCodes(text.trim().runes.take(limit));
}
