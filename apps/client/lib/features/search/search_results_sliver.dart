import 'package:material_ui/material_ui.dart';

import '../../models/search_results.dart';
import 'search_controller.dart';

class SearchResultsSliver extends StatelessWidget {
  const SearchResultsSliver({
    required this.controller,
    required this.onOpen,
    super.key,
  });

  final CatalogSearchController controller;
  final ValueChanged<SearchHit> onOpen;

  @override
  Widget build(BuildContext context) {
    final results = controller.results;
    if (results != null && !results.isEmpty) {
      return SliverPadding(
        padding: const EdgeInsets.only(bottom: 24),
        sliver: SliverList.list(
          children: [
            for (final kind in SearchKind.values)
              for (final hit in results[kind])
                _ResultTile(hit: hit, onOpen: () => onOpen(hit)),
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

class _ResultTile extends StatelessWidget {
  const _ResultTile({required this.hit, required this.onOpen});

  final SearchHit hit;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final subtitle = switch (hit.kind) {
      SearchKind.song => 'Song · ${hit.artistCredit}',
      SearchKind.album => '${hit.subtype} · ${hit.artistCredit}',
      SearchKind.artist =>
        hit.subtype == 'Unknown' ? 'Artist' : 'Artist · ${hit.subtype}',
    };
    final icon = switch (hit.kind) {
      SearchKind.song => Icons.music_note_rounded,
      SearchKind.album => Icons.album_outlined,
      SearchKind.artist => Icons.person_outline_rounded,
    };
    final artwork = hit.artworkUri;
    final placeholder = Icon(icon, color: colors.primary);
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Material(
        color: colors.surfaceContainer,
        borderRadius: BorderRadius.circular(14),
        clipBehavior: Clip.antiAlias,
        child: ListTile(
          leading: SizedBox.square(
            dimension: 44,
            child: artwork == null
                ? placeholder
                : Image.network(
                    artwork.toString(),
                    fit: BoxFit.cover,
                    excludeFromSemantics: true,
                    webHtmlElementStrategy: WebHtmlElementStrategy.fallback,
                    frameBuilder: (_, child, frame, _) =>
                        frame == null ? placeholder : child,
                    errorBuilder: (_, _, _) => placeholder,
                  ),
          ),
          title: Text(hit.displayName),
          subtitle: Text(
            subtitle,
            style: TextStyle(color: colors.onSurfaceVariant),
          ),
          trailing: const Icon(Icons.arrow_outward_rounded, size: 16),
          onTap: onOpen,
        ),
      ),
    );
  }
}
