import 'package:material_ui/material_ui.dart';

import '../../data/selection_inference_repository.dart';
import 'search_hit_tile.dart';
import 'selection_controller.dart';
import 'selection_inference_dialog.dart';

/// Reviews the same selection that the search results edit.
class SelectionSheet extends StatelessWidget {
  const SelectionSheet({
    required this.selection,
    this.inferenceRepository,
    super.key,
  });

  final SelectionController selection;
  final SelectionInferenceRepository? inferenceRepository;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
        child: ListenableBuilder(
          listenable: selection,
          builder: (context, _) {
            final items = selection.items;
            return Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Semantics(
                        header: true,
                        child: Text(
                          'Selected (${items.length})',
                          style: theme.textTheme.titleLarge?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: 'Close selection',
                      onPressed: () => Navigator.of(context).pop(),
                      icon: const Icon(Icons.close_rounded),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Flexible(
                  child: ListView.builder(
                    primary: false,
                    shrinkWrap: true,
                    itemCount: items.isEmpty ? 1 : items.length,
                    itemBuilder: (context, index) {
                      if (items.isEmpty) {
                        return Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: Text(
                            'Add songs, albums, or artists from search results.',
                            style: TextStyle(
                              color: theme.colorScheme.onSurfaceVariant,
                            ),
                          ),
                        );
                      }
                      final hit = items[index];
                      return SearchHitTile(
                        hit: hit,
                        action: IconButton(
                          tooltip:
                              'Remove ${hit.selectionLabel} from selection',
                          onPressed: () => selection.remove(hit),
                          icon: const Icon(Icons.remove_circle_outline_rounded),
                        ),
                      );
                    },
                  ),
                ),
                if (items.isNotEmpty)
                  Align(
                    alignment: AlignmentDirectional.centerEnd,
                    child: TextButton(
                      onPressed: selection.clear,
                      child: const Text('Remove all'),
                    ),
                  ),
                if (inferenceRepository
                    case final SelectionInferenceRepository repository
                    when items.isNotEmpty)
                  FilledButton(
                    onPressed: items.length > inferenceSelectionLimit
                        ? null
                        : () => showDialog<void>(
                            context: context,
                            barrierDismissible: false,
                            builder: (_) => SelectionInferenceDialog(
                              repository: repository,
                              items: items,
                            ),
                          ),
                    child: Text(
                      items.length > inferenceSelectionLimit
                          ? 'Select up to $inferenceSelectionLimit items to analyze'
                          : 'Analyze selection',
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    );
  }
}
