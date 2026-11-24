import 'package:material_ui/material_ui.dart';

import '../../data/search_repository.dart';
import '../../models/search_results.dart';
import 'search_controller.dart';

class SearchPage extends StatefulWidget {
  const SearchPage({required this.repository, required this.openLink, super.key});

  final Future<bool> Function(Uri) openLink;
  final SearchRepository? repository;

  @override
  State<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends State<SearchPage> {
  final _query = TextEditingController();
  final _searchFocus = FocusNode();
  final _scroll = ScrollController();
  late final _layout = Listenable.merge([_query, _searchFocus]);
  late final _search = CatalogSearchController(widget.repository);

  bool get _compact => _searchFocus.hasFocus || _query.text.isNotEmpty;

  @override
  void dispose() {
    _search.dispose();
    _query.dispose();
    _searchFocus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _clearQuery() {
    _query.clear();
    _updateQuery('');
  }

  void _updateQuery(String text) {
    _search.edit(text);
    if (text.isEmpty) {
      _searchFocus.unfocus();
      // Restore the intro from the top even if the results were scrolled.
      if (_scroll.hasClients) _scroll.jumpTo(0);
    }
  }

  Future<void> _openResult(SearchHit hit) async {
    try {
      if (await widget.openLink(hit.musicBrainzUri)) return;
    } on Exception {
      // The platform may refuse or be unable to open the link.
    }
    if (!mounted) return;
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(const SnackBar(content: Text('Couldn’t open MusicBrainz.')));
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final transition = MediaQuery.disableAnimationsOf(context)
        ? Duration.zero
        : const Duration(milliseconds: 240);

    return Scaffold(
      backgroundColor: colors.surface,
      body: ListenableBuilder(
        listenable: _layout,
        builder: (context, child) => AnimatedContainer(
          duration: transition,
          decoration: BoxDecoration(
            color: colors.surface,
            gradient: _compact
                ? null
                : const RadialGradient(
                    center: Alignment(0.95, -0.85),
                    radius: 1.05,
                    colors: [Color(0xFF292F1E), Color(0xFF141712)],
                  ),
          ),
          child: child,
        ),
        child: SafeArea(
          child: LayoutBuilder(
            builder: (context, viewport) {
              final wide = viewport.maxWidth >= 600;
              return Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 624),
                  child: Padding(
                    padding: EdgeInsets.symmetric(horizontal: wide ? 40 : 24),
                    child: CustomScrollView(
                      controller: _scroll,
                      keyboardDismissBehavior:
                          ScrollViewKeyboardDismissBehavior.onDrag,
                      slivers: [
                        SliverToBoxAdapter(
                          child: ListenableBuilder(
                            listenable: _layout,
                            builder: (context, intro) {
                              final compact = _compact;
                              return TweenAnimationBuilder<double>(
                                tween: Tween(end: compact ? 0 : 1),
                                duration: transition,
                                curve: Curves.easeInOutCubic,
                                child: intro,
                                builder: (context, fraction, child) => ClipRect(
                                  child: Align(
                                    alignment: Alignment.topCenter,
                                    heightFactor: fraction,
                                    child: ExcludeSemantics(
                                      excluding: compact,
                                      child: Opacity(
                                        opacity: fraction,
                                        child: child,
                                      ),
                                    ),
                                  ),
                                ),
                              );
                            },
                            child: _Intro(
                              wide: wide,
                              narrow: viewport.maxWidth < 360,
                            ),
                          ),
                        ),
                        PinnedHeaderSliver(
                          child: ListenableBuilder(
                            listenable: _layout,
                            builder: (context, child) => ColoredBox(
                              color: _compact
                                  ? colors.surface
                                  : Colors.transparent,
                              child: child,
                            ),
                            child: Padding(
                              padding: const EdgeInsets.only(
                                top: 12,
                                bottom: 12,
                              ),
                              child: _buildSearchField(theme),
                            ),
                          ),
                        ),
                        ListenableBuilder(
                          listenable: _search,
                          builder: (context, _) => _buildResults(),
                        ),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ),
      ),
    );
  }

  Widget _buildSearchField(ThemeData theme) {
    final colors = theme.colorScheme;
    final shape = BorderRadius.circular(20);
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: _query,
      builder: (context, value, child) => TextField(
        controller: _query,
        focusNode: _searchFocus,
        onChanged: _updateQuery,
        textInputAction: TextInputAction.search,
        style: theme.textTheme.bodyLarge,
        decoration: InputDecoration(
          labelText: 'Song, album, or artist',
          labelStyle: TextStyle(color: colors.onSurfaceVariant),
          floatingLabelStyle: TextStyle(color: colors.primary),
          filled: true,
          fillColor: colors.surfaceContainer,
          prefixIcon: const Icon(Icons.search_rounded),
          prefixIconColor: colors.primary,
          prefixIconConstraints: const BoxConstraints(minWidth: 54),
          suffixIcon: value.text.isEmpty
              ? null
              : IconButton(
                  tooltip: 'Clear search',
                  onPressed: _clearQuery,
                  icon: const Icon(Icons.close_rounded),
                ),
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 16,
            vertical: 20,
          ),
          border: OutlineInputBorder(borderRadius: shape),
          enabledBorder: OutlineInputBorder(
            borderRadius: shape,
            borderSide: BorderSide(color: colors.outline),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: shape,
            borderSide: BorderSide(color: colors.primary, width: 2),
          ),
        ),
      ),
    );
  }

  Widget _buildResults() {
    final results = _search.results;
    if (results != null && !results.isEmpty) {
      return SliverPadding(
        padding: const EdgeInsets.only(bottom: 24),
        sliver: SliverList.list(
          children: [
            for (final kind in SearchKind.values)
              for (final hit in results[kind])
                _ResultTile(hit: hit, onOpen: () => _openResult(hit)),
          ],
        ),
      );
    }

    final message = switch (_search.phase) {
      SearchPhase.idle => null,
      SearchPhase.loading => 'Searching…',
      SearchPhase.complete => 'No matches. Try another search.',
      SearchPhase.failed => 'Couldn’t load results.',
      SearchPhase.tooLong => 'Use ${CatalogSearchController.maxQueryLength} characters or fewer.',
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
                  if (_search.phase == SearchPhase.failed)
                    TextButton(
                      onPressed: _search.retry,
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
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Material(
        color: colors.surfaceContainer,
        borderRadius: BorderRadius.circular(14),
        clipBehavior: Clip.antiAlias,
        child: ListTile(
          leading: Icon(icon, color: colors.primary),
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

class _Intro extends StatelessWidget {
  const _Intro({required this.wide, required this.narrow});

  final bool wide;
  final bool narrow;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Padding(
      padding: const EdgeInsets.only(top: 24, bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              ExcludeSemantics(
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: colors.primary,
                    borderRadius: BorderRadius.circular(11),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(8),
                    child: Icon(
                      Icons.graphic_eq_rounded,
                      color: colors.onPrimary,
                      size: 20,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Flexible(
                child: Text(
                  'Discoveri',
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                    letterSpacing: -0.6,
                  ),
                ),
              ),
            ],
          ),
          SizedBox(height: wide ? 104 : (narrow ? 32 : 56)),
          Semantics(
            header: true,
            child: Text(
              'Find your\nmusic.',
              style: theme.textTheme.displayLarge?.copyWith(
                fontSize: wide ? 76 : (narrow ? 42 : 54),
                height: 0.99,
                letterSpacing: -2.8,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
