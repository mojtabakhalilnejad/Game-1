import 'dart:async';
import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/play/intro_screen.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

/// Case 1 played to its ending, everything right.
Playthrough fullGame(CaseBundle bundle) => playUntil(
  Playthrough.start(bundle.engine),
  (g) => bundle.scenario.nodes[g.state.nodeId] is EndingNode,
);

/// The score jobs of the worker, counted and, if [held], not answered before
/// [release].
class ScoreWorker {
  ScoreWorker({this.held = false});

  final bool held;
  int jobs = 0;
  final _gate = Completer<void>();

  void release() => _gate.complete();

  Future<R> call<R>(R Function() job) async {
    if (R != ScoreResult) return job();
    jobs++;
    if (held) await _gate.future;
    return job();
  }
}

Scored scored(Playthrough game) => scoreOf(game) as Scored;

Future<void> shown(WidgetTester tester, String text) async {
  await tester.scrollUntilVisible(
    find.text(text),
    200,
    scrollable: find.byType(Scrollable).first,
  );
  await tester.pumpAndSettle();
}

/// The total and every section's points and lines.
void expectCard(Game game, Scored score) {
  expect(find.text(Strings.reportCard), findsOneWidget);
  expect(find.text(Strings.outOf(score.total, 100)), findsOneWidget);
  for (final section in score.sections) {
    expect(find.text(game.text(section.titleKey)), findsOneWidget);
    for (final criterion in section.criteria) {
      for (final key in [?criterion.metKey, ?criterion.missedKey]) {
        final said = criterion.met ? criterion.metKey : criterion.missedKey;
        expect(
          find.text(game.text(key)),
          key == said ? findsOneWidget : findsNothing,
          reason: key,
        );
      }
    }
  }
}

