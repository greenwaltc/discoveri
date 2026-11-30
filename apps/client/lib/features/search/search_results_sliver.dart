import 'package:material_ui/material_ui.dart';

import '../../models/search_results.dart';
import 'search_controller.dart';
import 'search_hit_tile.dart';
import 'selection_controller.dart';

class SearchResultsSliver extends StatelessWidget {
  const SearchResultsSliver({
    required this.controller,
    required this.onOpen,
    required this.selection,
    super.key,
  });

  final CatalogSearchController controller;
  final ValueChanged<SearchHit> onOpen;
  final SelectionController selection;

  @override
  Widget build(BuildContext context) {
    final results = controller.results;
    if (results != null && results.isNotEmpty) {
      return SliverPadding(
        padding: const EdgeInsets.only(bottom: 24),
        sliver: SliverList.list(
          children: [
            for (final hit in results)
              SearchHitTile(
                hit: hit,
                onOpen: () => onOpen(hit),
                action: _SelectionToggle(hit: hit, selection: selection),
              ),
          ],
        ),
      );
    }

    final message = switch (controller.phase) {
      SearchPhase.idle => null,
      SearchPhase.loading => 'Searching…',
      SearchPhase.complete => 'No matches. Try another search.',
      SearchPhase.failed => 'Couldn’t load results.',
      SearchPhase.tooLong =>
        'Use ${CatalogSearchController.maxQueryLength} characters or fewer.',
      SearchPhase.unavailable => 'Search is unavailable.',
    };
    return SliverToBoxAdapter(
      child: message == null
          ? const SizedBox.shrink()
          : Padding(
              padding: const EdgeInsets.fromLTRB(4, 12, 4, 24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(liveRegion: true, child: Text(message)),
                  if (controller.phase == SearchPhase.failed)
                    TextButton(
                      onPressed: controller.retry,
                      child: const Text('Retry'),
                    ),
                ],
              ),
            ),
    );
  }
}

class _SelectionToggle extends StatelessWidget {
  const _SelectionToggle({required this.hit, required this.selection});

  final SearchHit hit;
  final SelectionController selection;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    return ListenableBuilder(
      listenable: selection,
      builder: (context, _) {
        final selected = selection.contains(hit);
        return IconButton(
          isSelected: selected,
          tooltip: selected
              ? 'Remove ${hit.selectionLabel} from selection'
              : 'Add ${hit.selectionLabel} to selection',
          color: selected ? colors.primary : colors.onSurfaceVariant,
          onPressed: () => selection.toggle(hit),
          icon: const Icon(Icons.add_circle_outline_rounded),
          selectedIcon: const Icon(Icons.check_circle_rounded),
        );
      },
    );
  }
}
