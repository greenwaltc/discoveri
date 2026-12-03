import 'package:material_ui/material_ui.dart';

import '../../data/search_repository.dart';
import '../../data/selection_inference_service.dart';
import '../../models/search_results.dart';
import 'search_controller.dart';
import 'search_results_sliver.dart';
import 'search_source_attribution.dart';
import 'selection_controller.dart';
import 'selection_sheet.dart';

class SearchPage extends StatefulWidget {
  const SearchPage({
    required this.repository,
    required this.openLink,
    this.selectionInferenceService,
    super.key,
  });

  final Future<bool> Function(Uri) openLink;
  final SearchRepository repository;
  final SelectionInferenceService? selectionInferenceService;

  @override
  State<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends State<SearchPage> {
  final _query = TextEditingController();
  final _searchFocus = FocusNode();
  final _scroll = ScrollController();
  late final _layout = Listenable.merge([_query, _searchFocus]);
  late final _search = CatalogSearchController(widget.repository);
  final _selection = SelectionController();
  late final _field = Listenable.merge([_query, _search]);

  bool get _compact => _searchFocus.hasFocus || _query.text.isNotEmpty;

  @override
  void dispose() {
    _search.dispose();
    _selection.dispose();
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
      if (await widget.openLink(hit.entityUri)) return;
    } on Exception {
      // The platform may refuse or be unable to open the link.
    }
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('Couldn’t open ${hit.source.label}.')),
    );
  }

  void _showSelection() {
    _searchFocus.unfocus();
    showModalBottomSheet<void>(
      context: context,
      backgroundColor: Theme.of(context).colorScheme.surface,
      constraints: BoxConstraints(
        maxWidth: 624,
        maxHeight: MediaQuery.sizeOf(context).height * 0.72,
      ),
      isScrollControlled: true,
      showDragHandle: true,
      useSafeArea: true,
      builder: (context) => SelectionSheet(
        selection: _selection,
        onOpen: _openResult,
        selectionInferenceService: widget.selectionInferenceService,
      ),
    );
  }

  Widget _buildSearchActions(ColorScheme colors) {
    return ListenableBuilder(
      listenable: _search,
      builder: (context, selectionButton) {
        final results = _search.results;
        if (results == null || results.isEmpty) {
          return Align(
            alignment: AlignmentDirectional.centerEnd,
            child: selectionButton,
          );
        }
        return OverflowBar(
          alignment: MainAxisAlignment.spaceBetween,
          overflowAlignment: OverflowBarAlignment.end,
          children: [
            SearchSourceAttribution(hits: results),
            selectionButton!,
          ],
        );
      },
      child: ListenableBuilder(
        listenable: _selection,
        builder: (context, _) => OutlinedButton.icon(
          onPressed: _showSelection,
          style: OutlinedButton.styleFrom(
            foregroundColor: _selection.count == 0
                ? colors.onSurfaceVariant
                : colors.primary,
            side: BorderSide(color: colors.outline),
          ),
          icon: const Icon(Icons.playlist_add_check_rounded, size: 20),
          label: Text('Selected (${_selection.count})'),
        ),
      ),
    );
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
                      scrollCacheExtent: const ScrollCacheExtent.pixels(0),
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
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  _buildSearchField(theme),
                                  const SizedBox(height: 4),
                                  _buildSearchActions(colors),
                                ],
                              ),
                            ),
                          ),
                        ),
                        ListenableBuilder(
                          listenable: _search,
                          builder: (context, _) => SearchResultsSliver(
                            controller: _search,
                            onOpen: _openResult,
                            selection: _selection,
                          ),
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
    const actionStyle = ButtonStyle(
      minimumSize: WidgetStatePropertyAll(Size.square(48)),
    );
    return ListenableBuilder(
      listenable: _field,
      builder: (context, child) => TextField(
        controller: _query,
        focusNode: _searchFocus,
        onChanged: _updateQuery,
        textInputAction: TextInputAction.search,
        onSubmitted: (_) => _search.submit(),
        style: theme.textTheme.bodyLarge,
        decoration: InputDecoration(
          labelText: 'Song, album, or artist',
          labelStyle: TextStyle(color: colors.onSurfaceVariant),
          floatingLabelStyle: TextStyle(color: colors.primary),
          filled: true,
          fillColor: colors.surfaceContainer,
          suffixIcon: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (_query.text.isNotEmpty)
                IconButton(
                  tooltip: 'Clear search',
                  style: actionStyle,
                  onPressed: _clearQuery,
                  icon: const Icon(Icons.close_rounded),
                ),
              IconButton(
                tooltip: 'Search',
                style: actionStyle,
                color: colors.primary,
                onPressed: _search.canSubmit ? _search.submit : null,
                icon: const Icon(Icons.search_rounded),
              ),
            ],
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
