import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/ui/check_review.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

OutcomeRow _row({
  required String jobCard,
  required String customer,
  required String reason,
}) {
  return OutcomeRow(
    mark: statusCheck,
    category: '',
    jobCard: jobCard,
    vehicle: 'KL41N4584',
    customer: customer,
    when: '21 Aug 2026',
    adviser: 'Roshan',
    branch: 'Aluva',
    reason: reason,
    tallyBills: 'KL10000126004054',
    trackBill: '',
    amount: '646.04',
    status: 'Received',
    service: 'Repair Job',
    phone: '',
    model: 'Activa',
    booking: 'Walk-in',
    technician: 'Achu',
    labour: '',
    spares: '516.21',
    vas: '',
    payment: '',
    items: '',
  );
}

void main() {
  testWidgets('only the first check group starts open', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CheckWorkbench(
            rows: [
              _row(
                jobCard: '004614',
                customer: 'Later Group',
                reason:
                    'This job card and vehicle are on the Tracksheet more than once. Nothing was changed.',
              ),
              _row(
                jobCard: '004546',
                customer: 'First Group',
                reason: 'Totals differ between the Tracksheet and Tally.',
              ),
            ],
            vouchers: const [],
            canWrite: false,
            isWritten: (_) => false,
            onWrite: (_) {},
          ),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('First Group'), findsWidgets);
    expect(find.text('Later Group'), findsNothing);
    expect(find.text('Open · JC 004614'), findsNothing);

    await tester.tap(find.text('Duplicate on the Tracksheet').first);
    await tester.pump();
    expect(find.text('Later Group'), findsWidgets);

    await tester.tap(find.text('Later Group').first);
    await tester.pump();
    await tester.tap(find.text('Duplicate on the Tracksheet').first);
    await tester.pump();

    expect(find.text('Open · JC 004614'), findsOneWidget);
    expect(find.text('First Group'), findsWidgets);
  });
}
