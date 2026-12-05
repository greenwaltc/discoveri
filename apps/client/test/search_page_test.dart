import 'dart:async';
import 'dart:convert';

import 'package:discoveri/data/mock_search_repository.dart';
import 'package:discoveri/data/search_repository.dart';
import 'package:discoveri/data/supabase_search_repository.dart';
import 'package:discoveri/data/supabase_selection_inference_service.dart';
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

SearchHit _hit(
  SearchKind kind,
  int id,
  String name, {
  String? subtype,
  int? releaseYear,
  List<String> writerNames = const [],
}) => SearchHit(
  source: SearchSource.musicBrainz,
  kind: kind,
  id: '$id',
  displayName: name,
  entityUri: Uri.https(
    'musicbrainz.org',
    '/${switch (kind) {
      SearchKind.song => 'recording',
      SearchKind.album => 'release-group',
      SearchKind.artist => 'artist',
    }}/$id',
  ),
  subtype: subtype,
  releaseYear: releaseYear,
  writerNames: writerNames,
  artistCredits: [if (kind != SearchKind.artist) 'Écho 夜'],
);

SearchHit _song(int id, String name) => _hit(SearchKind.song, id, name);

Future<void> _tapSearch(WidgetTester tester) async {
  await tester.pumpAndSettle();
  await tester.tap(find.byTooltip('Search'));
  await tester.pump();
}

