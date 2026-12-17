import 'package:flutter/material.dart';

import '../models/compare_models.dart';
import 'copyable.dart';
import 'theme.dart';

const checkCauseAll = 'All';

const checkCauseOrder = <String>[
  'Total differs',
  'Bill number differs',
  'Vehicle number differs',
  'In Tally, not on the Tracksheet',
  'Service bill not assigned',
  'Same job card, two vehicles',
  'Duplicate on the Tracksheet',
  'Job Card incomplete',
  'Tally bill incomplete',
  'Zero bill',
  'Ledger not in the list',
  'VAS needs review',
  'Other',
];

String checkCause(String reason) {
  final text = reason.toLowerCase();
  if (text.contains('not in the ledger list') ||
      text.contains('ledger list could not be read') ||
      text.contains('not a vas option')) {
    return 'Ledger not in the list';
  }
  if (text.contains('kept for review') || text.contains('were not swapped')) {
    return 'VAS needs review';
  }
  if (text.contains('zero bill')) {
    return 'Zero bill';
  }
  if (text.contains('totals differ')) {
    return 'Total differs';
  }
  if (text.contains('bill numbers differ')) {
    return 'Bill number differs';
  }
  if (text.contains('vehicle numbers do not match')) {
    return 'Vehicle number differs';
  }
  if (text.contains('not on the tracksheet') ||
      text.contains('not on the practice copy')) {
    return 'In Tally, not on the Tracksheet';
  }
  if (text.contains('was not added to a job') ||
      text.contains('could not be joined') ||
      text.contains('two hirise bills') ||
      text.contains('share this customer and date')) {
    return 'Service bill not assigned';
  }
  if (text.contains('different vehicles')) {
    return 'Same job card, two vehicles';
  }
  if (text.contains('more than once')) {
    return 'Duplicate on the Tracksheet';
  }
  if (text.contains('this tally bill') &&
      (text.contains('no job-card') ||
          text.contains('no job card') ||
          text.contains('no vehicle'))) {
    return 'Tally bill incomplete';
  }
  if (text.contains('missing on the tracksheet') ||
      text.contains('missing the job card') ||
      text.contains('has no vehicle number') ||
      text.contains('has no job card number') ||
      text.contains('no job card number and no vehicle number')) {
    return 'Job Card incomplete';
  }
  if (text.contains('no job-card') ||
      text.contains('no job card') ||
      text.contains('no vehicle')) {
    return 'Tally bill incomplete';
  }
  return 'Other';
}

/// A saved run can still name a Tracksheet VAS word the field does not accept.
/// Write stores the compare VAS. A ledger list that could not be read stays blocked.
bool vasWordChoice(String reason) {
  final text = reason.toLowerCase();
  if (!text.contains('not a vas option')) {
    return false;
  }
  if (text.contains('ledger list could not be read') ||
      text.contains('not in the ledger list')) {
    return false;
  }
  return true;
}

/// Write can update a job card that is already on the Tracksheet.
/// A Tally bill with no Tracksheet row cannot be written.
bool checkRowWriteEnabled(String reason) {
  final cause = checkCause(reason);
  if (cause == 'Zero bill' || cause == 'Job Card incomplete') {
    return false;
  }
  if (cause == 'Ledger not in the list') {
    return vasWordChoice(reason);
  }
  if (reason.contains('Possible match:')) {
    return true;
  }
  return checkCause(reason) != 'In Tally, not on the Tracksheet';
}

/// Shorter wording for remarks already saved with the old sentences.
String plainRemark(
  String reason, {
  String jobCard = '',
  String vehicle = '',
}) {
  final raw = reason.trim();
  if (raw.isEmpty) {
    return raw;
  }

  final date = RegExp(
    r'Job [Cc]ard date (.+?) differs from (?:the Tally bill date|bill date) (.+?)\.',
  ).firstMatch(raw);
  final dateLine = date == null
      ? ''
      : ' The job card date (${date.group(1)}) is different from the Tally bill date (${date.group(2)}).';

  final add = RegExp(r'Add on Tracksheet: ([^\n]+)').firstMatch(raw);
  if (add != null) {
    var fill = add.group(1)!.trim();
    fill = fill.replaceAll(RegExp(r'\s*Figures shown are from Tally.*'), '');
    fill = fill.replaceAll(';', ',').trim();
    fill = fill.replaceAllMapped(
      RegExp(r'\b(Labour|Spares) ([0-9][0-9,]*(?:\.[0-9]+)?)'),
      (match) => '${match[1]} ₹${match[2]}',
    );
    return remarkLines(
      'Ready to fill: $fill.$dateLine Labour and spares are before GST. Nothing is written until you press Write.',
    );
  }

  if (raw.contains('was not added to a job')) {
    final service = RegExp(
      r'Service bill (.+?) on (.+?) for (.+?) was not added to a job\.',
    ).firstMatch(raw);
    if (service != null) {
      return 'Service bill ${service.group(1)} on ${service.group(2)} for ${service.group(3)} could not be joined to one job. A service bill joins a job when its date falls between the job card date and 10 days after the Hirise bill. Nothing was written.';
    }
  }

  if (raw.toLowerCase().contains('not on the tracksheet')) {
    final hint = RegExp(r'Possible match: .+?\.').firstMatch(raw);
    final line = hint == null ? '' : '\n${hint.group(0)}';
    return 'This bill is in Tally, but it is not on the Tracksheet. '
        'Check it before adding a job card.$line';
  }

  if (raw.contains('missing on the tracksheet') ||
      raw.contains('missing the job card')) {
    return _blankFieldRemark(jobCard, vehicle, onTally: false);
  }

  if (raw.contains('no job-card number or no vehicle number') ||
      raw.contains('no job card number or no vehicle number')) {
    return _blankFieldRemark(jobCard, vehicle, onTally: true);
  }

  var text = raw.replaceAll(
    'Figures shown are from Tally and were not written to the Tracksheet. Labour and Spares are before GST. Total includes GST.',
    'Labour and spares are before GST. Nothing is written until you press Write.',
  );
  text = text.replaceAll(
    'Items column lists stock lines from the bill; full voucher also on Vouchers sheet.',
    '',
  );
  text = text.replaceAll(RegExp(r'[ \t]{2,}'), ' ');
  return remarkLines(text);
}

