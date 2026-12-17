import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:intl/intl.dart';

import '../bridge/python_bridge.dart';
import '../models/compare_models.dart';
import '../ui/check_review.dart';
import '../services/result_store.dart';
import '../services/settings_store.dart';

const allBranches = 'All branches';

/// To date of the latest finished compare for this Tally company and branch.
String? latestToFor({
  required String company,
  required String branch,
  required List<HistoryRunSummary> runs,
  CompareResultView? pending,
}) {
  HistoryRunSummary? best;
  for (final run in runs) {
    if (!_sameText(run.company, company) || !_sameText(run.branch, branch)) {
      continue;
    }
    if (run.to.trim().isEmpty) {
      continue;
    }
    if (best == null || _savedAfter(run.savedAtTime, best.savedAtTime)) {
      best = run;
    }
  }
  var to = best?.to;
  var bestSaved = best?.savedAtTime;
  if (pending != null &&
      _sameText(pending.company, company) &&
      _sameText(pending.branch, branch) &&
      pending.to.trim().isNotEmpty) {
    final pendingSaved = DateTime.tryParse(pending.savedAt);
    if (pendingSaved == null || _savedAfter(pendingSaved, bestSaved)) {
      to = pending.to;
    }
  }
  final text = (to ?? '').trim();
  return text.isEmpty ? null : text;
}

bool _sameText(String left, String right) => left.trim() == right.trim();

/// Shown when the selected branch is not linked to the open Tally company.
class BranchCompanyMismatch {
  const BranchCompanyMismatch({
    required this.tally,
    required this.app,
    this.linkedBranch = '',
    this.unlinked = false,
  });

  final String tally;
  final String app;
  final String linkedBranch;
  final bool unlinked;

  static const title = 'Branch and Company opened in tally differ';
  static const unlinkedTitle = 'Tally company not linked';

  String get dialogTitle => unlinked ? unlinkedTitle : title;

  String get body {
    if (unlinked) {
      return 'Tally : $tally\n'
          'App : $app\n\n'
          'Link this company to a Tracksheet branch in Settings.';
    }
    if (linkedBranch.isNotEmpty) {
      return 'Tally : $tally\n'
          'Linked branch : $linkedBranch\n'
          'App : $app\n\n'
          'Choose the correct company or branch (or fix the link in Settings).';
    }
    return 'Tally : $tally\nApp : $app\n\nchoose the correct company or branch';
  }
}

/// Tracksheet branch saved for this exact Tally company name.
String linkedBranchForCompany(
  String companyName,
  Map<String, String> companyBranchByCompany,
) {
  final company = companyName.trim();
  if (company.isEmpty) {
    return '';
  }
  final exact = (companyBranchByCompany[company] ?? '').trim();
  if (exact.isNotEmpty) {
    return exact;
  }
  for (final entry in companyBranchByCompany.entries) {
    if (entry.key.trim().toLowerCase() == company.toLowerCase()) {
      return entry.value.trim();
    }
  }
  return '';
}

/// Other Tally companies already linked to [branch] (excludes [excludingCompany]).
List<String> companiesLinkedToBranch(
  String branch,
  Map<String, String> companyBranchByCompany, {
  String excludingCompany = '',
}) {
  final target = branch.trim().toLowerCase();
  if (target.isEmpty) {
    return const [];
  }
  final exclude = excludingCompany.trim().toLowerCase();
  final names = <String>[
    for (final entry in companyBranchByCompany.entries)
      if (entry.value.trim().toLowerCase() == target &&
          (exclude.isEmpty || entry.key.trim().toLowerCase() != exclude))
        entry.key,
  ];
  names.sort((a, b) => a.toLowerCase().compareTo(b.toLowerCase()));
  return names;
}

/// Saved company→branch pairs, sorted by branch then company.
List<MapEntry<String, String>> sortedCompanyBranchLinks(
  Map<String, String> companyBranchByCompany,
) {
  final entries = [
    for (final entry in companyBranchByCompany.entries)
      if (entry.key.trim().isNotEmpty && entry.value.trim().isNotEmpty)
        MapEntry(entry.key, entry.value.trim()),
  ];
  entries.sort((a, b) {
    final byBranch = a.value.toLowerCase().compareTo(b.value.toLowerCase());
    if (byBranch != 0) {
      return byBranch;
    }
    return a.key.toLowerCase().compareTo(b.key.toLowerCase());
  });
  return entries;
}

/// Null when the compare can start.
BranchCompanyMismatch? branchMismatch({
  required String selected,
  required String companyName,
  required Map<String, String> companyBranchByCompany,
}) {
  final chosen = selected.trim().isEmpty ? allBranches : selected.trim();
  final company = companyName.trim();
  if (company.isEmpty) {
    return BranchCompanyMismatch(
      tally: 'the open company',
      app: chosen,
      unlinked: true,
    );
  }
  final linked = linkedBranchForCompany(company, companyBranchByCompany);
  if (linked.isEmpty) {
    return BranchCompanyMismatch(tally: company, app: chosen, unlinked: true);
  }
  if (chosen != allBranches && chosen.toLowerCase() != linked.toLowerCase()) {
    return BranchCompanyMismatch(
      tally: company,
      app: chosen,
      linkedBranch: linked,
    );
  }
  return null;
}

bool _savedAfter(DateTime? candidate, DateTime? current) {
  if (candidate == null) {
    return false;
  }
  if (current == null) {
    return true;
  }
  return candidate.isAfter(current);
}

class VasLedgerRow {
  const VasLedgerRow({
    required this.id,
    required this.ledgerName,
    required this.vasName,
    required this.updatedAt,
  });

  final String id;
  final String ledgerName;
  final String vasName;
  final String updatedAt;
}

class _VasSave {
  _VasSave({
    required this.clientId,
    required this.ledgerName,
    required this.vasName,
    required this.updatedAt,
    this.previous,
  });

  String clientId;
  String ledgerName;
  String vasName;
  String sentLedger = '';
  String sentVas = '';
  bool inFlight = false;
  bool cancel = false;
  final String updatedAt;
  final VasLedgerRow? previous;
}

String _cleanVasText(String value) => value.trim().replaceAll(RegExp(r'\s+'), ' ');

String _foldVas(String value) => _cleanVasText(value).toLowerCase();

bool _vasSaveRejected(String note) {
  return note == 'That ledger is already on the list.' ||
      note == 'Type the Tally ledger and the Tracksheet VAS.' ||
      note == 'That ledger is not on the list.';
}

class CompareController extends ChangeNotifier {
  CompareController({PythonBridge? bridge, ResultStore? store, SettingsStore? settings})
      : _bridge = bridge ?? PythonBridge(),
        _store = store ?? ResultStore(),
        _settings = settings ?? SettingsStore();

  final PythonBridge _bridge;
  final ResultStore _store;
  final SettingsStore _settings;
  final DateFormat _apiDate = DateFormat('yyyy-MM-dd');
  final DateFormat _uiDate = DateFormat('dd-MM-yyyy');

