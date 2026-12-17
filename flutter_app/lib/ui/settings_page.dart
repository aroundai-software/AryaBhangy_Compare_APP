import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../app_version.dart';
import '../state/compare_controller.dart';
import 'theme.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({
    super.key,
    required this.controller,
    this.onOpenVasLedgers,
    this.onHome,
  });

  final CompareController controller;
  final VoidCallback? onOpenVasLedgers;
  final VoidCallback? onHome;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  late final TextEditingController _port;
  late final TextEditingController _website;
  late final TextEditingController _linkSearch;
  final ScrollController _linkScroll = ScrollController();
  String? _draftBranch;
  String _draftCompany = '';

  @override
  void initState() {
    super.initState();
    _port = TextEditingController(text: widget.controller.tallyPort);
    _website = TextEditingController(text: widget.controller.website);
    _linkSearch = TextEditingController();
  }

  @override
  void dispose() {
    _port.dispose();
    _website.dispose();
    _linkSearch.dispose();
    _linkScroll.dispose();
    super.dispose();
  }

  void _syncDraftBranch(CompareController controller) {
    final company = controller.company.trim();
    final linked = company.isEmpty ? '' : controller.linkedBranchFor(company);
    final choices = controller.linkableBranches;
    if (company != _draftCompany) {
      _draftCompany = company;
      _draftBranch = linked.isNotEmpty && choices.contains(linked)
          ? linked
          : (choices.isEmpty ? null : choices.first);
      return;
    }
    if (linked.isNotEmpty &&
        choices.contains(linked) &&
        (_draftBranch == null || _draftBranch == linked)) {
      _draftBranch = linked;
      return;
    }
    if (_draftBranch != null && choices.contains(_draftBranch)) {
      return;
    }
    _draftBranch = choices.isEmpty ? null : choices.first;
  }

  void _pushFields() {
    widget.controller.setConnectionFields(_port.text, _website.text);
  }

  Future<void> _onSaveLink(CompareController controller) async {
    final company = controller.company.trim();
    final branch = (_draftBranch ?? '').trim();
    if (company.isEmpty || branch.isEmpty) {
      return;
    }

    final already = controller.linkedBranchFor(company);
    if (already.isNotEmpty && already.toLowerCase() == branch.toLowerCase()) {
      if (!mounted) {
        return;
      }
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Already linked'),
          content: Text('$company is already linked to $branch.'),
          actions: [
            FilledButton(
              onPressed: () => Navigator.of(context).pop(),
              child: const Text('OK'),
            ),
          ],
        ),
      );
      return;
    }

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Link this Tally company?'),
        content: Text(
          'Tally company:\n$company\n\n'
          'Tracksheet branch:\n$branch\n\n'
          'Compare will use this branch’s job cards for this company until the link changes.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            style: glassLook(fill: tsGreen, foreground: tsWhite),
            child: const Text('Link'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) {
      return;
    }

    final others = controller.companiesLinkedTo(
      branch,
      excludingCompany: company,
    );
    if (others.isNotEmpty) {
      final proceed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Branch already linked'),
          content: Text(
            '$branch is already linked to:\n'
            '${others.map((name) => '• $name').join('\n')}\n\n'
            'Link $company to $branch as well?',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(context).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(context).pop(true),
              style: glassLook(fill: tsGreen, foreground: tsWhite),
              child: const Text('Link anyway'),
            ),
          ],
        ),
      );
      if (proceed != true || !mounted) {
        return;
      }
    }

    controller.saveCompanyBranchLink(branch);
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final practice = controller.practiceSite;
        if (controller.company.isNotEmpty &&
            controller.voucherTypesCompany != controller.company &&
            !controller.loadingVoucherTypes) {
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted) {
              widget.controller.loadVoucherTypes();
            }
          });
        }
        _syncDraftBranch(controller);
        final company = controller.company.trim();
        final linkedBranch = company.isEmpty
            ? ''
            : controller.linkedBranchFor(company);
        final linkChoices = controller.linkableBranches;
        final savedLinks = controller.savedCompanyBranchLinks;
        final saveNote = practice
            ? 'Write can fill Bill #, Labour, Spares, Total and VAS. On demo Tracksheet it also fills Bill Date, Tally Checked.'
            : controller.liveWebsite
            ? 'Saving stays off until the update token is in the app.'
            : 'Saving stays off for this address.';
        final connected =
            controller.tallyOnline && !controller.checkingConnection;
        final connectionProblem =
            controller.connectionNote.contains('Unable') ||
            controller.connectionNote.toLowerCase().contains('could not');
        final connectionCard = _Card(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Connection',
                style: TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                  color: tsInk,
                ),
              ),
              const SizedBox(height: 14),
              const _FieldLabel('Tally port'),
              TextField(
                controller: _port,
                enabled: !controller.checkingConnection,
                keyboardType: TextInputType.number,
                inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                decoration: _decoration(hint: '9000'),
                onChanged: (_) => _pushFields(),
              ),
              const SizedBox(height: 14),
              const _FieldLabel('Website'),
              TextField(
                controller: _website,
                enabled: !controller.checkingConnection,
                decoration: _decoration(hint: 'https://example.com'),
                onChanged: (_) => _pushFields(),
              ),
              const SizedBox(height: 16),
              Wrap(
                spacing: 12,
                runSpacing: 10,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  FilledButton.icon(
                    onPressed: controller.checkingConnection
                        ? null
                        : () {
                            _pushFields();
                            controller.checkConnection();
                          },
                    style: glassLook(
                      fill: tsGreen,
                      foreground: tsWhite,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 12,
                      ),
                    ),
                    icon: Icon(
                      controller.checkingConnection
                          ? Icons.hourglass_top
                          : Icons.lan_outlined,
                      size: 18,
                    ),
                    label: Text(
                      controller.checkingConnection
                          ? 'Checking…'
                          : 'Check connection',
                    ),
                  ),
                  if (connected) const _ConnectedMark(),
                ],
              ),
              if (!connected &&
                  connectionProblem &&
                  controller.connectionNote.isNotEmpty) ...[
                const SizedBox(height: 10),
                Text(
                  controller.connectionNote,
                  style: const TextStyle(
                    color: tsInk,
                    height: 1.35,
                    fontSize: 12,
                  ),
                ),
              ],
            ],
          ),
        );

        final linkQuery = _linkSearch.text.trim().toLowerCase();
        final shownLinks = [
          for (final entry in savedLinks)
            if (linkQuery.isEmpty ||
                entry.key.toLowerCase().contains(linkQuery) ||
                entry.value.toLowerCase().contains(linkQuery))
              entry,
        ];

        final branchTop = <Widget>[
          const Text(
            'Tracksheet branch',
            style: TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: tsInk,
            ),
          ),
          if (company.isEmpty || linkedBranch.isEmpty) ...[
            const SizedBox(height: 4),
            Text(
              company.isEmpty
                  ? 'Open a company in Tally, then link it to a Tracksheet branch.'
                  : 'Nothing is linked for $company yet.',
              style: const TextStyle(
                fontSize: 12,
                color: tsAmber,
                height: 1.35,
                fontWeight: FontWeight.w600,
              ),
            ),
          ],
          const SizedBox(height: 10),
          DropdownButtonFormField<String>(
            // ignore: deprecated_member_use
            value: _draftBranch != null && linkChoices.contains(_draftBranch)
                ? _draftBranch
                : null,
            isExpanded: true,
            decoration: _decoration(hint: 'Select branch'),
            items: [
              for (final name in linkChoices)
                DropdownMenuItem(value: name, child: Text(name)),
            ],
            onChanged: company.isEmpty || linkChoices.isEmpty
                ? null
                : (value) {
                    setState(() => _draftBranch = value);
                  },
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              FilledButton(
                onPressed:
                    company.isEmpty ||
                        _draftBranch == null ||
                        _draftBranch!.isEmpty
                    ? null
                    : () => _onSaveLink(controller),
                style: glassLook(
                  fill: tsGreen,
                  foreground: tsWhite,
                  padding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 10,
                  ),
                  visualDensity: VisualDensity.compact,
                ),
                child: const Text('Save link'),
              ),
              const SizedBox(width: 8),
              OutlinedButton(
                onPressed: linkedBranch.isEmpty
                    ? null
                    : controller.clearCompanyBranchLink,
                style: glassLook(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 10,
                  ),
                  visualDensity: VisualDensity.compact,
                ),
                child: const Text('Clear'),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Text(
            'Saved links (${savedLinks.length})',
            style: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: tsInk,
            ),
          ),
          const SizedBox(height: 8),
          TextField(
            controller: _linkSearch,
            decoration: _decoration(hint: 'Search links'),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 8),
        ];

        Widget linkRow(MapEntry<String, String> entry) {
          return DecoratedBox(
            decoration: BoxDecoration(
              color: tsWhite,
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: tsLine),
            ),
            child: Padding(
              padding: const EdgeInsets.only(left: 8),
              child: Row(
                children: [
                  Expanded(
                    child: Tooltip(
                      message: '${entry.key} \u2192 ${entry.value}',
                      child: Text(
                        '${entry.key} \u2192 ${entry.value}',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          color: tsInk,
                          height: 1.3,
                        ),
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Remove link',
                    onPressed: () =>
                        controller.clearCompanyBranchLinkFor(entry.key),
                    visualDensity: VisualDensity.compact,
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(
                      minWidth: 30,
                      minHeight: 30,
                    ),
                    icon: const Icon(Icons.close, size: 16, color: tsRed),
                  ),
                ],
              ),
            ),
          );
        }

        final linksNote = Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Text(
            savedLinks.isEmpty
                ? 'No companies linked yet.'
                : 'No link matches that search.',
            style: const TextStyle(fontSize: 12, color: tsMuted, height: 1.35),
          ),
        );

        final branchCard = _Card(
          child: LayoutBuilder(
            builder: (context, box) {
              // Normal case: only the saved-links list scrolls.
              if (box.maxHeight >= 300) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    ...branchTop,
                    Expanded(
                      child: shownLinks.isEmpty
                          ? linksNote
                          : Scrollbar(
                              controller: _linkScroll,
                              thumbVisibility: true,
                              child: ListView.separated(
                                controller: _linkScroll,
                                padding: const EdgeInsets.only(right: 10),
                                itemCount: shownLinks.length,
                                separatorBuilder: (_, _) =>
                                    const SizedBox(height: 6),
                                itemBuilder: (context, index) =>
                                    linkRow(shownLinks[index]),
                              ),
                            ),
                    ),
                  ],
                );
              }
              // Very short window: the card's own contents scroll.
              return SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    ...branchTop,
                    if (shownLinks.isEmpty)
                      linksNote
                    else
                      for (final entry in shownLinks) ...[
                        linkRow(entry),
                        const SizedBox(height: 6),
                      ],
                  ],
                ),
              );
            },
          ),
        );

        final allowCard = _Card(
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      'Allow saving on the Tracksheet',
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: tsInk,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      saveNote,
                      style: const TextStyle(
                        fontSize: 11,
                        color: tsMuted,
                        height: 1.3,
                      ),
                    ),
                  ],
                ),
              ),
              Switch(
                value: practice && controller.allowPracticeSave,
                activeThumbColor: tsGreen,
                onChanged: practice && !controller.checkingConnection
                    ? controller.setAllowPracticeSave
                    : null,
              ),
            ],
          ),
        );

        return Padding(
          padding: const EdgeInsets.fromLTRB(28, 22, 28, 8),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  const Text(
                    'Settings',
                    style: TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.w700,
                      color: tsInk,
                    ),
                  ),
                  const Spacer(),
                  OutlinedButton(
                    onPressed: widget.onOpenVasLedgers,
                    style: glassLook(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 6,
                      ),
                      visualDensity: VisualDensity.compact,
                    ),
                    child: const Text(
                      'VAS Ledger',
                      style: TextStyle(fontSize: 13),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),
              Expanded(
                child: LayoutBuilder(
                  builder: (context, area) {
                    // Wider left cards on big windows; never more than ~45%.
                    final leftWidth = (area.maxWidth * 0.45).clamp(
                      380.0,
                      520.0,
                    );
                    return Row(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        SizedBox(
                          width: leftWidth,
                          child: LayoutBuilder(
                            builder: (context, box) {
                              // Normal case: the three cards fill the column.
                              if (box.maxHeight >= 640) {
                                return Column(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
                                  children: [
                                    connectionCard,
                                    const SizedBox(height: 14),
                                    allowCard,
                                    const SizedBox(height: 14),
                                    Expanded(child: branchCard),
                                  ],
                                );
                              }
                              // Very short window: this column's cards scroll.
                              return SingleChildScrollView(
                                child: Column(
                                  crossAxisAlignment:
                                      CrossAxisAlignment.stretch,
                                  children: [
                                    connectionCard,
                                    const SizedBox(height: 14),
                                    allowCard,
                                    const SizedBox(height: 14),
                                    SizedBox(height: 360, child: branchCard),
                                  ],
                                ),
                              );
                            },
                          ),
                        ),
                        const SizedBox(width: 16),
                        Expanded(child: _VoucherTypes(controller: controller)),
                      ],
                    );
                  },
                ),
              ),
              const SizedBox(height: 10),
              const Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(
                    appVersionLabel,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: tsMuted,
                    ),
                  ),
                  SizedBox(width: 10),
                  Text(
                    'aroundai',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w400,
                      color: tsMuted,
                    ),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }
}

