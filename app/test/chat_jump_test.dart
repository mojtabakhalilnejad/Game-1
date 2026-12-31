// The jump to the newest line from far up: what it builds, and what still works
// after it. Counts, never times.
import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/components/chat_parts.dart';
import 'package:game_app/ui/play/chat_items.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/projection.dart';
import 'package:game_app/ui/strings.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

final _list = find.byKey(const Key('chat-lines'));
final _button = find.text(Strings.newMessages);

/// Case 1 with [extra] messages before its start, in the thread it starts in,
/// reusing its own texts.
CaseBundle _longCase(int extra) {
  final json = jsonDecode(caseJson()) as Map<String, Object?>;
  final nodes = (json['nodes']! as List<Object?>).cast<Map<String, Object?>>();
  final header = json['case']! as Map<String, Object?>;
  final start = header['start_node']! as String;
  final first = nodes.firstWhere((n) => n['type'] == 'message');
  final keys = [
    for (final node in nodes)
      if (node['type'] == 'message') node['text_key']! as String,
  ];
  header['start_node'] = 'zz_0';
  (json['nodes']! as List<Object?>).addAll([
    for (var i = 0; i < extra; i++)
      {
        'id': 'zz_$i',
        'type': 'message',
        'thread': first['thread'],
        'from': i % 4 == 1 || i % 4 == 2 ? 'player' : first['from'],
        'text_key': keys[i % keys.length],
        'next': i == extra - 1 ? start : 'zz_${i + 1}',
      },
  ]);
  return caseBundle(jsonEncode(json));
}

/// Deep in the added messages, with one from the other side coming next: only
/// those count as unread.
bool _incomingNext(Playthrough game) =>
    game.history.length >= 150 &&
    game
        .apply(const Continue())
        .result
        .events
        .whereType<MessageShown>()
        .any((e) => !game.engine.scenario.characters[e.from]!.isPlayer);

int _sum(List<int> frames) => frames.fold(0, (a, b) => a + b);

/// An open chat with a long history.
class _Chat {
  _Chat(this.tester, this.game, this.threadId);

  final WidgetTester tester;
  final Game game;
  final String threadId;

  /// Opens the chat of the first place [until] is true of.
  static Future<_Chat> open(
    WidgetTester tester, {
    bool Function(Playthrough)? until,
    double width = 360,
    double textScale = 1,
    int extra = 200,
  }) async {
    setScreen(tester, width, height: 800, textScale: textScale);
    final game = Game(bundle: _longCase(extra));
    final saved = playUntil(
      Playthrough.start(game.bundle.engine),
      until ?? (g) => g.history.length >= 150,
    );
    await game.save(saved);
    await game.openCase(tester);
    final threadId = switch (interactionOf(saved)) {
      AwaitContinue(:final threadId) => threadId,
      AwaitChoice(:final threadId) => threadId,
      _ => throw StateError('not in a chat'),
    };
    await tester.tap(find.text(game.bundle.threadTitle(threadId)).first);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    return _Chat(tester, game, threadId);
  }

  /// Not to be kept: a far jump makes a new list.
  ScrollPosition get position => tester
      .state<ScrollableState>(
        find.descendant(of: _list, matching: find.byType(Scrollable)),
      )
      .position;

  int get count =>
      game.session.threads.firstWhere((t) => t.id == threadId).items.length;

  int get unread =>
      game.session.threads.firstWhere((t) => t.id == threadId).unread;

  Finder line(int index) =>
      find.descendant(of: _list, matching: find.byKey(ValueKey(index)));

  Future<void> scrollUp(double screens) async {
    await tester.drag(_list, const Offset(0, 100));
    final goal =
        position.maxScrollExtent - screens * position.viewportDimension;
    while (position.pixels > goal) {
      final next = position.pixels - 500;
      position.jumpTo(next > goal ? next : goal);
      await tester.pump();
    }
  }

  /// The message being typed arrives, below.
  Future<void> waitForMessage() async {
    final before = count;
    await tester.pump(const Duration(seconds: 2));
    await tester.pump();
    expect(count, before + 1);
    expect(_button, findsOneWidget);
  }

