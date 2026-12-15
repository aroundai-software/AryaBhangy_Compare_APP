import 'package:aryabhangy_compare/app_version.dart';
import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:aryabhangy_compare/ui/settings_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('settings page shows the version', (tester) async {
    final controller = CompareController();
    await tester.pumpWidget(
      MaterialApp(home: Scaffold(body: SettingsPage(controller: controller))),
    );
    expect(find.text(appVersionLabel), findsOneWidget);
    expect(find.text('aroundai'), findsOneWidget);
    final version = tester.widget<Text>(find.text(appVersionLabel));
    final mark = tester.widget<Text>(find.text('aroundai'));
    expect(version.style?.fontWeight, FontWeight.w700);
    expect(mark.style?.fontWeight, FontWeight.w400);
    expect(mark.style?.color, version.style?.color);
  });

  testWidgets('saved voucher types sit side by side', (tester) async {
    tester.view.physicalSize = const Size(900, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final controller = CompareController();
    addTearDown(controller.dispose);
    controller.company = 'Arya Bhangy Motors, Aluva - (2025-2026)';
    controller.voucherTypesByCompany = {
      controller.company: [
        'Hirise Invoice Service',
        'SERVICE BILL -GST',
        'SERVICE BILL ( NEW)',
      ],
    };

    await tester.pumpWidget(
      MaterialApp(home: Scaffold(body: SettingsPage(controller: controller))),
    );
    await tester.pump();

    expect(find.text('Hirise Invoice Service'), findsOneWidget);
    expect(find.text('SERVICE BILL -GST'), findsOneWidget);

    final first = tester.getTopLeft(find.text('Hirise Invoice Service'));
    final second = tester.getTopLeft(find.text('SERVICE BILL -GST'));
    expect(second.dx, greaterThan(first.dx));
    expect(second.dy, first.dy);
  });
}
