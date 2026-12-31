import 'dart:ui';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/main.dart';
import 'package:game_app/proof/sample_bubble.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart' show SelectableText;

import 'support.dart';

/// Elements of the benchmark's bubbles that the next frame creates.
Future<int> newBubbles(WidgetTester tester, Future<void> Function() act) async {
  final seen = <Element>{
    ...find.byType(SampleBubble, skipOffstage: false).evaluate(),
  };
  var created = 0;
  debugOnRebuildDirtyWidget = (element, _) {
    if (element.widget is SampleBubble && seen.add(element)) created++;
  };
  await act();
  await tester.pump();
  debugOnRebuildDirtyWidget = null;
  return created;
}

ScrollPosition position(WidgetTester tester) =>
    tester.state<ScrollableState>(find.byType(Scrollable).first).position;

final button = find.byKey(const Key('benchmark-button'));

Future<void> openChat(WidgetTester tester) async {
  setScreen(tester, 360, height: 800);
  await tester.pumpWidget(
    MainApp(
      developerTools: true,
      platform: const FakePlatform(),
      load: () async => [],
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text(Strings.developerTools));
  await tester.pumpAndSettle();
  await tester.ensureVisible(find.text(Strings.openChat));
  await tester.pumpAndSettle();
  await tester.tap(find.text(Strings.openChat));
  await tester.pumpAndSettle();
}

/// Reads back a long way, one screen at a time.
Future<void> readBack(WidgetTester tester) async {
  while (position(tester).pixels < 8000) {
    position(tester).jumpTo(position(tester).pixels + 500);
    await tester.pump();
  }
}

Future<void> leave(WidgetTester tester) async {
  await tester.tap(find.byTooltip(Strings.back));
  await tester.pumpAndSettle();
}

/// The run has started at the newest message and is scrolling.
Future<void> expectScrolling(WidgetTester tester) async {
  await tester.pump(const Duration(milliseconds: 100));
  await tester.pump(const Duration(milliseconds: 100));
  expect(position(tester).pixels, inExclusiveRange(0, 1000));
  expect(tester.takeException(), isNull);
}

/// Lets the run finish and returns the report's line about what came before.
Future<String> preparationLine(WidgetTester tester) async {
  // The window's first tick, past its 30 s, then the delay for late timings.
  await tester.pump(const Duration(milliseconds: 16));
  await tester.pump(const Duration(seconds: 31));
  await tester.pump(const Duration(seconds: 2));
  await tester.pumpAndSettle();
  final report = tester
      .widgetList<SelectableText>(find.byType(SelectableText))
      .map((t) => t.data!)
      .single;
  return report
      .split('\n')
      .singleWhere((line) => line.startsWith('Before the window'));
}

/// As the engine would report the frame it is now on.
void reportTiming({required int buildUs, required int rasterUs}) {
  final dispatcher = PlatformDispatcher.instance;
  dispatcher.onReportTimings!([
    FrameTiming(
      vsyncStart: 0,
      buildStart: 0,
      buildFinish: buildUs,
      rasterStart: buildUs,
      rasterFinish: buildUs + rasterUs,
      rasterFinishWallTime: buildUs + rasterUs,
      frameNumber: dispatcher.frameData.frameNumber,
    ),
  ]);
}

void main() {
  testWidgets('the report times the rebuild of a scrolled list', (
    tester,
  ) async {
    await openChat(tester);
    await readBack(tester);
    await tester.tap(button);
    await tester.pump();
    reportTiming(buildUs: 41000, rasterUs: 12000);
    expect(
      await preparationLine(tester),
      matches(
        r'^Before the window \(outside it and every verdict\): \d+\.\d ms '
        r'from the tap on Start; list rebuilt, that frame: '
        r'build 41\.0 ms, raster 12\.0 ms$',
      ),
    );
  });

  testWidgets('the report says no list was rebuilt on a fresh screen', (
    tester,
  ) async {
    await openChat(tester);
    await tester.tap(button);
    await tester.pump();
    reportTiming(buildUs: 41000, rasterUs: 12000);
    expect(
      await preparationLine(tester),
      matches(r'ms from the tap on Start; no list was rebuilt$'),
    );
  });

  testWidgets('start after reading lays out one screen, before the run', (
    tester,
  ) async {
    await openChat(tester);
    final onOneScreen = find
        .byType(SampleBubble, skipOffstage: false)
        .evaluate()
        .length;
    await readBack(tester);

    // The frame of the tap builds the new list and is not measured.
    final created = await newBubbles(tester, () => tester.tap(button));
    expect(position(tester).pixels, 0);
    expect(created, lessThanOrEqualTo(onOneScreen));
    // The first measured frame builds no new bubble.
    expect(await newBubbles(tester, () async {}), 0);

    await expectScrolling(tester);
    await leave(tester);
  });

  testWidgets('start during a fling', (tester) async {
    await openChat(tester);
    // The list is reversed: dragging down goes to older messages.
    await tester.fling(
      find.byKey(const Key('chat-list')),
      const Offset(0, 400),
      4000,
    );
    await tester.pump(const Duration(milliseconds: 100));
    expect(position(tester).isScrollingNotifier.value, isTrue);
    await tester.tap(button);
    await tester.pump();
    expect(position(tester).pixels, 0);
    await expectScrolling(tester);
    await leave(tester);
  });

  for (final scrolled in [false, true]) {
    testWidgets('a second tap before the next frame, scrolled: $scrolled', (
      tester,
    ) async {
      await openChat(tester);
      if (scrolled) await readBack(tester);
      await tester.tap(button);
      await tester.tap(button);
      await tester.pump();
      await expectScrolling(tester);
      await leave(tester);
    });
  }

  testWidgets('leaving the app before the run has begun stops it', (
    tester,
  ) async {
    await openChat(tester);
    await readBack(tester);
    await tester.tap(button);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pumpAndSettle();
    expect(find.text(Strings.benchmarkInterrupted), findsOneWidget);
    expect(position(tester).pixels, 0);
    expect(tester.hasRunningAnimations, isFalse);
    await leave(tester);
  });
}