  /// Bubbles built in each of the three frames after [act].
  Future<List<int>> built(Future<void> Function() act) async {
    final seen = find
        .byType(ChatItemView, skipOffstage: false)
        .evaluate()
        .toSet();
    final frames = <int>[];
    var built = 0;
    debugOnRebuildDirtyWidget = (element, _) {
      if (element.widget is ChatItemView && seen.add(element)) built++;
    };
    try {
      await act();
      for (var i = 0; i < 3; i++) {
        built = 0;
        await tester.pump(const Duration(milliseconds: 16));
        frames.add(built);
      }
    } finally {
      debugOnRebuildDirtyWidget = null;
    }
    return frames;
  }

  void expectAtMostTwoScreens(List<int> frames) =>
      expect(_sum(frames), lessThanOrEqualTo(2 * onScreen), reason: '$frames');

  /// Bubbles on one screen, as it is now.
  int get onScreen => find.byType(ChatItemView).evaluate().length;

  void expectAtNewest() {
    expect(position.extentAfter, lessThan(0.5));
    expect(line(count - 1), findsOneWidget);
    expect(
      tester.getRect(line(count - 1)).bottom,
      moreOrLessEquals(tester.getRect(_list).bottom, epsilon: 16),
    );
    expect(_button, findsNothing);
  }

  Future<void> showNewest() async {
    await tester.tap(_button);
    for (var i = 0; i < 3; i++) {
      await tester.pump(const Duration(milliseconds: 16));
    }
  }

  Future<void> close() => tester.pumpWidget(const SizedBox());
}

