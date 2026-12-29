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

Future<void> openChat(
  WidgetTester tester, {
  PlatformInfo platform = const FakePlatform(),
}) async {
  await tester.pumpWidget(MainApp(platform: platform));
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
    expect(find.textContaining('۲ از ۵'), findsOneWidget);
    expect(
      Directionality.of(tester.element(find.text('mock'))),
      TextDirection.rtl,
    );
  });

  testWidgets('a missing cold start is labelled unavailable', (tester) async {
    await tester.pumpWidget(
      const MainApp(platform: FakePlatform(coldStartInfo: null)),
    );
    await tester.pumpAndSettle();
    expect(
      find.text('${Strings.coldStart}: ${Strings.unavailable}'),
      findsOneWidget,
    );
  });

  for (final (status, ms, shown) in [
    (ColdStartStatus.uncertain, 9000, '9000 ms ${Strings.uncertain}'),
    (ColdStartStatus.notCold, null, Strings.notColdStart),
  ]) {
    testWidgets('home labels a ${status.name} start', (tester) async {
      await tester.pumpWidget(
        MainApp(
          platform: FakePlatform(
            coldStartInfo: ColdStartInfo(status: status, ms: ms),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.textContaining(shown), findsOneWidget);
    });
  }

  testWidgets('leaving the app stops the run until it is repeated', (
    tester,
  ) async {
    await openChat(tester);
    final button = find.byKey(const Key('benchmark-button'));
    await tester.tap(button);
    await tester.pump(const Duration(seconds: 1));
    final binding = tester.binding;
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      binding.handleAppLifecycleStateChanged(state);
    }
    await tester.pumpAndSettle();
    expect(find.text(Strings.benchmarkInterrupted), findsOneWidget);
    expect(tester.widget<FilledButton>(button).onPressed, isNotNull);
    await tester.pump(benchmarkDuration + timingsFlushDelay);
    await tester.pumpAndSettle();
    expect(find.byType(ReportScreen), findsNothing);

    await tester.tap(button);
    await tester.pump();
    expect(find.text(Strings.benchmarkInterrupted), findsNothing);
    await tester.pageBack();
    await tester.pumpAndSettle();
  });

  testWidgets('leaving while the report is prepared also stops the run', (
    tester,
  ) async {
    await openChat(tester);
    await tester.tap(find.byKey(const Key('benchmark-button')));
    await tester.pump();
    await tester.pump(benchmarkDuration);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump(timingsFlushDelay);
    await tester.pumpAndSettle();
    expect(find.byType(ReportScreen), findsNothing);
    expect(find.text(Strings.benchmarkInterrupted), findsOneWidget);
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
    // A widget test is no phone: no frame timings arrive, and it is not a release build.
    expect(clipboard, contains('Result of this run: INVALID'));
    expect(clipboard, contains('timings missing for 1 of 1 frames'));
  });

  testWidgets('a refresh rate change during the run is reported', (
    tester,
  ) async {
    await openChat(
      tester,
      platform: const FakePlatform(refreshRates: [90, 60]),
    );
    await tester.tap(find.byKey(const Key('benchmark-button')));
    await tester.pump();
    await tester.pump(benchmarkDuration);
    await tester.pump(timingsFlushDelay);
    await tester.pumpAndSettle();
    expect(
      find.textContaining('display refresh rate changed during the run'),
      findsOneWidget,
    );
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

  test('channel decodes refresh rates, unreadable ones as unknown', () async {
    final binding = TestWidgetsFlutterBinding.ensureInitialized();
    var reply = <double>[60, 90];
    binding.defaultBinaryMessenger.setMockMethodCallHandler(
      ChannelPlatformInfo.channel,
      (call) async => reply,
    );
    addTearDown(
      () => binding.defaultBinaryMessenger.setMockMethodCallHandler(
        ChannelPlatformInfo.channel,
        null,
      ),
    );
    const platform = ChannelPlatformInfo();
    expect(await platform.stopRefreshRateWatch(), [60, 90]);
    reply = [60, 0];
    expect(await platform.stopRefreshRateWatch(), isEmpty);
  });

  test('channel without an Android side answers null', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    const platform = ChannelPlatformInfo();
    expect(await platform.storeName(), isNull);
    expect((await platform.deviceInfo()).model, isNull);
    expect(await platform.coldStart(testSha), isNull);
    expect(await platform.stopRefreshRateWatch(), isEmpty);
  });

  test('channel decodes the cold start reply', () async {
    final binding = TestWidgetsFlutterBinding.ensureInitialized();
    binding.defaultBinaryMessenger.setMockMethodCallHandler(
      ChannelPlatformInfo.channel,
      (call) async => {
        'status': 'uncertain',
        'ms': 4000,
        'recent': [
          {'ms': 4000, 'certain': false},
        ],
      },
    );
    addTearDown(
      () => binding.defaultBinaryMessenger.setMockMethodCallHandler(
        ChannelPlatformInfo.channel,
        null,
      ),
    );
    final info = await const ChannelPlatformInfo().coldStart(testSha);
    expect(info!.status, ColdStartStatus.uncertain);
    expect(info.recent.single.certain, isFalse);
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
