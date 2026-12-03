import 'package:material_ui/material_ui.dart';

import '../../models/search_results.dart';

/// Attributes the sources visible in a result list or the selection sheet.
class SearchSourceAttribution extends StatelessWidget {
  const SearchSourceAttribution({required this.hits, super.key});

  final List<SearchHit> hits;

  @override
  Widget build(BuildContext context) => Wrap(
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      for (final source in hits.map((hit) => hit.source).toSet())
        Padding(
          padding: const EdgeInsets.all(10),
          child: source == SearchSource.spotify
              ? Image.asset(
                  'assets/spotify-wordmark-white.png',
                  width: 70,
                  semanticLabel: 'Spotify',
                )
              : Text(
                  source.label,
                  style: Theme.of(context).textTheme.labelSmall,
                ),
        ),
    ],
  );
}
