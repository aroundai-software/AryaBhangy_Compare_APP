import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:aryabhangy_compare/ui/settings_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  for (final size in const [
    Size(1280, 800),
    Size(1100, 640),
    Size(1000, 500),
  ]) {
    testWidgets('settings renders without overflow at $size', (tester) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      final controller = CompareController();
      controller.company = 'Arya Bhangy Motors, Angamally Branch - (2025-2026)';
      controller.branches = const [allBranches, 'Aluva', 'Angamaly'];
      controller.companyBranchByCompany = {
        for (var i = 0; i < 12; i++)
          'Arya Bhangy Motors, Branch $i (2025-2026)': 'Aluva',
      };
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: SettingsPage(controller: controller)),
        ),
      );
      await tester.pump();
      expect(find.text('Saved links (12)'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