void main() {
  testWidgets(
    'recommendations include selection facts and retry the same musical direction',
    (tester) async {
      final search = _PendingSearch();
      final inferenceRequests = <http.Request>[];
      final client = MockClient((request) async {
        inferenceRequests.add(request);
        if (inferenceRequests.length == 1) {
          return http.Response('{"error":"provider_busy"}', 429);
        }
        return http.Response(
          jsonEncode({
            'summary':
                '1. Lantern Echo (artist) · Partial match\nLayered vocals.',
          }),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      });
      addTearDown(client.close);
      await tester.pumpWidget(
        DiscoveriApp(
          searchRepository: search,
          selectionInferenceService: SupabaseSelectionInferenceService(
            httpClient: client,
            supabaseUrl: Uri.https('discoveri.example'),
            supabasePublishableKey: 'sb_publishable_fixture',
          ),
        ),
      );
      await tester.enterText(find.byType(TextField), 'Lanterns');
      await _tapSearch(tester);
      search.responses.single.complete([
        _hit(
          SearchKind.song,
          1,
          'Lanterns',
          releaseYear: 1999,
          writerNames: ['Writer One', 'Writer Two'],
        ),
        _hit(
          SearchKind.album,
          2,
          'Lanterns Again',
          subtype: 'Album',
          releaseYear: 2005,
        ),
        _hit(SearchKind.artist, 3, 'Lanterns Ensemble'),
        _song(4, 'Unselected'),
      ]);
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Add Lanterns (Song) to selection'));
      await tester.pumpAndSettle();
      await tester.tap(
        find.byTooltip('Add Lanterns Again (Album) to selection'),
      );
      await tester.pumpAndSettle();
      await tester.tap(
        find.byTooltip('Add Lanterns Ensemble (Artist) to selection'),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Selected (3)'));
      await tester.pumpAndSettle();
      expect(inferenceRequests, isEmpty);
      await tester.tap(find.text('Recommend music'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).last, ' intimate vocals ');
      await tester.tap(find.text('Get recommendations'));
      await tester.pumpAndSettle();
      expect(
        find.text('Selection inference is busy. Try again in a moment.'),
        findsOneWidget,
      );
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(inferenceRequests, hasLength(2));
      for (final call in inferenceRequests) {
        expect(call.url.path, '/functions/v1/selection-inference-v1');
        expect(call.headers['apikey'], 'sb_publishable_fixture');
        expect(call.headers['Authorization'], isNull);
        expect(jsonDecode(call.body), {
          'direction': 'intimate vocals',
          'selection': [
            {
              'type': 'song',
              'name': 'Lanterns',
              'authorship': 'Writer One, Writer Two',
              'artist_credit': 'Écho 夜',
              'year': 1999,
            },
            {
              'type': 'album',
              'name': 'Lanterns Again',
              'artist_credit': 'Écho 夜',
              'subtype': 'Album',
              'year': 2005,
            },
            {'type': 'artist', 'name': 'Lanterns Ensemble'},
          ],
        });
      }
      expect(
        find.text(
          '1. Lantern Echo (artist) · Partial match\nLayered vocals.',
          findRichText: true,
        ),
        findsOneWidget,
      );
      await tester.tap(find.text('Close'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Recommend music'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Get recommendations'));
      await tester.pumpAndSettle();
      expect(inferenceRequests, hasLength(3));
      expect(
        jsonDecode(inferenceRequests.last.body),
        isNot(contains('direction')),
      );
    },
  );

  testWidgets(
    'an injected mock searches bundled results and handles no matches',
    (tester) async {
      await tester.pumpWidget(
        const DiscoveriApp(searchRepository: MockSearchRepository()),
      );
      final field = find.byType(TextField);

      await tester.enterText(field, 'Violator Dep');
      await _tapSearch(tester);
      await tester.pumpAndSettle();
      expect(find.text('Violator'), findsOneWidget);

      await tester.enterText(field, 'zzxqpk');
      await _tapSearch(tester);
      await tester.pumpAndSettle();
      expect(find.text('No matches. Try another search.'), findsOneWidget);
      expect(find.text('Violator'), findsNothing);
    },
  );

  testWidgets(
    'uses ranked canonical RPC hits for display, links and selection',
    (tester) async {
      const id = '10000000-0000-4000-8000-000000000001';
      final searchQueries = <String>[];
      final inference = <Map<String, Object?>>[];
      final urls = <Uri>[];
      final client = MockClient((request) async {
        final body = jsonDecode(request.body) as Map<String, Object?>;
        if (request.url.path.startsWith('/functions/')) {
          inference.add(body);
          return http.Response(
            '{"summary":"A canonical recommendation."}',
            200,
          );
        }
        expect(request.method, 'POST');
        expect(request.url.path, '/rest/v1/rpc/search_catalog_v2');
        expect(request.headers['apikey'], 'sb_publishable_test');
        searchQueries.add(body['query_text']! as String);
        return http.Response(
          jsonEncode({
            'results': [
              {
                'type': 'song',
                'mbid': id,
                'display_name': 'Studio Anchor',
                'subtype': 'Recording',
                'artist_credit': 'A feat. B',
              },
              {
                'type': 'artist',
                'mbid': id,
                'display_name': 'Night',
                'subtype': 'Person',
                'artist_credit': null,
              },
            ],
          }),
          200,
        );
      });
      addTearDown(client.close);
      final baseUrl = Uri.https('discoveri.example');
      final repository = SupabaseSearchRepository(
        client: client,
        baseUrl: baseUrl,
        publishableKey: 'sb_publishable_test',
      );
      await tester.pumpWidget(
        DiscoveriApp(
          searchRepository: repository,
          selectionInferenceService: SupabaseSelectionInferenceService(
            httpClient: client,
            supabaseUrl: baseUrl,
            supabasePublishableKey: 'sb_publishable_test',
          ),
          openLink: (uri) async {
            urls.add(uri);
            return true;
          },
        ),
      );
      final field = find.byType(TextField);
      await tester.enterText(field, 'Bridge Live');
      await tester.pumpAndSettle();
      expect(searchQueries, isEmpty);
      await _tapSearch(tester);
      await tester.pumpAndSettle();
      expect(searchQueries, ['Bridge Live']);
      expect(
        tester.widgetList<ListTile>(find.byType(ListTile)).first.subtitle,
        isA<Text>().having((text) => text.data, 'subtitle', contains('Song')),
      );
      await tester.tap(find.text('Studio Anchor'));
      await tester.pumpAndSettle();
      expect(urls, [Uri.https('musicbrainz.org', '/recording/$id')]);
      await tester.tap(find.byTooltip('Add Studio Anchor (Song) to selection'));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Clear search'));
      await tester.pumpAndSettle();
      await tester.enterText(field, 'Studio Anchor');
      await _tapSearch(tester);
      await tester.pumpAndSettle();
      expect(searchQueries, ['Bridge Live', 'Studio Anchor']);
      expect(
        find.byTooltip('Remove Studio Anchor (Song) from selection'),
        findsOneWidget,
      );
      await tester.tap(find.text('Selected (1)'));
      await tester.pumpAndSettle();
      expect(find.text('MusicBrainz'), findsWidgets);
      await tester.tap(find.text('Recommend music'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Get recommendations'));
      await tester.pumpAndSettle();
      expect(inference.single, {
        'selection': [
          {
            'type': 'song',
            'name': 'Studio Anchor',
            'subtype': 'Recording',
            'artist_credit': 'A feat. B',
          },
        ],
      });
    },
  );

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
    await _tapSearch(tester);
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
    await tester.pumpWidget(
      const DiscoveriApp(searchRepository: MockSearchRepository()),
    );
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

  testWidgets('only submits explicitly and ignores stale completions', (
    tester,
  ) async {
    final search = _PendingSearch();
    await tester.pumpWidget(DiscoveriApp(searchRepository: search));
    final field = find.byType(TextField);

    await tester.enterText(field, '𠮷');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pump();
    expect(search.calls, isEmpty);
    await tester.enterText(field, 'a' * 129);
    await tester.pump();
    expect(find.text('Use 128 characters or fewer.'), findsOneWidget);
    await tester.enterText(field, '𠮷夜');
    await tester.pump(const Duration(milliseconds: 250));
    await tester.enterText(field, '\u3000Écho 夜\u00A0');
    await tester.pump(const Duration(seconds: 1));
    expect(search.calls, isEmpty);
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pump();
    expect(search.calls, ['Écho 夜']);
    expect(
      tester
          .widget<IconButton>(
            find.widgetWithIcon(IconButton, Icons.search_rounded),
          )
          .onPressed,
      isNull,
    );
    await tester.enterText(field, 'Night');
    await _tapSearch(tester);
    expect(search.calls, ['Écho 夜', 'Night']);

    search.responses.last.complete([_song(1, 'Night Signals')]);
    await tester.pumpAndSettle();
    search.responses.first.completeError(Exception('stale request'));
    await tester.pumpAndSettle();
    expect(find.text('Night Signals'), findsOneWidget);
    expect(find.text('Retry'), findsNothing);

    await tester.enterText(field, 'Signals');
    await _tapSearch(tester);
    await tester.tap(find.byTooltip('Clear search'));
    search.responses.last.complete([_song(2, 'Late result')]);
    await tester.pumpAndSettle();
    expect(find.text('Late result'), findsNothing);
    expect(find.text('Searching…'), findsNothing);
  });

  testWidgets(
    'an edit back to the same draft and disposal discard old replies',
    (tester) async {
      final search = _PendingSearch();
      await tester.pumpWidget(DiscoveriApp(searchRepository: search));
      final field = find.byType(TextField);
      await tester.enterText(field, 'Night');
      await _tapSearch(tester);
      await tester.enterText(field, 'Day');
      await tester.enterText(field, 'Night');
      await _tapSearch(tester);
      search.responses.first.complete([_song(1, 'Old response')]);
      await tester.pumpAndSettle();
      expect(find.text('Old response'), findsNothing);
      expect(find.text('Searching…'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
      search.responses.last.complete([_song(2, 'Disposed response')]);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    },
  );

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
    await _tapSearch(tester);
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
    expect(find.text('MusicBrainz').hitTestable(), findsOneWidget);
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
    await _tapSearch(tester);
    search.responses.single.complete([
      _hit(SearchKind.album, 2, 'Night Signals', subtype: 'Album'),
      _song(1, 'Night Signals'),
      _hit(SearchKind.album, 3, 'Midnight', subtype: 'EP'),
      _hit(SearchKind.artist, 4, 'Écho 夜', subtype: 'Group'),
    ]);
    await tester.pumpAndSettle();

    expect(
      tester.widgetList<ListTile>(find.byType(ListTile)).map((tile) {
        return (tile.subtitle! as Text).data;
      }),
      ['Album · Écho 夜', 'Song · Écho 夜', 'EP · Écho 夜', 'Artist · Group'],
    );
    // Results without artwork use the entity icon.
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
    expect(opened, Uri.https('musicbrainz.org', '/release-group/3'));
    await tester.tap(find.text('Song · Écho 夜'));
    expect(opened, _song(1, 'Night Signals').entityUri);
    await tester.tap(find.text('Artist · Group'));
    expect(opened, Uri.https('musicbrainz.org', '/artist/4'));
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
        await _tapSearch(tester);
        search.responses.last.complete(hits);
        await tester.pumpAndSettle();
      }

      await showResults('Night', [_song(1, 'Night Signals')]);
      await tester.tap(addNight);
      await tester.pumpAndSettle();
      expect(find.text('Selected (1)'), findsOneWidget);
      expect(removeNight, findsOneWidget);

      // New objects for the same provider entity keep their selected state.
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
    await _tapSearch(tester);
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
      await tester.pumpWidget(
        const DiscoveriApp(searchRepository: MockSearchRepository()),
      );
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

    await tester.pumpWidget(
      const DiscoveriApp(searchRepository: MockSearchRepository()),
    );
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
    await tester.enterText(field, 'Night');
    await tester.pumpAndSettle();
    for (final label in ['Search', 'Clear search']) {
      final button = find.byTooltip(label).hitTestable();
      expect(button, findsOneWidget);
      expect(tester.getSize(button).shortestSide, greaterThanOrEqualTo(48));
    }
    expect(tester.takeException(), isNull);
  });
}