void main() {
  setUpAll(loadFonts);

  for (final (width, textScale) in [(360.0, 1.0), (320.0, 1.3)]) {
    testWidgets('a far jump builds no more than two screens, at $width dp and '
        '$textScale text', (tester) async {
      final chat = await _Chat.open(
        tester,
        width: width,
        textScale: textScale,
        until: _incomingNext,
      );
      await chat.scrollUp(20);
      await chat.waitForMessage();
      // Not read while it waits below.
      expect(chat.unread, greaterThan(0));
      // The jump shows; it does not play: same story, same messages.
      final story = chat.game.session.state.game;
      final built = await chat.built(() => tester.tap(_button));
      chat.expectAtNewest();
      expect(chat.unread, 0);
      expect(chat.game.session.state.game, same(story));
      chat.expectAtMostTwoScreens(built);
      await chat.close();
    });
  }

  testWidgets('from the top of 500 lines the jump builds two screens', (
    tester,
  ) async {
    final chat = await _Chat.open(
      tester,
      extra: 560,
      until: (g) => g.history.length >= 505 && _incomingNext(g),
    );
    expect(chat.count, greaterThanOrEqualTo(500));
    // Up to the first line: the lazy list finds its top on the way.
    await tester.drag(_list, const Offset(0, 100));
    while (chat.position.pixels > chat.position.minScrollExtent) {
      final next = chat.position.pixels - 500;
      final first = chat.position.minScrollExtent;
      chat.position.jumpTo(next > first ? next : first);
      await tester.pump();
    }
    expect(chat.line(0), findsOneWidget);
    await chat.waitForMessage();
    final story = chat.game.session.state.game;
    final built = await chat.built(() => tester.tap(_button));
    chat.expectAtNewest();
    chat.expectAtMostTwoScreens(built);
    expect(chat.game.session.state.game, same(story));
    await chat.close();
  });

  testWidgets('a near jump keeps the list and ends at the newest line', (
    tester,
  ) async {
    final chat = await _Chat.open(tester);
    await chat.scrollUp(2);
    await chat.waitForMessage();
    final position = chat.position;
    final built = await chat.built(() => tester.tap(_button));
    expect(chat.position, same(position));
    // Only the way back: two screens and what lies next to them.
    expect(_sum(built), lessThanOrEqualTo(3 * chat.onScreen), reason: '$built');
    chat.expectAtNewest();
    await chat.close();
  });

  testWidgets('after a far jump: the next message, a second far jump, and the '
      'history back to its first line', (tester) async {
    final chat = await _Chat.open(tester);
    await chat.scrollUp(10);
    await chat.waitForMessage();
    await chat.showNewest();
    chat.expectAtNewest();

    // The story goes on, and the new line shows at the end.
    final count = chat.count;
    await tester.pump(const Duration(seconds: 2));
    await tester.pump();
    await tester.pump();
    expect(chat.count, count + 1);
    chat.expectAtNewest();

    await chat.scrollUp(10);
    await chat.waitForMessage();
    final built = await chat.built(() => tester.tap(_button));
    chat.expectAtNewest();
    chat.expectAtMostTwoScreens(built);

    while (chat.position.pixels > chat.position.minScrollExtent) {
      final next = chat.position.pixels - 500;
      final first = chat.position.minScrollExtent;
      chat.position.jumpTo(next > first ? next : first);
      await tester.pump();
    }
    await tester.pumpAndSettle();
    expect(
      tester.getRect(chat.line(0)).top,
      moreOrLessEquals(tester.getRect(_list).top, epsilon: 16),
    );
    await chat.close();
  });

  testWidgets('two taps before a frame, then a smaller and a turned screen', (
    tester,
  ) async {
    final chat = await _Chat.open(tester);
    await chat.scrollUp(10);
    await chat.waitForMessage();
    await tester.tap(_button);
    await chat.showNewest();
    expect(tester.takeException(), isNull);
    chat.expectAtNewest();
    // As with a keyboard, then a turned phone.
    for (final (width, height) in [(360.0, 450.0), (800.0, 360.0)]) {
      setScreen(tester, width, height: height);
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(chat.position.extentAfter, lessThan(0.5));
    }
    expect(tester.takeException(), isNull);
    await chat.close();
  });

  testWidgets('with a screen reader: the jump by its button, right to left', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    reduceMotion(tester, screenReader: true);
    final chat = await _Chat.open(tester, until: _incomingNext);
    await chat.scrollUp(10);
    final count = chat.count;
    await tester.tap(find.text(Strings.nextMessage));
    await tester.pump();
    await tester.pump();
    expect(chat.count, count + 1);

    final node = tester.getSemantics(_button);
    expect(node.label, Strings.newMessages);
    final built = await chat.built(
      () async =>
          tester.semantics.tap(find.semantics.byLabel(Strings.newMessages)),
    );
    chat.expectAtNewest();
    chat.expectAtMostTwoScreens(built);
    final newest = chat.line(count);
    expect(Directionality.of(tester.element(newest)), TextDirection.rtl);
    // The screen reader finds the line, with its text.
    expect(tester.getSemantics(newest).toStringDeep(), contains('label:'));
    // And the story goes on from there.
    await tester.tap(find.text(Strings.nextMessage));
    await tester.pump();
    await tester.pump();
    expect(chat.count, greaterThan(count + 1));
    chat.expectAtNewest();
    await chat.close();
    semantics.dispose();
  });

  for (final fling in [false, true]) {
    testWidgets('a reply chosen from far up${fling ? ', in a fling' : ''}', (
      tester,
    ) async {
      final chat = await _Chat.open(
        tester,
        until: (g) =>
            g.history.length >= 150 && interactionOf(g) is AwaitChoice,
      );
      await chat.scrollUp(10);
      await tester.pumpAndSettle();
      final choice = chat.game.session.state.game!;
      final option = (interactionOf(choice) as AwaitChoice).options.first;
      final reply = find.descendant(
        of: find.byType(ChoiceButtons),
        matching: find.text(chat.game.text(option.textKey)),
      );
      if (fling) {
        await tester.fling(_list, const Offset(0, 300), 3000);
        await tester.pump(const Duration(milliseconds: 50));
        expect(chat.position.isScrollingNotifier.value, isTrue);
      }
      final count = chat.count;
      final built = await chat.built(() => tester.tap(reply));
      expect(chat.count, greaterThan(count));
      // The reply was given once, and is the one that was tapped.
      final chosen = chat.game.session.state.game!.history
          .skip(choice.history.length)
          .map((s) => s.action)
          .whereType<ChooseOption>();
      expect(chosen.map((c) => c.optionId), [option.id]);
      chat.expectAtNewest();
      chat.expectAtMostTwoScreens(built);
      await chat.close();
    });
  }
}
