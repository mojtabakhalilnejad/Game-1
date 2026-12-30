import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/main.dart';
import 'package:game_app/ui/case_library.dart';
import 'package:game_app/ui/components/chat_parts.dart';
import 'package:game_app/ui/components/message_bubble.dart';
import 'package:game_app/ui/components/states.dart';
import 'package:game_app/ui/display_text.dart';
import 'package:game_app/ui/play/call_screen.dart';
import 'package:game_app/ui/play/chat_screen.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/projection.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'puzzle_support.dart';
import 'support.dart';

/// Every text a screen may show: the locale file, and interface labels, alone
/// or wrapped around a text of the locale.
Set<String> allowedTexts(Game game) {
  final locale = (jsonDecode(
    File('$caseDir/locales/fa.json').readAsStringSync(),
  ) as Map<String, Object?>).values.cast<String>();
  final scenario = game.bundle.scenario;
  final names = [
    for (final c in scenario.characters.values) game.text(c.nameKey),
  ];
  final titles = [
    for (final t in scenario.threads.values) game.text(t.titleKey),
  ];
  final accusation = scenario.puzzles.values
      .whereType<AccusationPuzzle>()
      .single;
  return {
    for (final text in locale) ...[
      text,
      ...text.split('\n'),
      '${Strings.you}: $text'.replaceAll('\n', ' '),
      text.replaceAll('\n', ' '),
      '${Strings.goal}: $text',
    ],
    for (final name in names) ...[
      name.characters.first,
      Strings.callFrom(name),
      Strings.typing(name),
    ],
    for (final title in titles) ...[
      title.characters.first,
      Strings.newMessageIn(title),
      Strings.continueIn(title),
    ],
    for (final puzzle in scenario.puzzles.values.whereType<OrderPuzzle>())
      for (final item in puzzle.items)
        for (var i = 1; i <= puzzle.items.length; i++)
          Strings.movedTo(game.text(item.labelKey), i),
    for (var i = 1; i < 99; i++) toPersianDigits('$i'),
    for (var i = 0; i <= 3; i++) Strings.hintCount(i, 3),
    for (var i = 1; i <= 3; i++) ...[Strings.hint(i), Strings.showHint(i, 3)],
    for (var i = 1; i <= 2; i++) Strings.nextHintCosts(i),
    Strings.nextHintFree,
    Strings.rereadFree,
    for (var i = 0; i <= 3 * scenario.puzzles.length; i++)
      Strings.hintsTaken(i),
    for (var i = 0; i <= 10; i++) Strings.hintDeduction(i),
    Strings.minutes(scenario.info.estimatedMinutes),
    Strings.appTitle,
    Strings.startCase,
    Strings.navMessages,
    Strings.navEvidence,
    Strings.navNotebook,
    Strings.noMessages,
    Strings.waitingForYou,
    Strings.call,
    for (final c in scenario.characters.values)
      Strings.callWith(game.text(c.nameKey)),
    Strings.clue,
    Strings.imageUnavailable,
    Strings.soundUnavailable,
    Strings.puzzleWaiting,
    Strings.openPuzzle,
    Strings.open,
    Strings.incomingCall,
    Strings.answerCall,
    Strings.endCall,
    Strings.callTranscript,
    Strings.caseEnded,
    Strings.seeEnding,
    Strings.returnHome,
    Strings.help,
    Strings.reportCard,
    Strings.reportPreparing,
    Strings.reviewCase,
    for (var i = 0; i <= 100; i++)
      for (final section in scenario.scoring!.sections)
        Strings.outOf(i, section.criteria.fold(0, (sum, c) => sum + c.points)),
    for (var i = 0; i <= 100; i++) Strings.outOf(i, scoreTotal),
    Strings.startOver,
    Strings.puzzleTitle,
    Strings.seeEvidence,
    Strings.submit,
    Strings.codeLabel,
    Strings.wrongAnswer,
    Strings.solved,
    Strings.reportFiled,
    Strings.backToChat,
    Strings.orderHelp,
    Strings.dragHandle,
    Strings.allHintsShown,
    Strings.lastHintQuestion,
    Strings.lastHintExplain,
    Strings.showLastHint,
    Strings.cancel,
    Strings.accusationQuestion,
    Strings.reviewReport,
    Strings.fileReport,
    for (final kind in [
      Strings.kindPhoto,
      Strings.kindMessage,
      Strings.kindLog,
      Strings.kindRecording,
      Strings.kindDocument,
      Strings.kindObject,
    ])
      kind,
    // The filed report repeats the player's own choices.
    for (final a in accusation.fields[0].options)
      for (final b in accusation.fields[1].options)
        for (final c in accusation.fields[2].options)
          [
            for (final (i, option) in [a, b, c].indexed)
              '${game.text(accusation.fields[i].promptKey)}\n'
                  '${game.text(option.labelKey)}',
            Strings.accusationFinal,
          ].join('\n\n'),
  };
}

/// Plays through the screens to an ending, by taps and typing only: every
/// puzzle wrong once and then right. Returns every text that was on screen.
Future<Set<String>> playThroughUi(
  WidgetTester tester,
  Game game, {
  bool distrust = false,
  bool hints = false,
  Set<String>? correct,
}) async {
  setScreen(tester, 420, height: 9000);
  reduceMotion(tester);
  await game.openCase(tester);
  final shown = <String>{};
  void see() {
    expect(tester.takeException(), isNull);
    shown.addAll(textsOnScreen(tester));
  }

  for (var turn = 0; turn < 600; turn++) {
    await tester.pumpAndSettle();
    see();
    final state = game.session.state;

    if (find.byType(CallScreen).evaluate().isNotEmpty) {
      await tester.tap(find.text(Strings.answerCall));
      await tester.pumpAndSettle();
      shown.addAll(textsOnScreen(tester));
      await tester.tap(find.text(Strings.endCall));
      continue;
    }
    if (state is SessionEnded) return shown;

    final interaction = interactionOf(state.game!);
    if (interaction case AwaitPuzzle(:final puzzle)) {
      await tapAndSettle(tester, find.text(Strings.openPuzzle));
      if (hints) await takeAllHints(tester, puzzle);
      await solvePuzzle(tester, game, correct: correct, seen: see);
      continue;
    }

    final thread = switch (interaction) {
      AwaitContinue(:final threadId) => threadId,
      AwaitChoice(:final threadId) => threadId,
      _ => null,
    };
    if (thread == null) continue;
    final open = chatScreen.evaluate().isEmpty
        ? null
        : tester.widget<ChatScreen>(chatScreen).threadId;
    if (open == null) {
      await game.openThread(tester, thread);
    } else if (open != thread) {
      await tester.tap(find.widgetWithText(FilledButton, Strings.open));
    } else if (interaction case AwaitChoice(:final options)) {
      final distrusted = distrust && thread == 'th_laleh';
      final option = distrusted ? options.last : options.first;
      await tester.tap(
        find.widgetWithText(OutlinedButton, game.text(option.textKey)),
      );
    }
  }
  fail('no ending, at ${game.session.state.game!.state.nodeId}');
}

