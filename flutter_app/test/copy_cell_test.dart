import 'package:aryabhangy_compare/ui/copyable.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final copied = <String>[];

  setUp(() {
    copied.clear();
    resetHighlightedCopy();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') {
        final args = Map<String, dynamic>.from(call.arguments as Map);
        copied.add('${args['text']}');
      }
      return null;
    });
  });

  tearDown(() {
    resetHighlightedCopy();
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, null);
  });

  testWidgets(
    'right-click copies the cell, including empty space and the Write label',
    (tester) async {
      await tester.pumpWidget(_jcCell());

      final box = tester.getRect(find.byKey(const Key('cell')));
      await _copyAt(tester, box.centerRight - const Offset(8, 0));
      expect(copied, ['JC-002091']);

      final write = tester.getRect(find.text('Write'));
      await _copyAt(tester, write.center);
      expect(copied, ['JC-002091', 'JC-002091']);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'right-click on chip padding copies the chip text',
    (tester) async {
      await tester.pumpWidget(_chipCell());
      final text = tester.getRect(find.text('Paid Service'));
      await _copyAt(tester, text.centerLeft - const Offset(3, 0));
      expect(copied, ['Paid Service']);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'Copy shows however long the right button is held',
    (tester) async {
      await tester.pumpWidget(_jcCell());
      final text = tester.getRect(find.text('JC-002091'));
      for (final hold in const [0, 50, 100, 150, 300, 800]) {
        await _rightClick(tester, text.center, Duration(milliseconds: hold));
        expect(find.text('Copy'), findsOneWidget, reason: 'held $hold ms');
        await tester.tap(find.text('Copy'));
        await tester.pump();
        expect(find.text('Copy'), findsNothing);
      }
      expect(copied, List.filled(6, 'JC-002091'));
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'a left-click between right-clicks does not stop Copy',
    (tester) async {
      await tester.pumpWidget(_jcCell());
      final box = tester.getRect(find.byKey(const Key('cell')));
      await _rightClick(tester, box.center, const Duration(milliseconds: 200));
      expect(find.text('Copy'), findsOneWidget);
      await tester.tapAt(box.center + const Offset(0, 20));
      await tester.pump();
      expect(find.text('Copy'), findsNothing);
      await _rightClick(tester, box.center, const Duration(milliseconds: 200));
      expect(find.text('Copy'), findsOneWidget);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'Escape and a click elsewhere close the menu',
    (tester) async {
      await tester.pumpWidget(_jcCell());
      final box = tester.getRect(find.byKey(const Key('cell')));
      await _rightClick(tester, box.center, const Duration(milliseconds: 200));
      expect(find.text('Copy'), findsOneWidget);
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pump();
      expect(find.text('Copy'), findsNothing);

      await _rightClick(tester, box.center, const Duration(milliseconds: 200));
      expect(find.text('Copy'), findsOneWidget);
      await tester.tapAt(const Offset(5, 5));
      await tester.pump();
      expect(find.text('Copy'), findsNothing);
      expect(copied, isEmpty);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'a drag that highlights the job card copies only that number',
    (tester) async {
      await tester.pumpWidget(_jcCell());
      final text = tester.getRect(find.text('JC-002091'));
      final gesture = await tester.startGesture(
        text.centerLeft + const Offset(1, 0),
        kind: PointerDeviceKind.mouse,
      );
      await gesture.moveBy(const Offset(60, 0));
      await tester.pump();
      await gesture.up();
      await tester.pump();
      copyHighlightedText();
      expect(copied, hasLength(1));
      expect(copied.single, isNot(contains('Write')));
      expect('JC-002091', contains(copied.single));
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );

  testWidgets(
    'a drag on the empty part of the JC cell copies the job card only',
    (tester) async {
      await tester.pumpWidget(_jcCell());
      final box = tester.getRect(find.byKey(const Key('cell')));
      final gesture = await tester.startGesture(
        box.centerRight - const Offset(16, 0),
        kind: PointerDeviceKind.mouse,
      );
      await gesture.moveBy(const Offset(-24, 0));
      await tester.pump();
      await gesture.up();
      await tester.pump();
      await tester.pump();
      copyHighlightedText();
      expect(copied, ['JC-002091']);
    },
    variant: TargetPlatformVariant.only(TargetPlatform.windows),
  );
}

Future<void> _rightClick(
  WidgetTester tester,
  Offset position,
  Duration hold,
) async {
  final gesture = await tester.startGesture(
    position,
    kind: PointerDeviceKind.mouse,
    buttons: kSecondaryMouseButton,
  );
  await tester.pump(hold);
  await gesture.up();
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
}

Future<void> _copyAt(WidgetTester tester, Offset position) async {
  await tester.tapAt(position, buttons: kSecondaryMouseButton);
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 300));
  expect(find.text('Copy'), findsOneWidget);
  await tester.tap(find.text('Copy'));
  await tester.pump();
}

/// Same window-wide selection layer the app shell puts around every page.
Widget _shell(Widget child) {
  return MaterialApp(
    home: Scaffold(
      body: SelectionArea(
        contextMenuBuilder: copyContextMenu,
        child: TextHoverCursor(child: Center(child: child)),
      ),
    ),
  );
}

Widget _jcCell() {
  return _shell(
    InkWell(
      onTap: () {},
      child: SizedBox(
        key: const Key('cell'),
        width: 160,
        height: 96,
        child: Copyable(
          copyText: 'JC-002091',
          fill: true,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              const Text('JC-002091'),
              SelectionContainer.disabled(
                child: TextButton(
                  onPressed: () {},
                  style: TextButton.styleFrom(
                    padding: EdgeInsets.zero,
                    minimumSize: const Size(0, 22),
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                  child: const Text('Write'),
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

Widget _chipCell() {
  return _shell(
    SizedBox(
      width: 160,
      height: 96,
      child: Copyable(
        copyText: 'Paid Service',
        fill: true,
        child: Align(
          alignment: Alignment.centerLeft,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
            decoration: BoxDecoration(
              color: const Color(0xFFDCFCE7),
              borderRadius: BorderRadius.circular(999),
            ),
            child: const Text('Paid Service'),
          ),
        ),
      ),
    ),
  );
}
