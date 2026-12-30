/// What hints cost, as the screens say it.
library;

import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter/gestures.dart' show kDoubleTapTimeout;
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/components/puzzle.dart';
import 'package:game_app/ui/profile_screen.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';
import 'support.dart';

/// Case 1 with this `hint_cost`, or none.
CaseBundle costing(int? points, [int? max]) {
  final json = jsonDecode(caseJson()) as Map<String, Object?>;
  final scoring = json['scoring']! as Map<String, Object?>;
  if (points == null) {
    scoring.remove('hint_cost');
  } else {
    scoring['hint_cost'] = {'points': points, 'max': max};
  }
  return caseBundle(jsonEncode(json));
}

/// Case 1 with one more code puzzle between the report and its best ending.
CaseBundle puzzleAfterReport() {
  final json = jsonDecode(caseJson()) as Map<String, Object?>;
  (json['scoring']! as Map)['hint_cost'] = {'points': 2, 'max': 30};
  Map<String, Object?> entry(String section, bool Function(Map) match) =>
      (json[section]! as List).cast<Map<String, Object?>>().firstWhere(match);
  final puzzles = json['puzzles']! as List;
  puzzles.add({
    ...entry('puzzles', (p) => p['type'] == 'code'),
    'id': 'pz_late',
  });
  final report = entry('puzzles', (p) => p['type'] == 'accusation');
  final best = (report['outcomes']! as List).first as Map;
  (json['nodes']! as List).add({
    'id': 'n_late',
    'type': 'puzzle',
    'puzzle': 'pz_late',
    'next': best['next'],
  });
  best['next'] = 'n_late';
  return caseBundle(jsonEncode(json));
}

int used(Game game) => game.session.state.game!.state.hintsUsed.values.fold(
  0,
  (sum, n) => sum + n,
);

