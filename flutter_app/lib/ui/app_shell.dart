import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../state/compare_controller.dart';
import 'copyable.dart';
import 'history_page.dart';
import 'home_page.dart';
import 'settings_page.dart';
import 'vas_ledgers_page.dart';
import 'reconix_icon.dart';
import 'theme.dart';

class AppShell extends StatefulWidget {
  const AppShell({super.key, required this.controller});

  final CompareController controller;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> with TickerProviderStateMixin {
  int _tab = 0;
  bool _vasOpen = false;
  bool _vasPrefetchStarted = false;
  int _fromTab = 0;
  String? _historyOpenRunId;
  String? _historyOpenMark;
  int _historyOpenToken = 0;
  int _shownHistoryToken = 0;
  String? _shownHistoryRunId;
  String? _shownHistoryMark;
  late final AnimationController _pages;
  late final CurvedAnimation _pageSlide;
  late final AnimationController _vasSlide;
  late final CurvedAnimation _vasCurve;
  Widget? _homePage;
  Widget? _settingsPage;
  Widget? _vasPage;
  final GlobalKey _settingsKey = GlobalKey();
  final GlobalKey _vasKey = GlobalKey();

  @override
  void initState() {
    super.initState();
    _pages = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 420),
      value: 1,
    )..addStatusListener(_onPageSettled);
    _pageSlide = CurvedAnimation(parent: _pages, curve: Curves.easeOutQuart);
    _vasSlide = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 420),
    )..addStatusListener(_onVasSettled);
    _vasCurve = CurvedAnimation(
      parent: _vasSlide,
      curve: Curves.easeOutQuart,
      reverseCurve: Curves.easeOutQuart,
    );
  }

  @override
  void didUpdateWidget(covariant AppShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.controller != widget.controller) {
      _homePage = null;
      _settingsPage = null;
      _vasPage = null;
      _vasPrefetchStarted = false;
    }
  }

  void _onPageSettled(AnimationStatus status) {
    if (status == AnimationStatus.completed && _fromTab != _tab && mounted) {
      if (_tab == 2) {
        // Warm VAS off-screen after Settings has finished sliding in.
        _ensureVasPage();
        _prefetchVasLedgers();
      }
      setState(() {
        _fromTab = _tab;
        _showHistoryOpen();
      });
    }
  }

  void _onVasSettled(AnimationStatus status) {
    if (!mounted) {
      return;
    }
    if (status == AnimationStatus.completed && _vasOpen) {
      // Prefetch usually filled the list while Settings was open; only load if empty.
      if (!widget.controller.vasLedgersReady) {
        widget.controller.loadVasLedgers();
      }
      return;
    }
    if (status == AnimationStatus.dismissed && _vasOpen) {
      setState(() => _vasOpen = false);
    }
  }

  /// Settled on Settings — keep VAS mounted at Offset(1,0) so open only slides.
  bool get _holdVasWarm => _tab == 2 && _fromTab == 2;

  void _showHistoryOpen() {
    _shownHistoryToken = _historyOpenToken;
    _shownHistoryRunId = _historyOpenRunId;
    _shownHistoryMark = _historyOpenMark;
  }

  bool get _pageMoving => _fromTab != _tab;

  @override
  void dispose() {
    _pages.removeStatusListener(_onPageSettled);
    _pageSlide.dispose();
    _pages.dispose();
    _vasSlide.removeStatusListener(_onVasSettled);
    _vasCurve.dispose();
    _vasSlide.dispose();
    super.dispose();
  }

  void _moveTo(int index) {
    if (index == _tab) {
      return;
    }
    setState(() {
      _fromTab = _tab;
      _tab = index;
    });
    _startSlide();
  }

  /// Starts the slide immediately so the page responds on the first frame
  /// after the click instead of holding while the destination builds.
  void _startSlide() {
    if (MediaQuery.disableAnimationsOf(context)) {
      _pages.value = 1;
      setState(() {
        _fromTab = _tab;
        _showHistoryOpen();
      });
      return;
    }
    _pages.forward(from: 0);
  }

  void _selectTab(int index) {
    if (_vasOpen || _vasSlide.value > 0) {
      if (index == _tab) {
        _closeVasLedgers();
        return;
      }
      _vasSlide.value = 0;
      _vasOpen = false;
    }
    if (index != 1) {
      _historyOpenRunId = null;
      _historyOpenMark = null;
    }
    _moveTo(index);
  }

  void _ensureVasPage() {
    _vasPage ??= VasLedgersPage(
      key: _vasKey,
      controller: widget.controller,
      onBack: _closeVasLedgers,
    );
  }

  void _prefetchVasLedgers() {
    if (_vasPrefetchStarted) {
      return;
    }
    _vasPrefetchStarted = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        widget.controller.loadVasLedgers();
      }
    });
  }

  void _openVasLedgers() {
    if (_vasOpen && _vasSlide.value == 1) {
      return;
    }
    _ensureVasPage();
    _prefetchVasLedgers();
    if (MediaQuery.disableAnimationsOf(context)) {
      setState(() => _vasOpen = true);
      _vasSlide.value = 1;
      if (!widget.controller.vasLedgersReady) {
        widget.controller.loadVasLedgers();
      }
      return;
    }
    // Same kick as tab slides: first frame after the click already moves.
    setState(() => _vasOpen = true);
    if (_vasSlide.status == AnimationStatus.reverse) {
      _vasSlide.forward();
    } else {
      _vasSlide.forward(from: 0);
    }
  }

  void _closeVasLedgers() {
    if (!_vasOpen && _vasSlide.value == 0) {
      return;
    }
    if (MediaQuery.disableAnimationsOf(context)) {
      _vasSlide.value = 0;
      setState(() => _vasOpen = false);
      return;
    }
    _vasSlide.reverse();
  }

  /// History keeps an open run painted until the slide has left the screen.
  bool get _historyActive => _tab == 1 || (_fromTab == 1 && _pageMoving);

  bool get _historySettled => _tab == 1 && !_pageMoving;

  bool get _historyMoving => _pageMoving && (_tab == 1 || _fromTab == 1);

  void _openHistoryRun(String? runId, String mark) {
    final changed = _tab != 1;
    setState(() {
      if (changed) {
        _fromTab = _tab;
      }
      _tab = 1;
      _historyOpenRunId = runId;
      _historyOpenMark = mark;
      _historyOpenToken++;
      _showHistoryOpen();
    });
    if (!changed) {
      return;
    }
    _startSlide();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: tsBg,
      body: CallbackShortcuts(
        bindings: <ShortcutActivator, VoidCallback>{
          const SingleActivator(LogicalKeyboardKey.keyC, control: true):
              copyHighlightedText,
        },
        child: SelectionArea(
        contextMenuBuilder: copyContextMenu,
        child: TextHoverCursor(
        child: Column(
        children: [
          ListenableBuilder(
            listenable: widget.controller,
            builder: (context, _) => _ShellTopBar(
              selected: _tab,
              practiceSave: widget.controller.allowPracticeSave &&
                  widget.controller.practiceSite,
              onSelect: _selectTab,
            ),
          ),
          Expanded(
            child: ClipRect(
              child: AnimatedBuilder(
                animation: _vasCurve,
                builder: (context, _) {
                  final t = _vasCurve.value;
                  final keepVas =
                      (_holdVasWarm || _vasOpen || t > 0) && _vasPage != null;
                  final opening = _vasSlide.status != AnimationStatus.reverse;
                  final direction = opening ? 1.0 : -1.0;
                  final travel = opening ? t : 1 - t;
                  // Stable tree: same page body as tab slides; VAS overlays it.
                  // No Settings reparent — that was the hitch vs Compare/History.
                  return Stack(
                    fit: StackFit.expand,
                    children: [
                      ExcludeFocus(
                        excluding: t > 0,
                        child: IgnorePointer(
                          ignoring: t > 0,
                          child: FractionalTranslation(
                            translation: Offset(-t, 0),
                            transformHitTests: false,
                            child: RepaintBoundary(
                              child: _pageBody(includeSettings: true),
                            ),
                          ),
                        ),
                      ),
                      if (keepVas)
                        ExcludeFocus(
                          excluding: t < 1,
                          child: IgnorePointer(
                            ignoring: t < 1,
                            child: FractionalTranslation(
                              translation: Offset(1 - t, 0),
                              transformHitTests: false,
                              child: RepaintBoundary(child: _vasPage!),
                            ),
                          ),
                        ),
                      if (t > 0 && t < 1)
                        Positioned.fill(
                          child: IgnorePointer(
                            child: Align(
                              alignment: Alignment(direction * (1 - (2 * travel)), 0),
                              child: const FractionallySizedBox(
                                widthFactor: 0.16,
                                heightFactor: 1,
                                child: DecoratedBox(
                                  decoration: BoxDecoration(
                                    gradient: LinearGradient(
                                      colors: [
                                        Color(0x00FFFFFF),
                                        Color(0x24FFFFFF),
                                        Color(0x00FFFFFF),
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ),
                    ],
                  );
                },
              ),
            ),
          ),
        ],
        ),
        ),
        ),
      ),
    );
  }

  Widget _cachedSettings() {
    return _settingsPage ??= SettingsPage(
      key: _settingsKey,
      controller: widget.controller,
      onOpenVasLedgers: _openVasLedgers,
      onHome: () => _selectTab(0),
    );
  }

  Widget _pageBody({required bool includeSettings}) {
    return _GlassPageSwitch(
      animation: _pageSlide,
      index: _tab,
      from: _fromTab,
      children: [
        _homePage ??= HomePage(
          controller: widget.controller,
          showTopBar: false,
          onOpenHistoryRun: _openHistoryRun,
        ),
        HistoryPage(
          controller: widget.controller,
          active: _historyActive,
          settled: _historySettled,
          motion: _historyMoving,
          openRunId: _shownHistoryRunId,
          openMark: _shownHistoryMark,
          openRunToken: _shownHistoryToken,
          onHome: () => _selectTab(0),
        ),
        includeSettings
            ? _cachedSettings()
            : const ColoredBox(color: tsBg),
      ],
    );
  }
}

class _ShellTopBar extends StatefulWidget {
  const _ShellTopBar({
    required this.selected,
    required this.practiceSave,
    required this.onSelect,
  });

  final int selected;
  final bool practiceSave;
  final ValueChanged<int> onSelect;

  @override
  State<_ShellTopBar> createState() => _ShellTopBarState();
}

class _ShellTopBarState extends State<_ShellTopBar> {
  static const _window = MethodChannel('reconix/window');
  bool _maximized = false;

  @override
  void initState() {
    super.initState();
    _refreshMaximized();
  }

  Future<void> _refreshMaximized() async {
    try {
      final value = await _window.invokeMethod<bool>('isMaximized');
      if (mounted && value != null) {
        setState(() => _maximized = value);
      }
    } catch (_) {}
  }

  Future<void> _drag() async {
    try {
      await _window.invokeMethod<void>('drag');
      await _refreshMaximized();
    } catch (_) {}
  }

  Future<void> _toggleMaximize() async {
    try {
      final value = await _window.invokeMethod<bool>('toggleMaximize');
      if (mounted && value != null) {
        setState(() => _maximized = value);
      }
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: tsGreen,
      child: SizedBox(
        height: 48,
        child: Stack(
          children: [
            Positioned.fill(
              child: GestureDetector(
                behavior: HitTestBehavior.translucent,
                onPanStart: (_) => _drag(),
                onDoubleTap: _toggleMaximize,
              ),
            ),
            Row(
              children: [
                const SizedBox(width: 14),
                const IgnorePointer(
                  child: Row(
                    children: [
                      const ReconixIcon(size: 30),
                      SizedBox(width: 10),
                      Image(
                        image: AssetImage('assets/reconix_word.png'),
                        width: 110,
                        fit: BoxFit.contain,
                        filterQuality: FilterQuality.high,
                        isAntiAlias: true,
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: Center(
                    child: _GlassTabs(
                      selected: widget.selected,
                      onSelect: widget.onSelect,
                    ),
                  ),
                ),
                Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Material(
                      color: widget.practiceSave
                          ? const Color(0xFF0E241B)
                          : const Color(0xFF78350F),
                      borderRadius: BorderRadius.circular(999),
                      child: InkWell(
                        onTap: () => widget.onSelect(2),
                        borderRadius: BorderRadius.circular(999),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 12,
                            vertical: 4,
                          ),
                          child: Row(
                            children: [
                              Container(
                                width: 8,
                                height: 8,
                                decoration: BoxDecoration(
                                  color: widget.practiceSave
                                      ? const Color(0xFF34D399)
                                      : const Color(0xFFFBBF24),
                                  shape: BoxShape.circle,
                                ),
                              ),
                              const SizedBox(width: 8),
                              Text(
                                widget.practiceSave
                                    ? 'Tracksheet  ·  saving allowed'
                                    : 'Tracksheet  ·  read-only',
                                style: const TextStyle(
                                  color: tsWhite,
                                  fontSize: 12,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(width: 8),
                _CaptionButton(
                  icon: Icons.remove,
                  tooltip: 'Minimize',
                  onTap: () => _window.invokeMethod<void>('minimize'),
                ),
                _CaptionButton(
                  icon: _maximized ? Icons.filter_none : Icons.crop_square,
                  tooltip: _maximized ? 'Restore' : 'Maximize',
                  iconSize: _maximized ? 12 : 14,
                  onTap: _toggleMaximize,
                ),
                _CaptionButton(
                  icon: Icons.close,
                  tooltip: 'Close',
                  close: true,
                  onTap: () => _window.invokeMethod<void>('close'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _CaptionButton extends StatefulWidget {
  const _CaptionButton({
    required this.icon,
    required this.tooltip,
    required this.onTap,
    this.close = false,
    this.iconSize = 14,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback onTap;
  final bool close;
  final double iconSize;

  @override
  State<_CaptionButton> createState() => _CaptionButtonState();
}

class _CaptionButtonState extends State<_CaptionButton> {
  bool _hover = false;

  @override
  Widget build(BuildContext context) {
    final hover = _hover
        ? (widget.close ? const Color(0xFFC42B1C) : tsWhite.withValues(alpha: 0.12))
        : const Color(0x00000000);
    return Tooltip(
      message: widget.tooltip,
      child: MouseRegion(
        onEnter: (_) => setState(() => _hover = true),
        onExit: (_) => setState(() => _hover = false),
        child: GestureDetector(
          onTap: widget.onTap,
          child: ColoredBox(
            color: hover,
            child: SizedBox(
              width: 40,
              height: 48,
              child: Icon(widget.icon, size: widget.iconSize, color: tsWhite),
            ),
          ),
        ),
      ),
    );
  }
}

class _GlassTabs extends StatefulWidget {
  const _GlassTabs({required this.selected, required this.onSelect});

  final int selected;
  final ValueChanged<int> onSelect;

  @override
  State<_GlassTabs> createState() => _GlassTabsState();
}

class _GlassTabsState extends State<_GlassTabs> {
  static const _labels = ['Compare', 'History', 'Settings'];

  final GlobalKey _stackKey = GlobalKey();
  final List<GlobalKey> _tabKeys = List.generate(3, (_) => GlobalKey());
  int? _hover;
  bool _pillReady = false;
  bool _animatePill = false;
  double _pillLeft = 0;
  double _pillTop = 0;
  double _pillWidth = 0;
  double _pillHeight = 0;

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) => _measure());
    return Stack(
      key: _stackKey,
      clipBehavior: Clip.none,
      alignment: Alignment.centerLeft,
      children: [
        if (_pillReady)
          AnimatedPositioned(
            duration: _animatePill
                ? const Duration(milliseconds: 280)
                : Duration.zero,
            curve: Curves.easeOutCubic,
            left: _pillLeft,
            top: _pillTop,
            width: _pillWidth,
            height: _pillHeight,
            child: IgnorePointer(
              child: _GlassPill(bright: _hover == widget.selected),
            ),
          ),
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (var i = 0; i < _labels.length; i++) ...[
              if (i > 0) const SizedBox(width: 6),
              _GlassTab(
                key: _tabKeys[i],
                label: _labels[i],
                selected: widget.selected == i,
                hovered: _hover == i,
                onHover: (hovering) => setState(() {
                  _hover = hovering ? i : (_hover == i ? null : _hover);
                }),
                onTap: () => widget.onSelect(i),
              ),
            ],
          ],
        ),
      ],
    );
  }

  void _measure() {
    if (!mounted) {
      return;
    }
    final stackBox = _stackKey.currentContext?.findRenderObject() as RenderBox?;
    final tabBox =
        _tabKeys[widget.selected].currentContext?.findRenderObject() as RenderBox?;
    if (stackBox == null ||
        tabBox == null ||
        !stackBox.hasSize ||
        !tabBox.hasSize ||
        !stackBox.attached ||
        !tabBox.attached) {
      return;
    }
    final origin = tabBox.localToGlobal(Offset.zero, ancestor: stackBox);
    final left = origin.dx;
    final top = origin.dy;
    final width = tabBox.size.width;
    final height = tabBox.size.height;
    final moved = !_pillReady ||
        (left - _pillLeft).abs() > 0.5 ||
        (top - _pillTop).abs() > 0.5 ||
        (width - _pillWidth).abs() > 0.5 ||
        (height - _pillHeight).abs() > 0.5;
    if (!moved) {
      return;
    }
    final first = !_pillReady;
    setState(() {
      _pillLeft = left;
      _pillTop = top;
      _pillWidth = width;
      _pillHeight = height;
      _pillReady = true;
      if (first) {
        _animatePill = false;
      }
    });
    if (first) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) {
          setState(() => _animatePill = true);
        }
      });
    }
  }
}

class _GlassTab extends StatelessWidget {
  const _GlassTab({
    super.key,
    required this.label,
    required this.selected,
    required this.hovered,
    required this.onHover,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final bool hovered;
  final ValueChanged<bool> onHover;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final showHover = hovered && !selected;
    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => onHover(true),
      onExit: (_) => onHover(false),
      child: Semantics(
        button: true,
        selected: selected,
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            onTap: onTap,
            borderRadius: BorderRadius.circular(8),
            hoverColor: Colors.transparent,
            highlightColor: tsWhite.withValues(alpha: 0.04),
            splashColor: tsWhite.withValues(alpha: 0.12),
            child: AnimatedContainer(
              duration: const Duration(milliseconds: 180),
              curve: Curves.easeOut,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(8),
                color: showHover ? tsWhite.withValues(alpha: 0.10) : const Color(0x00FFFFFF),
                border: Border.all(
                  color: showHover
                      ? tsWhite.withValues(alpha: 0.28)
                      : const Color(0x00FFFFFF),
                ),
              ),
              child: AnimatedDefaultTextStyle(
                duration: const Duration(milliseconds: 180),
                curve: Curves.easeOut,
                style: TextStyle(
                  color: selected || hovered
                      ? tsWhite
                      : tsWhite.withValues(alpha: 0.86),
                  fontSize: 13,
                  fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                ),
                child: Text(label),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GlassPill extends StatelessWidget {
  const _GlassPill({required this.bright});

  final bool bright;

  @override
  Widget build(BuildContext context) {
    return TweenAnimationBuilder<double>(
      tween: Tween(end: bright ? 1 : 0),
      duration: const Duration(milliseconds: 180),
      curve: Curves.easeOut,
      builder: (context, glare, _) {
        final top = 0.22 + (0.10 * glare);
        final bottom = 0.08 + (0.06 * glare);
        return DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(8),
            boxShadow: [
              BoxShadow(
                color: const Color(0x22000000),
                blurRadius: 8,
                offset: const Offset(0, 1),
              ),
            ],
          ),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: BackdropFilter(
              filter: ui.ImageFilter.blur(sigmaX: 12, sigmaY: 12),
              child: DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [
                      tsWhite.withValues(alpha: top),
                      tsWhite.withValues(alpha: bottom),
                    ],
                  ),
                  border: Border.all(
                    color: tsWhite.withValues(alpha: 0.30 + (0.16 * glare)),
                  ),
                ),
                child: const SizedBox.expand(),
              ),
            ),
          ),
        );
      },
    );
  }
}

class _GlassPageSwitch extends StatelessWidget {
  const _GlassPageSwitch({
    required this.animation,
    required this.index,
    required this.from,
    required this.children,
  });

  final Animation<double> animation;
  final int index;
  final int from;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return ClipRect(
      child: AnimatedBuilder(
        animation: animation,
        builder: (context, _) {
          final t = animation.value;
          final moving = index != from && t < 1;
          final direction = index >= from ? 1.0 : -1.0;
          return Stack(
            fit: StackFit.loose,
            alignment: Alignment.topLeft,
            clipBehavior: Clip.hardEdge,
            children: [
              for (var i = 0; i < children.length; i++)
                Visibility(
                  visible: i == index || (moving && i == from),
                  maintainState: true,
                  maintainAnimation: true,
                  maintainSize: true,
                  child: ExcludeFocus(
                    excluding: i != index,
                    child: IgnorePointer(
                      ignoring: i != index || moving,
                      child: FractionalTranslation(
                        translation: Offset(
                          _slide(i, t, moving, direction),
                          0,
                        ),
                        transformHitTests: false,
                        child: RepaintBoundary(child: children[i]),
                      ),
                    ),
                  ),
                ),
              if (moving)
                Positioned.fill(
                  child: IgnorePointer(
                    child: Align(
                      alignment: Alignment(direction * (1 - (2 * t)), 0),
                      child: const FractionallySizedBox(
                        widthFactor: 0.16,
                        heightFactor: 1,
                        child: DecoratedBox(
                          decoration: BoxDecoration(
                            gradient: LinearGradient(
                              colors: [
                                Color(0x00FFFFFF),
                                Color(0x24FFFFFF),
                                Color(0x00FFFFFF),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
            ],
          );
        },
      ),
    );
  }

  double _slide(int i, double t, bool moving, double direction) {
    if (!moving) {
      return 0;
    }
    if (i == index) {
      return direction * (1 - t);
    }
    if (i == from) {
      return -direction * t;
    }
    return 0;
  }
}

