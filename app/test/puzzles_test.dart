import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/components/cards.dart';
import 'package:game_app/ui/components/message_bubble.dart';
import 'package:game_app/ui/components/notebook.dart';
import 'package:game_app/ui/display_text.dart';
import 'package:game_app/ui/game_app.dart';
import 'package:game_app/ui/play/evidence.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'puzzle_support.dart';
import 'support.dart';

const ids = [
  'pz_lock_code',
  'pz_timeline',
  'pz_alibi',
  'pz_compare',
  'pz_accusation',
];

/// What a screen reader meets, in order: label and tooltip of each node.
List<String> read(WidgetTester tester) => [
  for (final node in tester.semantics.simulatedAccessibilityTraversal())
    [node.label, node.tooltip, node.value, node.hint]
        .where((s) => s.isNotEmpty)
        .join(' ')
        .replaceAll(RegExp('[\u2066\u2069]'), ''),
];

Future<Game> opened(
  WidgetTester tester,
  String puzzle, {
  double width = 420,
  double height = 2400,
  double textScale = 1,
}) async {
  setScreen(tester, width, height: height, textScale: textScale);
  reduceMotion(tester);
  final game = Game();
  await openPuzzleOf(tester, game, atPuzzleId(game.bundle, puzzle));
  return game;
}

int actions(Game game) => game.session.state.game!.state.actionCount;

Future<void> back(WidgetTester tester) async {
  await tester.binding.handlePopRoute();
  await tester.pumpAndSettle();
}

