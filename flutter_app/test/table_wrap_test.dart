import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/ui/jobs_result_table.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';

OutcomeRow _row({
  required String service,
  required String status,
  required String customer,
  required String model,
}) {
  return OutcomeRow(
    mark: 'Added to track',
    category: '',
    jobCard: '001876',
    vehicle: 'KL63G7608',
    customer: customer,
    when: '09 Sep 2026 and 24 Sep 2026',
    adviser: 'Jerin George',
    branch: 'Angamaly',
    reason: '',
    tallyBills: '',
    trackBill: '1001',
    amount: '2200.10',
    status: status,
    service: service,
    phone: '9847000001',
    model: model,
    booking: 'Booked (Call Center)',
    technician: 'Ganga Krishnan',
    labour: '500',
    spares: '600',
    vas: '',
    payment: 'Cash',
    items: '',
  );
}

void main() {
  testWidgets('long SERVICE, STATUS, CUSTOMER and MODEL show in full', (tester) async {
    tester.view.physicalSize = const Size(2800, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    const values = [
      'Repair Job and Hirise Invoice Service',
      'FREE 03 and Hirise Invoice Service',
      'Ready For Delivery',
      'SAJEEV ITTYYACHAN and SAJEEV KL63G7608',
      'ACTIVA 6G DLX OBD2 and SHINE 100 DRUM',
    ];
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: JobsResultTable(
            rows: [
              _row(
                service: values[0],
                status: values[2],
                customer: values[3],
                model: values[4],
              ),
              _row(
                service: values[1],
                status: 'Received',
                customer: 'GEO MJ',
                model: 'Activa',
              ),
            ],
            emptyLabel: 'No rows',
          ),
        ),
      ),
    );
    await tester.pump();

    for (final value in values) {
      final text = find.text(value);
      expect(text, findsOneWidget, reason: value);
      final paragraph = tester.renderObject<RenderParagraph>(
        find.descendant(of: text, matching: find.byType(RichText)),
      );
      expect(paragraph.didExceedMaxLines, isFalse, reason: value);
      final needed = paragraph.getMinIntrinsicHeight(paragraph.size.width);
      expect(needed, lessThanOrEqualTo(paragraph.size.height + 0.5), reason: value);
      expect(paragraph.size.height, lessThan(JobsResultTable.rowHeight), reason: value);
    }
    expect(tester.takeException(), isNull);
  });

  testWidgets('the date column labels Job card date and Tally bill date', (tester) async {
    tester.view.physicalSize = const Size(800, 400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final row = _row(
      service: 'Hirise Invoice Service',
      status: 'Received',
      customer: 'AMAL',
      model: 'Activa',
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: JobsResultTable(
            rows: [
              OutcomeRow(
                mark: row.mark,
                category: row.category,
                jobCard: row.jobCard,
                vehicle: row.vehicle,
                customer: row.customer,
                when: row.when,
                adviser: row.adviser,
                branch: row.branch,
                reason: row.reason,
                tallyBills: row.tallyBills,
                trackBill: row.trackBill,
                amount: row.amount,
                status: row.status,
                service: row.service,
                phone: row.phone,
                model: row.model,
                booking: row.booking,
                technician: row.technician,
                labour: row.labour,
                spares: row.spares,
                vas: row.vas,
                payment: row.payment,
                items: row.items,
                sheetWhen: '25 Sep 2026',
                tallyWhen: '28 Sep 2026',
                sheetKnown: true,
              ),
            ],
            emptyLabel: 'No rows',
          ),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('Job card date'), findsOneWidget);
    expect(find.text('25 Sep 2026'), findsOneWidget);
    expect(find.text('Tally bill date'), findsOneWidget);
    expect(find.text('28 Sep 2026'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
