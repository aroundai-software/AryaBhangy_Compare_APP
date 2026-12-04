import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:aryabhangy_compare/ui/home_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

CompareResultView _view({required int removed}) {
  return CompareResultView(
    company: 'Arya Bhangy Motors, Aluva - (2025-2026)',
    branch: 'Aluva',
    from: '2026-10-01',
    to: '2026-10-31',
    trackRows: 1,
    tallyRows: 1,
    uncoveredRows: 0,
    added: 1,
    removed: removed,
    check: 1,
    keep: 1,
    voucherRows: 0,
    bothMatchCount: 1,
    oneMatchCount: 1,
    notMatchingCount: 0,
    hiriseBills: 1,
    branches: const ['Aluva'],
    rows: const [],
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('the removed card stays hidden when that count is zero', (tester) async {
    tester.view.physicalSize = const Size(1440, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final controller = CompareController();
    addTearDown(controller.dispose);
    controller.starting = false;
    controller.result = _view(removed: 0);

    await tester.pumpWidget(
      MaterialApp(home: HomePage(controller: controller)),
    );
    await tester.pump();

    expect(find.text('REMOVED FROM SHEET'), findsNothing);
    expect(find.text('ADD TO TRACK'), findsOneWidget);
    expect(find.text('CHECK MANUALLY'), findsOneWidget);
    expect(find.text('NO CHANGE'), findsOneWidget);

    controller.result = _view(removed: 2);
    controller.notifyListeners();
    await tester.pump();

    expect(find.text('REMOVED FROM SHEET'), findsOneWidget);
  });
}