void main() {
  setUpAll(loadFonts);

  group('code answers reach the engine as typed', () {
    // solution, normalize, typed, shown in the field, right, number pad
    const cases = [
      ('1297', true, '1297', '۱۲۹۷', true, true),
      ('1297', true, '۱۲۹۷', '۱۲۹۷', true, true),
      ('1297', true, '12 97', '۱۲ ۹۷', false, true),
      ('1297', true, 'a1297', 'a۱۲۹۷', false, true),
      ('12 97', true, '12 97', '۱۲ ۹۷', true, false),
      ('12 97', true, '۱۲ ۹۷', '۱۲ ۹۷', true, false),
      ('12 97', true, '12\n97', '۱۲\n۹۷', true, false),
      ('12 97', true, '1297', '۱۲۹۷', false, false),
      ('Rose 12', true, 'rose ۱۲', 'rose ۱۲', true, false),
      ('۱۲۹۷', false, '۱۲۹۷', '۱۲۹۷', true, false),
      ('۱۲۹۷', false, '1297', '1297', false, false),
      ('1297', false, '1297', '1297', true, false),
      ('1297', false, '۱۲۹۷', '۱۲۹۷', false, false),
    ];
    for (final (solution, normalize, typed, shown, right, pad) in cases) {
      testWidgets('$solution, normalize $normalize: "$typed"', (tester) async {
        setScreen(tester, 360);
        reduceMotion(tester);
        final game = Game(
          bundle: tinyCase(solutions: [solution], normalizeDigits: normalize),
        );
        await openPuzzleOf(
          tester,
          game,
          playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
        );
        await tester.enterText(find.byType(TextField), typed);
        await tester.pumpAndSettle();
        final field = tester.widget<TextField>(find.byType(TextField));
        expect(field.controller!.text, shown);
        expect(
          field.keyboardType,
          pad ? TextInputType.number : TextInputType.text,
        );
        await tapAndSettle(tester, submitButton);
        final action = game.session.state.game!.history.last.action;
        expect((action! as SubmitCode).text, shown);
        expect(find.text(Strings.solved), findsNWidgets(right ? 1 : 0));
        expect(find.text(Strings.wrongAnswer), findsNWidgets(right ? 0 : 1));
      });
    }

    testWidgets('groups of digits keep their order in the field', (
      tester,
    ) async {
      setScreen(tester, 360);
      final game = Game(bundle: tinyCase(solutions: ['12 97']));
      await openPuzzleOf(
        tester,
        game,
        playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
      );
      TextDirection direction() =>
          tester.widget<TextField>(find.byType(TextField)).textDirection!;
      await tester.enterText(find.byType(TextField), '12 97');
      await tester.pump();
      expect(direction(), TextDirection.ltr);
      await tester.enterText(find.byType(TextField), 'گل 12');
      await tester.pump();
      expect(direction(), TextDirection.rtl);
    });

    testWidgets('over 256 code points is said, not cut', (tester) async {
      setScreen(tester, 320, textScale: 2);
      final game = Game();
      await openPuzzleOf(tester, game, atPuzzleId(game.bundle, ids.first));
      FilledButton submit() => tester.widget<FilledButton>(submitButton);
      expect(submit().onPressed, isNull);
      await tester.enterText(find.byType(TextField), '1' * 256);
      await tester.pumpAndSettle();
      expect(find.text(Strings.codeTooLong), findsNothing);
      expect(submit().onPressed, isNotNull);
      // Two UTF-16 units each, one code point.
      final long = '\u{1F600}' * 257;
      await tester.enterText(find.byType(TextField), long);
      await tester.pumpAndSettle();
      final field = tester.widget<TextField>(find.byType(TextField));
      expect(field.controller!.text, long);
      expect(find.text(Strings.codeTooLong), findsOneWidget);
      expect(submit().onPressed, isNull);
      expect(tester.takeException(), isNull);
    });
  });

  group('restored in the middle of each puzzle', () {
    for (final id in ids) {
      testWidgets(id, (tester) async {
        setScreen(tester, 420, height: 2400);
        reduceMotion(tester);
        final game = Game();
        var saved = atPuzzleId(game.bundle, id);
        // One hint was taken before the app was closed.
        final turn = saved.apply(const RequestHint());
        if (turn.result.rejection == null) saved = turn.playthrough;
        final shown = saved.state.hintsUsed[id]!;
        await openPuzzleOf(tester, game, saved);
        final puzzle = currentPuzzle(game);
        for (var i = 0; i < puzzle.hints.length; i++) {
          expect(
            find.text(game.text(puzzle.hints[i])),
            findsNWidgets(i < shown ? 1 : 0),
          );
        }
        expect(
          find.text(Strings.hintCount(shown, puzzle.hints.length)),
          findsOneWidget,
        );
        await solvePuzzle(tester, game);
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('hints', () {
    testWidgets('one at a time; the last asks first; nothing left after', (
      tester,
    ) async {
      final game = await opened(tester, 'pz_alibi');
      final hints = currentPuzzle(game).hints;
      await tapAndSettle(tester, find.text(Strings.showHint(1, 3)));
      expect(find.text(game.text(hints[0])), findsOneWidget);
      expect(find.text(game.text(hints[1])), findsNothing);
      await tapAndSettle(tester, find.text(Strings.showHint(2, 3)));
      await tapAndSettle(tester, find.text(Strings.showHint(3, 3)));
      expect(find.text(Strings.lastHintQuestion), findsOneWidget);
      await tapAndSettle(tester, find.text(Strings.cancel));
      expect(find.text(game.text(hints[2])), findsNothing);
      await tapAndSettle(tester, find.text(Strings.showHint(3, 3)));
      await tapAndSettle(tester, find.text(Strings.showLastHint));
      expect(find.text(game.text(hints[2])), findsOneWidget);
      final button = tester.widget<OutlinedButton>(
        find.widgetWithText(OutlinedButton, Strings.allHintsShown),
      );
      expect(button.onPressed, isNull);

      // Still there after a restart.
      await game.session.saved;
      await game.openCase(tester);
      await tapAndSettle(tester, find.text(Strings.openPuzzle));
      for (final hint in hints) {
        expect(find.text(game.text(hint)), findsOneWidget);
      }
    });

    testWidgets('a double tap takes one', (tester) async {
      final game = await opened(tester, 'pz_alibi');
      final before = actions(game);
      final button = find.text(Strings.showHint(1, 3));
      await tester.ensureVisible(button);
      await tester.pumpAndSettle();
      await tester.tap(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(actions(game), before + 1);
    });
  });

  testWidgets('a double tap submits once; a report is asked about once', (
    tester,
  ) async {
    var game = await opened(tester, 'pz_compare');
    await enterAnswer(tester, game, currentPuzzle(game), right: false);
    var before = actions(game);
    await tester.ensureVisible(submitButton);
    await tester.tap(submitButton);
    await tester.tap(submitButton);
    await tester.pumpAndSettle();
    expect(actions(game), before + 1);

    await tester.pumpWidget(const SizedBox());
    game = await opened(tester, 'pz_accusation');
    await enterAnswer(tester, game, currentPuzzle(game), right: true);
    before = actions(game);
    await tester.ensureVisible(submitButton);
    await tester.tap(submitButton);
    await tester.tap(submitButton, warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    await tester.tap(find.text(Strings.fileReport));
    await tester.tap(find.text(Strings.fileReport), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(actions(game), before + 1);
    expect(puzzleScreenFinder, findsOneWidget);
  });

  testWidgets('a draft stays: evidence, leaving, rotation', (tester) async {
    final game = await opened(tester, 'pz_timeline');
    final puzzle = currentPuzzle(game) as OrderPuzzle;
    final second = game.text(puzzle.items[1].labelKey);
    await tapAndSettle(tester, find.byTooltip(Strings.moveItemUp(second)));
    final moved = Strings.movedTo(second, 1);
    expect(find.text(moved), findsOneWidget);
    double top(String text) => tester.getTopLeft(find.text(text)).dy;
    final first = game.text(puzzle.items[0].labelKey);
    expect(top(second), lessThan(top(first)));

    await tapAndSettle(tester, find.text(Strings.seeEvidence));
    await tapAndSettle(tester, find.byType(EvidenceCard).first);
    await back(tester);
    await back(tester);
    expect(top(second), lessThan(top(first)));

    await back(tester);
    expect(puzzleScreenFinder, findsNothing);
    await tapAndSettle(tester, find.text(Strings.openPuzzle));
    expect(top(second), lessThan(top(first)));

    tester.view.physicalSize = const Size(800, 420);
    await tester.pumpAndSettle();
    expect(top(second), lessThan(top(first)));
    expect(tester.takeException(), isNull);
  });

  testWidgets('a typed code stays while the player looks around', (
    tester,
  ) async {
    await opened(tester, 'pz_lock_code');
    await tester.enterText(find.byType(TextField), '12');
    await back(tester);
    await tapAndSettle(tester, find.text(Strings.openPuzzle));
    expect(find.text('۱۲'), findsOneWidget);
  });

  testWidgets('dragging the handle moves an item', (tester) async {
    final game = await opened(tester, 'pz_timeline');
    final items = (currentPuzzle(game) as OrderPuzzle).items;
    final first = game.text(items[0].labelKey);
    final second = game.text(items[1].labelKey);
    final drag = await tester.startGesture(
      tester.getCenter(find.byIcon(Icons.drag_handle).first),
    );
    await tester.pump(const Duration(milliseconds: 100));
    for (var i = 0; i < 10; i++) {
      await drag.moveBy(const Offset(0, 14));
      await tester.pump(const Duration(milliseconds: 50));
    }
    await drag.up();
    await tester.pumpAndSettle();
    expect(
      tester.getTopLeft(find.text(second)).dy,
      lessThan(tester.getTopLeft(find.text(first)).dy),
    );
  });

  group('nothing is given away', () {
    testWidgets('the order starts as authored, not solved', (tester) async {
      final game = await opened(tester, 'pz_timeline');
      final puzzle = currentPuzzle(game) as OrderPuzzle;
      final authored = [for (final item in puzzle.items) item.id];
      expect(authored, isNot(puzzle.solution));
      final tops = [
        for (final item in puzzle.items)
          tester.getTopLeft(find.text(game.text(item.labelKey))).dy,
      ];
      expect(tops, [...tops]..sort());
    });

    testWidgets('no hint, unseen evidence or future person on screen or '
        'spoken', (tester) async {
      final semantics = tester.ensureSemantics();
      for (final id in ids) {
        final game = await opened(tester, id);
        final state = game.session.state.game!.state;
        final spoken = [...read(tester), ...textsOnScreen(tester)].join('\n');
        final scenario = game.bundle.scenario;
        for (final puzzle in scenario.puzzles.values) {
          for (final hint in puzzle.hints) {
            expect(spoken, isNot(contains(game.text(hint))));
          }
        }
        for (final evidence in scenario.evidence.values) {
          if (!state.evidence.contains(evidence.id)) {
            expect(spoken, isNot(contains(game.text(evidence.titleKey))));
          }
        }
        for (final internal in [...scenario.evidence.keys, 'rg_', 'it_']) {
          expect(spoken, isNot(contains(internal)));
        }
        await tester.pumpWidget(const SizedBox());
      }
      semantics.dispose();
    });

    testWidgets('a wrong report says only that it was filed', (tester) async {
      final game = await opened(tester, 'pz_accusation');
      await enterAnswer(
        tester,
        game,
        currentPuzzle(game),
        right: false,
        correct: {},
      );
      await tapAndSettle(tester, submitButton);
      await tapAndSettle(tester, find.text(Strings.fileReport));
      expect(textsOnScreen(tester).toSet(), {
        Strings.puzzleTitle,
        Strings.reportFiled,
        Strings.backToChat,
      });
    });

    testWidgets('the notebook holds only what has come out', (tester) async {
      setScreen(tester, 360, height: 2400);
      final game = Game();
      final saved = atPuzzleId(game.bundle, 'pz_lock_code');
      await game.save(saved);
      await game.openCase(tester);
      await tapAndSettle(tester, find.text(Strings.navNotebook));
      expect(find.byType(NotebookEntry), findsNWidgets(3));
      expect(find.text(Strings.noConclusions), findsOneWidget);
      await tapAndSettle(tester, find.text(Strings.tabTimeline));
      expect(find.text(Strings.noTimelineTitle), findsOneWidget);
      await tapAndSettle(tester, find.text(Strings.tabPeople));
      final scenario = game.bundle.scenario;
      // Met: those who have written or called. Laleh is only talked about.
      for (final id in ['taraneh', 'sina', 'norouzi', 'kiumars']) {
        expect(find.text(game.bundle.characterName(id)), findsOneWidget);
        expect(
          find.text(game.text(scenario.characters[id]!.bioKey)),
          findsOneWidget,
        );
      }
      expect(find.text(game.bundle.characterName('laleh')), findsNothing);
    });
  });

  testWidgets('the notebook later: ordered timeline and conclusions apart '
      'from clues', (tester) async {
    setScreen(tester, 420, height: 4000);
    final game = Game();
    final saved = atPuzzleId(game.bundle, 'pz_accusation');
    await game.save(saved);
    await game.openCase(tester);
    await tapAndSettle(tester, find.text(Strings.navNotebook));
    final entries = tester
        .widgetList<NotebookEntry>(find.byType(NotebookEntry))
        .toList();
    final clues = entries.where((e) => e.isClue);
    expect(clues.length, saved.state.evidence.length);
    // The contradiction and the two photos, not the lock or the order.
    final alibi =
        game.bundle.scenario.puzzles['pz_alibi']! as ContradictionPuzzle;
    expect(
      [for (final e in entries.where((e) => !e.isClue)) e.text],
      [
        Strings.doesNotFit(
          game.text(game.bundle.scenario.evidence[alibi.solution]!.titleKey),
          game.text(alibi.statementKey),
        ),
        game.text('pz.compare.rg_border'),
      ],
    );
    await tapAndSettle(tester, find.text(Strings.tabTimeline));
    final revealed =
        game.bundle.scenario.timeline.values
            .where((e) => saved.state.timeline.contains(e.id))
            .toList()
          ..sort((a, b) => a.order.compareTo(b.order));
    expect(
      tester
          .widgetList<TimelineItem>(find.byType(TimelineItem))
          .map((t) => t.title),
      [for (final entry in revealed) game.text(entry.textKey)],
    );
  });

  testWidgets('evidence: newest marked and first, each opens with its text', (
    tester,
  ) async {
    setScreen(tester, 360, height: 2400);
    final game = Game();
    final saved = atPuzzleId(game.bundle, 'pz_accusation');
    await game.save(saved);
    await game.openCase(tester);
    await tapAndSettle(tester, find.text(Strings.navEvidence));
    final cards = tester
        .widgetList<EvidenceCard>(find.byType(EvidenceCard))
        .toList();
    expect(cards.length, saved.state.evidence.length);
    expect(cards.first.badge, Strings.newEvidence);
    expect(cards.skip(1).every((c) => c.badge == null), isTrue);
    for (final (i, id) in saved.state.evidence.reversed.indexed) {
      final evidence = game.bundle.scenario.evidence[id]!;
      expect(cards[i].title, game.text(evidence.titleKey));
      await tapAndSettle(tester, find.byType(EvidenceCard).at(i));
      for (final line in game.text(evidence.bodyKey).split('\n')) {
        expect(find.text(isolateDigitRuns(line)), findsOneWidget);
      }
      if (evidence.asset case final asset?) {
        expect(
          find.text(isolateDigitRuns(game.bundle.media(asset).alt)),
          findsOneWidget,
        );
      }
      expect(tester.takeException(), isNull);
      await back(tester);
    }
  });

  testWidgets('a bundled picture opens and zooms', (tester) async {
    setScreen(tester, 360);
    await tester.pumpWidget(
      const GameApp(
        home: Scaffold(
          body: EvidencePicture(
            media: CaseMedia(alt: 'شرح', kind: 'image', assetKey: 'none.png'),
            title: 'عکس',
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tapAndSettle(tester, find.text(Strings.enlarge));
    final viewer = tester.widget<InteractiveViewer>(
      find.byType(InteractiveViewer),
    );
    double scale() =>
        viewer.transformationController!.value.getMaxScaleOnAxis();
    await tester.tap(find.byTooltip(Strings.zoomIn));
    expect(scale(), 2);
    await tester.tap(find.byTooltip(Strings.zoomOut));
    expect(scale(), 1);

    final centre = tester.getCenter(find.byType(InteractiveViewer));
    final one = await tester.startGesture(centre - const Offset(30, 0));
    final two = await tester.startGesture(centre + const Offset(30, 0));
    await one.moveBy(const Offset(-60, 0));
    await two.moveBy(const Offset(60, 0));
    await one.up();
    await two.up();
    await tester.pumpAndSettle();
    expect(scale(), greaterThan(1.5));
  });

  group('the action limit', () {
    testWidgets('said at the last action and after a restart; nothing is '
        'lost', (tester) async {
      setScreen(tester, 360, height: 900);
      reduceMotion(tester);
      final game = Game();
      await openPuzzleOf(
        tester,
        game,
        fillHistory(Playthrough.start(game.bundle.engine), maxHistorySteps - 1),
      );
      await tester.enterText(find.byType(TextField), '0000');
      await tester.pumpAndSettle();
      expect(find.text(Strings.historyFullTitle), findsNothing);
      await tapAndSettle(tester, submitButton);
      expect(game.session.state, isA<SessionHistoryFull>());
      // The dialog, over the notice of the screen.
      expect(find.byType(AlertDialog), findsOneWidget);
      expect(find.text(Strings.historyFullTitle), findsNWidgets(2));
      expect(find.text(Strings.historyFullMessage), findsNWidgets(2));
      await tapAndSettle(tester, find.text(Strings.keepReading));
      expect(puzzleScreenFinder, findsNothing);

      Future<void> readable() async {
        expect(find.text(Strings.historyFullTitle), findsOneWidget);
        expect(find.text(Strings.openPuzzle), findsNothing);
        await game.openThread(tester, game.session.threads.first.id);
        expect(find.byType(MessageBubble), findsWidgets);
        expect(find.text(Strings.historyFullTitle), findsOneWidget);
        expect(actions(game), maxHistorySteps);
      }

      await readable();
      await game.session.saved;
      final save = game.files.saved[game.path('save.json')];
      await game.openCase(tester);
      expect(game.session.state, isA<SessionHistoryFull>());
      await readable();
      expect(game.files.saved[game.path('save.json')], save);
      expect(game.files.saved.keys.where((k) => k.contains('kept')), isEmpty);
    });

    testWidgets('a hint can be the last action too', (tester) async {
      setScreen(tester, 320, textScale: 2, height: 640);
      reduceMotion(tester);
      final game = Game();
      await openPuzzleOf(
        tester,
        game,
        fillHistory(Playthrough.start(game.bundle.engine), maxHistorySteps - 1),
      );
      final used = game.session.state.game!.state.hintsUsed;
      final next = (used.values.firstOrNull ?? 0) + 1;
      await tapAndSettle(tester, find.text(Strings.showHint(next, 3)));
      expect(find.byType(AlertDialog), findsOneWidget);
      expect(tester.takeException(), isNull);
      // Only the player starts over.
      await tapAndSettle(tester, find.text(Strings.startOver).last);
      await tapAndSettle(tester, find.text(Strings.startOver).last);
      expect(game.session.state, isA<SessionPlaying>());
      expect(game.files.saved.keys, contains(game.path('save.kept-1.json')));
    });
  });

  group('accessibility', () {
    testWidgets('the order of a puzzle as it is read', (tester) async {
      final semantics = tester.ensureSemantics();
      final game = await opened(tester, 'pz_alibi');
      final puzzle = currentPuzzle(game) as ContradictionPuzzle;
      final spoken = read(tester);
      final expected = [
        Strings.seeEvidence,
        game.text(puzzle.statementKey),
        game.text(puzzle.promptKey),
        for (final id in game.bundle.engine.availableEvidence(
          game.session.state.game!.state,
        ))
          game.text(game.bundle.scenario.evidence[id]!.titleKey),
        Strings.submit,
        Strings.showHint(1, 3),
      ];
      var at = 0;
      for (final text in expected) {
        final found = spoken.indexWhere((s) => s.contains(text), at);
        expect(found, isNonNegative, reason: '$text in $spoken');
        at = found + 1;
      }
      semantics.dispose();
    });

    testWidgets('a screen reader can order with the named actions', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      final game = await opened(tester, 'pz_timeline');
      final items = (currentPuzzle(game) as OrderPuzzle).items;
      final labels = [for (final i in items) game.text(i.labelKey)];
      expect(
        read(tester),
        containsAllInOrder([
          contains(labels[0]),
          contains(Strings.moveItemDown(labels[0])),
          contains(labels[1]),
          contains(Strings.moveItemUp(labels[1])),
        ]),
      );
      final actionNames = [
        for (final node in tester.semantics.simulatedAccessibilityTraversal())
          for (final id
              in node.getSemanticsData().customSemanticsActionIds ?? [])
            CustomSemanticsAction.getAction(id)!.label,
      ];
      expect(actionNames, contains(Strings.moveUp));
      expect(actionNames, everyElement(isNot(matches('[A-Za-z]'))));
      semantics.dispose();
    });

    for (final id in ids) {
      testWidgets('$id: 320 dp at 200%, 48 dp targets', (tester) async {
        final semantics = tester.ensureSemantics();
        final game = await opened(
          tester,
          id,
          width: 320,
          height: 640,
          textScale: 2,
        );
        final puzzle = currentPuzzle(game);
        await takeAllHints(tester, puzzle);
        await enterAnswer(tester, game, puzzle, right: false);
        if (puzzle is! AccusationPuzzle) {
          await tapAndSettle(tester, submitButton);
        }
        expect(tester.takeException(), isNull);
        tester.view.physicalSize = const Size(320, 6000);
        await tester.pumpAndSettle();
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        tester.view.physicalSize = const Size(320, 640);
        await tester.pumpAndSettle();
        await enterAnswer(tester, game, puzzle, right: true);
        await tapAndSettle(tester, submitButton);
        if (puzzle is AccusationPuzzle) {
          await tapAndSettle(tester, find.text(Strings.fileReport));
        }
        expect(find.text(Strings.backToChat), findsOneWidget);
        expect(tester.takeException(), isNull);
        semantics.dispose();
      });
    }

    testWidgets('evidence and notebook at 320 dp and 200%', (tester) async {
      final semantics = tester.ensureSemantics();
      setScreen(tester, 320, textScale: 2, height: 640);
      reduceMotion(tester);
      final game = Game();
      await game.save(atPuzzleId(game.bundle, 'pz_accusation'));
      await game.openCase(tester);
      Future<void> meets() async {
        expect(tester.takeException(), isNull);
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }

      await tapAndSettle(tester, find.text(Strings.navEvidence));
      await meets();
      for (var i = 0; i < 3; i++) {
        await tapAndSettle(tester, find.byType(EvidenceCard).at(i));
        await meets();
        await back(tester);
      }
      await tapAndSettle(tester, find.text(Strings.navNotebook));
      await meets();
      for (final tab in [Strings.tabTimeline, Strings.tabPeople]) {
        await tapAndSettle(tester, find.text(tab));
        await meets();
      }
      semantics.dispose();
    });
  });

  testWidgets('a chat of 600 long lines is built lazily, right at both ends', (
    tester,
  ) async {
    setScreen(tester, 320, height: 640);
    String line(int i) =>
        'خط $i: ${'متنی بلند و پشت سر هم with Latin ' * (i % 7)}';
    final game = Game(bundle: tinyCase(lines: 600, line: line));
    await game.save(playUntil(Playthrough.start(game.bundle.engine), atPuzzle));
    await game.openCase(tester);
    await game.openThread(tester, 'th');
    int built() =>
        find.byType(MessageBubble, skipOffstage: false).evaluate().length;
    expect(find.text(line(599)).hitTestable(), findsOneWidget);
    expect(built(), lessThan(40));
    final position = tester
        .state<ScrollableState>(
          find.descendant(
            of: find.byKey(const Key('chat-lines')),
            matching: find.byType(Scrollable),
          ),
        )
        .position;
    // The far end of a lazy list is an estimate until it is reached.
    for (var i = 0; i < 2000 && find.text(line(0)).evaluate().isEmpty; i++) {
      position.jumpTo(position.pixels - 2000);
      await tester.pump();
      expect(built(), lessThan(60));
    }
    position.jumpTo(position.minScrollExtent);
    await tester.pumpAndSettle();
    expect(find.text(line(0)), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