/// One sentence on each line. The GST note stays with the date sentence.
/// "Nothing is written until you press Write." stays on its own line.
String remarkLines(String text) {
  const gst = 'Labour and spares are before GST.';
  const write = 'Nothing is written until you press Write.';
  var body = text.replaceAll(
    RegExp(r'\s*The bill number on the Tracksheet is empty\.\s*'),
    ' ',
  );
  final hasGst = body.contains(gst);
  final hasWrite = body.contains(write);
  body = body.replaceAll(gst, ' ').replaceAll(write, ' ');
  body = body.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (body.isEmpty && !hasGst && !hasWrite) {
    return '';
  }

  final parts = <String>[];
  final breaks = RegExp(r'\.\s+(?=[A-Z])');
  var start = 0;
  for (final match in breaks.allMatches(body)) {
    final sentence = body.substring(start, match.start + 1).trim();
    if (sentence.isNotEmpty) {
      parts.add(sentence);
    }
    start = match.end;
  }
  final tail = body.substring(start).trim();
  if (tail.isNotEmpty) {
    parts.add(tail.endsWith('.') ? tail : '$tail.');
  }

  if (hasGst && parts.isNotEmpty) {
    parts[parts.length - 1] = '${parts.last} $gst';
  } else if (hasGst) {
    parts.add(gst);
  }
  if (hasWrite) {
    parts.add(write);
  }
  return parts.join('\n');
}

(String, String)? vehicleMismatch(String reason) {
  final match = RegExp(
    r'on the Tracksheet for (.+?)\. The Tally bill is for (.+?)\.',
  ).firstMatch(reason);
  if (match == null) {
    return null;
  }
  return (match.group(1)!.trim(), match.group(2)!.trim());
}

String _blankFieldRemark(
  String jobCard,
  String vehicle, {
  required bool onTally,
}) {
  final jc = jobCard.trim();
  final reg = vehicle.trim();
  if (jc.isNotEmpty && reg.isEmpty) {
    return onTally
        ? 'Job Card $jc has no vehicle number on the Tally bill, so it could not be matched. Nothing was changed.'
        : 'Job Card $jc has no vehicle number. Nothing was changed.';
  }
  if (jc.isEmpty && reg.isNotEmpty) {
    return onTally
        ? 'The Tally bill for $reg has no job card number. Nothing was changed.'
        : 'Vehicle $reg has no job card number. Nothing was changed.';
  }
  return onTally
      ? 'This Tally bill has no job card number and no vehicle number. Nothing was changed.'
      : 'This row has no job card number and no vehicle number. Nothing was changed.';
}

class CheckCauseBar extends StatelessWidget {
  const CheckCauseBar({
    super.key,
    required this.rows,
    required this.selected,
    required this.onSelected,
  });

  final List<OutcomeRow> rows;
  final String selected;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    final counts = <String, int>{for (final cause in checkCauseOrder) cause: 0};
    for (final row in rows) {
      final cause = checkCause(row.reason);
      counts[cause] = (counts[cause] ?? 0) + 1;
    }
    final chips = <(String, int)>[
      (checkCauseAll, rows.length),
      for (final cause in checkCauseOrder)
        if ((counts[cause] ?? 0) > 0) (cause, counts[cause]!),
    ];
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [
          for (final chip in chips)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                label: Text('${chip.$1}  ${chip.$2}'),
                selected: selected == chip.$1,
                onSelected: (_) => onSelected(chip.$1),
                selectedColor: tsCheckBg,
                backgroundColor: tsWhite,
                labelStyle: TextStyle(
                  color: selected == chip.$1 ? tsAmber : tsInk,
                  fontWeight: FontWeight.w600,
                  fontSize: 12,
                ),
                side: BorderSide(
                  color: selected == chip.$1 ? tsAmber : tsLine,
                ),
                visualDensity: VisualDensity.compact,
                materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
            ),
        ],
      ),
    );
  }
}

class CheckComparePanel extends StatelessWidget {
  const CheckComparePanel({
    super.key,
    required this.row,
    required this.canWrite,
    required this.written,
    required this.onWrite,
  });

  final OutcomeRow row;
  final bool canWrite;
  final bool written;
  final VoidCallback? onWrite;

