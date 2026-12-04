import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/ui/copyable.dart';
import 'package:aryabhangy_compare/ui/jobs_result_table.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

OutcomeRow _row(int n) {
  return OutcomeRow(
    mark: 'Added to track',
    category: '',
    jobCard: 'JC-00$n',
    vehicle: 'KL63L000$n',
    customer: 'Customer $n',
    when: '24 Sep 2026',
    adviser: 'Delsy Anil',
    branch: 'Angamaly',
    reason: '',
    tallyBills: '',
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
    vas: 'Paid Service',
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

  testWidgets(
    'held right-clicks on table cells always offer Copy for that cell',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SelectionArea(
              contextMenuBuilder: copyContextMenu,
              child: TextHoverCursor(
                child: JobsResultTable(
                  rows: [for (var i = 1; i <= 4; i++) _row(i)],
                  emptyLabel: 'No rows',
                  onWrite: (_) {},
                ),
              ),
            ),
          ),
        ),
      );
      await tester.pump();

      final cells = {
        'JC-002': 'JC-002',
        'KL63L0003': 'KL63L0003',
        'Customer 1': 'Customer 1',
        'Activa': 'Activa',
      };
      for (final hold in const [40, 150, 400]) {
        for (final entry in cells.entries) {
          final target = find.text(entry.key).first;
          final gesture = await tester.startGesture(
            tester.getCenter(target),
            kind: PointerDeviceKind.mouse,
            buttons: kSecondaryMouseButton,
          );
          await tester.pump(Duration(milliseconds: hold));
          await gesture.up();
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 200));
          expect(
            find.text('Copy'),
            findsOneWidget,
            reason: '${entry.key} held $hold ms',
          );
          await tester.tap(find.text('Copy'));
          await tester.pump();
          expect(copied.last, entry.value);
        }
      }
      expect(tester.takeException(), isNull);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );
}
