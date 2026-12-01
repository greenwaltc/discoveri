import 'dart:async';
import 'dart:convert';

import 'package:discoveri/data/search_repository.dart';
import 'package:discoveri/data/supabase_selection_inference_repository.dart';
import 'package:discoveri/main.dart';
import 'package:discoveri/models/search_results.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

class _PendingSearch implements SearchRepository {
  final calls = <String>[];
  final responses = <Completer<List<SearchHit>>>[];

  @override
  Future<List<SearchHit>> search(String query) {
    calls.add(query);
    final response = Completer<List<SearchHit>>();
    responses.add(response);
    return response.future;
  }
}

SearchHit _song(int id, String name) => SearchHit(
  kind: SearchKind.song,
  mbid: 'da110000-1111-4111-8111-${id.toString().padLeft(12, '0')}',
  displayName: name,
  subtype: 'Recording',
  artistCredit: 'Écho 夜',
);

void main() {
  testWidgets('submits the current bucket without a user session', (
    tester,
  ) async {
    final search = _PendingSearch();
    http.Request? captured;
    final client = MockClient((request) async {
      captured = request;
      return http.Response('{"summary":"Both use layered vocals."}', 200);
    });
    addTearDown(client.close);
    await tester.pumpWidget(
      DiscoveriApp(
        searchRepository: search,
        inferenceRepository: SupabaseSelectionInferenceRepository(
          client: client,
          baseUrl: Uri.https('discoveri.example', ''),
          publishableKey: 'sb_publishable_fixture',
        ),
      ),
    );
    final selected = _song(1, 'Lanterns');
    await tester.enterText(find.byType(TextField), 'Lanterns');
    await tester.pump(const Duration(milliseconds: 200));
    search.responses.single.complete([selected, _song(2, 'Other result')]);
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Add Lanterns (Song) to selection'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Selected (1)'));
    await tester.pumpAndSettle();
    expect(captured, isNull);
    await tester.tap(find.text('Analyze selection'));
    await tester.pumpAndSettle();

    final request = captured!;
    expect(request.url.path, '/functions/v1/selection-inference-v1');
    expect(request.headers['Authorization'], isNull);
    expect(request.headers['apikey'], 'sb_publishable_fixture');
    expect(jsonDecode(request.body), {
      'selection': [
        {
          'type': 'song',
          'mbid': selected.mbid,
          'display_name': 'Lanterns',
          'subtype': 'Recording',
          'artist_credit': 'Écho 夜',
        },
      ],
    });
    expect(find.text('Both use layered vocals.'), findsOneWidget);
  });

  testWidgets('keeps a clipped recording qualifier visible in both views', (
    tester,
  ) async {
    final search = _PendingSearch();
    const canonical =
        'A recording with a long title about lanterns and other things '
        'that continues for many words (Live Remix)';
    const literal = 'Live and Let Die';
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 844);
    tester.platformDispatcher.textScaleFactorTestValue = 1.6;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await tester.pumpWidget(DiscoveriApp(searchRepository: search));
    await tester.enterText(find.byType(TextField), 'Lanterns');
    await tester.pump(const Duration(milliseconds: 200));
    search.responses.single.complete([_song(1, canonical), _song(2, literal)]);
    await tester.pumpAndSettle();

    final match = find.byWidgetPredicate(
      (widget) => widget is Text && widget.semanticsLabel == canonical,
    );
    void expectVisibleVersion(Finder title) {
      final visible = tester.widget<Text>(title).data!;
      expect(RegExp('Live').allMatches(visible), hasLength(1));
      expect(RegExp('Remix').allMatches(visible), hasLength(1));
      expect(visible, contains('…'));
      final paragraph = find.descendant(
        of: title,
        matching: find.byType(RichText),
      );
      expect(
        tester.renderObject<RenderParagraph>(paragraph).didExceedMaxLines,
        isFalse,
      );
    }

    expectVisibleVersion(match);
    expect(find.text(literal), findsOneWidget);
    await tester.tap(find.byTooltip('Add $canonical (Song) to selection'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Selected (1)'));
    await tester.pumpAndSettle();
    expectVisibleVersion(match.last);
  });

  testWidgets('focus fades the intro and moves the same field to the top', (
    tester,
  ) async {
    await tester.pumpWidget(const DiscoveriApp());
    final field = find.byType(TextField);
    final original = tester.getTopLeft(field).dy;
    final intro = find.text('Find your\nmusic.');
    final opacity = find
        .ancestor(of: intro, matching: find.byType(Opacity))
        .first;

    await tester.tap(field);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 120));
    expect(tester.widget<Opacity>(opacity).opacity, inExclusiveRange(0, 1));
    expect(tester.getTopLeft(field).dy, lessThan(original));
    await tester.pumpAndSettle();

    expect(intro.hitTestable(), findsNothing);
    expect(tester.getTopLeft(field).dy, 12);
    expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
  });

  testWidgets('debounces trimmed input and ignores an outdated error', (
    tester,
  ) async {
    final search = _PendingSearch();
    await tester.pumpWidget(DiscoveriApp(searchRepository: search));
    final field = find.byType(TextField);

    await tester.enterText(field, '𠮷');
    await tester.pump(const Duration(milliseconds: 250));
    expect(search.calls, isEmpty);
    await tester.enterText(field, '𠮷夜');
    await tester.pump(const Duration(milliseconds: 150));
    await tester.enterText(field, '\u3000Écho 夜\u00A0');
    await tester.pump(const Duration(milliseconds: 199));
    expect(search.calls, isEmpty);
    await tester.pump(const Duration(milliseconds: 1));
    expect(search.calls, ['Écho 夜']);
    await tester.enterText(field, 'Night');
    await tester.pump(const Duration(milliseconds: 200));
    expect(search.calls, ['Écho 夜', 'Night']);

    search.responses.last.complete([_song(1, 'Night Signals')]);
    await tester.pumpAndSettle();
    search.responses.first.completeError(Exception('stale request'));
    await tester.pumpAndSettle();
    expect(find.text('Night Signals'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);

    await tester.enterText(field, 'Signals');
    await tester.pump(const Duration(milliseconds: 200));
    await tester.tap(find.byTooltip('Clear search'));
    search.responses.last.complete([_song(2, 'Late result')]);
    await tester.pumpAndSettle();
    expect(find.text('Late result'), findsNothing);
    expect(find.text('Searching…'), findsNothing);
  });

  testWidgets('retry renders six consecutive songs and keeps search pinned', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 380);
    addTearDown(tester.view.reset);
    final search = _PendingSearch();
    await tester.pumpWidget(DiscoveriApp(searchRepository: search));
    final field = find.byType(TextField);
    final idleTop = tester.getTopLeft(field).dy;

    await tester.enterText(field, 'Night');
    await tester.pump(const Duration(milliseconds: 200));
    search.responses.first.completeError(Exception('offline'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Retry'));
    expect(search.calls, ['Night', 'Night']);
    search.responses.last.complete([
      for (var i = 1; i <= 6; i++) _song(i, 'Rank $i'),
    ]);
    await tester.pumpAndSettle();
    expect(find.text('Rank 1'), findsOneWidget);
    final scrollable = find
        .descendant(
          of: find.byType(CustomScrollView),
          matching: find.byType(Scrollable),
        )
        .first;
    await tester.scrollUntilVisible(
      find.text('Rank 6'),
      100,
      scrollable: scrollable,
    );
    await tester.pumpAndSettle();
    expect(find.text('Rank 6').hitTestable(), findsOneWidget);
    expect(tester.getTopLeft(field).dy, 12);

    await tester.tap(find.byTooltip('Clear search'));
    await tester.pumpAndSettle();
    expect(tester.getTopLeft(field).dy, idleTop);
    expect(find.text('Rank 6'), findsNothing);
  });

  testWidgets('labels each result in one list, including EPs', (tester) async {
    final search = _PendingSearch();
    Uri? opened;
    await tester.pumpWidget(
      DiscoveriApp(
        searchRepository: search,
        openLink: (uri) async {
          opened = uri;
          return true;
        },
      ),
    );
    await tester.enterText(find.byType(TextField), 'Écho 夜');
    await tester.pump(const Duration(milliseconds: 200));
    search.responses.single.complete([
      SearchHit(
        kind: SearchKind.album,
        mbid: 'da110000-1111-4111-8111-000000000002',
        displayName: 'Night Signals',
        subtype: 'Album',
        artistCredit: 'Écho 夜',
      ),
      _song(1, 'Night Signals'),
      SearchHit(
        kind: SearchKind.album,
        mbid: 'da110000-1111-4111-8111-000000000003',
        displayName: 'Midnight',
        subtype: 'EP',
        artistCredit: 'Écho 夜',
      ),
      SearchHit(
        kind: SearchKind.artist,
        mbid: 'da110000-1111-4111-8111-000000000004',
        displayName: 'Écho 夜',
        subtype: 'Group',
        artistCredit: null,
      ),
    ]);
    await tester.pumpAndSettle();

    expect(
      tester.widgetList<ListTile>(find.byType(ListTile)).map((tile) {
        return (tile.subtitle! as Text).data;
      }),
      ['Album · Écho 夜', 'Song · Écho 夜', 'EP · Écho 夜', 'Artist · Group'],
    );
    // Widget tests serve HTTP 400 for external images.
    expect(find.byIcon(Icons.album_outlined), findsNWidgets(2));
    expect(find.byIcon(Icons.arrow_outward_rounded), findsNothing);
    expect(
      find.byTooltip('Add Night Signals (Song) to selection'),
      findsOneWidget,
    );
    expect(
      find.byTooltip('Add Night Signals (Album) to selection'),
      findsOneWidget,
    );
    await tester.tap(find.text('Midnight'));
    expect(opened?.path, '/release-group/da110000-1111-4111-8111-000000000003');
    await tester.tap(find.text('Song · Écho 夜'));
    expect(opened, _song(1, 'Night Signals').musicBrainzUri);
    for (final heading in ['Songs', 'Albums', 'Artists']) {
      expect(find.text(heading), findsNothing);
    }
  });

  testWidgets(
    'accumulates selections across searches and removes from either view',
    (tester) async {
      final search = _PendingSearch();
      var linksOpened = 0;
      await tester.pumpWidget(
        DiscoveriApp(
          searchRepository: search,
          openLink: (_) async {
            linksOpened++;
            return true;
          },
        ),
      );
      final field = find.byType(TextField);
      final addNight = find.byTooltip('Add Night Signals (Song) to selection');
      final removeNight = find.byTooltip(
        'Remove Night Signals (Song) from selection',
      );
      final removeWindow = find.byTooltip(
        'Remove Open Window (Song) from selection',
      );

      Future<void> showResults(String query, List<SearchHit> hits) async {
        await tester.enterText(field, query);
        await tester.pump(const Duration(milliseconds: 200));
        search.responses.last.complete(hits);
        await tester.pumpAndSettle();
      }

      await showResults('Night', [_song(1, 'Night Signals')]);
      await tester.tap(addNight);
      await tester.pumpAndSettle();
      expect(find.text('Selected (1)'), findsOneWidget);
      expect(removeNight, findsOneWidget);

      // New objects for the same MusicBrainz entity keep their selected state.
      await showResults('Signals', [
        _song(1, 'Night Signals'),
        _song(2, 'Open Window'),
      ]);
      expect(removeNight, findsOneWidget);
      await tester.tap(find.byTooltip('Add Open Window (Song) to selection'));
      await tester.pumpAndSettle();
      expect(find.text('Selected (2)'), findsOneWidget);

      await tester.tap(find.byTooltip('Clear search'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Selected (2)'));
      await tester.pumpAndSettle();
      expect(find.text('Night Signals').hitTestable(), findsOneWidget);
      expect(find.text('Open Window').hitTestable(), findsOneWidget);
      expect(
        tester.getTopLeft(find.text('Night Signals')).dy,
        lessThan(tester.getTopLeft(find.text('Open Window')).dy),
      );
      await tester.tap(removeWindow);
      await tester.pumpAndSettle();
      expect(find.text('Open Window'), findsNothing);
      expect(find.text('Selected (1)').hitTestable(), findsOneWidget);
      await tester.tap(find.byTooltip('Close selection'));
      await tester.pumpAndSettle();

      await showResults('Night', [_song(1, 'Night Signals')]);
      await tester.tap(removeNight);
      await tester.pumpAndSettle();
      expect(addNight, findsOneWidget);
      await tester.tap(find.text('Selected (0)'));
      await tester.pumpAndSettle();
      expect(
        find.text('Add songs, albums, or artists from search results.'),
        findsOneWidget,
      );
      expect(linksOpened, 0);
    },
  );

  testWidgets('remove all clears the sheet and updates every result', (
    tester,
  ) async {
    final search = _PendingSearch();
    const title =
        'A very long recording title that wraps across many lines '
        'when the listener opens search on a phone';
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(360, 640);
    addTearDown(tester.view.reset);
    await tester.pumpWidget(DiscoveriApp(searchRepository: search));
    await tester.enterText(find.byType(TextField), 'Night');
    await tester.pump(const Duration(milliseconds: 200));
    search.responses.single.complete([_song(1, title), _song(2, 'Night')]);
    await tester.pumpAndSettle();

    final titleText = tester.widget<Text>(find.text(title));
    expect(titleText.maxLines, 2);
    expect(titleText.overflow, TextOverflow.ellipsis);

    final addLong = find.byTooltip('Add $title (Song) to selection');
    final addNight = find.byTooltip('Add Night (Song) to selection');
    await tester.tap(addLong);
    await tester.pump();
    await tester.tap(addNight);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Selected (2)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Remove all'));
    await tester.pumpAndSettle();
    expect(find.text('Selected (0)').hitTestable(), findsOneWidget);
    expect(find.text('Remove all'), findsNothing);
    expect(find.text(title).hitTestable(), findsNothing);
    await tester.tap(find.byTooltip('Close selection'));
    await tester.pumpAndSettle();
    expect(addLong, findsOneWidget);
    expect(addNight, findsOneWidget);
    expect(
      tester.widget<TextField>(find.byType(TextField)).controller!.text,
      'Night',
    );
  });

  for (final method in ['clear button', 'keyboard deletion']) {
    testWidgets('$method animates back to the intro', (tester) async {
      await tester.pumpWidget(const DiscoveriApp());
      final field = find.byType(TextField);
      final clear = find.byTooltip('Clear search');
      final intro = find.text('Find your\nmusic.');
      final opacity = find
          .ancestor(of: intro, matching: find.byType(Opacity))
          .first;
      final idleTop = tester.getTopLeft(field).dy;

      await tester.enterText(field, 'Écho 夜');
      await tester.pumpAndSettle();
      final pinnedTop = tester.getTopLeft(field).dy;
      expect(pinnedTop, 12);
      expect(intro.hitTestable(), findsNothing);

      if (method == 'clear button') {
        await tester.testTextInput.receiveAction(TextInputAction.search);
        await tester.pumpAndSettle();
        expect(tester.getTopLeft(field).dy, pinnedTop);
        await tester.tap(clear);
      } else {
        await tester.enterText(field, '');
      }
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 120));
      expect(tester.widget<Opacity>(opacity).opacity, inExclusiveRange(0, 1));
      expect(tester.getTopLeft(field).dy, inExclusiveRange(pinnedTop, idleTop));
      await tester.pumpAndSettle();

      expect(intro.hitTestable(), findsOneWidget);
      expect(tester.getTopLeft(field).dy, idleTop);
      expect(tester.widget<TextField>(field).controller!.text, isEmpty);
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isFalse);
      expect(clear, findsNothing);

      await tester.tap(field);
      await tester.pumpAndSettle();
      expect(tester.getTopLeft(field).dy, pinnedTop);
    });
  }

  testWidgets('the field remains reachable on a compact phone at large text', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 480);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

    await tester.pumpWidget(const DiscoveriApp());
    final field = find.byType(TextField);
    final visibleField = field.hitTestable();
    for (var i = 0; i < 4 && visibleField.evaluate().isEmpty; i++) {
      await tester.drag(find.byType(CustomScrollView), const Offset(0, -100));
      await tester.pumpAndSettle();
    }
    expect(visibleField, findsOneWidget);
    await tester.tap(visibleField);
    tester.view.viewInsets = const FakeViewPadding(bottom: 240);
    await tester.pumpAndSettle();

    expect(field.hitTestable(), findsOneWidget);
    final bounds = tester.getRect(field);
    expect(bounds.left, greaterThanOrEqualTo(0));
    expect(bounds.right, lessThanOrEqualTo(320));
    expect(tester.takeException(), isNull);
  });
}