void main() {
  setUpAll(loadFonts);

  test('the real worker scores a very long game', () async {
    final root = tempDirectory();
    addTearDown(() => root.deleteSync(recursive: true));
    final bundle = caseBundle();
    final long = playUntil(
      fillHistory(Playthrough.start(bundle.engine), 9000),
      (g) => bundle.scenario.nodes[g.state.nodeId] is EndingNode,
    );
    final saves = SaveFiles(root.path);
    await saves.save(bundle.scenario, long);
    final session = GameSession(bundle, saves);
    addTearDown(session.dispose);
    await session.open();

    final game = session.state.game!;
    final report = session.report(game);
    // Not on this isolate: the call returns before there is a score.
    expect(report.value, isNull);
    expect(session.report(game), same(report));
    final done = Completer<void>();
    report.addListener(done.complete);
    await done.future;
    final score = report.value!.score! as Scored;
    expect(score.total, scored(long).total);
  });

  group('the report card', () {
    Future<Game> open(
      WidgetTester tester,
      Playthrough Function(CaseBundle) play, {
      ScoreWorker? worker,
      double width = 420,
      double height = 3000,
      double textScale = 1,
    }) async {
      setScreen(tester, width, height: height, textScale: textScale);
      reduceMotion(tester);
      final game = Game(worker: (worker ?? ScoreWorker()).call);
      await game.save(play(game.bundle));
      await game.openCase(tester);
      return game;
    }

    testWidgets('a full game, the same after the app is closed', (
      tester,
    ) async {
      final game = await open(tester, fullGame);
      final score = scored(game.session.state.game!);
      // One hint at each of the five puzzles.
      expect(score.total, 90);
      expectCard(game, score);
      expect(find.text('۹۰ از ۱۰۰'), findsOneWidget);
      expect(find.text('راهنمایی‌های گرفته‌شده: ۵'), findsOneWidget);
      expect(find.text('۱۰ نمره کم شد'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await game.openCase(tester);
      expectCard(game, score);
    });

    testWidgets('a partial game: what was missed is said', (tester) async {
      final game = await open(tester, partialGame);
      final score = scored(game.session.state.game!);
      expect(score.total, inExclusiveRange(0, 100));
      expectCard(game, score);
      // Met and missed differ by shape, not only by colour.
      expect(find.byIcon(Icons.check_circle), findsWidgets);
      expect(find.byIcon(Icons.highlight_off), findsWidgets);
    });

    testWidgets('a game begun on an older version says why it has none', (
      tester,
    ) async {
      setScreen(tester, 360, height: 2000);
      final old = Game();
      await old.save(fullGame(old.bundle));
      final game = Game(files: old.files, bundle: caseBundle(newerCaseJson()));
      await game.openCase(tester);
      expect(find.text(Strings.reportOldVersion), findsOneWidget);
      expect(find.text(Strings.reportCard), findsNothing);
      expect(find.text(Strings.reviewCase), findsOneWidget);
    });

    testWidgets('a case without a score shows nothing of it', (tester) async {
      setScreen(tester, 360, height: 2000);
      final bundle = caseBundle(unscoredCaseJson());
      final worker = ScoreWorker();
      final game = Game(bundle: bundle, worker: worker.call);
      await game.save(fullGame(bundle));
      await game.openCase(tester);
      expect(find.text(Strings.reviewCase), findsOneWidget);
      expect(find.text(Strings.reportCard), findsNothing);
      expect(find.text(Strings.reportPreparing), findsNothing);
      expect(worker.jobs, 0);
    });

    testWidgets('worked out once, with a note meanwhile', (tester) async {
      final worker = ScoreWorker(held: true);
      final game = await open(tester, fullGame, worker: worker);
      expect(find.text(Strings.reportPreparing), findsOneWidget);
      expect(find.text(Strings.reportCard), findsNothing);
      // The ending works meanwhile.
      expect(find.text(Strings.returnHome), findsOneWidget);
      worker.release();
      await tester.pumpAndSettle();
      expect(find.text(Strings.reportCard), findsOneWidget);

      await tester.tap(find.text(Strings.navNotebook));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.navMessages));
      await tester.pumpAndSettle();
      await shown(tester, Strings.returnHome);
      await tester.tap(find.text(Strings.returnHome));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.openCase));
      await tester.pumpAndSettle();
      expect(find.text(Strings.reportCard), findsOneWidget);
      expect(worker.jobs, 1);
      expect(game.session.state.game!.history, isNotEmpty);
    });

    testWidgets('looking again changes nothing', (tester) async {
      final game = await open(tester, fullGame, width: 320, height: 640);
      final saves = {...game.files.saved};
      final history = '${game.session.state.game!.history}';
      // The order of the buttons.
      await shown(tester, Strings.returnHome);
      double top(String label) => tester.getTopLeft(find.text(label)).dy;
      expect(top(Strings.reviewCase), lessThan(top(Strings.startOver)));
      expect(top(Strings.startOver), lessThan(top(Strings.returnHome)));
      await tester.tap(find.text(Strings.reviewCase));
      await tester.pumpAndSettle();
      expect(find.text(Strings.newEvidence), findsOneWidget);
      // Back to the ending.
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.text(Strings.caseEnded), findsWidgets);
      expect('${game.session.state.game!.history}', history);
      expect(game.files.saved, saves);
    });

    testWidgets('read aloud: the total a header, one node a section', (
      tester,
    ) async {
      final semantics = tester.ensureSemantics();
      final game = await open(tester, partialGame);
      final score = scored(game.session.state.game!);
      expect(
        tester.getSemantics(find.text(Strings.outOf(score.total, 100))),
        matchesSemantics(
          label: Strings.outOf(score.total, 100),
          isHeader: true,
          textDirection: TextDirection.rtl,
        ),
      );
      for (final section in score.sections) {
        final title = game.text(section.titleKey);
        final node = tester.getSemantics(find.text(title));
        final said = node.label.split('\n');
        expect(
          said.first,
          '$title، ${Strings.outOf(section.points, section.max)}',
        );
        final lines = [
          for (final c in section.criteria)
            if (c.met ? c.metKey : c.missedKey case final key?)
              '${c.met ? Strings.criterionMet : Strings.criterionMissed}: '
                  '${game.text(key)}',
        ];
        expect(node.label, [said.first, ...lines].join('\n'));
      }
      semantics.dispose();
    });

    testWidgets('at 320 dp with 130% text nothing is cut', (tester) async {
      await open(tester, partialGame, width: 320, height: 560, textScale: 1.3);
      await shown(tester, Strings.returnHome);
      expect(tester.takeException(), isNull);
      for (final label in [
        Strings.reviewCase,
        Strings.startOver,
        Strings.returnHome,
      ]) {
        final button = find.ancestor(
          of: find.text(label),
          matching: find.byWidgetPredicate((w) => w is ButtonStyleButton),
        );
        expect(tester.getSize(button).height, greaterThanOrEqualTo(48));
      }
    });
  });

  group('the introduction', () {
    final intro = find.byType(IntroScreen);

    Future<Game> home(
      WidgetTester tester, {
      CaseBundle? bundle,
      double textScale = 1,
    }) async {
      setScreen(tester, 320, height: 480, textScale: textScale);
      reduceMotion(tester);
      final game = Game(bundle: bundle);
      await game.start(tester);
      return game;
    }

    Future<void> tap(WidgetTester tester, String label) async {
      await tester.ensureVisible(find.text(label));
      await tester.pumpAndSettle();
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
    }

    Future<void> back(WidgetTester tester) async {
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
    }

    testWidgets('three pages before a new case, and back one at a time', (
      tester,
    ) async {
      final game = await home(tester, textScale: 1.3);
      await tap(tester, Strings.startCase);
      expect(find.text(Strings.introFirstTitle), findsOneWidget);
      await tap(tester, Strings.introNext);
      expect(find.text(Strings.introWrongAnswers), findsOneWidget);
      await tap(tester, Strings.introNext);
      for (final section in game.bundle.scenario.scoring!.sections) {
        expect(find.text(game.text(section.titleKey)), findsOneWidget);
        final points = section.criteria.fold(0, (sum, c) => sum + c.points);
        expect(find.text(Strings.points(points)), findsWidgets);
      }
      expect(tester.takeException(), isNull);
      expect(find.text(Strings.introSkip), findsNothing);
      for (final label in [Strings.introStart]) {
        expect(find.text(label).hitTestable(), findsOneWidget);
        final button = find.ancestor(
          of: find.text(label),
          matching: find.byWidgetPredicate((w) => w is ButtonStyleButton),
        );
        expect(tester.getSize(button).height, greaterThanOrEqualTo(48));
      }

      await back(tester);
      expect(find.text(Strings.introSecondTitle), findsOneWidget);
      await back(tester);
      expect(find.text(Strings.introFirstTitle), findsOneWidget);
      await back(tester);
      expect(intro, findsNothing);
      expect(caseScreen, findsNothing);

      // Nothing was done, so it comes again; the last button starts the case.
      await tap(tester, Strings.startCase);
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introStart);
      expect(caseScreen, findsOneWidget);
      await back(tester);
      expect(intro, findsNothing);
      expect(find.text(game.title), findsOneWidget);
    });

    testWidgets('skipped into the case; read again from it, and closed', (
      tester,
    ) async {
      final game = await home(tester);
      await tap(tester, Strings.startCase);
      await tap(tester, Strings.introSkip);
      expect(caseScreen, findsOneWidget);
      final history = '${game.session.state.game!.history}';

      await tester.tap(find.byTooltip(Strings.help));
      await tester.pumpAndSettle();
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introNext);
      expect(find.text(Strings.introStart), findsNothing);
      await tap(tester, Strings.close);
      expect(intro, findsNothing);
      expect(caseScreen, findsOneWidget);
      expect('${game.session.state.game!.history}', history);
    });

    testWidgets('the help on the home screen closes back to it', (
      tester,
    ) async {
      await home(tester);
      await tap(tester, Strings.help);
      expect(find.text(Strings.introSkip), findsNothing);
      await tap(tester, Strings.close);
      expect(intro, findsNothing);
      expect(caseScreen, findsNothing);
      expect(find.text(Strings.startCase), findsOneWidget);
    });

    testWidgets('not shown for a begun case', (tester) async {
      setScreen(tester, 360);
      final game = Game();
      await game.save(
        playUntil(Playthrough.start(game.bundle.engine), atPuzzle),
      );
      await game.start(tester);
      await tap(tester, Strings.continueCase);
      expect(intro, findsNothing);
      expect(caseScreen, findsOneWidget);
    });

    testWidgets('a case without a score says nothing about marks', (
      tester,
    ) async {
      await home(tester, bundle: caseBundle(unscoredCaseJson()));
      await tap(tester, Strings.startCase);
      await tap(tester, Strings.introNext);
      expect(find.text(Strings.introHints), findsOneWidget);
      expect(find.text(Strings.introHintsFree), findsNothing);
      expect(find.text(Strings.introWrongAnswers), findsNothing);
      expect(find.text(Strings.introNext), findsNothing);
      expect(find.text(Strings.introStart), findsOneWidget);
    });

    // Two inputs before the next frame: no pump between them.
    Future<void> tapAtOnce(
      WidgetTester tester,
      String first, [
      String? second,
    ]) async {
      await tester.tap(find.text(first));
      await tester.tap(find.text(second ?? first), warnIfMissed: false);
      await tester.pumpAndSettle();
    }

    Future<void> backAtOnce(WidgetTester tester) async {
      await tester.binding.handlePopRoute();
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
    }

    void onPage(WidgetTester tester, int page, {int of = 3}) {
      expect(tester.takeException(), isNull);
      expect(find.text(Strings.introPage(page, of)), findsOneWidget);
    }

    Future<Game> intro1(WidgetTester tester, {CaseBundle? bundle}) async {
      final game = await home(tester, bundle: bundle);
      await tap(tester, Strings.startCase);
      return game;
    }

    testWidgets('next tapped twice turns one page', (tester) async {
      await intro1(tester);
      await tapAtOnce(tester, Strings.introNext);
      onPage(tester, 2);
      await tapAtOnce(tester, Strings.introNext);
      onPage(tester, 3);
    });

    testWidgets('next tapped twice in the two-page version', (tester) async {
      await intro1(tester, bundle: caseBundle(unscoredCaseJson()));
      await tapAtOnce(tester, Strings.introNext);
      onPage(tester, 2, of: 2);
    });

    testWidgets('back pressed twice goes back one page', (tester) async {
      await intro1(tester);
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introNext);
      await backAtOnce(tester);
      onPage(tester, 2);
      await backAtOnce(tester);
      onPage(tester, 1);
    });

    testWidgets('next and back at once: the first one counts', (tester) async {
      await intro1(tester);
      await tap(tester, Strings.introNext);
      await tester.tap(find.text(Strings.introNext));
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      onPage(tester, 3);

      await back(tester);
      await tester.binding.handlePopRoute();
      await tester.tap(find.text(Strings.introNext));
      await tester.pumpAndSettle();
      onPage(tester, 1);

      // The first page was still shown, so back leaves it.
      await tester.tap(find.text(Strings.introNext));
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(intro, findsNothing);
      expect(find.text(Strings.startCase), findsOneWidget);
    });

    testWidgets('a back refused on the first page stays there', (tester) async {
      await intro1(tester);
      // As when something else on the route blocks the pop.
      final scope = tester.widget(
        find.descendant(
          of: intro,
          matching: find.byWidgetPredicate((w) => w is PopScope),
        ),
      );
      (scope as PopScope).onPopInvokedWithResult!(false, null);
      await tester.pumpAndSettle();
      onPage(tester, 1);
    });

    for (final (name, first, second) in [
      ('skip twice', Strings.introSkip, Strings.introSkip),
      ('next, then skip', Strings.introNext, Strings.introSkip),
      ('skip, then next', Strings.introSkip, Strings.introNext),
    ]) {
      testWidgets('$name at once: one case screen', (tester) async {
        await intro1(tester);
        await tapAtOnce(tester, first, second);
        expect(tester.takeException(), isNull);
        expect(intro, findsNothing);
        expect(caseScreen, findsOneWidget);
        await back(tester);
        expect(find.text(Strings.startCase), findsOneWidget);
      });
    }

    testWidgets('start tapped twice: one case screen', (tester) async {
      await intro1(tester);
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introNext);
      await tapAtOnce(tester, Strings.introStart);
      expect(tester.takeException(), isNull);
      expect(caseScreen, findsOneWidget);
      await back(tester);
      expect(find.text(Strings.startCase), findsOneWidget);
    });

    testWidgets('close tapped twice leaves only the help', (tester) async {
      await intro1(tester);
      await tap(tester, Strings.introSkip);
      await tester.tap(find.byTooltip(Strings.help));
      await tester.pumpAndSettle();
      await tap(tester, Strings.introNext);
      await tap(tester, Strings.introNext);
      await tapAtOnce(tester, Strings.close);
      expect(tester.takeException(), isNull);
      expect(intro, findsNothing);
      expect(caseScreen, findsOneWidget);
    });
  });
}

/// Case 1 without its rubric.
String unscoredCaseJson() => jsonEncode(
  (jsonDecode(caseJson()) as Map<String, Object?>)..remove('scoring'),
);
