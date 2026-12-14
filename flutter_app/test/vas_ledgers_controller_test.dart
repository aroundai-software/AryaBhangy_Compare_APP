import 'package:aryabhangy_compare/bridge/python_bridge.dart';
import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:fake_async/fake_async.dart';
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

void main() {
  late FakePythonBridge bridge;
  late CompareController controller;

  setUp(() async {
    bridge = FakePythonBridge();
    controller = CompareController(bridge: bridge);
    await controller.start();
    // Clear the ready state from start()'s list request so tests control replies.
    bridge.emit({
      'event': 'vas_ledgers.loaded',
      'rows': <Map<String, dynamic>>[],
      'words': <String>[],
      'source': 'remote',
      'note': '',
    });
    bridge.sent.clear();
  });

  tearDown(() async {
    await controller.disposeBridge();
  });

  test('save shows the ledger on the table before the worker replies', () {
    controller.saveVasLedger(id: '', ledgerName: 'AMC', vasName: 'AMC');

    expect(controller.vasLedgers, hasLength(1));
    expect(controller.vasLedgers.single.ledgerName, 'AMC');
    expect(controller.vasLedgers.single.vasName, 'AMC');
    expect(bridge.sent.single['action'], 'save');
    expect(bridge.sent.single['client_id'], isNotEmpty);
  });

  test('duplicate ledger is refused before sending', () {
    controller.saveVasLedger(id: '', ledgerName: 'AMC', vasName: 'AMC');
    bridge.sent.clear();

    expect(
      controller.vasLedgerProblem(id: '', ledgerName: 'amc', vasName: 'Other'),
      'That ledger is already on the list.',
    );
    controller.saveVasLedger(id: '', ledgerName: 'amc', vasName: 'Other');

    expect(controller.vasLedgers, hasLength(1));
    expect(bridge.sent, isEmpty);
  });

  test('remove hides the ledger before the worker replies', () {
    controller.saveVasLedger(id: '', ledgerName: 'AMC', vasName: 'AMC');
    final clientId = controller.vasLedgers.single.id;
    bridge.emit({
      'event': 'vas_ledgers.loaded',
      'rows': [
        {
          'id': 'server-1',
          'ledger_name': 'AMC',
          'vas_name': 'AMC',
          'updated_at': '2026-12-12T10:00:00+05:30',
        },
      ],
      'words': <String>[],
      'source': 'remote',
      'note': '',
      'client_id': clientId,
    });
    expect(controller.vasLedgers.single.id, 'server-1');
    bridge.sent.clear();

    controller.removeVasLedger('server-1');

    expect(controller.vasLedgers, isEmpty);
    expect(bridge.sent.single['action'], 'remove');
    expect(bridge.sent.single['id'], 'server-1');
  });

  test('a late saved-copy list does not flash a removed ledger back', () {
    bridge.emit({
      'event': 'vas_ledgers.loaded',
      'rows': [
        {
          'id': 'server-1',
          'ledger_name': 'AMC',
          'vas_name': 'AMC',
          'updated_at': '2026-12-12T10:00:00+05:30',
        },
      ],
      'words': <String>[],
      'source': 'remote',
      'note': '',
    });
    expect(controller.vasLedgers, hasLength(1));

    controller.removeVasLedger('server-1');
    expect(controller.vasLedgers, isEmpty);

    bridge.emit({
      'event': 'vas_ledgers.loaded',
      'rows': [
        {
          'id': 'server-1',
          'ledger_name': 'AMC',
          'vas_name': 'AMC',
          'updated_at': '2026-12-12T10:00:00+05:30',
        },
      ],
      'words': <String>[],
      'source': 'copy',
      'note': '',
    });
    expect(controller.vasLedgers, isEmpty);

    bridge.emit({
      'event': 'vas_ledgers.loaded',
      'rows': [
        {
          'id': 'server-1',
          'ledger_name': 'AMC',
          'vas_name': 'AMC',
          'updated_at': '2026-12-12T10:00:00+05:30',
        },
      ],
      'words': <String>[],
      'source': 'remote',
      'note': '',
      'client_id': 'server-1',
    });
    expect(controller.vasLedgers, isEmpty);
  });

  test('first list load unlocks if the worker never replies', () {
    fakeAsync((async) {
      final localBridge = FakePythonBridge();
      final local = CompareController(bridge: localBridge);

      expect(local.vasLedgersReady, isFalse);
      local.loadVasLedgers();
      expect(local.loadingVasLedgers, isTrue);

      async.elapse(const Duration(seconds: 8));

      expect(local.loadingVasLedgers, isFalse);
      expect(local.vasLedgersReady, isTrue);
      expect(local.vasLedgerNote, contains('could not be reached'));
      local.disposeBridge();
    });
  });

  test('skips a fresh list reload within two minutes', () {
    bridge.sent.clear();
    controller.loadVasLedgers();
    expect(bridge.sent, isEmpty);

    controller.loadVasLedgers(force: true);
    expect(bridge.sent, hasLength(1));
    expect(bridge.sent.single['action'], 'list');
  });

  test('forced refresh shows a short updated note then clears it', () {
    fakeAsync((async) {
      controller.loadVasLedgers(force: true);
      expect(controller.loadingVasLedgers, isTrue);

      bridge.emit({
        'event': 'vas_ledgers.loaded',
        'rows': <Map<String, dynamic>>[],
        'words': <String>[],
        'source': 'remote',
        'note': '',
      });

      expect(controller.loadingVasLedgers, isFalse);
      expect(controller.vasLedgerNote, CompareController.vasListUpdatedNote);

      async.elapse(const Duration(seconds: 3));
      expect(controller.vasLedgerNote, isEmpty);
    });
  });
}
