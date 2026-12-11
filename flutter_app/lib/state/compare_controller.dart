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

/// Tally spells this branch with two L's. The Tracksheet spells it with one.
String _companyForBranchMatch(String companyName) {
  return companyName.toLowerCase().replaceAll('angamally', 'angamaly');
}

/// The branch named in the open Tally company. The longer name wins.
String companyBranch(String companyName, List<String> branches) {
  final folded = _companyForBranchMatch(companyName);
  String? matched;
  for (final name in branches) {
    if (name.isEmpty || name == allBranches) {
      continue;
    }
    if (folded.contains(name.toLowerCase())) {
      if (matched == null || name.length > matched.length) {
        matched = name;
      }
    }
  }
  return matched ?? '';
}

/// Shown when the selected branch is not the company open in Tally.
class BranchCompanyMismatch {
  const BranchCompanyMismatch({required this.tally, required this.app});

  final String tally;
  final String app;

  static const title = 'Branch and Company opened in tally differ';

  String get body =>
      'Tally : $tally\nApp : $app\n\nchoose the correct company or branch';
}

/// Null when the compare can start.
BranchCompanyMismatch? branchMismatch({
  required String selected,
  required String companyName,
  required List<String> branches,
}) {
  final found = companyBranch(companyName, branches);
  final chosen = selected.trim().isEmpty ? allBranches : selected.trim();
  final company = companyName.trim().isEmpty
      ? 'the open company'
      : companyName.trim();
  if (found.isEmpty) {
    return BranchCompanyMismatch(tally: company, app: chosen);
  }
  if (chosen != allBranches && chosen.toLowerCase() != found.toLowerCase()) {
    return BranchCompanyMismatch(tally: found, app: chosen);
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
  List<String> availableVoucherTypes = const [];
  Map<String, String> voucherTypeAliases = {};
  String voucherTypesCompany = '';
  bool loadingVoucherTypes = false;
  Set<String> draftVoucherTypes = {};
  bool writing = false;
  String writeStatus = '';
  String writtenFor = '';
  final Map<String, Set<String>> writtenByRun = {};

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
      originalWritable = false;
      await _bridge.start();
      if (_settingsProblem() == null) {
        _sendSettings();
      }
      _bridge.send(const {'cmd': 'ping'});
      _bridge.send(const {'cmd': 'branches.load'});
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
        ),
      );
    } catch (error) {
      debugPrint('Could not save settings: $error');
    }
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

  int writeAllCount(Iterable<OutcomeRow> rows, {String? runId}) =>
      rows.where((row) => _isPendingBulkRow(row, runId)).length;

  bool wasWritten(OutcomeRow row, {String? runId}) {
    final target = runId ?? lastHistoryRunId ?? 'latest';
    return writtenByRun[target]?.contains(_writeKey(row)) ?? false;
  }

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
    status = bulk
        ? 'Writing ${rows.length} job cards to the Tracksheet…'
        : 'Writing JC $targetCard to the Tracksheet…';
    notifyListeners();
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
          'Choose the branch for this Tally company. Sync from last continues that branch only.';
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
          'Run a compare with dates first for $branch. Sync from last continues the day after that.';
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

  String? _syncBranch() {
    if (selectedBranch != allBranches) {
      return selectedBranch;
    }
    final matched = companyBranch(company, branches);
    return matched.isEmpty ? null : matched;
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
      branches: branches,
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

  void saveExcel(String path) {
    if (result == null) {
      lastError = 'Run compare before exporting Excel.';
      notifyListeners();
      return;
    }
    status = 'Writing Excel…';
    notifyListeners();
    _bridge.send({'cmd': 'report.save', 'path': path});
  }

  void saveExcelFromSnapshot(String path, CompareResultView snapshot) {
    status = 'Writing Excel…';
    lastError = null;
    notifyListeners();
    _bridge.send({
      'cmd': 'report.save',
      'path': path,
      'snapshot': snapshot.toJson(),
    });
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
      case 'report.saved':
        status = 'Excel saved: ${event['path']}';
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
          lastError = 'Wrote $updated. $failedCount could not be written. $detail'.trim();
          writeStatus = lastError!;
          status = writeStatus;
        }
        break;
      case 'settings.applied':
        _acceptSaveSite(event['save_site'] == true);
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
        writtenFor = lastHistoryRunId!;
        if (pending != null && pending.isNotEmpty) {
          writtenByRun[writtenFor] = pending;
          await _store.saveWrittenKeys(writtenFor, pending);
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
    final matched = companyBranch(companyName, branches);
    if (matched.isNotEmpty) {
      selectedBranch = matched;
    }
  }
}
