import 'dart:io';

import 'package:aryabhangy_compare/bridge/python_bridge.dart';
import 'package:aryabhangy_compare/models/compare_models.dart';
import 'package:aryabhangy_compare/services/result_store.dart';
import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:flutter_test/flutter_test.dart';

class FakePythonBridge extends PythonBridge {
  final List<Map<String, dynamic>> sent = <Map<String, dynamic>>[];

  @override
  Future<void> start() async {}

  @override
  Future<void> stop() async {}

  @override
  void send(Map<String, dynamic> command) {
    sent.add(Map<String, dynamic>.from(command));
  }

  void emit(Map<String, dynamic> event) {
    onEvent?.call(event);
  }
}

VoucherRowView claimVoucher({
  String number = 'HQ/CP/105/26-27',
  String branch = 'Aluva',
}) {
  return VoucherRowView(
    voucherNumber: number,
    when: '20 Aug 2026',
    branch: branch,
    registration: 'KL40X3520',
    jobCard: '',
    hasJobCard: false,
    labour: '',
    spares: '24207.61',
    vas: '',
    items: '',
    note: 'Claim bill. This vehicle is on more than one job card.',
    voucherType: 'Claim Bill-Parts',
    jobCardRow: '',
    total: '28585',
    customer: 'UNITED INDIA',
    ledgers: '',
    status: 'Check manually',
    readAt: '',
    matchedSheetRowId: 0,
    ledgerLines: '',
  );
}

void main() {
  late FakePythonBridge bridge;
  late CompareController controller;
  late Directory tempRoot;
  late ResultStore store;

  setUp(() async {
    tempRoot = await Directory.systemTemp.createTemp('reconix_voucher_fb_');
    store = ResultStore(rootPath: tempRoot.path);
    bridge = FakePythonBridge();
    controller = CompareController(bridge: bridge, store: store);
    await controller.start();
    bridge.sent.clear();
    controller.setConnectionFields(
      '9000',
      'https://aryabhangytracksheetdemo.vercel.app',
    );
    bridge.emit({'event': 'settings.applied', 'save_site': true});
    controller.setAllowPracticeSave(true);
    bridge.sent.clear();
  });

  tearDown(() async {
    await controller.disposeBridge();
    // Let any fire-and-forget disk save finish before deleting the temp root.
    await Future<void>.delayed(const Duration(milliseconds: 80));
    try {
      if (await tempRoot.exists()) {
        await tempRoot.delete(recursive: true);
      }
    } catch (_) {}
  });

  test('claim write tracks Writing then Written without blocking canSavePractice',
      () async {
    final voucher = claimVoucher();
    final other = claimVoucher(number: 'HQ/CP/106/26-27');

    expect(controller.canSavePractice, isTrue);
    expect(controller.canWriteToPractice, isTrue);

    controller.writeClaimVouchers(vouchers: [voucher], runId: 'run-1');

    expect(controller.writing, isTrue);
    expect(controller.canWriteToPractice, isFalse);
    expect(controller.canSavePractice, isTrue);
    expect(controller.isVoucherWriting(voucher), isTrue);
    expect(controller.isVoucherWriting(other), isFalse);
    expect(controller.wasVoucherWritten(voucher, runId: 'run-1'), isFalse);
    expect(
      bridge.sent.single['cmd'],
      'tracksheet.write_vouchers',
    );

    bridge.emit({
      'event': 'tracksheet.vouchers_written',
      'updated': 1,
      'failed': <Map<String, dynamic>>[],
      'claims_only': true,
    });

    expect(controller.writing, isFalse);
    expect(controller.writingVoucherKeys, isEmpty);
    expect(controller.isVoucherWriting(voucher), isFalse);
    expect(controller.wasVoucherWritten(voucher, runId: 'run-1'), isTrue);
    expect(controller.wasVoucherWritten(other, runId: 'run-1'), isFalse);
    expect(controller.writeStatus, contains('Wrote 1'));
    expect(controller.lastError, isNull);
    expect(
      controller.claimVoucherWriteCount([voucher, other], runId: 'run-1'),
      1,
    );
    await Future<void>.delayed(const Duration(milliseconds: 50));
  });

  test('failed voucher is not marked Written', () async {
    final voucher = claimVoucher();
    controller.writeClaimVouchers(vouchers: [voucher], runId: 'run-2');
    bridge.emit({
      'event': 'tracksheet.vouchers_written',
      'updated': 0,
      'failed': [
        {
          'voucher_number': voucher.voucherNumber,
          'branch': voucher.branch,
          'error': 'Could not write that voucher.',
        },
      ],
      'claims_only': true,
    });

    expect(controller.wasVoucherWritten(voucher, runId: 'run-2'), isFalse);
    expect(controller.lastError, isNotNull);
  });

  test('write error clears writing voucher keys', () async {
    final voucher = claimVoucher();
    controller.writeClaimVouchers(vouchers: [voucher], runId: 'run-3');
    expect(controller.writingVoucherKeys, isNotEmpty);

    bridge.emit({
      'event': 'error',
      'message': 'Turn on saving for the Tracksheet in Settings.',
    });

    expect(controller.writing, isFalse);
    expect(controller.writingVoucherKeys, isEmpty);
    expect(controller.wasVoucherWritten(voucher, runId: 'run-3'), isFalse);
  });

  test('written claim status reloads after a restart', () async {
    final root = await Directory.systemTemp.createTemp('reconix_written_v_');
    addTearDown(() async {
      try {
        if (await root.exists()) {
          await root.delete(recursive: true);
        }
      } catch (_) {}
    });

    final store = ResultStore(rootPath: root.path);
    final firstBridge = FakePythonBridge();
    final first = CompareController(bridge: firstBridge, store: store);
    await first.start();
    firstBridge.emit({'event': 'settings.applied', 'save_site': true});
    first.setAllowPracticeSave(true);

    final voucher = claimVoucher();
    first.writeClaimVouchers(vouchers: [voucher], runId: 'run-persist');
    firstBridge.emit({
      'event': 'tracksheet.vouchers_written',
      'updated': 1,
      'failed': <Map<String, dynamic>>[],
      'claims_only': true,
    });
    expect(first.wasVoucherWritten(voucher, runId: 'run-persist'), isTrue);

    // Disk save is fire-and-forget; wait until the run key is on disk.
    final key = first.voucherWriteKey(voucher);
    var persisted = false;
    for (var i = 0; i < 40; i++) {
      final loaded = await store.loadWrittenVoucherKeys();
      if (loaded['run-persist']?.contains(key) == true) {
        persisted = true;
        break;
      }
      await Future<void>.delayed(const Duration(milliseconds: 25));
    }
    expect(persisted, isTrue);
    await first.disposeBridge();

    final secondBridge = FakePythonBridge();
    final second = CompareController(bridge: secondBridge, store: store);
    await second.start();
    expect(second.wasVoucherWritten(voucher, runId: 'run-persist'), isTrue);
    await second.disposeBridge();
  });
}
