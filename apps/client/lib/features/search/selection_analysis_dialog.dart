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
  late Future<String> _analysisRequest;

  @override
  void initState() {
    super.initState();
    _analysisRequest = widget.selectionInferenceService.analyzeSelection(
      widget.selectionSnapshot,
    );
  }

  void _retryAnalysis() {
    setState(() {
      _analysisRequest = widget.selectionInferenceService.analyzeSelection(
        widget.selectionSnapshot,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<String>(
      future: _analysisRequest,
      builder: (context, snapshot) {
        final isAnalyzing = snapshot.connectionState == ConnectionState.waiting;
        final error = snapshot.error;
        return PopScope(
          canPop: !isAnalyzing,
          child: AlertDialog(
            title: const Text('Analyze selection'),
            scrollable: true,
            content: switch (snapshot) {
              _ when isAnalyzing => const LinearProgressIndicator(
                semanticsLabel: 'Analyzing selection',
              ),
              AsyncSnapshot(data: final String analysisText) => SelectableText(
                analysisText,
              ),
              _ => Semantics(
                liveRegion: true,
                child: Text(
                  error is SelectionInferenceException
                      ? error.message
                      : 'Couldn’t analyze the selection. Try again.',
                ),
              ),
            },
            actions: [
              TextButton(
                onPressed: isAnalyzing
                    ? null
                    : () => Navigator.of(context).pop(),
                child: const Text('Close'),
              ),
              if (!isAnalyzing && snapshot.hasError)
                FilledButton(
                  onPressed: _retryAnalysis,
                  child: const Text('Try again'),
                ),
            ],
          ),
        );
      },
    );
  }
}
