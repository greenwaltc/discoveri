import 'package:unorm_dart/unorm_dart.dart' as unicode;

import '../models/search_results.dart';
import 'search_proxy.dart';

class TextSearchRanker implements SearchRanker {
  const TextSearchRanker();

  static final _latinDiacritics = RegExp(
    r'(\p{Script=Latin})\p{M}+',
    unicode: true,
  );
  static final _words = RegExp(
    r'[\p{L}\p{N}][\p{L}\p{N}\p{M}]*',
    unicode: true,
  );
  static final _finalFragment = RegExp(r'\s[\p{L}\p{N}]{3,}$', unicode: true);
  static final _lettersOrDigits = RegExp(r'^[\p{L}\p{N}]+$', unicode: true);

  @override
  List<SearchHit> rank(String query, List<SearchCandidate> candidates) {
    final normalized = _normalize(query);
    final terms = _tokenize(normalized);
    final length = query.runes.length;
    final scores = [
      for (final candidate in candidates)
        _score(normalized, terms, length, candidate),
    ]..sort();
    return [for (final score in scores) score.candidate.hit];
  }

  static String _normalize(String text) => unicode.nfc(
    unicode
        .nfd(text.toLowerCase())
        .replaceAllMapped(_latinDiacritics, (match) => match[1]!),
  );

  static List<String> _tokenize(String text) => [
    for (final match in _words.allMatches(text)) match[0]!,
  ];

  static _Score _score(
    String query,
    List<String> terms,
    int length,
    SearchCandidate candidate,
  ) {
    final hit = candidate.hit;
    final title = _normalize(hit.displayName);
    final creditNames = hit.artistCredits.map(_normalize).toList();
    final credits = [
      ...creditNames,
      if (creditNames.length > 1) creditNames.join(' '),
    ];
    final titleWords = _tokenize(title);
    final creditWords = _tokenize(creditNames.join(' '));
    final allWords = [...titleWords, ...creditWords];
    final direct = title == query;
    final artist = hit.kind == SearchKind.artist;
    final artistAlternate =
        artist &&
        query.isNotEmpty &&
        (query.startsWith('the ')
            ? title == query.substring(4)
            : title == 'the $query');
    final finalPrefix = terms.length >= 2 && _finalFragment.hasMatch(query);

    var tier = switch (true) {
      _ when query.isEmpty => 6,
      _ when direct || artistAlternate => 0,
      _ when title.startsWith(query) => 1,
      _ when credits.any((credit) => credit.startsWith(query)) => 2,
      _ when length >= 4 && _covers(allWords, terms, prefix: false) => 3,
      _ when finalPrefix && _covers(allWords, terms, prefix: true) => 4,
      _ => 6,
    };
    var similarity = 0.0;
    if (tier == 6 && length >= 4 && _lettersOrDigits.hasMatch(query)) {
      similarity = _bestSimilarity(query, allWords);
      if (similarity > 0.45) tier = 5;
    }

    final useWordEvidence = length >= 4 && tier <= 4 && terms.isNotEmpty;
    final prefix = tier == 4;
    final combined =
        useWordEvidence &&
        terms.length >= 2 &&
        _covers(allWords, terms, prefix: prefix) &&
        _contributes(titleWords, terms, prefix: prefix) &&
        _contributes(creditWords, terms, prefix: prefix);
    final span = useWordEvidence
        ? _titleSpan(titleWords, terms, prefix: prefix)
        : null;

    return _Score(
      candidate,
      tier,
      artist && tier == 0 ? (direct ? 0 : 1) : 2,
      combined ? 0 : 1,
      span ?? 0x7fffffff,
      tier == 5 ? similarity : 0,
    );
  }

  static bool _covers(
    Iterable<String> words,
    List<String> terms, {
    required bool prefix,
  }) {
    if (terms.isEmpty) return false;
    final remaining = words.toList();
    final exact = prefix ? terms.take(terms.length - 1) : terms;
    for (final term in exact) {
      if (!remaining.remove(term)) return false;
    }
    return !prefix || remaining.any((word) => word.startsWith(terms.last));
  }

  static bool _contributes(
    List<String> words,
    List<String> terms, {
    required bool prefix,
  }) => words.any(
    (word) => terms.contains(word) || (prefix && word.startsWith(terms.last)),
  );

  // A contiguous phrase outranks any out-of-order or gapped title window.
  static int? _titleSpan(
    List<String> words,
    List<String> terms, {
    required bool prefix,
  }) {
    int? shortest;
    for (var start = 0; start + terms.length <= words.length; start++) {
      var offset = 0;
      while (offset < terms.length) {
        final word = words[start + offset];
        final term = terms[offset];
        if (prefix && offset == terms.length - 1
            ? !word.startsWith(term)
            : word != term) {
          break;
        }
        offset++;
      }
      if (offset == terms.length) return 0;

      final maxLength = shortest == null ? words.length - start : shortest - 1;
      for (
        var length = terms.length;
        length <= maxLength && start + length <= words.length;
        length++
      ) {
        if (_covers(
          words.getRange(start, start + length),
          terms,
          prefix: prefix,
        )) {
          shortest = length;
          break;
        }
      }
    }
    return shortest;
  }

  static double _bestSimilarity(String query, List<String> words) {
    final queryTrigrams = _trigrams(query);
    var best = 0.0;
    for (final word in words) {
      final trigrams = _trigrams(word);
      final overlap = trigrams.intersection(queryTrigrams).length;
      final similarity =
          overlap / (trigrams.length + queryTrigrams.length - overlap);
      if (similarity > best) best = similarity;
    }
    return best;
  }

  static Set<String> _trigrams(String word) {
    final points = '  $word '.runes.toList();
    return {
      for (var i = 0; i + 2 < points.length; i++)
        String.fromCharCodes(points, i, i + 3),
    };
  }
}

class _Score implements Comparable<_Score> {
  const _Score(
    this.candidate,
    this.tier,
    this.artistOrder,
    this.combinedOrder,
    this.titleSpan,
    this.similarity,
  );

  final SearchCandidate candidate;
  final int tier;
  final int artistOrder;
  final int combinedOrder;
  final int titleSpan;
  final double similarity;

  @override
  int compareTo(_Score other) {
    final hit = candidate.hit;
    final peer = other.candidate.hit;
    for (final order in [
      tier.compareTo(other.tier),
      artistOrder.compareTo(other.artistOrder),
      combinedOrder.compareTo(other.combinedOrder),
      titleSpan.compareTo(other.titleSpan),
      other.similarity.compareTo(similarity),
      candidate.position.compareTo(other.candidate.position),
      hit.source.name.compareTo(peer.source.name),
      hit.kind.name.compareTo(peer.kind.name),
    ]) {
      if (order != 0) return order;
    }
    return hit.id.compareTo(peer.id);
  }
}
