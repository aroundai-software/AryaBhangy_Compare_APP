import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../state/compare_controller.dart';
import 'theme.dart';

class VasLedgersPage extends StatefulWidget {
  const VasLedgersPage({super.key, required this.controller, required this.onBack});

  final CompareController controller;
  final VoidCallback onBack;

  @override
  State<VasLedgersPage> createState() => _VasLedgersPageState();
}

class _VasLedgersPageState extends State<VasLedgersPage> {
  late final TextEditingController _search;
  late final ScrollController _tableScroll;

  @override
  void initState() {
    super.initState();
    _search = TextEditingController();
    _tableScroll = ScrollController();
  }

  @override
  void dispose() {
    _search.dispose();
    _tableScroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final note = controller.vasLedgerNote.trim();
        final noteIsError = note.isNotEmpty && _vasNoteIsError(note);
        final busy = controller.loadingVasLedgers;
        final query = _search.text.trim().toLowerCase();
        final rows = controller.vasLedgers.where((row) {
          if (query.isEmpty) {
            return true;
          }
          return row.ledgerName.toLowerCase().contains(query) ||
              row.vasName.toLowerCase().contains(query);
        }).toList();
        return ColoredBox(
          color: tsBg,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(28, 8, 28, 20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    OutlinedButton(
                      onPressed: widget.onBack,
                      style: glassLook(
                        padding: const EdgeInsets.all(8),
                        minimumSize: const Size(36, 36),
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      child: const Icon(Icons.arrow_back, size: 18),
                    ),
                    const SizedBox(width: 12),
                    const Text(
                      'VAS Ledger',
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w700,
                        color: tsInk,
                      ),
                    ),
                    const Spacer(),
                    const SizedBox(width: 16),
                    SizedBox(
                      width: 260,
                      child: TextField(
                        controller: _search,
                        decoration: _searchDecoration(),
                        onChanged: (_) => setState(() {}),
                      ),
                    ),
                    const SizedBox(width: 10),
                    OutlinedButton.icon(
                      onPressed: busy
                          ? null
                          : () => controller.loadVasLedgers(force: true),
                      style: glassLook(foreground: tsGreen),
                      icon: busy
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: tsGreen,
                              ),
                            )
                          : const Icon(Icons.refresh, size: 18),
                      label: Text(busy ? 'Refreshing…' : 'Refresh'),
                    ),
                    const SizedBox(width: 10),
                    _AddLedgerButton(
                      onPressed: busy ? null : () => _edit(context, controller, null),
                    ),
                  ],
                ),
                const Padding(
                  padding: EdgeInsets.only(left: 48, top: 4),
                  child: Text(
                    'This list is shared across all branches. A change here is saved everywhere.',
                    style: TextStyle(color: tsMuted, height: 1.35),
                  ),
                ),
                if (note.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  Text(
                    note,
                    style: TextStyle(
                      color: noteIsError ? tsRed : tsMuted,
                      fontWeight: noteIsError ? FontWeight.w600 : FontWeight.w400,
                      height: 1.4,
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                Expanded(
                  child: RepaintBoundary(
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        color: tsWhite,
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(color: tsLine),
                      ),
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(10),
                        child: Column(
                          children: [
                            const _Header(),
                            Expanded(
                              child: !controller.vasLedgersReady
                                  ? const Center(child: CircularProgressIndicator())
                                  : rows.isEmpty
                                      ? _EmptyLedgers(
                                          filtered: controller.vasLedgers.isNotEmpty,
                                          onAdd: busy
                                              ? null
                                              : () => _edit(context, controller, null),
                                        )
                                      : Scrollbar(
                                          controller: _tableScroll,
                                          thumbVisibility: true,
                                          child: ListView.builder(
                                            controller: _tableScroll,
                                            physics: const BouncingScrollPhysics(
                                              parent: AlwaysScrollableScrollPhysics(),
                                            ),
                                            itemCount: rows.length,
                                            itemBuilder: (context, index) => _LedgerLine(
                                              controller: controller,
                                              row: rows[index],
                                              number: index + 1,
                                              shaded: index.isOdd,
                                            ),
                                          ),
                                        ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}

class _AddLedgerButton extends StatelessWidget {
  const _AddLedgerButton({required this.onPressed});

  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    return FilledButton.icon(
      onPressed: onPressed,
      style: glassLook(
        fill: tsGreen,
        foreground: tsWhite,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      ),
      icon: const Icon(Icons.add, size: 18),
      label: const Text('Add ledger'),
    );
  }
}

class _EmptyLedgers extends StatelessWidget {
  const _EmptyLedgers({required this.filtered, required this.onAdd});

  final bool filtered;
  final VoidCallback? onAdd;

  @override
  Widget build(BuildContext context) {
    if (filtered) {
      return const Center(
        child: Text(
          'No ledger matches that search.',
          style: TextStyle(color: tsMuted),
        ),
      );
    }
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const DecoratedBox(
            decoration: BoxDecoration(
              color: tsGreenSoft,
              shape: BoxShape.circle,
            ),
            child: Padding(
              padding: EdgeInsets.all(14),
              child: Icon(Icons.format_list_bulleted, color: tsGreen, size: 22),
            ),
          ),
          const SizedBox(height: 14),
          const Text(
            'No VAS ledgers yet',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700, color: tsInk),
          ),
          const SizedBox(height: 6),
          const Text(
            'Link a Tally ledger to a Tracksheet VAS column.',
            style: TextStyle(color: tsMuted),
          ),
          const SizedBox(height: 16),
          _AddLedgerButton(onPressed: onAdd),
        ],
      ),
    );
  }
}

InputDecoration _dialogField(String hint) {
  return InputDecoration(
    hintText: hint,
    isDense: true,
    filled: true,
    fillColor: tsWhite,
    contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
    border: const OutlineInputBorder(
      borderSide: BorderSide(color: tsLine),
      borderRadius: BorderRadius.all(Radius.circular(8)),
    ),
    enabledBorder: const OutlineInputBorder(
      borderSide: BorderSide(color: tsLine),
      borderRadius: BorderRadius.all(Radius.circular(8)),
    ),
  );
}

InputDecoration _searchDecoration() {
  return const InputDecoration(
    hintText: 'Search ledgers',
    isDense: true,
    filled: true,
    fillColor: tsWhite,
    prefixIcon: Icon(Icons.search, size: 18, color: tsMuted),
    contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 12),
    border: OutlineInputBorder(
      borderSide: BorderSide(color: tsLine),
      borderRadius: BorderRadius.all(Radius.circular(8)),
    ),
    enabledBorder: OutlineInputBorder(
      borderSide: BorderSide(color: tsLine),
      borderRadius: BorderRadius.all(Radius.circular(8)),
    ),
  );
}

class _Header extends StatelessWidget {
  const _Header();

  @override
  Widget build(BuildContext context) {
    return const ColoredBox(
      color: tsGreenSoft,
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: 12, vertical: 12),
        child: Row(
          children: [
            _Cell('Sl no', width: 64, strong: true),
            Expanded(child: _Cell('Tally ledger', strong: true)),
            Expanded(flex: 2, child: _Cell('Tracksheet VAS', strong: true)),
            Expanded(child: _Cell('Updated at', strong: true)),
            _Cell('Action', width: 150, strong: true),
          ],
        ),
      ),
    );
  }
}