  @override
  Widget build(BuildContext context) {
    final title = [
      if (row.jobCard.isNotEmpty) row.jobCard,
      if (row.vehicle.isNotEmpty) row.vehicle,
    ].join('  ·  ');
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: tsWhite,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: tsLine),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  title.isEmpty ? 'Check manually' : title,
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    color: tsInk,
                    fontSize: 14,
                  ),
                ),
              ),
              Text(
                checkCause(row.reason),
                style: const TextStyle(
                  color: tsAmber,
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                ),
              ),
              const SizedBox(width: 10),
              if (written)
                const Text(
                  'Saved',
                  style: TextStyle(
                    color: tsGreen,
                    fontWeight: FontWeight.w700,
                    fontSize: 12,
                  ),
                )
              else if (canWrite &&
                  row.jobCard.isNotEmpty &&
                  onWrite != null &&
                  checkRowWriteEnabled(row.reason))
                TextButton(
                  onPressed: onWrite,
                  style: TextButton.styleFrom(
                    foregroundColor: tsGreen,
                    visualDensity: VisualDensity.compact,
                  ),
                  child: Text(
                    row.suggestJobCard.isEmpty
                        ? 'Write this card'
                        : 'Write to this card',
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: _Side(
                  title: 'Tracksheet',
                  lines: [
                    _Line('Job card', row.jobCard),
                    _Line('Vehicle', row.vehicle),
                    _Line('Customer', row.customer),
                    _Line('Job card date', row.sheetWhen.trim().isNotEmpty ? row.sheetWhen : row.when),
                    _Line('Bill #', row.trackBill),
                    _Line('Status', row.status),
                  ],
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _Side(
                  title: 'Tally bill',
                  lines: [
                    _Line('Bill', row.tallyBills),
                    if (row.tallyWhen.trim().isNotEmpty) _Line('Tally bill date', row.tallyWhen),
                    _Line('Labour', row.labour),
                    _Line('Spares', row.spares),
                    _Line('Total', row.amount),
                    _Line('VAS', row.vas),
                    _Line('Items', row.items),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            row.reason.isEmpty
                ? 'No remark on this row.'
                : plainRemark(
                    row.reason,
                    jobCard: row.jobCard,
                    vehicle: row.vehicle,
                  ),
            style: const TextStyle(color: tsInk, fontSize: 12, height: 1.35),
          ),
        ],
      ),
    );
  }
}

class CheckWorkbench extends StatefulWidget {
  const CheckWorkbench({
    super.key,
    required this.rows,
    required this.vouchers,
    required this.canWrite,
    required this.isWritten,
    this.writtenEarlier,
    required this.onWrite,
  });

  final List<OutcomeRow> rows;
  final List<VoucherRowView> vouchers;
  final bool canWrite;
  final bool Function(OutcomeRow row) isWritten;
  final bool Function(OutcomeRow row)? writtenEarlier;
  final ValueChanged<OutcomeRow>? onWrite;

  @override
  State<CheckWorkbench> createState() => _CheckWorkbenchState();
}

class _CheckWorkbenchState extends State<CheckWorkbench> {
  final TextEditingController _search = TextEditingController();
  String _query = '';
  String? _selectedKey;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  String _key(OutcomeRow row) =>
      '${row.jobCard}|${row.vehicle}|${row.tallyBills}|${row.reason}';

  List<OutcomeRow> _filtered() {
    final q = _query.trim().toLowerCase();
    if (q.isEmpty) {
      return widget.rows;
    }
    return widget.rows.where((row) {
      final hay =
          '${row.jobCard} ${row.vehicle} ${row.customer} ${row.trackBill} ${row.tallyBills} ${row.adviser}'
              .toLowerCase();
      return hay.contains(q);
    }).toList();
  }

  OutcomeRow? _selected(List<OutcomeRow> rows) {
    if (rows.isEmpty) {
      return null;
    }
    if (_selectedKey != null) {
      for (final row in rows) {
        if (_key(row) == _selectedKey) {
          return row;
        }
      }
    }
    final firstByCause = <String, OutcomeRow>{};
    for (final row in rows) {
      firstByCause.putIfAbsent(checkCause(row.reason), () => row);
    }
    for (final cause in checkCauseOrder) {
      final row = firstByCause[cause];
      if (row != null) {
        return row;
      }
    }
    return rows.first;
  }

