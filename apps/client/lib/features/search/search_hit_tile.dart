import 'package:material_ui/material_ui.dart';

import '../../models/search_results.dart';

extension SearchHitPresentation on SearchHit {
  String get typeLabel => switch (kind) {
    SearchKind.song => 'Song',
    SearchKind.album => subtype,
    SearchKind.artist => 'Artist',
  };

  String get selectionLabel => '$displayName ($typeLabel)';
}

class SearchHitTile extends StatelessWidget {
  const SearchHitTile({
    required this.hit,
    required this.action,
    this.onOpen,
    super.key,
  });

  final SearchHit hit;
  final Widget action;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final subtitle = switch (hit.kind) {
      SearchKind.song ||
      SearchKind.album => '${hit.typeLabel} · ${hit.artistCredit}',
      SearchKind.artist =>
        hit.subtype == 'Unknown'
            ? hit.typeLabel
            : '${hit.typeLabel} · ${hit.subtype}',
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
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (onOpen != null)
                Icon(
                  Icons.arrow_outward_rounded,
                  size: 16,
                  color: colors.onSurfaceVariant,
                ),
              action,
            ],
          ),
          onTap: onOpen,
        ),
      ),
    );
  }
}
