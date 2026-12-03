import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/search_results.dart';
import 'selection_inference_service.dart';

class SupabaseSelectionInferenceService implements SelectionInferenceService {
  SupabaseSelectionInferenceService({
    required this._httpClient,
    required Uri supabaseUrl,
    required this._supabasePublishableKey,
  }) : _inferenceEndpoint = supabaseUrl.resolve(
         '/functions/v1/selection-inference-v1',
       );

  final http.Client _httpClient;
  final String _supabasePublishableKey;
  final Uri _inferenceEndpoint;

  @override
  Future<String> analyzeSelection(
    List<SearchHit> selectedHits, {
    String? direction,
  }) async {
    if (selectedHits.isEmpty ||
        selectedHits.length > maxSelectionInferenceItems) {
      throw const SelectionInferenceException(
        'Select between 1 and $maxSelectionInferenceItems items.',
      );
    }
    final request = http.Request('POST', _inferenceEndpoint)
      ..followRedirects = false
      ..headers.addAll({
        'apikey': _supabasePublishableKey,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
      })
      ..body = jsonEncode({
        if (direction != null && direction.trim().isNotEmpty)
          'direction': direction.trim(),
        'selection': [
          for (final hit in selectedHits)
            {
              'type': hit.kind.name,
              'name': _truncateCodePoints(hit.displayName, 240),
              if (hit.artistCredit case final credit?
                  when credit.trim().isNotEmpty)
                'artist_credit': _truncateCodePoints(credit, 240),
              if (hit.subtype case final subtype?
                  when subtype.trim().isNotEmpty)
                'subtype': _truncateCodePoints(subtype, 240),
              if (hit.kind != SearchKind.artist && hit.writerNames.isNotEmpty)
                'authorship': _truncateCodePoints(
                  hit.writerNames.join(', '),
                  240,
                ),
              'year': ?hit.releaseYear,
            },
        ],
      });
    final response = await _httpClient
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
    final Object? responseJson = jsonDecode(utf8.decode(response.bodyBytes));
    if (responseJson case {'summary': final String analysisText}
        when analysisText.trim().isNotEmpty && analysisText.length <= 4000) {
      return analysisText;
    }
    throw const FormatException('Invalid selection inference response.');
  }

  String _truncateCodePoints(String text, int limit) =>
      String.fromCharCodes(text.trim().runes.take(limit));
}
