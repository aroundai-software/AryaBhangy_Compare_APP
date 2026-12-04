import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

/// Right-click menu for selectable words. Select all is left out.
Widget copyContextMenu(BuildContext context, SelectableRegionState state) {
  final items = state.contextMenuButtonItems
      .where((item) => item.type != ContextMenuButtonType.selectAll)
      .toList();
  if (items.isEmpty) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (state.mounted) {
        state.hideToolbar();
      }
    });
    return const SizedBox.shrink();
  }
  return AdaptiveTextSelectionToolbar.buttonItems(
    anchors: state.contextMenuAnchors,
    buttonItems: items,
  );
}

final _cellMenu = ContextMenuController(onRemove: _unhookEscape);

/// Closes the cell Copy menu if it is open.
void hideCellCopyMenu() {
  if (_cellMenu.isShown) {
    _cellMenu.remove();
  }
}

bool _closeMenuOnEscape(KeyEvent event) {
  if (event is KeyDownEvent &&
      event.logicalKey == LogicalKeyboardKey.escape &&
      _cellMenu.isShown) {
    hideCellCopyMenu();
    return true;
  }
  return false;
}

void _unhookEscape() {
  HardwareKeyboard.instance.removeHandler(_closeMenuOnEscape);
}

void _showCellCopyMenu(BuildContext context, Offset position, String text) {
  _cellMenu.show(
    context: context,
    contextMenuBuilder: (context) => TapRegion(
      onTapOutside: (_) => hideCellCopyMenu(),
      child: AdaptiveTextSelectionToolbar.buttonItems(
        anchors: TextSelectionToolbarAnchors(primaryAnchor: position),
        buttonItems: [
          ContextMenuButtonItem(
            type: ContextMenuButtonType.copy,
            onPressed: () {
              Clipboard.setData(ClipboardData(text: text));
              hideCellCopyMenu();
            },
          ),
        ],
      ),
    ),
  );
  HardwareKeyboard.instance.addHandler(_closeMenuOnEscape);
}

/// Wins the right-click as soon as the button goes down.
///
/// The window-wide selection area also listens for right-clicks. If the
/// button is held past the tap timeout, both would open a menu and the
/// empty one would replace Copy, so the cell claims the click first.
class _RightClickRecognizer extends OneSequenceGestureRecognizer {
  _RightClickRecognizer({super.debugOwner});

  ValueChanged<Offset>? onRightClick;
  Offset? _position;

  @override
  bool isPointerAllowed(PointerDownEvent event) {
    return event.buttons == kSecondaryButton && super.isPointerAllowed(event);
  }

  @override
  void addAllowedPointer(PointerDownEvent event) {
    super.addAllowedPointer(event);
    _position = event.position;
    resolve(GestureDisposition.accepted);
  }

  @override
  void acceptGesture(int pointer) {
    final position = _position;
    _position = null;
    if (position != null) {
      onRightClick?.call(position);
    }
  }

  @override
  void rejectGesture(int pointer) {
    _position = null;
    stopTrackingPointer(pointer);
  }

  @override
  void handleEvent(PointerEvent event) {
    if (event is PointerUpEvent || event is PointerCancelEvent) {
      stopTrackingPointer(event.pointer);
    }
  }

  @override
  void didStopTrackingLastPointer(int pointer) {}

  @override
  String get debugDescription => 'cell right-click';
}

/// A right-click anywhere on [child] shows Copy for [copyText].
///
/// A [Copyable] inside it handles its own right-click first.
class CopyOnRightClick extends StatelessWidget {
  const CopyOnRightClick({
    super.key,
    required this.copyText,
    required this.child,
  });

  final String copyText;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (copyText.isEmpty) {
      return child;
    }
    return RawGestureDetector(
      behavior: HitTestBehavior.translucent,
      gestures: {
        _RightClickRecognizer:
            GestureRecognizerFactoryWithHandlers<_RightClickRecognizer>(
          () => _RightClickRecognizer(debugOwner: this),
          (recognizer) {
            recognizer.onRightClick = (position) {
              if (context.mounted) {
                _showCellCopyMenu(context, position, copyText);
              }
            };
          },
        ),
      },
      child: child,
    );
  }
}

/// Copies the highlighted words. Used by Ctrl+C.
void copyHighlightedText() {
  _ActiveCopySelection.copy();
}

/// Clears the remembered highlight and the open menu. Used by tests.
@visibleForTesting
void resetHighlightedCopy() {
  _ActiveCopySelection.region = null;
  _ActiveCopySelection.text = '';
  hideCellCopyMenu();
}

/// The words that are highlighted. Ctrl+C copies this text.
class _ActiveCopySelection {
  static SelectableRegionState? region;
  static String text = '';

  static void remember(SelectableRegionState next, String plainText) {
    final previous = region;
    region = next;
    text = plainText;
    if (previous != null && previous != next && previous.mounted) {
      previous.hideToolbar();
      previous.clearSelection();
    }
  }

  static void copy() {
    final value = text;
    if (value.isEmpty) {
      return;
    }
    Clipboard.setData(ClipboardData(text: value));
  }

  static void clearIfOutside(Offset globalPosition) {
    final current = region;
    if (current == null || !current.mounted) {
      region = null;
      text = '';
      return;
    }
    final object = current.context.findRenderObject();
    if (object is! RenderBox || !object.attached || !object.hasSize) {
      return;
    }
    final local = object.globalToLocal(globalPosition);
    if (object.size.contains(local)) {
      return;
    }
    region = null;
    text = '';
    current.hideToolbar();
    current.clearSelection();
  }
}

