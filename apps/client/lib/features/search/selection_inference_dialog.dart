import 'package:material_ui/material_ui.dart';

import '../../data/selection_inference_repository.dart';
import '../../models/search_results.dart';

/// Analyzes the selection snapshot captured when this dialog opens.
class SelectionInferenceDialog extends StatefulWidget {
  const SelectionInferenceDialog({
    required this.repository,
    required this.items,
    super.key,
  });

  final SelectionInferenceRepository repository;
  final List<SearchHit> items;

  @override
  State<SelectionInferenceDialog> createState() =>
      _SelectionInferenceDialogState();
}

class _SelectionInferenceDialogState extends State<SelectionInferenceDialog> {
  late Future<String> _request;

  @override
  void initState() {
    super.initState();
    _request = widget.repository.infer(widget.items);
  }

  void _retry() {
    setState(() {
      _request = widget.repository.infer(widget.items);
    });
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<String>(
      future: _request,
      builder: (context, snapshot) {
        final pending = snapshot.connectionState == ConnectionState.waiting;
        final error = snapshot.error;
        return PopScope(
          canPop: !pending,
          child: AlertDialog(
            title: const Text('Analyze selection'),
            scrollable: true,
            content: switch (snapshot) {
              _ when pending => const LinearProgressIndicator(
                semanticsLabel: 'Analyzing selection',
              ),
              AsyncSnapshot(data: final String summary) => SelectableText(
                summary,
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
                onPressed: pending ? null : () => Navigator.of(context).pop(),
                child: const Text('Close'),
              ),
              if (!pending && snapshot.hasError)
                FilledButton(onPressed: _retry, child: const Text('Try again')),
            ],
          ),
        );
      },
    );
  }
}
