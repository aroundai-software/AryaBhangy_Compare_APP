import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:aryabhangy_compare/ui/app_shell.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Finder _tab(String label) => find.widgetWithText(InkWell, label);

FractionalTranslation _slideOf(WidgetTester tester, String text) {
  final leaf = find.text(text).evaluate().single;
  final slides = <FractionalTranslation>[];
  leaf.visitAncestorElements((element) {
    final widget = element.widget;
    if (widget is FractionalTranslation) {
      slides.add(widget);
    }
    return true;
  });
  expect(slides, isNotEmpty);
  // Tab slides nest under the VAS overlay translation (often 0). Prefer motion.
  for (final slide in slides) {
    if (slide.translation != Offset.zero) {
      return slide;
    }
  }
  return slides.first;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('page change slides in from the side and then shows that page', (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final controller = CompareController();
    addTearDown(controller.dispose);

    await tester.pumpWidget(MaterialApp(home: AppShell(controller: controller)));
    await tester.pump();

    expect(find.text('Run compare').hitTestable(), findsOneWidget);
    expect(find.text('Compare history').hitTestable(), findsNothing);

    await tester.tap(_tab('History'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 170));

    expect(_slideOf(tester, 'Compare history').translation.dx, greaterThan(0));
    expect(_slideOf(tester, 'Run compare').translation.dx, lessThan(0));

    await tester.pump(const Duration(milliseconds: 400));
    expect(_slideOf(tester, 'Compare history').translation.dx, 0);
    expect(find.text('Compare history').hitTestable(), findsOneWidget);
    expect(find.text('Run compare').hitTestable(), findsNothing);
    expect(tester.takeException(), isNull);

    await tester.tap(_tab('Settings'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text('Tally port').hitTestable(), findsOneWidget);
    expect(find.text('Compare history').hitTestable(), findsNothing);
    expect(tester.takeException(), isNull);

    await tester.tap(find.widgetWithText(OutlinedButton, 'VAS Ledger'));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 170));

    const vasBlurb =
        'This list is shared across all branches. A change here is saved everywhere.';
    expect(_slideOf(tester, vasBlurb).translation.dx, greaterThan(0));
    expect(_slideOf(tester, 'Tally port').translation.dx, lessThan(0));

    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text(vasBlurb).hitTestable(), findsOneWidget);
    expect(find.text('Tally port').hitTestable(), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('every tab and VAS reverse slide settles cleanly', (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final controller = CompareController();
    addTearDown(controller.dispose);

    await tester.pumpWidget(MaterialApp(home: AppShell(controller: controller)));
    await tester.pump();

    Future<void> settleSlide() async {
      await tester.pump();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));
      expect(tester.takeException(), isNull);
    }

    // Compare → History → Settings → History → Compare
    await tester.tap(_tab('History'));
    await settleSlide();
    expect(find.text('Compare history').hitTestable(), findsOneWidget);

    await tester.tap(_tab('Settings'));
    await settleSlide();
    expect(find.text('Tally port').hitTestable(), findsOneWidget);

    await tester.tap(_tab('History'));
    await settleSlide();
    expect(find.text('Compare history').hitTestable(), findsOneWidget);
    expect(_slideOf(tester, 'Compare history').translation.dx, 0);

    await tester.tap(_tab('Compare'));
    await settleSlide();
    expect(find.text('Run compare').hitTestable(), findsOneWidget);
    expect(_slideOf(tester, 'Run compare').translation.dx, 0);

    // Settings → VAS → back → Compare
    await tester.tap(_tab('Settings'));
    await settleSlide();
    await tester.tap(find.widgetWithText(OutlinedButton, 'VAS Ledger'));
    await settleSlide();
    const vasBlurb =
        'This list is shared across all branches. A change here is saved everywhere.';
    expect(find.text(vasBlurb).hitTestable(), findsOneWidget);

    await tester.tap(find.widgetWithIcon(OutlinedButton, Icons.arrow_back).hitTestable());
    await settleSlide();
    expect(find.text('Tally port').hitTestable(), findsOneWidget);

    await tester.tap(_tab('Compare'));
    await settleSlide();
    expect(find.text('Run compare').hitTestable(), findsOneWidget);
  });

  testWidgets('rapid tab taps still finish on the last chosen page', (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final controller = CompareController();
    addTearDown(controller.dispose);

    await tester.pumpWidget(MaterialApp(home: AppShell(controller: controller)));
    await tester.pump();

    await tester.tap(_tab('History'));
    await tester.pump(const Duration(milliseconds: 40));
    await tester.tap(_tab('Settings'));
    await tester.pump(const Duration(milliseconds: 40));
    await tester.tap(_tab('Compare'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));

    expect(find.text('Run compare').hitTestable(), findsOneWidget);
    expect(find.text('Compare history').hitTestable(), findsNothing);
    expect(find.text('Tally port').hitTestable(), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
