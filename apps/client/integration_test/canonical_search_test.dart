import 'package:discoveri/main.dart' as app;
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('searches the canonical fixture through the normal app', (
    tester,
  ) async {
    app.main();
    await tester.pumpAndSettle();
    final field = find.byType(TextField);

    Future<void> search(String query) async {
      await tester.tap(field);
      await tester.pumpAndSettle();
      await tester.enterText(field, query);
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(field).controller?.text, query);
      final submit = find.widgetWithIcon(IconButton, Icons.search_rounded);
      expect(tester.widget<IconButton>(submit).onPressed, isNotNull);
      await tester.tap(submit);
      final title = find.descendant(
        of: find.byType(ListTile),
        matching: find.text('Studio Anchor'),
      );
      final elapsed = Stopwatch()..start();
      while (title.evaluate().isEmpty &&
          elapsed.elapsed < const Duration(seconds: 15)) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      await tester.pumpAndSettle();
      expect(title, findsOneWidget);
    }

    await search('Bridge Live');
    await tester.tap(find.byTooltip('Add Studio Anchor (Song) to selection'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Clear search'));
    await tester.pumpAndSettle();
    await search('Studio Anchor');
    expect(
      find.byTooltip('Remove Studio Anchor (Song) from selection'),
      findsOneWidget,
    );
    expect(find.text('Selected (1)'), findsOneWidget);
  });
}
