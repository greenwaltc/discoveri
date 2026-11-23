import 'package:discoveri/main.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('accepts, retains and clears a search query', (tester) async {
    await tester.pumpWidget(const DiscoveriApp());
    final field = find.byType(TextField);
    final clear = find.byTooltip('Clear search');

    expect(field, findsOneWidget);
    expect(clear, findsNothing);
    await tester.enterText(field, 'Écho 夜');
    await tester.pump();
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();

    expect(find.text('Écho 夜'), findsOneWidget);
    await tester.tap(clear);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(field).controller!.text, isEmpty);
    expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
    expect(clear, findsNothing);
  });

  testWidgets('the field remains reachable on a compact phone at large text', (
    tester,
  ) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(320, 480);
    tester.view.viewInsets = const FakeViewPadding(bottom: 240);
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);

    await tester.pumpWidget(const DiscoveriApp());
    final field = find.byType(TextField);
    await tester.ensureVisible(field);
    await tester.pumpAndSettle();

    expect(field.hitTestable(), findsOneWidget);
    final bounds = tester.getRect(field);
    expect(bounds.left, greaterThanOrEqualTo(0));
    expect(bounds.right, lessThanOrEqualTo(320));
    expect(tester.takeException(), isNull);
  });
}