class _LedgerLine extends StatelessWidget {
  const _LedgerLine({
    required this.controller,
    required this.row,
    required this.number,
    required this.shaded,
  });

  final CompareController controller;
  final VasLedgerRow row;
  final int number;
  final bool shaded;

  @override
  Widget build(BuildContext context) {
    final busy = controller.loadingVasLedgers;
    return ColoredBox(
      color: shaded ? const Color(0xFFF7FAF8) : tsWhite,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Row(
          children: [
            _Cell('$number', width: 64),
            Expanded(child: _Cell(row.ledgerName)),
            Expanded(flex: 2, child: _Cell(row.vasName)),
            Expanded(child: _Cell(vasUpdatedLabel(row.updatedAt))),
            SizedBox(
              width: 150,
              child: Row(
                children: [
                  TextButton(
                    onPressed: busy ? null : () => _edit(context, controller, row),
                    child: const Text('Edit'),
                  ),
                  TextButton(
                    onPressed: busy ? null : () => _remove(context, controller, row),
                    child: const Text('Remove', style: TextStyle(color: tsRed)),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Cell extends StatelessWidget {
  const _Cell(this.text, {this.width, this.strong = false});

  final String text;
  final double? width;
  final bool strong;

  @override
  Widget build(BuildContext context) {
    final label = Text(
      text,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: TextStyle(
        color: tsInk,
        fontWeight: strong ? FontWeight.w700 : FontWeight.w500,
        fontSize: strong ? 13 : 14,
      ),
    );
    if (width == null) {
      return label;
    }
    return SizedBox(width: width, child: label);
  }
}

String vasUpdatedLabel(String raw) {
  final parsed = DateTime.tryParse(raw);
  if (parsed == null) {
    return '';
  }
  // Supabase may send UTC. Show the time on this PC (India).
  return DateFormat('d MMM yyyy, h:mm a')
      .format(parsed.toLocal())
      .replaceAll('AM', 'am')
      .replaceAll('PM', 'pm');
}

bool _vasNoteIsError(String note) {
  const info = <String>{
    'This change is saved here for now. It will go to every branch when the connection is back.',
    'Some changes are still only here. They will go to every branch when the connection is back.',
    'The shared list is not connected here.',
    'Removed here for now.',
    'Showing the last downloaded list. The shared list could not be reached.',
    CompareController.vasListUpdatedNote,
  };
  return !info.contains(note.trim());
}

Future<void> _edit(
  BuildContext context,
  CompareController controller,
  VasLedgerRow? row,
) async {
  final ledger = TextEditingController(text: row?.ledgerName ?? '');
  final vas = TextEditingController(text: row?.vasName ?? '');
  final adding = row == null;
  final saved = await showDialog<bool>(
    context: context,
    builder: (context) {
      var problem = '';
      return StatefulBuilder(
        builder: (context, setState) {
          void clearProblem() {
            if (problem.isEmpty) {
              return;
            }
            setState(() => problem = '');
          }

          return Dialog(
            backgroundColor: tsWhite,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
            child: SizedBox(
              width: 440,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 8, 0),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            adding ? 'Add VAS ledger' : 'Edit VAS ledger',
                            style: const TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                              color: tsInk,
                            ),
                          ),
                        ),
                        IconButton(
                          onPressed: () => Navigator.of(context).pop(false),
                          icon: const Icon(Icons.close, size: 18),
                          color: tsMuted,
                        ),
                      ],
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
                    child: Text(
                      adding
                          ? 'Link a Tally ledger to a Tracksheet VAS.'
                          : 'Change the Tally ledger or the Tracksheet VAS.',
                      style: const TextStyle(color: tsMuted, height: 1.35),
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 20),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Tally ledger *',
                          style: TextStyle(fontWeight: FontWeight.w600, color: tsInk, fontSize: 13),
                        ),
                        const SizedBox(height: 6),
                        TextField(
                          controller: ledger,
                          decoration: _dialogField('Type the Tally ledger'),
                          textCapitalization: TextCapitalization.characters,
                          onChanged: (_) => clearProblem(),
                        ),
                        const SizedBox(height: 6),
                        const Text(
                          'Enter the Tally ledger name exactly as it appears in Tally.',
                          style: TextStyle(color: tsMuted, height: 1.35, fontSize: 12),
                        ),
                        const SizedBox(height: 14),
                        const Text(
                          'Tracksheet VAS *',
                          style: TextStyle(fontWeight: FontWeight.w600, color: tsInk, fontSize: 13),
                        ),
                        const SizedBox(height: 6),
                        TextField(
                          controller: vas,
                          decoration: _dialogField('Type the Tracksheet VAS'),
                          onChanged: (_) => clearProblem(),
                        ),
                        if (problem.isNotEmpty) ...[
                          const SizedBox(height: 12),
                          Text(
                            problem,
                            style: const TextStyle(
                              color: tsRed,
                              fontWeight: FontWeight.w600,
                              height: 1.35,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(height: 18),
                  const Divider(height: 1, color: tsLine),
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 12, 20, 14),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.end,
                      children: [
                        OutlinedButton(
                          onPressed: () => Navigator.of(context).pop(false),
                          style: glassLook(
                            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                          ),
                          child: const Text('Cancel'),
                        ),
                        const SizedBox(width: 8),
                        FilledButton(
                          onPressed: () {
                            final message = controller.vasLedgerProblem(
                              id: row?.id ?? '',
                              ledgerName: ledger.text,
                              vasName: vas.text,
                            );
                            if (message != null) {
                              setState(() => problem = message);
                              return;
                            }
                            Navigator.of(context).pop(true);
                          },
                          style: glassLook(
                            fill: tsGreen,
                            foreground: tsWhite,
                            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                          ),
                          child: const Text('Save'),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      );
    },
  );
  final ledgerName = ledger.text;
  final vasName = vas.text;
  ledger.dispose();
  vas.dispose();
  if (saved != true) {
    return;
  }
  controller.saveVasLedger(
    id: row?.id ?? '',
    ledgerName: ledgerName,
    vasName: vasName,
  );
}

Future<void> _remove(
  BuildContext context,
  CompareController controller,
  VasLedgerRow row,
) async {
  final localOnly = row.id.startsWith('local-');
  final message = localOnly
      ? 'Remove ${row.ledgerName}? It is only saved here so far and has not gone to every branch yet.'
      : 'Remove ${row.ledgerName} from the shared list? Bills with that ledger will no longer map to a VAS.';
  final remove = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      title: const Text('Remove ledger'),
      content: Text(message),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: () => Navigator.of(context).pop(true),
          style: glassLook(fill: tsRed, foreground: tsWhite),
          child: const Text('Remove'),
        ),
      ],
    ),
  );
  if (remove == true) {
    controller.removeVasLedger(row.id);
  }
}
