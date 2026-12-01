import 'package:flutter/foundation.dart';

import '../../models/search_results.dart';

/// Keeps the current session's selections, in the order they were added.
class SelectionController extends ChangeNotifier {
  final _items = <(SearchKind, String), SearchHit>{};

  int get count => _items.length;
  List<SearchHit> get items => List.unmodifiable(_items.values);

  bool contains(SearchHit hit) => _items.containsKey(_identity(hit));

  void toggle(SearchHit hit) {
    if (contains(hit)) {
      remove(hit);
      return;
    }
    _items[_identity(hit)] = hit;
    notifyListeners();
  }

  void remove(SearchHit hit) {
    if (_items.remove(_identity(hit)) != null) notifyListeners();
  }

  void clear() {
    if (_items.isEmpty) return;
    _items.clear();
    notifyListeners();
  }

  (SearchKind, String) _identity(SearchHit hit) => (hit.kind, hit.mbid);
}