/// Shows the text cursor while the pointer is over words.
///
/// Buttons keep their own click cursor. Blank space keeps the normal arrow,
/// so a click-drag there can still scroll.
class TextHoverCursor extends StatefulWidget {
  const TextHoverCursor({super.key, required this.child});

  final Widget child;

  @override
  State<TextHoverCursor> createState() => _TextHoverCursorState();
}

class _TextHoverCursorState extends State<TextHoverCursor> {
  bool _overText = false;

  void _update(Offset position, int viewId) {
    final result = HitTestResult();
    WidgetsBinding.instance.hitTestInView(result, position, viewId);
    var overText = false;
    for (final entry in result.path) {
      final target = entry.target;
      if (target is RenderParagraph || target is RenderEditable) {
        overText = true;
        break;
      }
    }
    if (overText != _overText) {
      setState(() => _overText = overText);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Listener(
      behavior: HitTestBehavior.translucent,
      onPointerDown: (event) => _ActiveCopySelection.clearIfOutside(event.position),
      child: MouseRegion(
        cursor: _overText ? SystemMouseCursors.text : MouseCursor.defer,
        onHover: (event) => _update(event.position, event.viewId),
        onExit: (_) {
          if (_overText) {
            setState(() => _overText = false);
          }
        },
        child: widget.child,
      ),
    );
  }
}

/// One block of text that can be dragged and copied.
///
/// When [copyText] is set, a right-click anywhere in the block copies that
/// value. A drag that misses the letters selects the whole value. Ctrl+C
/// still copies only the highlighted letters.
class Copyable extends StatefulWidget {
  const Copyable({
    super.key,
    required this.child,
    this.onTap,
    this.copyText,
    this.fill = false,
  });

  final Widget child;
  final VoidCallback? onTap;

  /// Whole value copied by a right-click. Null keeps the word-selection menu.
  final String? copyText;

  /// Stretch across the cell so the drag and the right-click cover it.
  final bool fill;

  @override
  State<Copyable> createState() => _CopyableState();
}

class _CopyableState extends State<Copyable> {
  final _areaKey = GlobalKey<SelectionAreaState>();
  String _highlighted = '';
  Offset? _down;
  bool _dragged = false;

  void _onSelectionChanged(SelectedContent? content) {
    final region = _areaKey.currentState?.selectableRegion;
    final plain = content?.plainText ?? '';
    _highlighted = plain;
    if (region == null || plain.isEmpty) {
      return;
    }
    _ActiveCopySelection.remember(region, plain);
  }

  void _onPointerDown(PointerDownEvent event) {
    if (event.buttons != kPrimaryButton || event.kind != PointerDeviceKind.mouse) {
      return;
    }
    _down = event.position;
    _dragged = false;
  }

  void _onPointerMove(PointerMoveEvent event) {
    final start = _down;
    if (start != null && (event.position - start).distance > 8) {
      _dragged = true;
    }
  }

  void _onPointerUp(PointerUpEvent event) {
    final dragged = _dragged;
    _down = null;
    _dragged = false;
    final copyText = widget.copyText;
    if (!dragged || copyText == null || copyText.isEmpty || _highlighted.isNotEmpty) {
      return;
    }
    final region = _areaKey.currentState?.selectableRegion;
    if (region == null || !region.mounted) {
      return;
    }
    // The drag missed the letters. Keep the whole cell value for Ctrl+C,
    // and highlight it.
    _highlighted = copyText;
    _ActiveCopySelection.remember(region, copyText);
    region.selectAll();
  }

  @override
  Widget build(BuildContext context) {
    final copyText = widget.copyText;
    Widget content = widget.child;
    if (widget.fill) {
      content = SizedBox.expand(
        child: Align(
          alignment: Alignment.centerLeft,
          child: widget.child,
        ),
      );
    }
    Widget body = SelectionArea(
      key: _areaKey,
      contextMenuBuilder: copyContextMenu,
      onSelectionChanged: _onSelectionChanged,
      child: content,
    );
    if (copyText != null) {
      body = CopyOnRightClick(copyText: copyText, child: body);
      body = Listener(
        behavior: HitTestBehavior.translucent,
        onPointerDown: _onPointerDown,
        onPointerMove: _onPointerMove,
        onPointerUp: _onPointerUp,
        onPointerCancel: (_) {
          _down = null;
          _dragged = false;
        },
        child: body,
      );
    }
    body = MouseRegion(
      cursor: SystemMouseCursors.text,
      child: body,
    );
    final onTap = widget.onTap;
    if (onTap == null) {
      return body;
    }
    return _CopyTap(onTap: onTap, child: body);
  }
}

/// A click still runs [onTap]. A drag is left to the selection gesture.
class _CopyTap extends StatefulWidget {
  const _CopyTap({required this.onTap, required this.child});

  final VoidCallback onTap;
  final Widget child;

  @override
  State<_CopyTap> createState() => _CopyTapState();
}

class _CopyTapState extends State<_CopyTap> {
  Offset? _down;
  bool _moved = false;

  @override
  Widget build(BuildContext context) {
    return Listener(
      behavior: HitTestBehavior.deferToChild,
      onPointerDown: (event) {
        if (event.buttons != kPrimaryButton) {
          return;
        }
        _down = event.position;
        _moved = false;
      },
      onPointerMove: (event) {
        final start = _down;
        if (start != null && (event.position - start).distance > 4) {
          _moved = true;
        }
      },
      onPointerUp: (_) {
        final start = _down;
        _down = null;
        if (start != null && !_moved) {
          widget.onTap();
        }
      },
      onPointerCancel: (_) => _down = null,
      child: widget.child,
    );
  }
}
