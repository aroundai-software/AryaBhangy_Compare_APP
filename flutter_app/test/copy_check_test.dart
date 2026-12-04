import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/ui/check_review.dart';
import 'package:aryabhangy_compare/ui/copyable.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

OutcomeRow _row(int n) {
  return OutcomeRow(
    mark: statusCheck,
    category: '',
    jobCard: 'JC-00$n',
    vehicle: 'KL63L000$n',
    customer: 'Customer $n',
    when: '24 Sep 2026',
    adviser: 'Delsy Anil',
    branch: 'Angamaly',
    reason: 'Totals differ between the Tracksheet and Tally.',
    tallyBills: 'SB-$n',
    trackBill: '100$n',
    amount: '2200$n.10',
    status: 'Received',
    service: 'Paid Service',
    phone: '98470000$n',
    model: 'Activa',
    booking: 'Walk-in',
    technician: 'Sooraj',
    labour: '50$n',
    spares: '60$n',
    vas: '',
    payment: 'Cash',
    items: 'BOLT DS5056\nWASHER DS5057',
  );
}

void main() {
  final copied = <String>[];

  setUp(() {
    copied.clear();
    resetHighlightedCopy();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') {
        final args = Map<String, dynamic>.from(call.arguments as Map);
        copied.add('${args['text']}');
      }
      return null;
    });
  });

  tearDown(() {
    resetHighlightedCopy();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, null);
  });

  Future<void> rightClickCopy(
    WidgetTester tester,
    Offset at,
    String expected, {
    int hold = 150,
  }) async {
    final gesture = await tester.startGesture(
      at,
      kind: PointerDeviceKind.mouse,
      buttons: kSecondaryMouseButton,
    );
    await tester.pump(Duration(milliseconds: hold));
    await gesture.up();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('Copy'), findsOneWidget, reason: '$expected held $hold ms');
    await tester.tap(find.text('Copy'));
    await tester.pump();
    expect(copied.last, expected);
  }

  testWidgets(
    'Check manually: right-click copies each value, a click still selects',
    (tester) async {
      tester.view.physicalSize = const Size(1400, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SelectionArea(
              contextMenuBuilder: copyContextMenu,
              child: TextHoverCursor(
                child: CheckWorkbench(
                  rows: [for (var i = 1; i <= 3; i++) _row(i)],
                  vouchers: const [],
                  canWrite: true,
                  isWritten: (_) => false,
                  onWrite: (_) {},
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      for (final hold in const [40, 150, 400]) {
        await rightClickCopy(
          tester,
          tester.getCenter(find.text('JC-002').first),
          'JC-002',
          hold: hold,
        );
        await rightClickCopy(
          tester,
          tester.getCenter(find.text('KL63L0002')),
          'KL63L0002',
          hold: hold,
        );
      }
      await rightClickCopy(
        tester,
        tester.getCenter(find.text('Customer 3').first),
        'Customer 3',
      );

      final card = find
          .ancestor(of: find.text('Customer 2').first, matching: find.byType(InkWell))
          .first;
      await rightClickCopy(
        tester,
        tester.getRect(card).centerRight - const Offset(12, 0),
        'JC-002',
      );

      expect(find.text('JC-002'), findsOneWidget);
      await tester.tap(find.text('JC-002'));
      await tester.pump();
      expect(find.text('JC-002'), findsNWidgets(2));

      await rightClickCopy(tester, tester.getCenter(find.text('JC-002').last), 'JC-002', hold: 400);
      await rightClickCopy(tester, tester.getCenter(find.text('1002')), '1002');
      await rightClickCopy(tester, tester.getCenter(find.text('502')), '502');
      await rightClickCopy(tester, tester.getCenter(find.text('Delsy Anil')), 'Delsy Anil');
      await rightClickCopy(
        tester,
        tester.getCenter(find.text('ITEMS (2)')),
        'BOLT DS5056\nWASHER DS5057',
      );
      await rightClickCopy(tester, tester.getCenter(find.text('WASHER DS5057')), 'WASHER DS5057');

      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      expect(find.text('Copy'), findsNothing);
      expect(tester.takeException(), isNull);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );
}