  bool starting = true;
  bool busy = false;
  bool tallyOnline = false;
  String company = '';
  String status = 'Starting…';
  String selectedDetail = '';
  String selectedMark = statusAdded;
  String selectedBranch = allBranches;
  List<String> branches = const [allBranches];
  DateTime fromDate = DateTime.now();
  DateTime toDate = DateTime.now();
  CompareResultView? result;
  String? lastHistoryRunId;
  String? lastError;
  String tallyPort = defaultTallyPort;
  String website = defaultWebsite;
  bool allowPracticeSave = false;
  bool hostedDemo = false;
  bool originalWritable = false;
  bool checkingConnection = false;
  String connectionNote = '';
  Map<String, List<String>> voucherTypesByCompany = {};
  Map<String, String> companyBranchByCompany = {};
  List<String> availableVoucherTypes = const [];
  Map<String, String> voucherTypeAliases = {};
  String voucherTypesCompany = '';
  bool loadingVoucherTypes = false;
  bool loadingVasLedgers = false;
  bool vasLedgersReady = false;
  List<VasLedgerRow> vasLedgers = const [];
  final Map<String, _VasSave> _vasSaves = {};
  final Map<String, VasLedgerRow> _vasRemoves = {};
  final Set<String> _vasRemoveInFlight = {};
  int _vasClientSeq = 0;
  Timer? _vasLoadTimer;
  Timer? _vasRefreshNoteTimer;
  bool _vasAwaitingRefreshNote = false;
  DateTime? _vasLastRemoteLoad;
  static const _vasFreshFor = Duration(minutes: 2);
  static const vasListUpdatedNote = 'List updated just now.';
  List<String> vasLedgerWords = const [];
  String vasLedgerNote = '';
  Set<String> draftVoucherTypes = {};
  bool writing = false;
  String writeStatus = '';
  String writtenFor = '';
  final Map<String, Set<String>> writtenByRun = {};
  /// Voucher keys (`number|branch`) currently in flight for Tally Vouchers write.
  final Set<String> writingVoucherKeys = <String>{};
  final Set<String> _pendingVoucherKeys = <String>{};
  /// Vouchers written this session, keyed by history run id.
  final Map<String, Set<String>> writtenVouchersByRun = {};

  bool get _localWebsite {
    final host = Uri.tryParse(website.trim())?.host.toLowerCase() ?? '';
    return host == '127.0.0.1' || host == 'localhost';
  }

  bool get liveWebsite {
    final host = Uri.tryParse(website.trim())?.host.toLowerCase() ?? '';
    return host == 'track.aryabhangymotors.com' ||
        host == 'tracksheet.aryabhangymotors.com';
  }

  bool get localWebsite => _localWebsite;

  /// The hosted demo, or the original Tracksheet once its update token is in the app.
  bool get practiceSite => hostedDemo || originalWritable;

  String get writeBlockedNote {
    if (practiceSite && allowPracticeSave) {
      return '';
    }
    if (liveWebsite && !originalWritable) {
      return 'Write stays off for the original Tracksheet until the update token is in the app.';
    }
    if (_localWebsite) {
      return 'Use the demo Tracksheet or the original Tracksheet address.';
    }
    if (!practiceSite) {
      return 'Check connection. Saving turns on for the hosted demo or the original Tracksheet.';
    }
    return 'Turn on Allow saving on the Tracksheet in Settings before writing.';
  }

  List<OutcomeRow> get visibleRows {
    final current = result;
    if (current == null) {
      return const [];
    }
    return current.rows.where((row) => row.mark == selectedMark).toList();
  }

  Future<void> start() async {
    starting = true;
    lastError = null;
    notifyListeners();
    _bridge.onEvent = _handleEvent;
    _bridge.onLog = debugPrint;
    try {
      writtenByRun
        ..clear()
        ..addAll(await _store.loadWrittenKeys());
      writtenVouchersByRun
        ..clear()
        ..addAll(await _store.loadWrittenVoucherKeys());
      final runs = await _store.listHistory();
      if (runs.isNotEmpty) {
        lastHistoryRunId = runs.first.id;
      }
      final saved = await _store.load();
      if (saved != null) {
        result = saved;
        _applyResultFilters(saved);
        selectedMark = _preferredMark(saved);
        status = 'Loaded last saved compare.';
      }
      final settings = await _settings.load();
      tallyPort = settings.tallyPort;
      website = settings.website;
      allowPracticeSave = settings.allowPracticeSave && !_localWebsite;
      voucherTypesByCompany = {
        for (final entry in settings.voucherTypesByCompany.entries)
          entry.key: List<String>.from(entry.value),
      };
      hostedDemo = false;
      companyBranchByCompany = {
        for (final entry in settings.companyBranchByCompany.entries)
          entry.key: entry.value,
      };
      originalWritable = false;
      await _bridge.start();
      if (_settingsProblem() == null) {
        _sendSettings();
      }
      _bridge.send(const {'cmd': 'ping'});
      _bridge.send(const {'cmd': 'branches.load'});
      _bridge.send(const {'cmd': 'vas_ledgers.load', 'action': 'list'});
      if (result == null) {
        status = 'Ready. Open a company in Tally, then run compare.';
      }
    } catch (error) {
      lastError = '$error';
      status = 'Could not start the Python worker.';
    } finally {
      starting = false;
      notifyListeners();
    }
  }

  Future<void> disposeBridge() async {
    _clearVasLoadTimer();
    _clearVasRefreshNoteTimer();
    await _bridge.stop();
  }

  void setBranch(String? value) {
    if (value == null || value.isEmpty) {
      return;
    }
    selectedBranch = value;
    notifyListeners();
  }

  void setFrom(DateTime value) {
    fromDate = DateTime(value.year, value.month, value.day);
    if (toDate.isBefore(fromDate)) {
      toDate = fromDate;
    }
    notifyListeners();
  }

  void setTo(DateTime value) {
    toDate = DateTime(value.year, value.month, value.day);
    if (toDate.isBefore(fromDate)) {
      fromDate = toDate;
    }
    notifyListeners();
  }

  void setConnectionFields(String port, String site) {
    tallyPort = port.trim();
    website = site.trim();
    hostedDemo = false;
    originalWritable = false;
    if (_localWebsite) {
      allowPracticeSave = false;
    }
    notifyListeners();
    if (_settingsProblem() == null) {
      _persistSettings();
    }
  }

  void setAllowPracticeSave(bool value) {
    allowPracticeSave = value && practiceSite;
    notifyListeners();
    _persistSettings();
    _sendSettings();
  }

  void checkConnection() {
    final problem = _settingsProblem();
    if (problem != null) {
      connectionNote = problem;
      notifyListeners();
      return;
    }
    checkingConnection = true;
    connectionNote = '';
    notifyListeners();
    _sendSettings(check: true);
  }

  String? _settingsProblem() {
    final port = int.tryParse(tallyPort.trim());
    if (port == null || port < 1 || port > 65535) {
      return 'Tally port must be from 1 to 65535.';
    }
    final uri = Uri.tryParse(website.trim());
    if (uri == null ||
        (uri.scheme != 'http' && uri.scheme != 'https') ||
        uri.host.isEmpty) {
      return 'Enter a website address starting with http:// or https://.';
    }
    return null;
  }

  void _sendSettings({bool check = false}) {
    _bridge.send({
      'cmd': check ? 'settings.check' : 'settings.apply',
      'tally_port': tallyPort.trim(),
      'website': website.trim(),
      'allow_practice_save': allowPracticeSave && practiceSite,
      'company_branch_by_company': Map<String, String>.from(companyBranchByCompany),
    });
  }

  Future<void> _persistSettings() async {
    try {
      await _settings.save(
        AppSettings(
          tallyPort: tallyPort.trim().isEmpty ? defaultTallyPort : tallyPort.trim(),
          website: website.trim(),
          allowPracticeSave: allowPracticeSave && !_localWebsite,
          voucherTypesByCompany: {
            for (final entry in voucherTypesByCompany.entries)
              entry.key: List<String>.from(entry.value),
          },
          companyBranchByCompany: Map<String, String>.from(companyBranchByCompany),
        ),
      );
    } catch (error) {
      debugPrint('Could not save settings: $error');
    }
  }