class _Card extends StatelessWidget {
  const _Card({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: tsWhite,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: tsLine),
      ),
      child: Padding(padding: const EdgeInsets.all(16), child: child),
    );
  }
}

class _ConnectedMark extends StatelessWidget {
  const _ConnectedMark();

  @override
  Widget build(BuildContext context) {
    return const Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        DecoratedBox(
          decoration: BoxDecoration(
            color: Color(0xFF1F8A4C),
            shape: BoxShape.circle,
          ),
          child: SizedBox(width: 8, height: 8),
        ),
        SizedBox(width: 6),
        Text(
          'Connected',
          style: TextStyle(
            color: Color(0xFF1F8A4C),
            fontWeight: FontWeight.w600,
            fontSize: 13,
          ),
        ),
      ],
    );
  }
}

class _VoucherTypes extends StatefulWidget {
  const _VoucherTypes({required this.controller});

  final CompareController controller;

  @override
  State<_VoucherTypes> createState() => _VoucherTypesState();
}

class _VoucherTypesState extends State<_VoucherTypes> {
  late final TextEditingController _search;

  @override
  void initState() {
    super.initState();
    _search = TextEditingController();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  void _save(Set<String> ticks) {
    widget.controller.saveVoucherTypes(ticks);
  }

  @override
  Widget build(BuildContext context) {
    final controller = widget.controller;
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final company = controller.company;
        final saved =
            company.isNotEmpty &&
            controller.voucherTypesByCompany.containsKey(company);
        final ticks = controller.dialogVoucherTypeTicks();
        final catalog = controller.availableVoucherTypes.isNotEmpty
            ? controller.availableVoucherTypes
            : controller.shownVoucherTypes(company);
        final query = _search.text.trim().toLowerCase();
        final matched = catalog.where(
          (name) => query.isEmpty || name.toLowerCase().contains(query),
        );
        final names = [
          ...matched.where(ticks.contains),
          ...matched.where((name) => !ticks.contains(name)),
        ];
        return _Card(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  const Text(
                    'Voucher types',
                    style: TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                      color: tsInk,
                    ),
                  ),
                  const SizedBox(width: 12),
                  if (catalog.isNotEmpty)
                    Expanded(
                      child: Text(
                        '${catalog.where(ticks.contains).length} of ${catalog.length} selected',
                        textAlign: TextAlign.right,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontSize: 12, color: tsMuted),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 10),
              if (company.isEmpty)
                const _Notice(
                  'Open a company in Tally first. The list is for that company only.',
                )
              else if (!saved)
                _Notice(
                  'Nothing is saved for $company yet. Tick the voucher types to save them.',
                )
              else
                Text(
                  'Saved for $company',
                  style: const TextStyle(
                    fontSize: 12,
                    color: tsMuted,
                    height: 1.35,
                  ),
                ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _search,
                      decoration: _decoration(hint: 'Search voucher types'),
                      onChanged: (_) => setState(() {}),
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: company.isEmpty || names.isEmpty
                        ? null
                        : () {
                            final next = controller.dialogVoucherTypeTicks()
                              ..addAll(names);
                            _save(next);
                          },
                    style: glassLook(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      visualDensity: VisualDensity.compact,
                    ),
                    child: const Text('Select all'),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: company.isEmpty ? null : () => _save(<String>{}),
                    style: glassLook(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                      visualDensity: VisualDensity.compact,
                    ),
                    child: const Text('Clear'),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Expanded(
                child: controller.loadingVoucherTypes && names.isEmpty
                    ? const Center(
                        child: Text('Reading voucher types from Tally…'),
                      )
                    : names.isEmpty
                    ? Center(
                        child: Text(
                          catalog.isEmpty
                              ? 'No voucher types were read. Open the company in Tally, then check the connection.'
                              : 'No voucher type matches that search.',
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: tsMuted, height: 1.35),
                        ),
                      )
                    : LayoutBuilder(
                        builder: (context, box) {
                          final cols = box.maxWidth >= 640 ? 3 : 2;
                          return ListView.builder(
                            itemCount: (names.length / cols).ceil(),
                            itemBuilder: (context, index) {
                              return Padding(
                                padding: const EdgeInsets.only(bottom: 8),
                                child: Row(
                                  children: [
                                    for (var k = 0; k < cols; k++) ...[
                                      if (k > 0) const SizedBox(width: 8),
                                      Expanded(
                                        child: index * cols + k < names.length
                                            ? _VoucherTick(
                                                name: names[index * cols + k],
                                                ticked: ticks.contains(
                                                  names[index * cols + k],
                                                ),
                                                enabled: company.isNotEmpty,
                                                onChanged: (value) => _toggle(
                                                  ticks,
                                                  names[index * cols + k],
                                                  value,
                                                ),
                                              )
                                            : const SizedBox.shrink(),
                                      ),
                                    ],
                                  ],
                                ),
                              );
                            },
                          );
                        },
                      ),
              ),
            ],
          ),
        );
      },
    );
  }

  void _toggle(Set<String> ticks, String name, bool? value) {
    final next = Set<String>.from(ticks);
    if (value == true) {
      next.add(name);
    } else {
      next.remove(name);
    }
    _save(next);
  }
}

