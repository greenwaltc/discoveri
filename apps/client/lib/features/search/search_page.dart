import 'package:material_ui/material_ui.dart';

/// The first search screen accepts query text and keeps it available to edit.
class SearchPage extends StatefulWidget {
  const SearchPage({super.key});

  @override
  State<SearchPage> createState() => _SearchPageState();
}

class _SearchPageState extends State<SearchPage> {
  final _query = TextEditingController();
  final _searchFocus = FocusNode();

  @override
  void dispose() {
    _query.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  void _clearQuery() {
    _query.clear();
    _searchFocus.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;

    return Scaffold(
      backgroundColor: colors.surface,
      body: DecoratedBox(
        decoration: const BoxDecoration(
          gradient: RadialGradient(
            center: Alignment(0.95, -0.85),
            radius: 1.05,
            colors: [Color(0xFF292F1E), Color(0xFF141712)],
          ),
        ),
        child: SafeArea(
          child: LayoutBuilder(
            builder: (context, viewport) {
              final wide = viewport.maxWidth >= 600;
              return SingleChildScrollView(
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                padding: EdgeInsets.fromLTRB(
                  wide ? 40 : 24,
                  24,
                  wide ? 40 : 24,
                  32,
                ),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 544),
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
                        SizedBox(height: wide ? 104 : 56),
                        Semantics(
                          header: true,
                          child: Text(
                            'Find your\nmusic.',
                            style: theme.textTheme.displayLarge?.copyWith(
                              fontSize: wide ? 76 : 54,
                              height: 0.99,
                              letterSpacing: -2.8,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                        const SizedBox(height: 28),
                        _buildSearchField(theme),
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
        textInputAction: TextInputAction.search,
        style: theme.textTheme.bodyLarge,
        decoration: InputDecoration(
          labelText: 'Song, album, or artist',
          labelStyle: TextStyle(color: colors.onSurfaceVariant),
          floatingLabelStyle: TextStyle(color: colors.primary),
          filled: true,
          fillColor: const Color(0xFF20251C),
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
}