  /// Tracksheet branches that can be linked (excludes All branches).
  List<String> get linkableBranches => [
        for (final name in branches)
          if (name.isNotEmpty && name != allBranches) name,
      ];

  String linkedBranchFor(String companyName) =>
      linkedBranchForCompany(companyName, companyBranchByCompany);

  List<String> companiesLinkedTo(String branch, {String excludingCompany = ''}) =>
      companiesLinkedToBranch(
        branch,
        companyBranchByCompany,
        excludingCompany: excludingCompany,
      );

  List<MapEntry<String, String>> get savedCompanyBranchLinks =>
      sortedCompanyBranchLinks(companyBranchByCompany);

  void saveCompanyBranchLink(String branch) {
    final companyName = company.trim();
    final chosen = branch.trim();
    if (companyName.isEmpty || chosen.isEmpty || chosen == allBranches) {
      return;
    }
    companyBranchByCompany[companyName] = chosen;
    notifyListeners();
    _persistSettings();
    _sendSettings();
    _preferCompanyBranch(companyName);
  }

  void clearCompanyBranchLink() => clearCompanyBranchLinkFor(company);

  void clearCompanyBranchLinkFor(String companyName) {
    final name = companyName.trim();
    if (name.isEmpty) {
      return;
    }
    var removed = companyBranchByCompany.remove(name) != null;
    if (!removed) {
      final keys = [
        for (final key in companyBranchByCompany.keys)
          if (key.trim().toLowerCase() == name.toLowerCase()) key,
      ];
      for (final key in keys) {
        companyBranchByCompany.remove(key);
        removed = true;
      }
    }
    if (!removed) {
      return;
    }
    notifyListeners();
    _persistSettings();
    _sendSettings();
  }

  void _acceptSaveSite(bool saveSite) {
    final wasWritable = practiceSite;
    if (_localWebsite) {
      hostedDemo = false;
      originalWritable = false;
      allowPracticeSave = false;
    } else if (liveWebsite) {
      hostedDemo = false;
      originalWritable = saveSite;
      if (!saveSite) {
        allowPracticeSave = false;
      }
    } else {
      originalWritable = false;
      hostedDemo = saveSite;
    }
    notifyListeners();
    if (_localWebsite || (liveWebsite && !saveSite)) {
      _persistSettings();
    }
    if (practiceSite && !wasWritable && allowPracticeSave) {
      _sendSettings();
    }
  }

  void selectMark(String mark) {
    selectedMark = mark;
    selectedDetail = '';
    notifyListeners();
  }

  void selectRow(OutcomeRow row) {
    selectedDetail = row.reason;
    notifyListeners();
  }

  bool get canWriteToPractice => practiceSite && allowPracticeSave && !writing && !busy;

  /// Saving allowed on the practice site (ignores in-flight write). Used so
  /// claim rows do not all disable while one voucher write runs.
  bool get canSavePractice => practiceSite && allowPracticeSave && !busy;

  int writeAllCount(Iterable<OutcomeRow> rows, {String? runId}) =>
      rows.where((row) => _isPendingBulkRow(row, runId)).length;

  int voucherWriteCount(Iterable<VoucherRowView> vouchers, {String? runId}) =>
      vouchers
          .where(
            (row) =>
                row.voucherNumber.trim().isNotEmpty &&
                !wasVoucherWritten(row, runId: runId),
          )
          .length;

  int claimVoucherWriteCount(Iterable<VoucherRowView> vouchers, {String? runId}) =>
      voucherWriteCount(claimBillRows(vouchers), runId: runId);

  bool wasWritten(OutcomeRow row, {String? runId}) {
    final target = runId ?? lastHistoryRunId ?? 'latest';
    return writtenByRun[target]?.contains(_writeKey(row)) ?? false;
  }

  String voucherWriteKey(VoucherRowView row) =>
      '${row.voucherNumber.trim()}|${row.branch.trim()}';

  bool wasVoucherWritten(VoucherRowView row, {String? runId}) {
    final target = runId ?? lastHistoryRunId ?? 'latest';
    return writtenVouchersByRun[target]?.contains(voucherWriteKey(row)) ?? false;
  }

  bool isVoucherWriting(VoucherRowView row) =>
      writingVoucherKeys.contains(voucherWriteKey(row));

  /// True when this job card and vehicle were written on another compare.
  /// The current run's own writes stay on [wasWritten].
  bool writtenEarlier(OutcomeRow row, {String? runId}) {
    if (row.jobCard.isEmpty) {
      return false;
    }
    final key = _writeKey(row);
    final target = runId ?? lastHistoryRunId ?? 'latest';
    for (final entry in writtenByRun.entries) {
      if (entry.key == target) {
        continue;
      }
      if (entry.value.contains(key)) {
        return true;
      }
    }
    return false;
  }

  void writeAll(Iterable<OutcomeRow> rows, {String? runId}) {
    _writeRows(
      rows.where((row) => _isPendingBulkRow(row, runId)).toList(),
      runId: runId,
      bulk: true,
    );
  }

