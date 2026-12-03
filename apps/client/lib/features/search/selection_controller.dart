import 'package:flutter/foundation.dart';

import '../../models/search_results.dart';

/// Keeps the current session's selections, in the order they were added.
class SelectionController extends ChangeNotifier {
  final _items = <SearchIdentity, SearchHit>{};

  int get count => _items.length;
  List<SearchHit> get items => List.unmodifiable(_items.values);

  bool contains(SearchHit hit) => _items.containsKey(hit.identity);

  void toggle(SearchHit hit) {
    if (contains(hit)) {
      remove(hit);
      return;
    }
    _items[hit.identity] = hit;
    notifyListeners();
  }

  void remove(SearchHit hit) {
    if (_items.remove(hit.identity) != null) notifyListeners();
  }

  void clear() {
    if (_items.isEmpty) return;
    _items.clear();
    notifyListeners();
  }
}