class _VoucherTick extends StatelessWidget {
  const _VoucherTick({
    required this.name,
    required this.ticked,
    required this.enabled,
    required this.onChanged,
  });

  final String name;
  final bool ticked;
  final bool enabled;
  final ValueChanged<bool?> onChanged;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: tsWhite,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(8),
        side: const BorderSide(color: tsLine),
      ),
      child: CheckboxListTile(
        dense: true,
        visualDensity: VisualDensity.compact,
        contentPadding: const EdgeInsets.symmetric(horizontal: 8),
        value: ticked,
        activeColor: tsGreen,
        checkboxShape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(4),
        ),
        title: Text(
          name,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: 13, color: tsInk),
        ),
        controlAffinity: ListTileControlAffinity.leading,
        onChanged: enabled ? onChanged : null,
      ),
    );
  }
}

class _Notice extends StatelessWidget {
  const _Notice(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: BoxDecoration(
        color: const Color(0xFFFDF1DC),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xFFF3DDB0)),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Padding(
              padding: EdgeInsets.only(top: 1),
              child: Icon(
                Icons.warning_amber_rounded,
                size: 14,
                color: tsAmber,
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                text,
                style: const TextStyle(
                  fontSize: 12,
                  color: tsAmber,
                  height: 1.35,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _FieldLabel extends StatelessWidget {
  const _FieldLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Text(
        text,
        style: const TextStyle(
          fontSize: 12,
          color: tsMuted,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }
}

InputDecoration _decoration({required String hint}) {
  return InputDecoration(
    hintText: hint,
    isDense: true,
    filled: true,
    fillColor: tsWhite,
    contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 12),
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
