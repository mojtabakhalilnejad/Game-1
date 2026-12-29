import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/chat_screen.dart';
import 'package:game_app/main.dart';
import 'package:game_app/platform_info.dart';
import 'package:game_app/report_screen.dart';
import 'package:game_app/sample_messages.dart';
import 'package:game_app/strings.dart';
import 'package:game_app/theme.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

Future<void> openChat(WidgetTester tester) async {
  await tester.pumpWidget(const MainApp(platform: FakePlatform()));
  await tester.pumpAndSettle();
  await tester.tap(find.text(Strings.openChat));
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(loadVazirmatn);

  test('500 messages mix the required content', () {
    final messages = generateMessages();
    expect(messages, hasLength(500));
    final all = messages.map((m) => '${m.text} ${m.time}').join('\n');
    for (final part in ['https://', '\u200c', '۱۴:۳۵', '07:45', 'Android']) {
      expect(all, contains(part));
    }
  });

  test('message direction follows the first letter', () {
    expect(startsLeftToRight('3) OK, فردا'), isTrue);
    expect(startsLeftToRight('۳) فردا OK'), isFalse);
    expect(startsLeftToRight('123'), isFalse);
  });

  testWidgets('home names the store and cold start, right to left', (
    tester,
  ) async {
    await tester.pumpWidget(const MainApp(platform: FakePlatform()));
    await tester.pumpAndSettle();
    expect(find.text('mock'), findsOneWidget);
    expect(find.textContaining('1234 ms'), findsOneWidget);
    expect(
      Directionality.of(tester.element(find.text('mock'))),
      TextDirection.rtl,
    );
  });

  testWidgets('a missing cold start is labelled unavailable', (tester) async {
    await tester.pumpWidget(
      const MainApp(platform: FakePlatform(coldStart: null)),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining(Strings.unavailable), findsOneWidget);
  });

  testWidgets('the list is lazy and scrolls to the oldest message', (
    tester,
  ) async {
    await openChat(tester);
    expect(find.textContaining('500) '), findsOneWidget);
    expect(find.byType(Text).evaluate().length, lessThan(100));
    await tester.scrollUntilVisible(
      find.textContaining('۱) '),
      2000,
      scrollable: find.descendant(
        of: find.byKey(const Key('chat-list')),
        matching: find.byType(Scrollable),
      ),
      maxScrolls: 200,
    );
    expect(find.textContaining('۱) '), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('benchmark scrolls for 30 s then shows a copyable report', (
    tester,
  ) async {
    String? clipboard;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          clipboard = (call.arguments as Map)['text'] as String;
        }
        return null;
      },
    );
    await openChat(tester);
    final position = tester
        .state<ScrollableState>(find.byType(Scrollable).first)
        .position;
    await tester.tap(find.byKey(const Key('benchmark-button')));
    await tester.pump();
    var furthest = 0.0;
    var turnedBack = false;
    for (var i = 0; i < 310; i++) {
      await tester.pump(const Duration(milliseconds: 100));
      if (find.byType(ReportScreen).evaluate().isNotEmpty) break;
      if (position.pixels < furthest) turnedBack = true;
      if (position.pixels > furthest) furthest = position.pixels;
    }
    expect(furthest, greaterThan(10000));
    expect(turnedBack, isTrue);
    await tester.pump(timingsFlushDelay);
    await tester.pumpAndSettle();
    expect(find.byType(ReportScreen), findsOneWidget);
    expect(find.text(Strings.debugWarning), findsOneWidget);
    await tester.tap(find.text(Strings.copy));
    await tester.pumpAndSettle();
    expect(clipboard, contains('Device: Test Phone'));
    expect(clipboard, contains('Total PSS after scroll: 102.4 MB'));
  });

  testWidgets('leaving during the benchmark is clean', (tester) async {
    await openChat(tester);
    await tester.tap(find.byKey(const Key('benchmark-button')));
    await tester.pump(const Duration(seconds: 1));
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(ChatScreen), findsNothing);
    expect(tester.takeException(), isNull);
  });

  test('channel without an Android side answers null', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    const platform = ChannelPlatformInfo();
    expect(await platform.storeName(), isNull);
    expect((await platform.deviceInfo()).model, isNull);
  });

  for (final width in [320.0, 480.0]) {
    testWidgets('no overflow at $width dp and 130% text', (tester) async {
      setScreen(tester, width, textScale: 1.3);
      await openChat(tester);
      for (var i = 0; i < 15; i++) {
        await tester.drag(
          find.byKey(const Key('chat-list')),
          const Offset(0, 500),
        );
        await tester.pump();
        expect(tester.takeException(), isNull);
      }
      await tester.pageBack();
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(
        MaterialApp(
          theme: buildInkTheme(),
          home: Directionality(
            textDirection: TextDirection.rtl,
            child: ReportScreen(
              report: 'Device: ${'x' * 120}\n' * 30,
              debugBuild: true,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }
}
