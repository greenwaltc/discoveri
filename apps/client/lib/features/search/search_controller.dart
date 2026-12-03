import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../data/search_repository.dart';
import '../../models/search_results.dart';

enum SearchPhase { idle, loading, complete, failed, tooLong }

class CatalogSearchController extends ChangeNotifier {
  CatalogSearchController(this._repository);

  static const minQueryLength = 2;
  static const maxQueryLength = 128;

  // Trim Unicode White_Space before counting query characters.
  static final _outerWhitespace = RegExp(
    r'^[\u0009-\u000D\u0020\u0085\u00A0\u1680\u2000-\u200A'
    r'\u2028\u2029\u202F\u205F\u3000]+|'
    r'[\u0009-\u000D\u0020\u0085\u00A0\u1680\u2000-\u200A'
    r'\u2028\u2029\u202F\u205F\u3000]+$',
  );

  final SearchRepository _repository;
  int _revision = 0;
  String _query = '';
  SearchPhase _phase = SearchPhase.idle;
  List<SearchHit>? _results;

  SearchFailureKind? _failure;

  SearchPhase get phase => _phase;
  List<SearchHit>? get results => _results;
  SearchFailureKind? get failure => _failure;
  bool get canSubmit =>
      _phase != SearchPhase.loading &&
      _query.runes.length >= minQueryLength &&
      _query.runes.length <= maxQueryLength;
  bool get canRetry =>
      _phase == SearchPhase.failed &&
      switch (_failure) {
        SearchFailureKind.configuration ||
        SearchFailureKind.access ||
        SearchFailureKind.quotaExceeded ||
        SearchFailureKind.rateLimited => false,
        _ => true,
      };

  /// Invalidate every prior edit, even if it has the same text.
  void edit(String input) {
    ++_revision;
    _query = input.replaceAll(_outerWhitespace, '');
    _results = null;
    _failure = null;
    _phase = _query.runes.length > maxQueryLength
        ? SearchPhase.tooLong
        : SearchPhase.idle;
    notifyListeners();
  }

  void submit() {
    if (!canSubmit) return;
    final query = _query;
    final revision = ++_revision;
    _phase = SearchPhase.loading;
    _results = null;
    _failure = null;
    notifyListeners();
    unawaited(_run(query, revision));
  }

  void retry() {
    if (canRetry) submit();
  }

  Future<void> _run(String query, int revision) async {
    try {
      final results = await _repository.search(query);
      if (revision != _revision) return;
      _results = results;
      _phase = SearchPhase.complete;
    } on Exception catch (error) {
      if (revision != _revision) return;
      _failure = error is SearchFailure ? error.kind : null;
      _phase = SearchPhase.failed;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    ++_revision;
    super.dispose();
  }
}