  void writeOne(OutcomeRow row, {String? runId, String vasMode = ''}) {
    if (row.jobCard.isEmpty) {
      lastError = 'That row has no job card to write.';
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    if (!checkRowWriteEnabled(row.reason)) {
      lastError = switch (checkCause(row.reason)) {
        'Zero bill' => 'JC ${row.jobCard} is a zero bill. Nothing was written.',
        'Job Card incomplete' =>
          'JC ${row.jobCard} has no Tally bill. Nothing was written.',
        'Ledger not in the list' =>
          'JC ${row.jobCard} has a ledger or a VAS word that needs confirming. Nothing was written.',
        _ => 'JC ${row.jobCard} is not on the Tracksheet. Nothing was written.',
      };
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    _writeRows([row], runId: runId, bulk: false);
  }

  bool _isBulkRow(OutcomeRow row) =>
      row.jobCard.isNotEmpty &&
      (row.mark == statusAdded || row.allowBulkWrite);

  bool _isPendingBulkRow(OutcomeRow row, String? runId) =>
      _isBulkRow(row) && !wasWritten(row, runId: runId);

  String _writeKey(OutcomeRow row) => '${row.jobCard}|${row.vehicle}';

  void _writeRows(
    List<OutcomeRow> rows, {
    String? runId,
    required bool bulk,
    String vasMode = '',
  }) {
    if (busy || writing) {
      return;
    }
    if (!practiceSite) {
      lastError = writeBlockedNote;
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    if (!allowPracticeSave) {
      lastError = 'Turn on Allow saving on the Tracksheet in Settings.';
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    if (rows.isEmpty) {
      lastError = bulk
          ? 'Nothing to write. No change and Check manually stay off Write all.'
          : 'Choose a job card to write.';
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    writing = true;
    writtenFor = runId ?? lastHistoryRunId ?? 'latest';
    lastError = null;
    final targetCard = rows.first.suggestJobCard.isNotEmpty
        ? rows.first.suggestJobCard
        : rows.first.jobCard;
    writeStatus = bulk
        ? 'Writing ${rows.length} job cards to the Tracksheet…'
        : 'Writing JC $targetCard to the Tracksheet…';
    status = writeStatus;
    notifyListeners();
    // Job Cards only — vouchers use writeVouchers / writeClaimVouchers.
    _bridge.send({
      'cmd': 'tracksheet.write',
      'website': website.trim(),
      'allow_practice_save': true,
      'rows': [
        for (final row in rows)
          {
            'key': _writeKey(row),
            'job_card': row.suggestJobCard.isNotEmpty
                ? row.suggestJobCard
                : row.jobCard,
            'vehicle': row.suggestVehicle.isNotEmpty
                ? row.suggestVehicle
                : row.vehicle,
            'reason': row.reason,
            'tally_bills': row.tallyBills,
            'bill': row.trackBill,
            'labour': row.labour,
            'spares': row.spares,
            'total': row.amount,
            'vas': row.vas,
            'vas_mode': vasMode,
            'sheet_vas': row.sheetVas,
            'bill_date': row.tallyWhen,
            'sheet_row_id': row.sheetRowId,
          },
      ],
    });
  }

  /// All vouchers from this run → Tally Vouchers (880 / demo). No Job Cards.
  void writeVouchers({
    Iterable<VoucherRowView>? vouchers,
    String? runId,
  }) {
    _writeVoucherRows(
      vouchers ?? result?.vouchers ?? const <VoucherRowView>[],
      runId: runId,
      claimsOnly: false,
    );
  }

  /// Claim Bill-Labour / Parts only → Tally Vouchers. No Job Cards.
  void writeClaimVouchers({
    Iterable<VoucherRowView>? vouchers,
    String? runId,
  }) {
    final source = vouchers ?? result?.vouchers ?? const <VoucherRowView>[];
    _writeVoucherRows(
      claimBillRows(source),
      runId: runId,
      claimsOnly: true,
    );
  }

  void _writeVoucherRows(
    Iterable<VoucherRowView> vouchers, {
    String? runId,
    required bool claimsOnly,
  }) {
    if (busy || writing) {
      return;
    }
    if (!practiceSite) {
      lastError = writeBlockedNote;
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    if (!allowPracticeSave) {
      lastError = 'Turn on Allow saving on the Tracksheet in Settings.';
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    final payload = [
      for (final voucher in vouchers)
        if (voucher.voucherNumber.trim().isNotEmpty) voucher.toJson(),
    ];
    if (payload.isEmpty) {
      lastError = claimsOnly
          ? 'No claim bills to write.'
          : 'No vouchers to write.';
      writeStatus = lastError!;
      status = lastError!;
      notifyListeners();
      return;
    }
    writing = true;
    writtenFor = runId ?? lastHistoryRunId ?? 'latest';
    writingVoucherKeys
      ..clear()
      ..addAll({
        for (final voucher in vouchers)
          if (voucher.voucherNumber.trim().isNotEmpty) voucherWriteKey(voucher),
      });
    _pendingVoucherKeys
      ..clear()
      ..addAll(writingVoucherKeys);
    lastError = null;
    writeStatus = claimsOnly
        ? 'Writing ${payload.length} claim bill(s) to Tally Vouchers…'
        : 'Writing ${payload.length} voucher(s) to Tally Vouchers…';
    status = writeStatus;
    notifyListeners();
    _bridge.send({
      'cmd': 'tracksheet.write_vouchers',
      'website': website.trim(),
      'allow_practice_save': true,
      'claims_only': claimsOnly,
      'vouchers': payload,
    });
  }

  Future<BranchCompanyMismatch?> syncFromLast() async {
    if (busy) {
      return null;
    }
    if (!tallyOnline || company.isEmpty) {
      lastError =
          'Tally is offline, or no company is loaded. Open a company in Tally first.';
      status = lastError!;
      notifyListeners();
      return null;
    }
    final typesPrompt = voucherTypesPrompt;
    if (typesPrompt.isNotEmpty) {
      lastError = typesPrompt;
      status = typesPrompt;
      notifyListeners();
      return null;
    }
    final branch = _syncBranch();
    if (branch == null) {
      lastError =
          'Choose the branch for this Tally company. Run from last continues that branch only.';
      status = lastError!;
      notifyListeners();
      return null;
    }
    final runs = await _store.listHistory();
    final lastText = latestToFor(
      company: company,
      branch: branch,
      runs: runs,
      pending: result,
    );
    final last = lastText == null ? null : DateTime.tryParse(lastText);
    if (last == null) {
      lastError =
          'Run a compare with dates first for $branch. Run from last continues the day after that.';
      status = lastError!;
      notifyListeners();
      return null;
    }
    final lastDay = DateTime(last.year, last.month, last.day);
    final start = lastDay.add(const Duration(days: 1));
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    if (start.isAfter(today)) {
      lastError = 'Nothing new for $branch since ${formatDate(lastDay)}.';
      status = lastError!;
      notifyListeners();
      return null;
    }
    selectedBranch = branch;
    fromDate = start;
    toDate = today;
    return runCompare();
  }

  void loadVasLedgers({bool force = false}) {
    if (!force &&
        vasLedgersReady &&
        _vasLastRemoteLoad != null &&
        DateTime.now().difference(_vasLastRemoteLoad!) < _vasFreshFor) {
      return;
    }
    // First open and Refresh both show busy; quiet background skips stay quiet.
    if (!vasLedgersReady || force) {
      loadingVasLedgers = true;
      if (force && vasLedgersReady) {
        _vasAwaitingRefreshNote = true;
        _clearVasRefreshNoteTimer();
        if (vasLedgerNote == vasListUpdatedNote) {
          vasLedgerNote = '';
        }
      }
      _vasLoadTimer?.cancel();
      _vasLoadTimer = Timer(const Duration(seconds: 8), _onVasLoadTimedOut);
      notifyListeners();
    }
    try {
      _bridge.send(const {'cmd': 'vas_ledgers.load', 'action': 'list'});
    } on StateError catch (_) {
      // Worker not up yet (tests, brief restart) — unlock the page, don't crash UI.
      _vasAwaitingRefreshNote = false;
      _clearVasLoadTimer();
      loadingVasLedgers = false;
      if (!vasLedgersReady) {
        vasLedgersReady = true;
        if (vasLedgerNote.trim().isEmpty) {
          vasLedgerNote =
              'Showing the last downloaded list. The shared list could not be reached.';
        }
      }
      notifyListeners();
    }
  }

  void _onVasLoadTimedOut() {
    _vasLoadTimer = null;
    _vasAwaitingRefreshNote = false;
    if (!loadingVasLedgers && vasLedgersReady) {
      return;
    }
    loadingVasLedgers = false;
    vasLedgersReady = true;
    if (vasLedgerNote.trim().isEmpty) {
      vasLedgerNote =
          'Showing the last downloaded list. The shared list could not be reached.';
    }
    notifyListeners();
  }

  void _clearVasLoadTimer() {
    _vasLoadTimer?.cancel();
    _vasLoadTimer = null;
  }

  void _clearVasRefreshNoteTimer() {
    _vasRefreshNoteTimer?.cancel();
    _vasRefreshNoteTimer = null;
  }

  void _scheduleVasRefreshNoteClear() {
    _clearVasRefreshNoteTimer();
    _vasRefreshNoteTimer = Timer(const Duration(seconds: 3), () {
      _vasRefreshNoteTimer = null;
      if (vasLedgerNote == vasListUpdatedNote) {
        vasLedgerNote = '';
        notifyListeners();
      }
    });
  }

  /// Empty text or a ledger already on the list. Null when Save can go ahead.
  String? vasLedgerProblem({
    required String id,
    required String ledgerName,
    required String vasName,
  }) {
    final name = _cleanVasText(ledgerName);
    final word = _cleanVasText(vasName);
    if (name.isEmpty || word.isEmpty) {
      return 'Type the Tally ledger and the Tracksheet VAS.';
    }
    final folded = _foldVas(name);
    final duplicate = vasLedgers.any(
      (row) => row.id != id && _foldVas(row.ledgerName) == folded,
    );
    if (duplicate) {
      return 'That ledger is already on the list.';
    }
    return null;
  }

  void saveVasLedger({
    required String id,
    required String ledgerName,
    required String vasName,
  }) {
    final problem = vasLedgerProblem(id: id, ledgerName: ledgerName, vasName: vasName);
    if (problem != null) {
      vasLedgerNote = problem;
      notifyListeners();
      return;
    }
    final name = _cleanVasText(ledgerName);
    final word = _cleanVasText(vasName);
    final clientId = id.isEmpty ? _newVasClientId() : id;
    final folded = _foldVas(name);
    _vasRemoves.removeWhere(
      (key, row) => key == id || key == clientId || _foldVas(row.ledgerName) == folded,
    );
    _vasRemoveInFlight.removeWhere((key) => !_vasRemoves.containsKey(key));
    final existing = _vasSaves[clientId];
    if (existing != null && existing.inFlight) {
      existing.ledgerName = name;
      existing.vasName = word;
    } else {
      VasLedgerRow? previous;
      for (final row in vasLedgers) {
        if (row.id == clientId) {
          previous = row;
          break;
        }
      }
      final save = existing ??
          _VasSave(
            clientId: clientId,
            ledgerName: name,
            vasName: word,
            updatedAt: DateTime.now().toLocal().toIso8601String(),
            previous: previous,
          );
      save.ledgerName = name;
      save.vasName = word;
      save.sentLedger = name;
      save.sentVas = word;
      save.inFlight = true;
      _vasSaves[clientId] = save;
      _sendVasSave(save, serverId: id);
    }
    vasLedgerNote = '';
    vasLedgersReady = true;
    vasLedgers = _withPending([
      for (final row in vasLedgers)
        if (row.id != clientId && _foldVas(row.ledgerName) != folded) row,
    ]);
    notifyListeners();
  }

  String _newVasClientId() {
    _vasClientSeq += 1;
    return 'local-$_vasClientSeq-${DateTime.now().microsecondsSinceEpoch}';
  }

  void _sendVasSave(_VasSave save, {required String serverId}) {
    _bridge.send({
      'cmd': 'vas_ledgers.load',
      'action': 'save',
      'id': serverId,
      'client_id': save.clientId,
      'ledger_name': save.ledgerName,
      'vas_name': save.vasName,
    });
  }

  List<VasLedgerRow> _withPending(List<VasLedgerRow> rows) {
    bool covered(VasLedgerRow row) {
      if (_vasRemoves.containsKey(row.id)) {
        return true;
      }
      for (final removed in _vasRemoves.values) {
        if (_foldVas(removed.ledgerName) == _foldVas(row.ledgerName)) {
          return true;
        }
      }
      for (final save in _vasSaves.values) {
        if (save.cancel) {
          continue;
        }
        if (row.id == save.clientId || _foldVas(row.ledgerName) == _foldVas(save.ledgerName)) {
          return true;
        }
        if (save.sentLedger.isNotEmpty && _foldVas(row.ledgerName) == _foldVas(save.sentLedger)) {
          return true;
        }
      }
      return false;
    }

    final merged = <VasLedgerRow>[
      for (final row in rows)
        if (!covered(row)) row,
    ];
    final seen = merged.map((row) => _foldVas(row.ledgerName)).toSet();
    for (final save in _vasSaves.values) {
      if (save.cancel || _vasRemoves.containsKey(save.clientId)) {
        continue;
      }
      if (seen.add(_foldVas(save.ledgerName))) {
        merged.add(
          VasLedgerRow(
            id: save.clientId,
            ledgerName: save.ledgerName,
            vasName: save.vasName,
            updatedAt: save.updatedAt,
          ),
        );
      }
    }
    merged.sort((a, b) => _foldVas(a.ledgerName).compareTo(_foldVas(b.ledgerName)));
    return merged;
  }

  String? _serverVasId(List<VasLedgerRow> rows, String ledger) {
    final folded = _foldVas(ledger);
    for (final row in rows) {
      if (_foldVas(row.ledgerName) == folded && !row.id.startsWith('local-')) {
        return row.id;
      }
    }
    for (final row in rows) {
      if (_foldVas(row.ledgerName) == folded) {
        return row.id;
      }
    }
    return null;
  }

  void removeVasLedger(String id) {
    VasLedgerRow? row;
    for (final item in vasLedgers) {
      if (item.id == id) {
        row = item;
        break;
      }
    }
    if (row == null) {
      return;
    }
    final save = _vasSaves[id];
    if (save != null && save.inFlight) {
      save.cancel = true;
    } else {
      _vasSaves.remove(id);
    }
    _vasRemoves[id] = row;
    if (save == null || !save.inFlight) {
      _vasRemoveInFlight.add(id);
    }
    vasLedgerNote = '';
    vasLedgers = _withPending([
      for (final item in vasLedgers)
        if (item.id != id) item,
    ]);
    notifyListeners();
    if (save != null && save.inFlight) {
      return;
    }
    _bridge.send({
      'cmd': 'vas_ledgers.load',
      'action': 'remove',
      'id': id,
      'client_id': id,
    });
  }

  void _pruneVasRemoves(List<VasLedgerRow> rows, String source) {
    if (source != 'remote') {
      return;
    }
    final ids = {for (final row in rows) row.id};
    final names = {for (final row in rows) _foldVas(row.ledgerName)};
    _vasRemoves.removeWhere((id, row) {
      if (_vasRemoveInFlight.contains(id)) {
        return false;
      }
      final stillThere = ids.contains(id) || names.contains(_foldVas(row.ledgerName));
      return !stillThere;
    });
    _vasRemoveInFlight.removeWhere((id) => !_vasRemoves.containsKey(id));
  }

  List<VasLedgerRow> _vasRows(Object? raw) {
    if (raw is! List) {
      return vasLedgers;
    }
    final rows = <VasLedgerRow>[];
    for (final item in raw) {
      if (item is! Map) {
        continue;
      }
      rows.add(
        VasLedgerRow(
          id: (item['id'] ?? '').toString(),
          ledgerName: (item['ledger_name'] ?? '').toString(),
          vasName: (item['vas_name'] ?? '').toString(),
          updatedAt: (item['updated_at'] ?? '').toString(),
        ),
      );
    }
    return rows;
  }

  List<String> _textList(Object? raw) {
    if (raw is! List) {
      return const [];
    }
    final names = <String>[];
    for (final item in raw) {
      final text = item.toString().trim();
      if (text.isNotEmpty && !names.contains(text)) {
        names.add(text);
      }
    }
    return names;
  }

  String? _syncBranch() {
    if (selectedBranch != allBranches) {
      return selectedBranch;
    }
    final linked = linkedBranchFor(company);
    return linked.isEmpty ? null : linked;
  }

  BranchCompanyMismatch? runCompare() {
    if (busy) {
      return null;
    }
    if (!tallyOnline || company.isEmpty) {
      lastError =
          'Tally is offline, or no company is loaded. Open a company in Tally first.';
      notifyListeners();
      return null;
    }
    final problem = _settingsProblem();
    if (problem != null) {
      lastError = problem;
      notifyListeners();
      return null;
    }
    final typesPrompt = voucherTypesPrompt;
    if (typesPrompt.isNotEmpty) {
      lastError = typesPrompt;
      status = typesPrompt;
      notifyListeners();
      return null;
    }
    final mismatch = branchMismatch(
      selected: selectedBranch,
      companyName: company,
      companyBranchByCompany: companyBranchByCompany,
    );
    if (mismatch != null) {
      return mismatch;
    }
    _sendSettings();
    busy = true;
    result = null;
    selectedDetail = '';
    lastError = null;
    lastHistoryRunId = null;
    writtenFor = '';
    writeStatus = '';
    status = 'Reading Tracksheet and Tally…';
    notifyListeners();
    _bridge.send({
      'cmd': 'compare.run',
      'from': _apiDate.format(fromDate),
      'to': _apiDate.format(toDate),
      'branch': selectedBranch,
      'voucher_types': List<String>.from(voucherTypesByCompany[company] ?? const []),
      'company_branch_by_company': Map<String, String>.from(companyBranchByCompany),
    });
    return null;
  }

  String get voucherTypesPrompt {
    if (!tallyOnline || company.isEmpty) {
      return '';
    }
    if (!voucherTypesByCompany.containsKey(company)) {
      return 'Choose the voucher types for $company in Settings and save them before comparing.';
    }
    if (voucherTypesByCompany[company]!.isEmpty) {
      return 'Tick at least one voucher type for $company in Settings and save before comparing.';
    }
    return '';
  }

  /// Amber note on Compare when the open company has no branch link (or the wrong branch is selected).
  String get companyBranchPrompt {
    if (!tallyOnline || company.isEmpty) {
      return '';
    }
    final linked = linkedBranchFor(company);
    if (linked.isEmpty) {
      return 'Link $company to a Tracksheet branch in Settings before comparing.';
    }
    if (selectedBranch != allBranches &&
        selectedBranch.toLowerCase() != linked.toLowerCase()) {
      return 'This company is linked to $linked. Select $linked (or All branches) before comparing.';
    }
    return '';
  }

  void loadVoucherTypes({bool force = false}) {
    if (!tallyOnline || company.isEmpty || loadingVoucherTypes) {
      return;
    }
    if (!force && voucherTypesCompany == company) {
      return;
    }
    loadingVoucherTypes = true;
    notifyListeners();
    _bridge.send(const {'cmd': 'voucher_types.list'});
  }

  /// List name of one saved spelling. Empty when it is not one current type.
  String voucherTypeListName(String name) {
    final text = name.trim();
    if (text.isEmpty) {
      return '';
    }
    if (availableVoucherTypes.contains(text)) {
      return text;
    }
    final alias = voucherTypeAliases[text];
    if (alias != null && alias.isNotEmpty) {
      return alias;
    }
    if (availableVoucherTypes.isEmpty && voucherTypeAliases.isEmpty) {
      return '';
    }
    final folded = text.replaceAll(RegExp(r'\s+'), '').toLowerCase();
    final hits = <String>[];
    for (final typeName in availableVoucherTypes) {
      if (typeName.replaceAll(RegExp(r'\s+'), '').toLowerCase() == folded &&
          !hits.contains(typeName)) {
        hits.add(typeName);
      }
    }
    for (final entry in voucherTypeAliases.entries) {
      if (entry.key.replaceAll(RegExp(r'\s+'), '').toLowerCase() == folded &&
          entry.value.isNotEmpty &&
          !hits.contains(entry.value)) {
        hits.add(entry.value);
      }
    }
    if (hits.length == 1) {
      return hits.single;
    }
    return '';
  }

  /// One chip per type: the name on the list, not a second spelling.
  List<String> shownVoucherTypes(String companyName) {
    final saved = voucherTypesByCompany[companyName] ?? const <String>[];
    final shown = <String>[];
    for (final name in saved) {
      final next = voucherTypeListName(name);
      final label = next.isEmpty ? name : next;
      if (label.isNotEmpty && !shown.contains(label)) {
        shown.add(label);
      }
    }
    return shown;
  }

  Set<String> dialogVoucherTypeTicks() {
    final saved = voucherTypesByCompany[company] ?? const <String>[];
    final ticks = <String>{};
    final catalogReady =
        availableVoucherTypes.isNotEmpty || voucherTypeAliases.isNotEmpty;
    for (final name in saved) {
      final listName = voucherTypeListName(name);
      if (listName.isNotEmpty) {
        ticks.add(listName);
      } else if (!catalogReady) {
        ticks.add(name);
      }
    }
    return ticks;
  }

  void _rewriteSavedVoucherTypes() {
    final saved = voucherTypesByCompany[company];
    if (saved == null) {
      return;
    }
    if (availableVoucherTypes.isEmpty && voucherTypeAliases.isEmpty) {
      return;
    }
    final resolved = <String>[];
    var changed = false;
    for (final name in saved) {
      final listName = voucherTypeListName(name);
      if (listName.isNotEmpty && listName != name) {
        changed = true;
        if (!resolved.contains(listName)) {
          resolved.add(listName);
        }
        // A bill can still carry the older spelling. Keep it for the request.
        if (!availableVoucherTypes.contains(name) && !resolved.contains(name)) {
          resolved.add(name);
        }
      } else if (name.isNotEmpty && !resolved.contains(name)) {
        resolved.add(name);
      }
    }
    if (!changed) {
      return;
    }
    resolved.sort();
    voucherTypesByCompany[company] = resolved;
    _persistSettings();
  }

  void saveVoucherTypes(Iterable<String> chosen) {
    if (company.isEmpty) {
      lastError = 'Open a company in Tally first.';
      status = lastError!;
      notifyListeners();
      return;
    }
    final names = <String>[];
    for (final item in chosen) {
      final text = item.trim();
      if (text.isNotEmpty && !names.contains(text)) {
        names.add(text);
      }
    }
    final catalogReady =
        availableVoucherTypes.isNotEmpty || voucherTypeAliases.isNotEmpty;
    if (catalogReady) {
      final previous = List<String>.from(voucherTypesByCompany[company] ?? const []);
      for (final old in previous) {
        if (old.isEmpty || names.contains(old) || availableVoucherTypes.contains(old)) {
          continue;
        }
        final listName = voucherTypeListName(old);
        if (listName.isNotEmpty && names.contains(listName)) {
          names.add(old);
        } else if (listName.isEmpty) {
          names.add(old);
        }
      }
    }
    names.sort();
    voucherTypesByCompany[company] = names;
    final shownCount = shownVoucherTypes(company).length;
    draftVoucherTypes = shownVoucherTypes(company).toSet();
    status = shownCount == 0
        ? 'Saved an empty voucher list for $company. Tick at least one type before comparing.'
        : 'Saved $shownCount voucher types for $company.';
    lastError = null;
    notifyListeners();
    _persistSettings();
  }

  Future<void> saveExcel(String path) async {
    final view = result;
    if (view == null) {
      lastError = 'Run compare before exporting Excel.';
      notifyListeners();
      return;
    }
    status = 'Writing Excel…';
    lastError = null;
    notifyListeners();
    try {
      // Persist so the worker can read the file; do not rely on worker memory
      // (empty after app restart) or a huge stdin JSON line.
      await _store.save(view);
      final snapshotPath = await _store.lastCompareFilePath();
      _bridge.send({
        'cmd': 'report.save',
        'path': path,
        'snapshot_path': snapshotPath,
      });
    } catch (error) {
      lastError = 'Could not prepare Excel export: $error';
      status = lastError!;
      notifyListeners();
    }
  }

  Future<void> saveExcelFromSnapshot(
    String path,
    CompareResultView snapshot, {
    String? snapshotPath,
  }) async {
    status = 'Writing Excel…';
    lastError = null;
    notifyListeners();
    try {
      final filePath = (snapshotPath != null && snapshotPath.trim().isNotEmpty)
          ? snapshotPath.trim()
          : await _store.writeExportSnapshot(snapshot);
      _bridge.send({
        'cmd': 'report.save',
        'path': path,
        'snapshot_path': filePath,
      });
    } catch (error) {
      lastError = 'Could not prepare Excel export: $error';
      status = lastError!;
      notifyListeners();
    }
  }

  String formatDate(DateTime value) => _uiDate.format(value);

  void _handleEvent(Map<String, dynamic> event) {
    final kind = (event['event'] ?? '').toString();
    switch (kind) {
      case 'pong':
        if (result == null) {
          status = 'Ready.';
        }
        break;
      case 'tally.status':
        tallyOnline = event['online'] == true;
        final nextCompany = (event['company'] ?? '').toString();
        if (nextCompany != company) {
          availableVoucherTypes = const [];
          voucherTypeAliases = {};
          voucherTypesCompany = '';
          draftVoucherTypes = {};
        }
        company = nextCompany;
        if (!tallyOnline) {
          status = 'Tally offline';
        } else if (company.isEmpty) {
          status = 'Tally online — no company loaded';
        } else {
          status = 'Tally online — $company';
          _preferCompanyBranch(company);
        }
        break;
      case 'branches.loaded':
        final names = <String>[allBranches];
        final raw = event['names'];
        if (raw is List) {
          for (final item in raw) {
            final text = item.toString();
            if (text.isNotEmpty && !names.contains(text)) {
              names.add(text);
            }
          }
        }
        branches = names;
        final preferred = (event['preferred'] ?? '').toString();
        if (preferred.isNotEmpty && names.contains(preferred)) {
          selectedBranch = preferred;
        } else if (!names.contains(selectedBranch)) {
          selectedBranch = allBranches;
        }
        _preferCompanyBranch(company);
        break;
      case 'progress':
        final source = (event['source'] ?? '').toString();
        final label = (event['label'] ?? event['day'] ?? '').toString();
        final count = event['count'] ?? 0;
        final elapsed = event['elapsed_s'];
        final clock = elapsed == null ? '' : ' · ${elapsed}s';
        status = 'Reading $source · $label · $count$clock';
        break;
      case 'compare.result':
        busy = false;
        final view = CompareResultView.fromJson(event);
        result = view;
        _applyResultFilters(view);
        selectedMark = _preferredMark(view);
        final timing = event['timing'];
        var timingNote = '';
        if (timing is Map) {
          final total = timing['total_s'];
          final track = timing['tracksheet_s'];
          final tally = timing['tally_s'];
          final jc = timing['extra_jc_s'];
          final cmp = timing['compare_s'];
          timingNote =
              ' Time ${total}s (Tracksheet ${track}s · Tally ${tally}s · '
              'Extra JC ${jc}s · Match ${cmp}s).';
        }
        status =
            '$statusAddedLabel ${view.added} · '
            '$statusRemoved ${view.removed} · $statusCheck ${view.check} · '
            '$statusKeep ${view.keep} · Vouchers ${view.voucherRows}. '
            'The Tracksheet is not changed until you write.'
            '$timingNote';
        _persist(view);
        break;
      case 'report.progress':
        final label = (event['label'] ?? 'Excel').toString();
        final done = event['done'];
        final total = event['total'];
        if (done != null && total != null) {
          status = 'Writing Excel… $label ($done / $total)';
        } else {
          status = 'Writing Excel… $label';
        }
        break;
      case 'report.saved':
        status = 'Excel saved: ${event['path']}';
        lastError = null;
        break;
      case 'tracksheet.written':
        writing = false;
        final written = event['written'];
        if (written is List) {
          final keys = writtenByRun.putIfAbsent(writtenFor, () => <String>{});
          for (final item in written) {
            final key = item.toString();
            if (key.isNotEmpty) {
              keys.add(key);
            }
          }
          if (writtenFor.isNotEmpty && writtenFor != 'latest') {
            _store.saveWrittenKeys(writtenFor, keys);
          }
        }
        final failed = event['failed'];
        final failedCount = failed is List ? failed.length : 0;
        final updated = event['updated'] ?? 0;
        if (failedCount == 0) {
          lastError = null;
          writeStatus = 'Wrote $updated job card row(s) on the Tracksheet.';
          status = writeStatus;
        } else {
          var detail = '';
          if (failed is List && failed.isNotEmpty && failed.first is Map) {
            final first = failed.first as Map;
            detail = '${first['job_card'] ?? ''} ${first['error'] ?? ''}'.trim();
          }
          lastError =
              'Wrote $updated. $failedCount job card(s) failed. $detail'.trim();
          writeStatus = lastError!;
          status = writeStatus;
        }
        break;
      case 'tracksheet.vouchers_written':
        writing = false;
        writingVoucherKeys.clear();
        final updated = event['updated'] ?? 0;
        final failed = event['failed'];
        final failedCount = failed is List ? failed.length : 0;
        final failedKeys = <String>{};
        if (failed is List) {
          for (final item in failed) {
            if (item is! Map) {
              continue;
            }
            final number = (item['voucher_number'] ?? '').toString().trim();
            final branch = (item['branch'] ?? '').toString().trim();
            if (number.isNotEmpty) {
              failedKeys.add('$number|$branch');
            }
          }
        }
        final keys =
            writtenVouchersByRun.putIfAbsent(writtenFor, () => <String>{});
        for (final key in _pendingVoucherKeys) {
          if (!failedKeys.contains(key)) {
            keys.add(key);
          }
        }
        _pendingVoucherKeys.clear();
        if (writtenFor.isNotEmpty &&
            writtenFor != 'latest' &&
            keys.isNotEmpty) {
          // ignore: unawaited_futures
          _store.saveWrittenVoucherKeys(writtenFor, Set<String>.from(keys));
        }
        final label = event['claims_only'] == true ? 'claim bill(s)' : 'voucher(s)';
        if (failedCount == 0) {
          lastError = null;
          writeStatus = 'Wrote $updated $label to Tally Vouchers.';
          status = writeStatus;
        } else {
          var detail = '';
          if (failed is List && failed.isNotEmpty && failed.first is Map) {
            final first = failed.first as Map;
            detail =
                '${first['voucher_number'] ?? ''} ${first['error'] ?? ''}'.trim();
          }
          lastError =
              'Wrote $updated $label. $failedCount failed. $detail'.trim();
          writeStatus = lastError!;
          status = writeStatus;
        }
        break;
      case 'settings.applied':
        _acceptSaveSite(event['save_site'] == true);
        break;
      case 'vas_ledgers.loaded':
        _clearVasLoadTimer();
        loadingVasLedgers = false;
        vasLedgersReady = true;
        final note = (event['note'] ?? '').toString();
        final clientId = (event['client_id'] ?? '').toString();
        final source = (event['source'] ?? '').toString();
        if (source == 'remote') {
          _vasLastRemoteLoad = DateTime.now();
        }
        var rows = _vasRows(event['rows']);
        final save = clientId.isEmpty ? null : _vasSaves[clientId];
        if (save != null && save.cancel) {
          _vasSaves.remove(clientId);
          if (_vasSaveRejected(note)) {
            _vasRemoves.remove(clientId);
            _vasRemoveInFlight.remove(clientId);
            vasLedgerNote = note;
          } else {
            final serverId = _serverVasId(rows, save.sentLedger) ?? clientId;
            final removed = _vasRemoves.remove(clientId);
            _vasRemoveInFlight.remove(clientId);
            if (removed != null) {
              _vasRemoves[serverId] = VasLedgerRow(
                id: serverId,
                ledgerName: removed.ledgerName,
                vasName: removed.vasName,
                updatedAt: removed.updatedAt,
              );
              _vasRemoveInFlight.add(serverId);
            }
            _bridge.send({
              'cmd': 'vas_ledgers.load',
              'action': 'remove',
              'id': serverId,
              'client_id': serverId,
            });
          }
        } else if (clientId.isNotEmpty && _vasRemoves.containsKey(clientId)) {
          if (_vasSaveRejected(note)) {
            final removed = _vasRemoves.remove(clientId);
            _vasRemoveInFlight.remove(clientId);
            if (removed != null && !rows.any((row) => row.id == removed.id)) {
              rows = [...rows, removed];
            }
            vasLedgerNote = note;
          } else {
            // Keep a tombstone so a late saved-copy list cannot flash the row back.
            _vasRemoveInFlight.remove(clientId);
            final hidden = _foldVas(_vasRemoves[clientId]?.ledgerName ?? '');
            rows = [
              for (final row in rows)
                if (row.id != clientId && (hidden.isEmpty || _foldVas(row.ledgerName) != hidden))
                  row,
            ];
            if (note.isNotEmpty) {
              vasLedgerNote = note;
            }
          }
        } else if (save != null) {
          if (_vasSaveRejected(note)) {
            _vasSaves.remove(clientId);
            if (save.previous != null && !rows.any((row) => row.id == save.previous!.id)) {
              rows = [...rows, save.previous!];
            }
            vasLedgerNote = note;
          } else if (save.ledgerName != save.sentLedger || save.vasName != save.sentVas) {
            final serverId = _serverVasId(rows, save.sentLedger);
            if (serverId != null && serverId != save.clientId) {
              _vasSaves.remove(save.clientId);
              save.clientId = serverId;
              _vasSaves[serverId] = save;
            }
            save.sentLedger = save.ledgerName;
            save.sentVas = save.vasName;
            vasLedgerNote = note;
            _sendVasSave(
              save,
              serverId: save.clientId.startsWith('local-') ? '' : save.clientId,
            );
          } else {
            _vasSaves.remove(clientId);
            vasLedgerNote = note;
          }
        } else if (clientId.isNotEmpty || note.isNotEmpty) {
          vasLedgerNote = note;
        }
        _pruneVasRemoves(rows, source);
        vasLedgers = _withPending(rows);
        final words = _textList(event['words']);
        if (words.isNotEmpty) {
          vasLedgerWords = words;
        }
        if (_vasAwaitingRefreshNote) {
          _vasAwaitingRefreshNote = false;
          if (note.isEmpty) {
            vasLedgerNote = vasListUpdatedNote;
            _scheduleVasRefreshNoteClear();
          }
        }
        break;
      case 'settings.checked':
        checkingConnection = false;
        final tallyMessage = (event['tally_message'] ?? '').toString();
        final websiteMessage = (event['website_message'] ?? '').toString();
        connectionNote = '$tallyMessage\n$websiteMessage';
        _acceptSaveSite(event['save_site'] == true);
        break;
      case 'voucher_types.loaded':
        loadingVoucherTypes = false;
        final loadedCompany = (event['company'] ?? company).toString();
        if (loadedCompany.isNotEmpty && loadedCompany != company) {
          break;
        }
        voucherTypesCompany = company;
        final names = <String>[];
        final rawNames = event['names'];
        if (rawNames is List) {
          for (final item in rawNames) {
            final text = item.toString().trim();
            if (text.isNotEmpty && !names.contains(text)) {
              names.add(text);
            }
          }
        }
        availableVoucherTypes = names;
        final aliases = <String, String>{};
        final rawAliases = event['aliases'];
        if (rawAliases is Map) {
          for (final entry in rawAliases.entries) {
            final from = entry.key.toString().trim();
            final to = entry.value.toString().trim();
            if (from.isNotEmpty && to.isNotEmpty && from != to) {
              aliases[from] = to;
            }
          }
        }
        voucherTypeAliases = aliases;
        _rewriteSavedVoucherTypes();
        draftVoucherTypes = shownVoucherTypes(company).toSet();
        break;
      case 'error':
        busy = false;
        final wasWriting = writing;
        writing = false;
        writingVoucherKeys.clear();
        _pendingVoucherKeys.clear();
        checkingConnection = false;
        if (loadingVoucherTypes) {
          loadingVoucherTypes = false;
          voucherTypesCompany = company;
        }
        lastError = (event['message'] ?? 'Unknown error').toString();
        status = lastError!;
        if (wasWriting) {
          writeStatus = lastError!;
        }
        break;
      case 'shutdown':
        status = 'Worker stopped';
        break;
    }
    notifyListeners();
  }

  Future<void> _persist(CompareResultView view) async {
    try {
      await _store.save(view);
      lastHistoryRunId = await _store.saveHistory(view);
      if (writtenFor == 'latest' && lastHistoryRunId != null) {
        final pending = writtenByRun.remove('latest');
        final pendingVouchers = writtenVouchersByRun.remove('latest');
        writtenFor = lastHistoryRunId!;
        if (pending != null && pending.isNotEmpty) {
          writtenByRun[writtenFor] = pending;
          await _store.saveWrittenKeys(writtenFor, pending);
        }
        if (pendingVouchers != null && pendingVouchers.isNotEmpty) {
          writtenVouchersByRun[writtenFor] = pendingVouchers;
          await _store.saveWrittenVoucherKeys(writtenFor, pendingVouchers);
        }
      }
      final stamped = await _store.load();
      if (stamped != null) {
        result = stamped;
      }
      notifyListeners();
    } catch (error) {
      debugPrint('Could not save compare result: $error');
    }
  }

  void _applyResultFilters(CompareResultView view) {
    if (view.branches.isNotEmpty) {
      branches = view.branches;
    }
    if (view.branch.isNotEmpty && branches.contains(view.branch)) {
      selectedBranch = view.branch;
    }
    final parsedFrom = DateTime.tryParse(view.from);
    final parsedTo = DateTime.tryParse(view.to);
    if (parsedFrom != null) {
      fromDate = DateTime(parsedFrom.year, parsedFrom.month, parsedFrom.day);
    }
    if (parsedTo != null) {
      toDate = DateTime(parsedTo.year, parsedTo.month, parsedTo.day);
    }
  }

  String _preferredMark(CompareResultView view) {
    if (view.added > 0) {
      return statusAdded;
    }
    if (view.removed > 0) {
      return statusRemoved;
    }
    if (view.check > 0) {
      return statusCheck;
    }
    return statusKeep;
  }

  void _preferCompanyBranch(String companyName) {
    if (companyName.isEmpty || selectedBranch != allBranches) {
      return;
    }
    final linked = linkedBranchFor(companyName);
    if (linked.isNotEmpty && branches.contains(linked)) {
      selectedBranch = linked;
    }
  }
}
