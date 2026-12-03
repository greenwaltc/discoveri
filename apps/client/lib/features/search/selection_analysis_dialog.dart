import 'package:material_ui/material_ui.dart';

import '../../data/selection_inference_service.dart';
import '../../models/search_results.dart';

/// Analyzes the selection snapshot captured when this dialog opens.
class SelectionAnalysisDialog extends StatefulWidget {
  const SelectionAnalysisDialog({
    required this.selectionInferenceService,
    required this.selectionSnapshot,
    super.key,
  });

  final SelectionInferenceService selectionInferenceService;
  final List<SearchHit> selectionSnapshot;

  @override
  State<SelectionAnalysisDialog> createState() =>
      _SelectionAnalysisDialogState();
}

class _SelectionAnalysisDialogState extends State<SelectionAnalysisDialog> {
  String _direction = '';
  String? _recommendations;
  String? _error;
  bool _loading = false;

  Future<void> _getRecommendations() async {
    if (_loading) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final result = await widget.selectionInferenceService.analyzeSelection(
        widget.selectionSnapshot,
        direction: _direction,
      );
      if (mounted) setState(() => _recommendations = result);
    } on Exception catch (error) {
      if (mounted) {
        setState(() {
          _error = error is SelectionInferenceException
              ? error.message
              : 'Couldn’t get recommendations. Try again.';
        });
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !_loading,
      child: AlertDialog(
        title: const Text('Music recommendations'),
        scrollable: true,
        content: switch ((_loading, _recommendations, _error)) {
          (true, _, _) => const LinearProgressIndicator(
            semanticsLabel: 'Finding recommendations',
          ),
          (_, final String text, _) => SelectableText(text),
          (_, _, final String message) => Semantics(
            liveRegion: true,
            child: Text(message),
          ),
          _ => TextField(
            decoration: const InputDecoration(
              labelText: 'Musical direction (optional)',
              hintText: 'e.g. intimate vocals',
            ),
            maxLength: 240,
            onChanged: (value) => _direction = value,
          ),
        },
        actions: [
          TextButton(
            onPressed: _loading ? null : () => Navigator.of(context).pop(),
            child: const Text('Close'),
          ),
          if (!_loading && _recommendations == null)
            FilledButton(
              onPressed: _getRecommendations,
              child: Text(_error != null ? 'Try again' : 'Get recommendations'),
            ),
        ],
      ),
    );
  }
}
