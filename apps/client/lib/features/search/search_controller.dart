import 'dart:async';

import 'package:flutter/foundation.dart';

import '../../data/search_repository.dart';
import '../../models/search_results.dart';

enum SearchPhase { idle, loading, complete, failed, tooLong, unavailable }

class CatalogSearchController extends ChangeNotifier {
  CatalogSearchController(this._repository);

  static const minQueryLength = 2;
  static const maxQueryLength = 128;
  static const debounce = Duration(milliseconds: 200);

  // Use the Unicode White_Space set defined by the search RPC contract.
  static final _outerWhitespace = RegExp(
    r'^[\u0009-\u000D\u0020\u0085\u00A0\u1680\u2000-\u200A'
    r'\u2028\u2029\u202F\u205F\u3000]+|'
    r'[\u0009-\u000D\u0020\u0085\u00A0\u1680\u2000-\u200A'
    r'\u2028\u2029\u202F\u205F\u3000]+$',
  );

  final SearchRepository? _repository;
  Timer? _timer;
  int _revision = 0;
  String _query = '';
  SearchPhase _phase = SearchPhase.idle;
  List<SearchHit>? _results;

  SearchPhase get phase => _phase;
  List<SearchHit>? get results => _results;

  /// Invalidate every prior edit, even if it has the same text.
  void edit(String input) {
    _timer?.cancel();
    final revision = ++_revision;
    _query = input.replaceAll(_outerWhitespace, '');
    _results = null;
    final length = _query.runes.length;
    _phase = switch (length) {
      < minQueryLength => SearchPhase.idle,
      > maxQueryLength => SearchPhase.tooLong,
      _ when _repository == null => SearchPhase.unavailable,
      _ => SearchPhase.loading,
    };
    if (_phase == SearchPhase.loading) {
      final query = _query;
      _timer = Timer(debounce, () {
        unawaited(_run(query, revision));
      });
    }
    notifyListeners();
  }

  void retry() {
    if (_phase != SearchPhase.failed) return;
    _phase = SearchPhase.loading;
    notifyListeners();
    unawaited(_run(_query, ++_revision));
  }

  Future<void> _run(String query, int revision) async {
    try {
      final results = await _repository!.search(query);
      if (revision != _revision) return;
      _results = results;
      _phase = SearchPhase.complete;
    } on Exception {
      if (revision != _revision) return;
      _phase = SearchPhase.failed;
    }
    notifyListeners();
  }

  @override
  void dispose() {
    ++_revision;
    _timer?.cancel();
    super.dispose();
  }
}