  @override
  Widget build(BuildContext context) {
    final visible = _filtered();
    final selected = _selected(visible);
    return SelectionContainer.disabled(
      child: NotificationListener<ScrollStartNotification>(
        onNotification: (_) {
          hideCellCopyMenu();
          return false;
        },
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: 340,
              child: Container(
                decoration: BoxDecoration(
                  color: tsWhite,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: tsLine),
                ),
                child: Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.all(10),
                      child: TextField(
                        controller: _search,
                        onChanged: (value) => setState(() => _query = value),
                        decoration: const InputDecoration(
                          isDense: true,
                          hintText: 'Search JC, vehicle, customer…',
                          prefixIcon: Icon(Icons.search, size: 18),
                          border: OutlineInputBorder(),
                        ),
                      ),
                    ),
                    Expanded(
                      child: _CheckList(
                        rows: visible,
                        groupsToken: widget.rows.isEmpty
                            ? '0'
                            : '${widget.rows.length}|${_key(widget.rows.first)}|${_key(widget.rows.last)}',
                        searching: _query.trim().isNotEmpty,
                        selectedKey: selected == null ? '' : _key(selected),
                        rowKey: _key,
                        isWritten: (row) =>
                            widget.isWritten(row) ||
                            (widget.writtenEarlier?.call(row) ?? false),
                        onSelect: (row) {
                          final key = _key(row);
                          if (key == _selectedKey) {
                            return;
                          }
                          setState(() => _selectedKey = key);
                        },
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Container(
                decoration: BoxDecoration(
                  color: tsWhite,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: tsLine),
                ),
                child: selected == null
                    ? const Center(
                        child: Text(
                          'No check rows match this search.',
                          style: TextStyle(color: tsMuted),
                        ),
                      )
                    : _Inspector(
                        row: selected,
                        vouchers: widget.vouchers,
                        written: widget.isWritten(selected),
                        writtenEarlier:
                            widget.writtenEarlier?.call(selected) ?? false,
                        canWrite: widget.canWrite && widget.onWrite != null,
                        onWrite: widget.onWrite == null
                            ? null
                            : () => widget.onWrite!(selected),
                      ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CheckList extends StatefulWidget {
  const _CheckList({
    required this.rows,
    required this.groupsToken,
    required this.searching,
    required this.selectedKey,
    required this.rowKey,
    required this.isWritten,
    required this.onSelect,
  });

  final List<OutcomeRow> rows;
  final String groupsToken;
  final bool searching;
  final String selectedKey;
  final String Function(OutcomeRow row) rowKey;
  final bool Function(OutcomeRow row) isWritten;
  final ValueChanged<OutcomeRow> onSelect;

  @override
  State<_CheckList> createState() => _CheckListState();
}

class _CheckListState extends State<_CheckList> {
  String? _rowsToken;
  final Set<String> _collapsed = {};

  void _prepare(List<OutcomeRow> rows) {
    if (widget.groupsToken == _rowsToken) {
      return;
    }
    _rowsToken = widget.groupsToken;
    final present = <String>{};
    for (final row in rows) {
      present.add(checkCause(row.reason));
    }
    var first = '';
    for (final cause in checkCauseOrder) {
      if (present.contains(cause)) {
        first = cause;
        break;
      }
    }
    _collapsed
      ..clear()
      ..addAll(checkCauseOrder.where((cause) => cause != first));
  }

  @override
  Widget build(BuildContext context) {
    _prepare(widget.rows);
    final grouped = <String, List<OutcomeRow>>{};
    for (final row in widget.rows) {
      grouped.putIfAbsent(checkCause(row.reason), () => []).add(row);
    }
    final slots = <_CheckSlot>[];
    for (final cause in checkCauseOrder) {
      final rows = grouped[cause];
      if (rows == null || rows.isEmpty) {
        continue;
      }
      final collapsed = widget.searching ? false : _collapsed.contains(cause);
      String? openLabel;
      if (collapsed) {
        for (final row in rows) {
          if (widget.rowKey(row) == widget.selectedKey) {
            openLabel = _openLabel(row);
            break;
          }
        }
      }
      slots.add(_CheckSlot.header(cause, rows.length, openLabel, collapsed));
      if (!collapsed) {
        for (final row in rows) {
          slots.add(_CheckSlot.card(row));
        }
      }
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(10, 0, 10, 10),
      itemCount: slots.length,
      itemBuilder: (context, index) {
        final slot = slots[index];
        if (slot.row == null) {
          return _CauseHeader(
            cause: slot.cause!,
            count: slot.count,
            collapsed: slot.collapsed,
            openLabel: slot.openLabel,
            onToggle: () => setState(() {
              final cause = slot.cause!;
              if (!_collapsed.add(cause)) {
                _collapsed.remove(cause);
              }
            }),
          );
        }
        final row = slot.row!;
        return _CheckCard(
          row: row,
          selected: widget.rowKey(row) == widget.selectedKey,
          written: widget.isWritten(row),
          onSelect: () => widget.onSelect(row),
        );
      },
    );
  }
}

String _openLabel(OutcomeRow row) {
  final jobCard = row.jobCard.trim();
  if (jobCard.isNotEmpty) {
    return 'Open · JC $jobCard';
  }
  final vehicle = row.vehicle.trim();
  if (vehicle.isNotEmpty) {
    return 'Open · $vehicle';
  }
  return 'Open · No job card';
}

class _CheckSlot {
  const _CheckSlot.header(this.cause, this.count, this.openLabel, this.collapsed)
      : row = null;

  const _CheckSlot.card(this.row)
      : cause = null,
        count = 0,
        openLabel = null,
        collapsed = true;

  final String? cause;
  final int count;
  final String? openLabel;
  final bool collapsed;
  final OutcomeRow? row;
}

class _CauseHeader extends StatelessWidget {
  const _CauseHeader({
    required this.cause,
    required this.count,
    required this.collapsed,
    required this.openLabel,
    required this.onToggle,
  });

  final String cause;
  final int count;
  final bool collapsed;
  final String? openLabel;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: InkWell(
        onTap: onToggle,
        borderRadius: BorderRadius.circular(8),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
          decoration: BoxDecoration(
            color: openLabel == null ? const Color(0xFFF1F5F4) : tsGreenSoft,
            borderRadius: BorderRadius.circular(8),
            border: Border.all(
              color: openLabel == null ? const Color(0xFFF1F5F4) : tsGreen,
            ),
          ),
          child: Row(
            children: [
              Icon(
                collapsed ? Icons.chevron_right : Icons.expand_more,
                size: 16,
                color: tsMuted,
              ),
              const SizedBox(width: 4),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      cause,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: tsInk,
                      ),
                    ),
                    if (openLabel != null)
                      Text(
                        openLabel!,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w700,
                          color: tsGreen,
                        ),
                      ),
                  ],
                ),
              ),
              Text(
                '$count',
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  color: tsMuted,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _CheckCard extends StatelessWidget {
  const _CheckCard({
    required this.row,
    required this.selected,
    required this.written,
    required this.onSelect,
  });

  final OutcomeRow row;
  final bool selected;
  final bool written;
  final VoidCallback onSelect;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Material(
        color: selected ? tsGreenSoft : tsWhite,
        borderRadius: BorderRadius.circular(8),
        child: CopyOnRightClick(
          copyText: row.jobCard.ifEmpty(row.vehicle).trim(),
          child: InkWell(
            onTap: onSelect,
            borderRadius: BorderRadius.circular(8),
            child: Container(
              width: double.infinity,
              padding: const EdgeInsets.fromLTRB(8, 8, 8, 8),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(8),
                border: Border(
                  left: BorderSide(color: selected ? tsGreen : tsLine, width: selected ? 4 : 1),
                  top: BorderSide(color: selected ? tsGreen : tsLine),
                  right: BorderSide(color: selected ? tsGreen : tsLine),
                  bottom: BorderSide(color: selected ? tsGreen : tsLine),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(child: _CardTitle(row: row, onTap: onSelect)),
                      if (written)
                        const Text(
                          'Written',
                          style: TextStyle(
                            color: tsGreen,
                            fontSize: 10,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                    ],
                  ),
                  if (row.customer.isNotEmpty)
                    Copyable(
                      copyText: row.customer,
                      onTap: onSelect,
                      child: Text(
                        row.customer,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(color: tsMuted, fontSize: 11),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// JC and vehicle on one line. Each part copies only its own value.
class _CardTitle extends StatelessWidget {
  const _CardTitle({required this.row, required this.onTap});

  final OutcomeRow row;
  final VoidCallback onTap;

  static const _style = TextStyle(fontSize: 12, fontWeight: FontWeight.w700);

  Widget _part(String value) => Flexible(
        child: Copyable(
          copyText: value,
          onTap: onTap,
          child: Text(value, overflow: TextOverflow.ellipsis, style: _style),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final jobCard = row.jobCard.trim();
    final vehicle = row.vehicle.trim();
    if (jobCard.isEmpty && vehicle.isEmpty) {
      return const Text('No job card', style: _style);
    }
    return Row(
      children: [
        if (jobCard.isNotEmpty) _part(jobCard),
        if (jobCard.isNotEmpty && vehicle.isNotEmpty)
          const Text('  ·  ', style: _style),
        if (vehicle.isNotEmpty) _part(vehicle),
      ],
    );
  }
}

/// A field value whose label is left out of the copy.
class _Labelled extends StatelessWidget {
  const _Labelled({
    required this.label,
    required this.value,
    required this.style,
  });

  final String label;
  final String value;
  final TextStyle style;

  @override
  Widget build(BuildContext context) {
    return Copyable(
      copyText: value,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          SelectionContainer.disabled(child: Text(label, style: style)),
          Flexible(child: Text(value, style: style)),
        ],
      ),
    );
  }
}

/// A small grey section heading. A right-click copies [copyText].
class _Heading extends StatelessWidget {
  const _Heading(this.label, {this.copyText});

  final String label;
  final String? copyText;

  @override
  Widget build(BuildContext context) {
    return Align(
      alignment: Alignment.centerLeft,
      child: Copyable(
        copyText: copyText ?? label,
        child: Text(
          label,
          style: const TextStyle(
            fontSize: 11,
            fontWeight: FontWeight.w700,
            color: tsMuted,
            letterSpacing: 0.4,
          ),
        ),
      ),
    );
  }
}

class _Inspector extends StatelessWidget {
  const _Inspector({
    required this.row,
    required this.vouchers,
    required this.written,
    this.writtenEarlier = false,
    required this.canWrite,
    required this.onWrite,
  });

  final OutcomeRow row;
  final List<VoucherRowView> vouchers;
  final bool written;
  final bool writtenEarlier;
  final bool canWrite;
  final VoidCallback? onWrite;

  static const _titleStyle = TextStyle(
    fontSize: 18,
    fontWeight: FontWeight.w700,
    color: tsInk,
  );
  static const _metaStyle = TextStyle(color: tsMuted, fontSize: 12);

  static String _voucherLine(VoucherRowView voucher) => [
        voucher.voucherNumber,
        voucher.when,
        if (voucher.labour.isNotEmpty) 'Labour ${voucher.labour}',
        if (voucher.spares.isNotEmpty) 'Spares ${voucher.spares}',
        if (voucher.vas.isNotEmpty) 'VAS ${voucher.vas}',
        if (voucher.note.isNotEmpty) voucher.note,
      ].where((part) => part.isNotEmpty).join('   ·   ');

  @override
  Widget build(BuildContext context) {
    final related = vouchers.where((voucher) {
      if (row.jobCard.isNotEmpty && voucher.jobCard == row.jobCard) {
        return true;
      }
      return row.vehicle.isNotEmpty &&
          voucher.registration.isNotEmpty &&
          voucher.registration == row.vehicle;
    }).toList();
    final items = row.items
        .split(RegExp(r'\r?\n'))
        .map((line) => line.trim())
        .where((line) => line.isNotEmpty)
        .toList();
    final remark = row.reason.isEmpty
        ? 'This row needs a manual check.'
        : plainRemark(
            row.reason,
            jobCard: row.jobCard,
            vehicle: row.vehicle,
          );
    return Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Wrap(
                spacing: 8,
                runSpacing: 6,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  if (row.jobCard.isEmpty)
                    const Text('No job card', style: _titleStyle)
                  else
                    _Labelled(
                      label: 'JC ',
                      value: row.jobCard,
                      style: _titleStyle,
                    ),
                  if (vehicleMismatch(row.reason) case (final sheet, final tally)) ...[
                    _Pill('Tracksheet $sheet', copyText: sheet),
                    _Pill('Tally $tally', copyText: tally),
                  ] else if (row.vehicle.isNotEmpty)
                    _Pill(row.vehicle),
                  if (row.status.isNotEmpty) _Pill(row.status),
                  _Pill(checkCause(row.reason)),
                  if (written)
                    const _Pill('Written', filled: true),
                ],
              ),
              if (row.customer.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Align(
                    alignment: Alignment.centerLeft,
                    child: Copyable(
                      copyText: row.customer,
                      child: Text(
                        row.customer,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                    ),
                  ),
                ),
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Wrap(
                  children: [
                    for (final (index, (label, value)) in [
                      if (row.model.isNotEmpty) ('Model: ', row.model),
                      if (row.adviser.isNotEmpty) ('Adviser: ', row.adviser),
                      if (row.technician.isNotEmpty) ('Tech: ', row.technician),
                    ].indexed) ...[
                      if (index > 0) const Text('   ·   ', style: _metaStyle),
                      _Labelled(label: label, value: value, style: _metaStyle),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 12),
              Copyable(
                copyText: remark,
                child: Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: tsCheckBg,
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: const Color(0xFFFDE68A)),
                  ),
                  child: Text(
                    remark,
                    style: const TextStyle(fontSize: 13, height: 1.35, color: tsInk),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              const _Heading('TRACKSHEET AND TALLY'),
              const SizedBox(height: 6),
              _DiffTable(row: row, tallyDate: _billDate(row, related)),
              if (related.isNotEmpty) ...[
                const SizedBox(height: 14),
                _Heading(
                  'TALLY VOUCHERS (${related.length})',
                  copyText: related.map(_voucherLine).join('\n'),
                ),
                const SizedBox(height: 6),
                for (final voucher in related)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Copyable(
                      copyText: _voucherLine(voucher),
                      child: Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: tsBg,
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(color: tsLine),
                        ),
                        child: Text(
                          _voucherLine(voucher),
                          style: const TextStyle(fontSize: 12, height: 1.35),
                        ),
                      ),
                    ),
                  ),
              ],
              if (items.isNotEmpty) ...[
                const SizedBox(height: 6),
                _Heading('ITEMS (${items.length})', copyText: items.join('\n')),
                const SizedBox(height: 6),
                for (final item in items)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: Copyable(
                      copyText: item,
                      child: Text(item, style: const TextStyle(fontSize: 12)),
                    ),
                  ),
              ],
            ],
          ),
        ),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
          decoration: const BoxDecoration(
            border: Border(top: BorderSide(color: tsLine)),
          ),
          child: Row(
            children: [
              if (written)
                const Text(
                  'Written on the Tracksheet',
                  style: TextStyle(color: tsGreen, fontWeight: FontWeight.w700),
                )
              else ...[
                if (writtenEarlier)
                  const Expanded(
                    child: Text(
                      'Written on an earlier compare',
                      style: TextStyle(color: tsGreen, fontWeight: FontWeight.w700),
                    ),
                  ),
                if (canWrite &&
                    row.jobCard.isNotEmpty &&
                    checkRowWriteEnabled(row.reason))
                  FilledButton.icon(
                    onPressed: onWrite,
                    style: glassLook(
                      fill: tsGreen,
                      foreground: tsWhite,
                    ),
                    icon: const Icon(Icons.save_outlined, size: 18),
                    label: Text(
                      row.suggestJobCard.isEmpty
                          ? 'Write Tally values to Tracksheet'
                          : 'Write to this card',
                    ),
                  )
                else if (!writtenEarlier)
                  const Text(
                    'This row stays on Check manually.',
                    style: TextStyle(color: tsMuted, fontSize: 12),
                  ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

String _billDate(OutcomeRow row, List<VoucherRowView> related) {
  if (row.tallyWhen.trim().isNotEmpty) {
    return row.tallyWhen;
  }
  final dates = <String>[];
  for (final voucher in related) {
    final when = voucher.when.trim();
    if (when.isNotEmpty && !dates.contains(when)) {
      dates.add(when);
    }
  }
  return dates.join(' and ');
}

class _DiffTable extends StatelessWidget {
  const _DiffTable({required this.row, required this.tallyDate});

  final OutcomeRow row;
  final String tallyDate;

  @override
  Widget build(BuildContext context) {
    final lines = <(String, String, String)>[
      if (vehicleMismatch(row.reason) case (final sheet, final tally))
        ('Vehicle', sheet, tally),
      ('Bill #', _dash(_sheetBill()), _dash(row.tallyBills)),
      ('Job card date\nTally bill date', _dash(_sheetDate()), _dash(tallyDate)),
      ('Labour', _dash(_sheetMoney(row.sheetLabour)), _dash(_tallyMoney(row.tallyLabour, row.labour))),
      ('Spares', _dash(_sheetMoney(row.sheetSpares)), _dash(_tallyMoney(row.tallySpares, row.spares))),
      ('Total', _dash(_sheetMoney(row.sheetTotal)), _dash(_tallyMoney(row.tallyTotal, row.amount))),
      ('VAS', _dash(_sheetMoney(row.sheetVas)), _dash(_tallyMoney(row.tallyVas, row.vas))),
    ];
    return Table(
      columnWidths: const {
        0: FixedColumnWidth(88),
        1: FlexColumnWidth(),
        2: FlexColumnWidth(),
      },
      border: TableBorder.all(color: tsLine),
      children: [
        const TableRow(
          decoration: BoxDecoration(color: Color(0xFFF8FAF9)),
          children: [
            _Cell('Field', head: true),
            _Cell('Tracksheet', head: true),
            _Cell('Tally', head: true),
          ],
        ),
        for (final line in lines)
          TableRow(
            children: [
              _Cell(line.$1),
              _Cell(line.$2),
              _Cell(line.$3),
            ],
          ),
      ],
    );
  }

  String _sheetBill() => row.sheetKnown ? row.sheetBill : row.trackBill;

  String _sheetDate() => row.sheetKnown ? row.sheetWhen : row.when;

  String _sheetMoney(String value) => row.sheetKnown ? value : '';

  String _tallyMoney(String tallyValue, String fallback) =>
      row.sheetKnown ? tallyValue : fallback;

  String _dash(String value) => value.trim().isEmpty ? '—' : value;
}

class _Cell extends StatelessWidget {
  const _Cell(this.text, {this.head = false});

  final String text;
  final bool head;

  @override
  Widget build(BuildContext context) {
    return Copyable(
      copyText: text == '—' ? '' : text,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
        child: Text(
          text,
          style: TextStyle(
            fontSize: 12,
            fontWeight: head ? FontWeight.w700 : FontWeight.w500,
            color: head ? tsMuted : tsInk,
          ),
        ),
      ),
    );
  }
}

class _Pill extends StatelessWidget {
  const _Pill(this.text, {this.filled = false, this.copyText});

  final String text;
  final bool filled;

  /// Copied by a right-click. Defaults to [text].
  final String? copyText;

  @override
  Widget build(BuildContext context) {
    return Copyable(copyText: copyText ?? text, child: _box());
  }

  Widget _box() {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: filled ? tsGreenSoft : const Color(0xFFF1F5F9),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: filled ? tsGreen : tsLine),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: filled ? tsGreen : tsInk,
        ),
      ),
    );
  }
}

extension on String {
  String ifEmpty(String fallback) => trim().isEmpty ? fallback : this;
}

class _Line {
  const _Line(this.label, this.value);
  final String label;
  final String value;
}

class _Side extends StatelessWidget {
  const _Side({required this.title, required this.lines});

  final String title;
  final List<_Line> lines;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: tsBg,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(
              color: tsGreen,
              fontWeight: FontWeight.w700,
              fontSize: 12,
            ),
          ),
          const SizedBox(height: 6),
          for (final line in lines)
            Padding(
              padding: const EdgeInsets.only(bottom: 3),
              child: Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: '${line.label}: ',
                      style: const TextStyle(
                        color: tsMuted,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    TextSpan(
                      text: line.value.trim().isEmpty ? '—' : line.value,
                      style: const TextStyle(color: tsInk, fontSize: 12),
                    ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Separate list for Claim Bill-Labour / Claim Bill-Parts (not Job Cards).
class ClaimBillsPanel extends StatefulWidget {
  const ClaimBillsPanel({
    super.key,
    required this.vouchers,
    this.canWrite = false,
    this.writing = false,
    this.claimWriteCount = 0,
    this.isWriting,
    this.isWritten,
    this.onWriteClaims,
    this.onWriteClaim,
  });

  final List<VoucherRowView> vouchers;
  /// Practice save allowed (not gated on a global in-flight write).
  final bool canWrite;
  /// True while any Tracksheet write is in flight — disables bulk only.
  final bool writing;
  final int claimWriteCount;
  final bool Function(VoucherRowView row)? isWriting;
  final bool Function(VoucherRowView row)? isWritten;
  final VoidCallback? onWriteClaims;
  final ValueChanged<VoucherRowView>? onWriteClaim;

  @override
  State<ClaimBillsPanel> createState() => _ClaimBillsPanelState();
}

class _ClaimBillsPanelState extends State<ClaimBillsPanel> {
  final TextEditingController _search = TextEditingController();

  static const _columnWidths = {
    0: FlexColumnWidth(1.3),
    1: FlexColumnWidth(0.9),
    2: FlexColumnWidth(1.3),
    3: FlexColumnWidth(1.5),
    4: FlexColumnWidth(1.05),
    5: FlexColumnWidth(1.05),
    6: FlexColumnWidth(0.95),
    7: FixedColumnWidth(88),
  };

  static const _headers = [
    'Voucher',
    'Date',
    'Voucher type',
    'Insurer',
    'Labour (excl. GST)',
    'Spares (excl. GST)',
    'Status',
    'Action',
  ];

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  static String _money(double value) {
    if (value == 0) {
      return '—';
    }
    if ((value - value.roundToDouble()).abs() < 0.005) {
      return value.round().toString().replaceAllMapped(
            RegExp(r'(\d)(?=(\d{3})+$)'),
            (m) => '${m[1]},',
          );
    }
    return value.toStringAsFixed(2).replaceAllMapped(
          RegExp(r'(\d)(?=(\d{3})+\.)'),
          (m) => '${m[1]},',
        );
  }

  static List<String> _cells(VoucherRowView row) => [
        row.voucherNumber,
        row.when,
        row.voucherType.isEmpty ? '—' : row.voucherType,
        row.customer,
        row.labour.isEmpty ? '—' : row.labour,
        row.spares.isEmpty ? '—' : row.spares,
        row.status.isEmpty ? '—' : row.status,
      ];

  static bool _matches(VoucherRowView row, String query) {
    final hay = [
      row.voucherNumber,
      row.when,
      row.voucherType,
      row.customer,
      row.labour,
      row.spares,
      row.total,
      row.status,
      row.jobCard,
      row.registration,
      row.branch,
    ].join(' ').toLowerCase();
    return hay.contains(query);
  }

  static Widget _cell(
    String value, {
    required bool header,
  }) {
    final padded = Padding(
      padding: EdgeInsets.symmetric(
        horizontal: 8,
        vertical: header ? 10 : 8,
      ),
      child: Text(
        value,
        style: TextStyle(
          color: header ? tsGreen : tsInk,
          fontWeight: header ? FontWeight.w700 : FontWeight.w400,
          fontSize: 12,
          height: header ? null : 1.3,
        ),
      ),
    );
    // Right-click Copy like other screens. Do not use fill: true here —
    // Table cells get unbounded height and SizedBox.expand would crash.
    return Copyable(copyText: value, child: padded);
  }

  static Widget _writeCell({
    required bool writingRow,
    required bool writtenRow,
    required bool enabled,
    required VoidCallback? onPressed,
  }) {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
      child: Align(
        alignment: Alignment.centerLeft,
        child: writingRow
            ? const Text(
                'Writing…',
                style: TextStyle(
                  color: tsMuted,
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              )
            : writtenRow
                ? const Text(
                    'Written',
                    style: TextStyle(
                      color: tsGreen,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  )
                : TextButton(
                    onPressed: enabled ? onPressed : null,
                    style: TextButton.styleFrom(
                      foregroundColor: tsGreen,
                      disabledForegroundColor: tsMuted,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 8,
                        vertical: 4,
                      ),
                      minimumSize: Size.zero,
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      visualDensity: VisualDensity.compact,
                    ),
                    child: const Text(
                      'Write',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final allClaims = claimBillRows(widget.vouchers);
    final query = _search.text.trim().toLowerCase();
    final claims = query.isEmpty
        ? allClaims
        : [
            for (final row in allClaims)
              if (_matches(row, query)) row,
          ];
    var labourTotal = 0.0;
    var sparesTotal = 0.0;
    var billTotal = 0.0;
    for (final row in claims) {
      labourTotal += parseMoneyDisplay(row.labour);
      sparesTotal += parseMoneyDisplay(row.spares);
      billTotal += parseMoneyDisplay(row.total);
    }
    if (allClaims.isEmpty) {
      return const Center(
        child: Text(
          'No claim bills in this compare.',
          style: TextStyle(color: tsMuted, fontSize: 14),
        ),
      );
    }
    final countLabel = query.isEmpty
        ? '${claims.length} claim bill${claims.length == 1 ? '' : 's'}'
        : '${claims.length} of ${allClaims.length} claim bills';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: SizedBox(
            height: 36,
            child: TextField(
              controller: _search,
              onChanged: (_) => setState(() {}),
              style: const TextStyle(fontSize: 12, color: tsInk),
              decoration: InputDecoration(
                isDense: true,
                filled: true,
                fillColor: tsWhite,
                hintText: 'Search voucher, insurer, type, status…',
                hintStyle: const TextStyle(fontSize: 12, color: tsMuted),
                prefixIcon: const Icon(Icons.search, size: 16, color: tsMuted),
                prefixIconConstraints: const BoxConstraints(
                  minWidth: 32,
                  minHeight: 32,
                ),
                suffixIcon: query.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Clear',
                        icon: const Icon(Icons.close, size: 16, color: tsMuted),
                        onPressed: () {
                          _search.clear();
                          setState(() {});
                        },
                      ),
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 8,
                  vertical: 8,
                ),
                border: const OutlineInputBorder(
                  borderSide: BorderSide(color: tsLine),
                  borderRadius: BorderRadius.all(Radius.circular(6)),
                ),
                enabledBorder: const OutlineInputBorder(
                  borderSide: BorderSide(color: tsLine),
                  borderRadius: BorderRadius.all(Radius.circular(6)),
                ),
                focusedBorder: const OutlineInputBorder(
                  borderSide: BorderSide(color: tsGreen),
                  borderRadius: BorderRadius.all(Radius.circular(6)),
                ),
              ),
            ),
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: tsWhite,
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: tsLine),
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Table(
                      border: const TableBorder(
                        bottom: BorderSide(color: tsLine),
                        verticalInside: BorderSide(color: tsLine),
                      ),
                      columnWidths: _columnWidths,
                      defaultVerticalAlignment:
                          TableCellVerticalAlignment.middle,
                      children: [
                        TableRow(
                          decoration: const BoxDecoration(color: tsGreenSoft),
                          children: [
                            for (final label in _headers)
                              _cell(label, header: true),
                          ],
                        ),
                      ],
                    ),
                    Expanded(
                      child: claims.isEmpty
                          ? const Center(
                              child: Text(
                                'No claim bills match this search.',
                                style: TextStyle(color: tsMuted, fontSize: 14),
                              ),
                            )
                          : SingleChildScrollView(
                              child: Table(
                                border: const TableBorder(
                                  horizontalInside: BorderSide(color: tsLine),
                                  verticalInside: BorderSide(color: tsLine),
                                ),
                                columnWidths: _columnWidths,
                                defaultVerticalAlignment:
                                    TableCellVerticalAlignment.middle,
                                children: [
                                  for (var i = 0; i < claims.length; i++)
                                    TableRow(
                                      decoration: BoxDecoration(
                                        color: i.isOdd ? tsBg : tsWhite,
                                      ),
                                      children: [
                                        for (final value in _cells(claims[i]))
                                          _cell(value, header: false),
                                        _writeCell(
                                          writingRow: widget.isWriting
                                                  ?.call(claims[i]) ??
                                              false,
                                          writtenRow: widget.isWritten
                                                  ?.call(claims[i]) ??
                                              false,
                                          // Keep other rows' Write green while one
                                          // row is in flight (avoids the table flash).
                                          enabled: widget.canWrite &&
                                              claims[i]
                                                  .voucherNumber
                                                  .trim()
                                                  .isNotEmpty &&
                                              widget.onWriteClaim != null,
                                          onPressed: widget.onWriteClaim == null
                                              ? null
                                              : () => widget
                                                  .onWriteClaim!(claims[i]),
                                        ),
                                      ],
                                    ),
                                ],
                              ),
                            ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
        Container(
          padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
          decoration: const BoxDecoration(
            color: tsWhite,
            border: Border(top: BorderSide(color: tsLine)),
          ),
          child: Row(
            children: [
              Text(
                countLabel,
                style: const TextStyle(
                  color: tsMuted,
                  fontWeight: FontWeight.w600,
                  fontSize: 12,
                ),
              ),
              const SizedBox(width: 12),
              OutlinedButton.icon(
                onPressed: widget.canWrite &&
                        !widget.writing &&
                        widget.claimWriteCount > 0 &&
                        widget.onWriteClaims != null
                    ? widget.onWriteClaims
                    : null,
                style: glassLook(
                  foreground: tsGreen,
                  visualDensity: VisualDensity.compact,
                ),
                icon: const Icon(Icons.save_outlined, size: 16),
                label: Text('Write all claims (${widget.claimWriteCount})'),
              ),
              const Spacer(),
              Text(
                'Labour (excl. GST) ${_money(labourTotal)}   '
                'Spares (excl. GST) ${_money(sparesTotal)}   '
                'Total (incl. GST) ${_money(billTotal)}',
                style: const TextStyle(
                  color: tsInk,
                  fontWeight: FontWeight.w700,
                  fontSize: 12,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
