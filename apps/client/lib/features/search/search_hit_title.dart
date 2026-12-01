import 'package:material_ui/material_ui.dart';

/// Keeps source version words legible when a recording title needs two-line clipping.
class SearchHitTitle extends StatelessWidget {
  const SearchHitTitle({
    required this.title,
    required this.isRecording,
    super.key,
  });

  static final _versionWord = RegExp(r'\b(live|remix)\b', caseSensitive: false);
  static final _versionContext = RegExp(
    r'\([^)]*\)|\[[^\]]*\]|\s+(?:live(?:\s*$|\s+(?:at|from|in|on)\b.*$)|remix\s*$)',
    caseSensitive: false,
  );

  final String title;
  final bool isRecording;

  Text _text(String visible) => Text(
    visible,
    maxLines: 2,
    overflow: TextOverflow.ellipsis,
    semanticsLabel: visible == title ? null : title,
  );

  @override
  Widget build(BuildContext context) {
    if (!isRecording || !_versionWord.hasMatch(title)) {
      return _text(title);
    }
    final qualifiers = <String, String>{};
    final base = title.replaceAllMapped(_versionContext, (context) {
      final text = context.group(0)!;
      final matches = _versionWord.allMatches(text);
      for (final match in matches) {
        final word = match.group(0)!;
        qualifiers.putIfAbsent(word.toLowerCase(), () => word);
      }
      return matches.isEmpty ? text : '';
    });
    if (qualifiers.isEmpty) return _text(title);
    return LayoutBuilder(
      builder: (context, constraints) {
        final painter = TextPainter(
          maxLines: 2,
          ellipsis: '…',
          textDirection: Directionality.of(context),
          textScaler: MediaQuery.textScalerOf(context),
          locale: Localizations.maybeLocaleOf(context),
          textWidthBasis: DefaultTextStyle.of(context).textWidthBasis,
          textHeightBehavior: DefaultTextStyle.of(context).textHeightBehavior,
        );
        final style = DefaultTextStyle.of(context).style;

        bool fits(String value) {
          painter.text = TextSpan(text: value, style: style);
          painter.layout(maxWidth: constraints.maxWidth);
          return !painter.didExceedMaxLines;
        }

        try {
          if (fits(title)) return _text(title);

          final words = qualifiers.values.join(' ');
          final suffix = fits('… ($words)') ? '… ($words)' : '… $words';
          if (!fits(suffix)) return _text(title);

          final titleCharacters = base.trim().characters.toList();
          var lower = 0;
          var upper = titleCharacters.length;
          while (lower < upper) {
            final middle = (lower + upper + 1) ~/ 2;
            if (fits(
              '${titleCharacters.take(middle).join().trimRight()}$suffix',
            )) {
              lower = middle;
            } else {
              upper = middle - 1;
            }
          }
          return _text(
            '${titleCharacters.take(lower).join().trimRight()}$suffix',
          );
        } finally {
          painter.dispose();
        }
      },
    );
  }
}