void main() {
  setUpAll(loadFonts);

  // Which report fields are right (null: all), and how Laleh is treated.
  for (final (ending, distrust, correct) in <(String, bool, Set<String>?)>[
    ('end_truth', false, null),
    ('end_truth', true, null),
    ('end_partial', false, {'f_who'}),
    ('end_wrong', false, {}),
  ]) {
    testWidgets('the screens reach $ending with case text only '
        '${distrust ? '(without the note)' : ''}', (tester) async {
      final game = Game();
      final shown = await playThroughUi(
        tester,
        game,
        distrust: distrust,
        correct: correct,
        // Once with every hint.
        hints: distrust,
      );
      expect((game.session.state as SessionEnded).endingId, ending);

      final allowed = allowedTexts(game);
      expect(
        shown
            .map((t) => t.replaceAll(RegExp('[\u2066\u2069]'), ''))
            .where((t) => !allowed.contains(t))
            .toList(),
        isEmpty,
      );
      // Every message, choice and call of the run was drawn.
      final history = game.session.state.game!.history;
      for (final step in history) {
        final keys = [
          ?step.choiceTextKey,
          for (final event in step.events)
            if (event is MessageShown) event.textKey,
        ];
        for (final key in keys) {
          expect(
            shown,
            contains(isolateDigitRuns(game.text(key))),
            reason: key,
          );
        }
      }

      // The ending: title and text from the case, start over, home.
      await tester.tap(find.text(Strings.seeEnding));
      await tester.pumpAndSettle();
      final data = game.bundle.scenario.endings[ending]!;
      expect(find.text(game.text(data.titleKey)), findsWidgets);
      for (final line in game.text(data.textKey).split('\n')) {
        expect(find.text(line), findsOneWidget);
      }
      await tester.tap(find.text(Strings.returnHome));
      await tester.pumpAndSettle();
      expect(find.text(Strings.caseEnded), findsOneWidget);
      await tester.tap(find.text(Strings.openCase));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.startOver));
      await tester.pumpAndSettle();
      expect(find.text(Strings.startOverExplain), findsOneWidget);
      await tester.tap(find.text(Strings.startOver).last);
      await tester.pumpAndSettle();
      expect(game.session.state.game!.history, hasLength(1));
      expect(game.files.saved.keys, contains(game.path('save.kept-1.json')));
    });
  }

  group('pacing', () {
    int length(Game game) => game.session.state.game!.history.length;

    Future<Game> openFirstChat(WidgetTester tester) async {
      setScreen(tester, 360);
      final game = Game();
      await game.openCase(tester);
      // Only the chat moves the story on.
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), 1);
      await tester.tap(find.text(game.bundle.threadTitle('th_taraneh')));
      // The page transition takes 800 ms.
      for (var i = 0; i < 9; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      return game;
    }

    testWidgets('one at a time, after a short typing delay', (tester) async {
      final game = await openFirstChat(tester);
      expect(find.byType(TypingIndicator), findsOneWidget);
      expect(length(game), 1);
      await tester.pump(const Duration(milliseconds: 800));
      expect(length(game), 2);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a tap skips the wait, once', (tester) async {
      final game = await openFirstChat(tester);
      await tester.tap(find.byType(TypingIndicator), warnIfMissed: false);
      expect(length(game), 2);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('two taps before a frame move on once', (tester) async {
      final game = await openFirstChat(tester);
      await tester.tap(find.byType(TypingIndicator), warnIfMissed: false);
      await tester.tap(find.byType(TypingIndicator), warnIfMissed: false);
      expect(length(game), 2);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a tap after the timer, before a frame, does nothing', (
      tester,
    ) async {
      final game = await openFirstChat(tester);
      // Time passes and no frame is drawn.
      await tester.binding.delayed(const Duration(seconds: 2));
      expect(length(game), 2);
      await tester.tap(find.byType(TypingIndicator), warnIfMissed: false);
      expect(length(game), 2);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a timer due after a tap, before a frame, does nothing', (
      tester,
    ) async {
      final game = await openFirstChat(tester);
      await tester.tap(find.byType(TypingIndicator), warnIfMissed: false);
      await tester.binding.delayed(const Duration(seconds: 2));
      expect(length(game), 2);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('nothing moves in the background or under a dialog', (
      tester,
    ) async {
      final game = await openFirstChat(tester);
      leaveApp(tester);
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), 1);
      returnToApp(tester);
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      expect(length(game), 2);

      await tester.pump();
      final dialog = showDialog<void>(
        context: tester.element(chatScreen),
        builder: (_) => const AlertDialog(),
      );
      await tester.pump(const Duration(seconds: 1));
      final before = length(game);
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), before);
      Navigator.of(tester.element(find.byType(AlertDialog))).pop();
      await dialog;
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('leaving the chat cancels the timer', (tester) async {
      final game = await openFirstChat(tester);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), 1);
      // A timer left running would fail the test at its end.
    });

    testWidgets('a screen reader user moves on with a button', (tester) async {
      setScreen(tester, 360);
      reduceMotion(tester, screenReader: true);
      final game = Game();
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), 1);
      await tester.tap(find.text(Strings.nextMessage));
      await tester.pumpAndSettle();
      expect(length(game), 2);
    });

    testWidgets('reduced motion waits for nothing', (tester) async {
      setScreen(tester, 360);
      reduceMotion(tester);
      final game = Game();
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      expect(find.byType(ChoiceButtons), findsOneWidget);
      expect(find.byType(TypingIndicator), findsNothing);
    });

    testWidgets('a double tap answers once', (tester) async {
      setScreen(tester, 360);
      reduceMotion(tester);
      final game = Game();
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      final before = length(game);
      final button = find.byType(OutlinedButton).first;
      await tester.tap(button);
      await tester.tap(button);
      expect(length(game), before + 1);
      await tester.pumpAndSettle();
    });
  });

  testWidgets('with the real worker: play, close, reopen, the same chat', (
    tester,
  ) async {
    setScreen(tester, 360, height: 4000);
    reduceMotion(tester);
    final root = tempDirectory();
    addTearDown(() => root.deleteSync(recursive: true));
    final game = Game(saveDirectory: root.path);
    const thread = 'th_taraneh';

    // Disk and isolate answer in real time only; their callbacks run on pump.
    Future<void> until(bool Function() done) async {
      while (!done()) {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 5)),
        );
        await tester.pump(const Duration(milliseconds: 100));
      }
      await tester.pumpAndSettle();
    }

    Future<void> saved() async {
      var done = false;
      unawaited(game.session.saved.then((_) => done = true));
      await until(() => done);
      expect(game.session.state.unsaved, isNull);
    }

    // The first reply leads to a call, which rings over the chat.
    Future<void> leaveCall() async {
      expect(find.byType(CallScreen), findsOneWidget);
      await tester.tap(find.byType(BackButton));
      await tester.pumpAndSettle();
    }

    Future<void> openChat({bool ringing = false}) async {
      await game.start(tester);
      await until(() => game.session.state is! SessionLoading);
      await tester.tap(find.byType(FilledButton).first);
      await tester.pumpAndSettle();
      await skipIntro(tester);
      if (ringing) await leaveCall();
      await game.openThread(tester, thread);
    }

    await openChat();
    await tester.tap(find.byType(OutlinedButton).first);
    await tester.pumpAndSettle();
    await leaveCall();
    expect(interactionOf(game.session.state.game!), isA<AwaitCall>());
    await saved();
    final state = game.session.state.game!.state;
    final threads = '${game.session.threads}';
    final texts = textsOnScreen(tester).toList();

    await tester.pumpWidget(const SizedBox());
    await openChat(ringing: true);
    expect(game.session.state.game!.state, state);
    expect('${game.session.threads}', threads);
    expect(textsOnScreen(tester), texts);
    // The worker's copy of the case, not the instance: it was really used.
    expect(
      game.session.state.game!.engine.scenario,
      isNot(same(game.bundle.scenario)),
    );

    // The loaded playthrough plays on and saves.
    final length = game.session.state.game!.history.length;
    await tester.tap(find.text(Strings.answerCall));
    await tester.pumpAndSettle();
    await tester.tap(find.text(Strings.answerCall));
    await tester.pumpAndSettle();
    await tester.tap(find.text(Strings.endCall));
    await tester.pumpAndSettle();
    expect(game.session.state.game!.history.length, greaterThan(length));
    await saved();
    expect(
      File('${root.path}/${game.bundle.scenario.info.id}/save.backup.json')
          .existsSync(),
      isTrue,
    );
  });

  testWidgets('a restored chat shows at once, at its end', (tester) async {
    setScreen(tester, 360, height: 600);
    final game = Game();
    final saved = playUntil(Playthrough.start(game.bundle.engine), atPuzzle);
    await game.save(saved);
    await game.openCase(tester);
    final thread = game.session.threads.first;
    expect(thread.unread, 0);
    await tester.tap(find.text(game.bundle.threadTitle(thread.id)));
    await tester.pumpAndSettle();
    final last = thread.items.whereType<MessageItem>().last;
    expect(find.text(game.text(last.textKey)).hitTestable(), findsOneWidget);
    expect(find.byType(TypingIndicator), findsNothing);
    // Lazy: a long history is not all built.
    expect(
      find.byType(MessageBubble).evaluate().length,
      lessThan(thread.items.length),
    );
    // Back to the oldest line.
    for (var i = 0; i < 60; i++) {
      await tester.drag(
        find.byKey(const Key('chat-lines')),
        const Offset(0, 500),
      );
      await tester.pump();
    }
    await tester.pumpAndSettle();
    final first = thread.items.whereType<MessageItem>().first;
    expect(find.text(game.text(first.textKey)), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('scrolled up, a new message offers a button', (tester) async {
    setScreen(tester, 320, height: 460);
    final game = Game();
    // Enough to scroll, with more messages still to come.
    var saved = playUntil(Playthrough.start(game.bundle.engine), (g) {
      if (g.history.length < 8 || interactionOf(g) is! AwaitContinue) {
        return false;
      }
      final here = (interactionOf(g) as AwaitContinue).threadId;
      return g
          .apply(const Continue())
          .result
          .events
          .any((e) => e is MessageShown && e.threadId == here);
    });
    await game.save(saved);
    await game.openCase(tester);
    final thread = (interactionOf(saved) as AwaitContinue).threadId;
    await tester.tap(find.text(game.bundle.threadTitle(thread)).first);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.byType(TypingIndicator), findsOneWidget);
    final list = find.byKey(const Key('chat-lines'));
    await tester.drag(list, const Offset(0, 300));
    await tester.pump(const Duration(seconds: 2));
    await tester.pump();
    final position = tester
        .state<ScrollableState>(
          find.descendant(of: list, matching: find.byType(Scrollable)),
        )
        .position;
    final kept = position.pixels;
    final length = game.session.state.game!.history.length;
    expect(length, saved.history.length + 1);
    expect(find.text(Strings.newMessages), findsOneWidget);
    // It does not pull the reader down, nor run ahead.
    await tester.pump(const Duration(seconds: 10));
    expect(position.pixels, kept);
    expect(game.session.state.game!.history.length, length);
    await tester.tap(find.text(Strings.newMessages));
    await tester.pump();
    await tester.pump();
    expect(position.extentAfter, lessThan(1));
    expect(find.text(Strings.newMessages), findsNothing);
    await tester.pumpWidget(const SizedBox());
  });

  group('the chat stays where the player put it', () {
    final list = find.byKey(const Key('chat-lines'));

    ScrollPosition positionOf(WidgetTester tester) => tester
        .state<ScrollableState>(
          find.descendant(of: list, matching: find.byType(Scrollable)),
        )
        .position;

    int length(Game game) => game.session.state.game!.history.length;

    /// A chat long enough to scroll, at its end, with the next message of the
    /// story being typed.
    Future<Game> openTyping(WidgetTester tester) async {
      setScreen(tester, 320, height: 460);
      final game = Game();
      final saved = playUntil(Playthrough.start(game.bundle.engine), (g) {
        if (g.history.length < 8 || interactionOf(g) is! AwaitContinue) {
          return false;
        }
        final here = (interactionOf(g) as AwaitContinue).threadId;
        return g
            .apply(const Continue())
            .result
            .events
            .any((e) => e is MessageShown && e.threadId == here);
      });
      await game.save(saved);
      await game.openCase(tester);
      final thread = (interactionOf(saved) as AwaitContinue).threadId;
      await tester.tap(find.text(game.bundle.threadTitle(thread)).first);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.byType(TypingIndicator), findsOneWidget);
      // At rest at its end.
      final position = positionOf(tester);
      expect(position.pixels, moreOrLessEquals(position.maxScrollExtent));
      expect(position.isScrollingNotifier.value, isFalse);
      return game;
    }

    /// The finger goes down the screen, a little each frame: earlier lines.
    Future<void> move(
      WidgetTester tester,
      TestGesture finger,
      double perFrame,
      int frames,
    ) async {
      for (var i = 0; i < frames; i++) {
        await finger.moveBy(Offset(0, perFrame));
        await tester.pump(const Duration(milliseconds: 16));
      }
    }

    testWidgets('opening a long chat lands on its real end, without a spring', (
      tester,
    ) async {
      setScreen(tester, 320, height: 460);
      final game = Game();
      final saved = playUntil(Playthrough.start(game.bundle.engine), (g) {
        if (g.history.length < 8 || interactionOf(g) is! AwaitContinue) {
          return false;
        }
        final here = (interactionOf(g) as AwaitContinue).threadId;
        return g
            .apply(const Continue())
            .result
            .events
            .any((e) => e is MessageShown && e.threadId == here);
      });
      await game.save(saved);
      await game.openCase(tester);
      final thread = (interactionOf(saved) as AwaitContinue).threadId;
      await tester.tap(find.text(game.bundle.threadTitle(thread)).first);
      await tester.pump();
      // Less than the typing delay in all, and nothing is scrolled here.
      for (var frame = 0; frame < 30; frame++) {
        await tester.pump(const Duration(milliseconds: 16));
        if (list.evaluate().isEmpty) continue;
        final position = positionOf(tester);
        final at =
            'frame $frame: ${position.pixels} of '
            '${position.maxScrollExtent}';
        // The first frame lays the list out and asks for the jump.
        if (frame > 1) {
          expect(position.extentAfter, lessThan(1), reason: at);
          expect(
            position.pixels,
            lessThan(position.maxScrollExtent + 0.5),
            reason: at,
          );
          expect(position.isScrollingNotifier.value, isFalse, reason: at);
        }
      }
      expect(find.byType(TypingIndicator), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    for (final step in [2.0, 8.0, 20.0]) {
      testWidgets('a drag of $step dp a frame leaves the end', (tester) async {
        setScreen(tester, 360, height: 640);
        final game = Game();
        await game.save(
          playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
        );
        await game.openCase(tester);
        await game.openThread(tester, game.session.threads.first.id);
        final position = positionOf(tester);
        final end = position.pixels;
        final finger = await tester.startGesture(tester.getCenter(list));
        await move(tester, finger, step, 120 ~/ step);
        // All of it but the slop before a drag is one.
        expect(end - position.pixels, greaterThan(90));
        final left = position.pixels;
        await finger.up();
        await tester.pumpAndSettle();
        expect(position.pixels, lessThanOrEqualTo(left));
        expect(position.extentAfter, greaterThan(90));
      });
    }

    testWidgets('away from the end the story waits, and goes on after', (
      tester,
    ) async {
      final game = await openTyping(tester);
      final before = length(game);
      final position = positionOf(tester);
      final finger = await tester.startGesture(tester.getCenter(list));
      await move(tester, finger, 8, 20);
      await finger.up();
      await tester.pump(const Duration(seconds: 2));
      await tester.pump();
      // What was being typed arrives, and nothing after it.
      expect(length(game), before + 1);
      final kept = position.pixels;
      await tester.pump(const Duration(seconds: 10));
      expect(length(game), before + 1);
      expect(position.pixels, kept);
      await tester.drag(list, const Offset(0, -600));
      await tester.pump(const Duration(seconds: 2));
      await tester.pump(const Duration(seconds: 2));
      expect(length(game), greaterThan(before + 1));
      await tester.pumpWidget(const SizedBox());
    });

    for (final (name, moved) in [('resting', 0.0), ('dragging', 30.0)]) {
      testWidgets('a message under a $name finger does not move the list', (
        tester,
      ) async {
        final game = await openTyping(tester);
        final before = length(game);
        final position = positionOf(tester);
        final finger = await tester.startGesture(tester.getCenter(list));
        if (moved > 0) {
          await finger.moveBy(const Offset(0, 20));
          await move(tester, finger, moved / 5, 5);
        }
        final kept = position.pixels;
        await tester.pump(const Duration(seconds: 2));
        await tester.pump();
        await tester.pump();
        expect(length(game), before + 1);
        expect(position.pixels, kept);
        await finger.up();
        await tester.pumpAndSettle();
        expect(position.pixels, kept);
        expect(find.text(Strings.newMessages), findsOneWidget);
        await tester.tap(find.text(Strings.newMessages));
        await tester.pump();
        await tester.pump();
        expect(position.extentAfter, lessThan(1));
        await tester.pumpWidget(const SizedBox());
      });
    }

    testWidgets('a tap on the list skips the wait and stays at the end', (
      tester,
    ) async {
      final game = await openTyping(tester);
      final before = length(game);
      await tester.tap(list);
      await tester.pump();
      await tester.pump();
      expect(length(game), before + 1);
      expect(positionOf(tester).extentAfter, lessThan(1));
      expect(find.text(Strings.newMessages), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('let go just above the end, it stays there', (tester) async {
      await openTyping(tester);
      final position = positionOf(tester);
      final finger = await tester.startGesture(tester.getCenter(list));
      await finger.moveBy(const Offset(0, 20));
      await move(tester, finger, 2, 10);
      final kept = position.pixels;
      expect(position.extentAfter, inExclusiveRange(1, 48));
      await finger.up();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 16));
      expect(position.pixels, kept);
      await tester.pumpWidget(const SizedBox());
    });

    /// The line the story is about to show in this chat.
    String nextText(Game game) {
      final playing = game.session.state.game!;
      final next = playing.engine
          .reduce(playing.state, const Continue())
          .events
          .whereType<MessageShown>()
          .first;
      return isolateDigitRuns(game.text(next.textKey));
    }

    /// Waits until the message being typed is due in [left].
    Future<void> untilDue(WidgetTester tester, Game game, Duration left) async {
      final playing = game.session.state.game!;
      final next = playing.engine
          .reduce(playing.state, const Continue())
          .events
          .whereType<MessageShown>()
          .first;
      // [openTyping] has used 400 ms of the delay.
      final wait =
          typingDelay(game.text(next.textKey).length) -
          const Duration(milliseconds: 400) -
          left;
      expect(wait, greaterThanOrEqualTo(Duration.zero));
      await tester.pump(wait);
    }

    /// The whole of the newest bubble is inside the list.
    void expectSeen(WidgetTester tester, String text) {
      final shown = tester.getRect(find.text(text));
      final room = tester.getRect(list);
      expect(shown.bottom, lessThanOrEqualTo(room.bottom));
      expect(shown.bottom, greaterThan(room.top));
    }

    /// At the end of the chat, the story goes on as it does.
    Future<void> goesOn(WidgetTester tester, Game game) async {
      expect(positionOf(tester).extentAfter, lessThan(1));
      expect(find.text(Strings.newMessages), findsNothing);
      final before = length(game);
      final next = interactionOf(game.session.state.game!);
      if (next is AwaitChoice) {
        await tester.tap(find.byType(OutlinedButton).first);
      }
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      await tester.pump(const Duration(seconds: 2));
      expect(length(game), greaterThan(before));
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    }

    Future<void> showNewest(WidgetTester tester) async {
      await tester.tap(find.text(Strings.newMessages));
      await tester.pump();
      await tester.pump();
    }

    /// Frames until the message arrives, then until the list rests. The list
    /// only goes the way of the fling ([way] 1 is towards the end), never
    /// faster than it was going: nothing but the fling moves it.
    Future<void> flingThrough(
      WidgetTester tester,
      Game game,
      double way,
      int before,
    ) async {
      final position = positionOf(tester);
      // Not yet: the finger of the fling is up.
      expect(length(game), before);
      var last = position.pixels;
      var speed = double.infinity;
      var arrived = false;
      for (var i = 0; i < 300; i++) {
        await tester.pump(const Duration(milliseconds: 16));
        final step = (position.pixels - last) * way;
        expect(step, greaterThanOrEqualTo(-0.01), reason: 'frame $i');
        // The first frame only starts the fling.
        if (i > 1) expect(step, lessThan(speed + 1), reason: 'frame $i');
        if (i > 0) speed = step;
        last = position.pixels;
        if (!arrived && length(game) > before) {
          arrived = true;
          expect(
            position.isScrollingNotifier.value,
            isTrue,
            reason: 'it arrived in the middle of the fling',
          );
        }
        if (arrived && !position.isScrollingNotifier.value) break;
      }
      expect(arrived, isTrue);
      expect(position.isScrollingNotifier.value, isFalse);
    }

    for (final due in [100, 250]) {
      testWidgets('a message in a fling up from the end, due in $due ms', (
        tester,
      ) async {
        final game = await openTyping(tester);
        final text = nextText(game);
        final before = length(game);
        await untilDue(tester, game, Duration(milliseconds: due));
        await tester.fling(list, const Offset(0, 80), 1500);
        await flingThrough(tester, game, -1, before);
        final position = positionOf(tester);
        expect(position.extentAfter, greaterThan(48));
        final kept = position.pixels;
        await tester.pump(const Duration(seconds: 10));
        expect(position.pixels, kept);
        expect(length(game), before + 1);
        expect(find.text(Strings.newMessages), findsOneWidget);
        await showNewest(tester);
        expectSeen(tester, text);
        await goesOn(tester, game);
      });
    }

    testWidgets('a message in a fling back down to the end', (tester) async {
      final game = await openTyping(tester);
      final text = nextText(game);
      final before = length(game);
      await tester.drag(list, const Offset(0, 400));
      await tester.pump();
      await untilDue(tester, game, const Duration(milliseconds: 200));
      await tester.fling(list, const Offset(0, -100), 1500);
      await flingThrough(tester, game, 1, before);
      final position = positionOf(tester);
      expect(length(game), before + 1);
      // The mark is there exactly while the end is not in sight.
      expect(
        find.text(Strings.newMessages),
        position.extentAfter > 4 ? findsOneWidget : findsNothing,
      );
      if (position.extentAfter > 4) await showNewest(tester);
      expectSeen(tester, text);
      await goesOn(tester, game);
    });

    /// A finger on the list, [above] dp short of the end.
    Future<TestGesture> holdAt(WidgetTester tester, double above) async {
      final position = positionOf(tester);
      final finger = await tester.startGesture(tester.getCenter(list));
      await finger.moveBy(const Offset(0, 20));
      await finger.moveBy(Offset(0, above - position.extentAfter));
      await tester.pump();
      expect(position.extentAfter, moreOrLessEquals(above, epsilon: 0.1));
      return finger;
    }

    /// Moves the finger until [after] dp are below the list.
    Future<void> moveTo(
      WidgetTester tester,
      TestGesture finger,
      double after,
    ) async {
      final position = positionOf(tester);
      await finger.moveBy(Offset(0, after - position.extentAfter));
      await tester.pump();
      await tester.pump();
      expect(position.extentAfter, moreOrLessEquals(after, epsilon: 0.1));
    }

    for (final above in [0.0, 47.0, 49.0]) {
      testWidgets('a message under a finger $above dp above the end', (
        tester,
      ) async {
        final game = await openTyping(tester);
        final text = nextText(game);
        final before = length(game);
        final position = positionOf(tester);
        final finger = await holdAt(tester, above);
        final kept = position.pixels;
        await tester.pump(const Duration(seconds: 2));
        await tester.pump();
        await tester.pump();
        expect(length(game), before + 1);
        expect(position.pixels, kept);
        expect(find.text(Strings.newMessages), findsOneWidget);
        // Back and forth over the 48 dp line: part of the message is still
        // below, so the mark stays.
        for (final after in [49.0, 47.0, 49.0, 47.0, 20.0, 47.0]) {
          await moveTo(tester, finger, after);
          expect(
            find.text(Strings.newMessages),
            findsOneWidget,
            reason: '$after dp below',
          );
        }
        // Down to the end: it is seen, and the mark goes.
        await moveTo(tester, finger, 0);
        expect(find.text(Strings.newMessages), findsNothing);
        expectSeen(tester, text);
        await finger.up();
        await tester.pump();
        await goesOn(tester, game);
      });
    }

    testWidgets('let go above the end with a new message, the mark stays', (
      tester,
    ) async {
      final game = await openTyping(tester);
      final position = positionOf(tester);
      final finger = await holdAt(tester, 0);
      await tester.pump(const Duration(seconds: 2));
      await tester.pump();
      await moveTo(tester, finger, 30);
      await finger.up();
      await tester.pump(const Duration(seconds: 10));
      expect(position.extentAfter, moreOrLessEquals(30, epsilon: 0.1));
      expect(find.text(Strings.newMessages), findsOneWidget);
      await showNewest(tester);
      await goesOn(tester, game);
    });

    testWidgets('the button works while another finger rests on the list', (
      tester,
    ) async {
      final game = await openTyping(tester);
      final text = nextText(game);
      final position = positionOf(tester);
      final resting = await tester.startGesture(
        tester.getTopLeft(list) + const Offset(24, 24),
      );
      await tester.pump(const Duration(seconds: 2));
      await tester.pump();
      expect(position.extentAfter, greaterThan(4));
      await showNewest(tester);
      expect(position.extentAfter, lessThan(1));
      expectSeen(tester, text);
      // Lifting a finger that never moved is a tap: it skips the wait.
      await resting.up();
      await tester.pump();
      await tester.pump();
      await goesOn(tester, game);
    });

    testWidgets('a smaller screen keeps the end, or the place', (tester) async {
      setScreen(tester, 360, height: 640);
      final game = Game();
      await game.save(
        playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
      );
      await game.openCase(tester);
      await game.openThread(tester, game.session.threads.first.id);
      final position = positionOf(tester);
      // As with a keyboard or a turned phone, and larger text.
      setScreen(tester, 480, height: 360, textScale: 1.3);
      await tester.pumpAndSettle();
      expect(position.extentAfter, lessThan(1));
      await tester.drag(list, const Offset(0, 200));
      await tester.pumpAndSettle();
      final kept = position.pixels;
      setScreen(tester, 480, height: 420, textScale: 1.3);
      await tester.pumpAndSettle();
      expect(position.pixels, kept);
    });

    testWidgets('a screen reader scrolls away from the end', (tester) async {
      final semantics = tester.ensureSemantics();
      setScreen(tester, 360, height: 640);
      reduceMotion(tester, screenReader: true);
      final game = Game();
      await game.save(
        playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
      );
      await game.openCase(tester);
      await game.openThread(tester, game.session.threads.first.id);
      final position = positionOf(tester);
      final end = position.pixels;
      tester.semantics.performAction(
        find.semantics.byAction(SemanticsAction.scrollDown),
        SemanticsAction.scrollDown,
      );
      await tester.pumpAndSettle();
      expect(position.pixels, lessThan(end - 48));
      semantics.dispose();
    });
  });

  group('calls', () {
    Playthrough atCall(Game game) => playUntil(
      Playthrough.start(game.bundle.engine),
      (g) => interactionOf(g) is AwaitCall,
    );

    testWidgets('restored, it rings; leaving it does not lose it', (
      tester,
    ) async {
      setScreen(tester, 360);
      final game = Game();
      final saved = atCall(game);
      final call = interactionOf(saved) as AwaitCall;
      await game.save(saved);
      await game.openCase(tester);
      expect(find.byType(CallScreen), findsOneWidget);
      expect(find.text(game.bundle.characterName(call.callerId)), findsWidgets);

      // Back: not answered, not gone, and it does not ring again by itself.
      await tester.tap(find.byType(BackButton));
      await tester.pumpAndSettle();
      expect(find.byType(CallScreen), findsNothing);
      expect('${game.session.state.game!.history}', '${saved.history}');

      await tester.tap(find.text(game.bundle.threadTitle(call.threadId!)));
      await tester.pumpAndSettle();
      expect(find.byType(CallScreen), findsNothing);
      await tester.tap(find.text(Strings.answerCall));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.answerCall));
      await tester.pumpAndSettle();
      for (final line in game.text(call.transcriptKey).split('\n')) {
        expect(find.text(line), findsOneWidget);
      }
      // Reading takes as long as it takes.
      await tester.pump(const Duration(minutes: 1));
      expect('${game.session.state.game!.history}', '${saved.history}');
      reduceMotion(tester);
      await tester.tap(find.text(Strings.endCall));
      // A second tap before the next frame must not pop the chat too.
      await tester.tap(find.text(Strings.endCall), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(chatScreen, findsOneWidget);
      expect(
        game.session.state.game!.history.length,
        greaterThan(saved.history.length),
      );

      // Read it again from the chat; that changes nothing.
      final callLabel = Strings.callWith(
        game.bundle.characterName(call.callerId),
      );
      final length = game.session.state.game!.history.length;
      await tester.scrollUntilVisible(
        find.text(callLabel),
        -200,
        scrollable: find.descendant(
          of: find.byKey(const Key('chat-lines')),
          matching: find.byType(Scrollable),
        ),
      );
      await tester.tap(find.text(callLabel));
      await tester.pumpAndSettle();
      expect(find.text(Strings.endCall), findsNothing);
      expect(
        find.text(game.text(call.transcriptKey).split('\n').first),
        findsOneWidget,
      );
      await tester.tap(find.text(Strings.close));
      await tester.pumpAndSettle();
      expect(game.session.state.game!.history.length, length);
    });
  });

  testWidgets('restored at a choice, the choice is there', (tester) async {
    setScreen(tester, 360);
    final game = Game();
    final saved = playUntil(
      Playthrough.start(game.bundle.engine),
      (g) => interactionOf(g) is AwaitChoice,
    );
    await game.save(saved);
    await game.openCase(tester);
    final choice = interactionOf(saved) as AwaitChoice;
    expect(find.text(Strings.waitingForYou), findsOneWidget);
    await game.openThread(tester, choice.threadId);
    for (final option in choice.options) {
      expect(find.text(game.text(option.textKey)), findsOneWidget);
    }
  });

  testWidgets('home tells where a started case is', (tester) async {
    setScreen(tester, 360, height: 900);
    final game = Game();
    final info = game.bundle.scenario.info;
    await game.start(tester);
    expect(find.text(game.title), findsOneWidget);
    expect(find.text(game.text(info.summaryKey)), findsOneWidget);
    expect(find.text(Strings.minutes(info.estimatedMinutes)), findsOneWidget);
    expect(find.text(Strings.startCase), findsOneWidget);

    final saved = playUntil(Playthrough.start(game.bundle.engine), atPuzzle);
    await game.save(saved);
    await game.start(tester);
    final chapter = game.bundle.scenario.chapters[saved.state.chapterId]!;
    expect(find.text(game.text(chapter.titleKey)), findsOneWidget);
    expect(
      find.text('${Strings.goal}: ${game.text(chapter.goalKey)}'),
      findsOneWidget,
    );
    expect(find.text(Strings.continueCase), findsOneWidget);
  });

  testWidgets('a puzzle waits, and opens from the list and from the chat', (
    tester,
  ) async {
    setScreen(tester, 360);
    final game = Game();
    await game.save(playUntil(Playthrough.start(game.bundle.engine), atPuzzle));
    await game.openCase(tester);
    expect(find.text(Strings.puzzleWaiting), findsOneWidget);
    await tester.tap(find.text(Strings.openPuzzle));
    await tester.pumpAndSettle();
    expect(puzzleScreenFinder, findsOneWidget);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await game.openThread(tester, game.session.threads.first.id);
    await tester.tap(find.text(Strings.openPuzzle));
    await tester.pumpAndSettle();
    expect(puzzleScreenFinder, findsOneWidget);
  });

  testWidgets('back goes chat, other tab, messages, home', (tester) async {
    setScreen(tester, 360);
    final game = Game();
    await game.openCase(tester);
    // Before anything is read there is no evidence.
    await tester.tap(find.text(Strings.navEvidence));
    await tester.pumpAndSettle();
    expect(find.text(Strings.noEvidenceTitle), findsOneWidget);
    await tester.tap(find.text(Strings.navMessages));
    await tester.pumpAndSettle();
    await game.openThread(tester, 'th_taraneh');
    Future<void> back() async {
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
    }

    await back();
    expect(chatScreen, findsNothing);
    await tester.tap(find.text(Strings.navEvidence));
    await tester.pumpAndSettle();
    // The opening messages brought some.
    final collected = game.session.state.game!.state.evidence;
    expect(collected, isNotEmpty);
    expect(find.text(Strings.noEvidenceTitle), findsNothing);
    for (final id in collected) {
      final evidence = game.bundle.scenario.evidence[id]!;
      expect(find.text(game.text(evidence.titleKey)), findsOneWidget);
    }
    await tester.tap(find.text(Strings.navNotebook));
    await tester.pumpAndSettle();
    expect(find.text(Strings.currentGoal), findsOneWidget);
    await back();
    expect(find.text(Strings.currentGoal), findsNothing);
    expect(caseScreen, findsOneWidget);
    await back();
    expect(caseScreen, findsNothing);
    expect(find.text(game.title), findsOneWidget);
  });

  group('startup', () {
    testWidgets('loads the bundled cases into the save folder', (tester) async {
      final root = tempDirectory();
      addTearDown(() => root.deleteSync(recursive: true));
      const channel = MethodChannel('ir.gameone.game_app/platform');
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        channel,
        (call) async => root.path,
      );
      addTearDown(
        () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
          channel,
          null,
        ),
      );
      final sessions = (await tester.runAsync(loadLibrary))!;
      expect(sessions, hasLength(1));
      expect(sessions.single.saves.root, root.path);
    });

    testWidgets('the first frame does not wait; errors can be retried', (
      tester,
    ) async {
      var tries = 0;
      await tester.pumpWidget(
        MainApp(
          developerTools: false,
          load: () async {
            if (++tries == 1) throw StateError('test');
            return [];
          },
        ),
      );
      expect(find.byType(LoadingState), findsOneWidget);
      await tester.pumpAndSettle();
      expect(find.text(Strings.loadFailed), findsOneWidget);
      expect(tester.takeException(), isStateError);
      await tester.tap(find.text(Strings.retry));
      await tester.pumpAndSettle();
      expect(find.text(Strings.noCasesTitle), findsOneWidget);
    });
  });

  group('session states', () {
    testWidgets('a refused save: retry, or start over after asking', (
      tester,
    ) async {
      setScreen(tester, 320, textScale: 2);
      final game = Game();
      game.files.saved[game.path('save.json')] = utf8.encode('not a save');
      await game.openCase(tester);
      expect(find.text(Strings.saveUnreadableTitle), findsWidgets);
      expect(tester.takeException(), isNull);
      await tester.tap(find.text(Strings.retry));
      await tester.pumpAndSettle();
      expect(game.session.state, isA<SessionRefused>());

      await tester.tap(find.text(Strings.startOver));
      await tester.pumpAndSettle();
      expect(find.text(Strings.startOverExplain), findsOneWidget);
      await tester.tap(find.text(Strings.cancel));
      await tester.pumpAndSettle();
      expect(game.session.state, isA<SessionRefused>());

      await tester.tap(find.text(Strings.startOver));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.startOver).last);
      await tester.pumpAndSettle();
      expect(game.session.state, isA<SessionPlaying>());
      expect(
        utf8.decode(game.files.saved[game.path('save.kept-1.json')]!),
        'not a save',
      );
    });

    testWidgets('a failed write is told, play goes on, retry writes', (
      tester,
    ) async {
      setScreen(tester, 360);
      reduceMotion(tester);
      final game = Game();
      game.files.failing = true;
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      expect(find.text(Strings.writeFailed), findsOneWidget);
      expect(find.byType(ChoiceButtons), findsOneWidget);
      game.files.failing = false;
      await tester.tap(find.text(Strings.retry));
      await tester.pumpAndSettle();
      expect(find.text(Strings.writeFailed), findsNothing);
      expect(game.files.saved, contains(game.path('save.json')));
    });

    testWidgets('a recovered save is told once', (tester) async {
      setScreen(tester, 360);
      final game = Game();
      final first = Playthrough.start(game.bundle.engine);
      await game.save(first);
      await game.save(first.apply(const Continue()).playthrough);
      game.files.saved[game.path('save.json')] = utf8.encode('cut');
      await game.openCase(tester);
      expect(find.text(Strings.recovered), findsOneWidget);
      await tester.tap(find.text(Strings.gotIt));
      await tester.pumpAndSettle();
      expect(find.text(Strings.recovered), findsNothing);
    });

    testWidgets('history full: readable, and start over', (tester) async {
      setScreen(tester, 360);
      final game = Game();
      await game.save(
        fillHistory(Playthrough.start(game.bundle.engine), maxHistorySteps),
      );
      await game.openCase(tester);
      expect(find.text(Strings.historyFullTitle), findsOneWidget);
      await game.openThread(tester, game.session.threads.first.id);
      expect(find.text(Strings.historyFullTitle), findsOneWidget);
      expect(find.byType(MessageBubble), findsWidgets);
      expect(find.byType(ChoiceButtons), findsNothing);
      await tester.tap(find.text(Strings.startOver));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.startOver).last);
      await tester.pumpAndSettle();
      expect(chatScreen, findsNothing);
      expect(game.session.state, isA<SessionPlaying>());
    });

    testWidgets('history full and unreadable after an update', (tester) async {
      setScreen(tester, 320, textScale: 2);
      final old = Game();
      await old.save(
        fillHistory(Playthrough.start(old.bundle.engine), maxHistorySteps),
      );
      final game = Game(files: old.files, bundle: caseBundle(newerCaseJson()));
      await game.openCase(tester);
      expect(find.text(Strings.historyUnreadableMessage), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tap(find.text(Strings.returnHome));
      await tester.pumpAndSettle();
      expect(caseScreen, findsNothing);
    });
  });

  group('accessibility', () {
    /// What a screen reader gets for the one node that starts with [label].
    SemanticsData node(String label) => find.semantics
        .byPredicate(
          (n) =>
              !n.isMergedIntoParent &&
              n.getSemanticsData().label.startsWith(label),
        )
        .evaluate()
        .single
        .getSemanticsData();

    testWidgets('a line is one node: sender, then text; only new ones are '
        'announced', (tester) async {
      final semantics = tester.ensureSemantics();
      setScreen(tester, 360);
      final game = Game();
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      await tester.pump(const Duration(milliseconds: 100));
      final items = game.session.threads.first.items;
      final first = items.whereType<MessageItem>().first;
      final sender = game.bundle.characterName(first.senderId);
      // Sender, then text, in one node.
      final old = node('$sender\n${game.text(first.textKey)}');
      expect(old.flagsCollection.isLiveRegion, isFalse);

      await tester.pump(const Duration(seconds: 2));
      await tester.pump();
      final newest = game.session.threads.first.items
          .whereType<MessageItem>()
          .last;
      expect(newest.textKey, isNot(first.textKey));
      expect(
        node('$sender\n${game.text(newest.textKey)}')
            .flagsCollection
            .isLiveRegion,
        isTrue,
      );
      expect(
        node('$sender\n${game.text(first.textKey)}')
            .flagsCollection
            .isLiveRegion,
        isFalse,
      );
      await tester.pumpWidget(const SizedBox());
      semantics.dispose();
    });

    testWidgets('targets are 48 dp and named', (tester) async {
      final semantics = tester.ensureSemantics();
      setScreen(tester, 360, height: 900);
      reduceMotion(tester);
      final game = Game();
      Future<void> meets() async {
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }

      await game.start(tester);
      await meets();
      await tester.tap(find.text(Strings.startCase));
      await tester.pumpAndSettle();
      // The introduction, then the case.
      await meets();
      await skipIntro(tester);
      await meets();
      await game.openThread(tester, 'th_taraneh');
      await meets();
      semantics.dispose();
    });

    testWidgets('no overflow at 320 dp with 200% text', (tester) async {
      setScreen(tester, 320, textScale: 2, height: 640);
      reduceMotion(tester);
      final game = Game();
      await game.openCase(tester);
      await game.openThread(tester, 'th_taraneh');
      expect(find.byType(ChoiceButtons), findsOneWidget);
      expect(tester.takeException(), isNull);

      // Call, then a puzzle card, then an ending, each on a fresh start.
      for (final done in <bool Function(Playthrough)>[
        (g) => interactionOf(g) is AwaitCall,
        atPuzzle,
        (g) => interactionOf(g) is StoryOver,
      ]) {
        final next = Game();
        await next.save(playUntil(Playthrough.start(next.bundle.engine), done));
        await next.openCase(tester);
        if (find.byType(CallScreen).evaluate().isNotEmpty) {
          expect(tester.takeException(), isNull);
          await tester.ensureVisible(find.text(Strings.answerCall));
          await tester.tap(find.text(Strings.answerCall));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
          await tester.tap(find.byType(BackButton));
          await tester.pumpAndSettle();
        }
        expect(tester.takeException(), isNull);
        final list = find.byType(ListView);
        for (var i = 0; i < 5; i++) {
          await tester.drag(list, const Offset(0, -400));
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull);
        }
      }
    });
  });
}