void main() {
  setUpAll(loadFonts);

  /// The first puzzle [at] which the run stops, open and untouched.
  Future<Game> puzzle(
    WidgetTester tester, {
    CaseBundle? bundle,
    bool Function(Playthrough) at = atPuzzle,
    double width = 360,
    double height = 2000,
    double textScale = 1,
  }) async {
    setScreen(tester, width, height: height, textScale: textScale);
    reduceMotion(tester);
    final game = Game(bundle: bundle);
    await game.save(playUntil(Playthrough.start(game.bundle.engine), at));
    await game.openCase(tester);
    await tester.ensureVisible(find.text(Strings.openPuzzle).first);
    await tester.tap(find.text(Strings.openPuzzle).first);
    await tester.pumpAndSettle();
    return game;
  }

  Finder button(int number) => find.text(Strings.showHint(number, 3));

  Future<void> take(WidgetTester tester, int number) async {
    await tester.ensureVisible(button(number));
    await tester.pumpAndSettle();
    await tester.tap(button(number));
    await tester.pump(kDoubleTapTimeout);
    await tester.pumpAndSettle();
  }

  testWidgets('the cost is said first, then the remainder, then nothing', (
    tester,
  ) async {
    final game = await puzzle(tester, bundle: costing(2, 3));
    expect(find.text(Strings.nextHintCosts(2)), findsOneWidget);
    expect(find.text(Strings.rereadFree), findsNothing);
    expect(used(game), 0);

    await take(tester, 1);
    expect(find.text(Strings.nextHintCosts(1)), findsOneWidget);
    expect(find.text(Strings.rereadFree), findsOneWidget);

    await take(tester, 2);
    expect(find.text(Strings.nextHintFree), findsOneWidget);

    // The last one asks first, and says what it takes.
    await take(tester, 3);
    expect(
      find.text('${Strings.lastHintExplain}\n${Strings.nextHintFree}'),
      findsOneWidget,
    );
    await tester.tap(find.text(Strings.showLastHint));
    await tester.pumpAndSettle();
    expect(used(game), 3);
    expect(find.text(Strings.nextHintFree), findsNothing);
    expect(find.text(Strings.rereadFree), findsOneWidget);
  });

  testWidgets('after the report a hint below the cap takes nothing', (
    tester,
  ) async {
    final game = await puzzle(
      tester,
      bundle: puzzleAfterReport(),
      at: (g) => g.state.nodeId == 'n_late',
    );
    final scenario = game.bundle.scenario;
    final late = scenario.puzzles['pz_late']! as CodePuzzle;
    Scored finish() {
      final solved = game.session.state.game!
          .apply(SubmitCode(late.solutions.first))
          .playthrough;
      return scoreOf(
        playUntil(solved, (g) => scenario.nodes[g.state.nodeId] is EndingNode),
      ) as Scored;
    }

    final before = finish();
    expect(before.hintPoints, inExclusiveRange(0, 30));
    expect(find.text(Strings.nextHintFree), findsOneWidget);

    final taken = used(game);
    await take(tester, 1);
    expect(used(game), taken + 1);
    final after = finish();
    expect((after.hintPoints, after.total), (before.hintPoints, before.total));
    expect(find.text(Strings.nextHintFree), findsOneWidget);
  });

  testWidgets('reading shown hints again takes nothing', (tester) async {
    final game = await puzzle(tester);
    await take(tester, 1);
    final saves = {...game.files.saved};

    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text(Strings.openPuzzle).first);
    await tester.tap(find.text(Strings.openPuzzle).first);
    await tester.pumpAndSettle();
    expect(find.text(Strings.hint(1)), findsOneWidget);
    expect(find.text(Strings.rereadFree), findsOneWidget);
    expect(used(game), 1);
    expect(game.files.saved, saves);
  });

  testWidgets('a double tap takes one hint', (tester) async {
    final game = await puzzle(tester);
    await tester.tap(button(1));
    // A frame between the two, as on a phone.
    await tester.pump(const Duration(milliseconds: 80));
    await tester.tap(button(2));
    await tester.pumpAndSettle();
    expect(used(game), 1);

    await tester.pump(kDoubleTapTimeout);
    await take(tester, 2);
    expect(used(game), 2);
  });

  testWidgets('without hint_cost the puzzle says nothing of marks', (
    tester,
  ) async {
    await puzzle(tester, bundle: costing(null));
    expect(find.text(Strings.nextHintCosts(2)), findsNothing);
    expect(find.text(Strings.nextHintFree), findsNothing);
    await take(tester, 1);
    expect(find.text(Strings.rereadFree), findsNothing);
  });

  testWidgets('large text at 320 wide', (tester) async {
    await puzzle(tester, width: 320, height: 560, textScale: 1.3);
    await take(tester, 1);
    await tester.ensureVisible(button(2));
    await tester.pumpAndSettle();
    expect(find.text(Strings.nextHintCosts(2)), findsOneWidget);
    expect(
      tester
          .getSize(
            find.descendant(
              of: find.byType(HintPanel),
              matching: find.byWidgetPredicate((w) => w is ButtonStyleButton),
            ),
          )
          .height,
      greaterThanOrEqualTo(48),
    );
    expect(tester.takeException(), isNull);
  });

  for (final (name, bundle, line) in [
    ('the cost and the cap', costing(2, 10), Strings.introHintsCost(2, 10)),
    ('that hints are free', costing(null), Strings.introHintsFree),
  ]) {
    testWidgets('the introduction says $name', (tester) async {
      setScreen(tester, 320, height: 900, textScale: 1.3);
      reduceMotion(tester);
      final game = Game(bundle: bundle);
      await game.start(tester);
      await tester.ensureVisible(find.text(Strings.help));
      await tester.tap(find.text(Strings.help));
      await tester.pumpAndSettle();
      await tester.tap(find.text(Strings.introNext));
      await tester.pumpAndSettle();
      expect(find.text(line), findsOneWidget);
      expect(find.text(Strings.introTone), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  /// A finished run with no hint: `nextAction` less its requests.
  Playthrough withoutHints(CaseBundle bundle) {
    var game = Playthrough.start(bundle.engine, runId: 'clean');
    while (bundle.scenario.nodes[game.state.nodeId] is! EndingNode) {
      var action = nextAction(game);
      if (action is RequestHint) {
        // The same puzzle as if the hint were already taken.
        final hinted = game.apply(action).playthrough;
        action = nextAction(hinted);
      }
      game = game.apply(action).playthrough;
    }
    return game;
  }

  for (final (name, play, count, points) in [
    ('none', withoutHints, 0, 0),
    (
      'five',
      (CaseBundle b) => playUntil(
        Playthrough.start(b.engine, runId: 'hinted'),
        (g) => b.scenario.nodes[g.state.nodeId] is EndingNode,
      ),
      5,
      10,
    ),
  ]) {
    testWidgets('report card and record with $name', (tester) async {
      final semantics = tester.ensureSemantics();
      setScreen(tester, 320, height: 4000, textScale: 1.3);
      reduceMotion(tester);
      final game = Game();
      await game.save(play(game.bundle));
      await game.openCase(tester);
      final total = Strings.outOf(100 - points, 100);
      expect(find.text(total), findsOneWidget);
      expect(
        tester.getSemantics(find.text(Strings.hintsTaken(count))).label,
        '${Strings.hintsTaken(count)}\n${Strings.hintDeduction(points)}',
      );
      expect(tester.takeException(), isNull);

      await game.start(tester);
      await tester.tap(find.byTooltip(Strings.profileTitle));
      await tester.pumpAndSettle();
      expect(find.byType(ProfileScreen), findsOneWidget);
      expect(find.text(total), findsOneWidget);
      // In the best and in the history, and not at all for no points.
      final line = find.textContaining(
        Strings.recordedHintDeduction(points),
        findRichText: true,
      );
      expect(line, points == 0 ? findsNothing : findsNWidgets(2));
      expect(tester.takeException(), isNull);
      semantics.dispose();
    });
  }
}
