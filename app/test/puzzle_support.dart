import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/components/cards.dart';
import 'package:game_app/ui/components/puzzle.dart';
import 'package:game_app/ui/play/puzzle_screen.dart';
import 'package:game_app/ui/session/case_bundle.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'case_support.dart';
import 'play_support.dart';

final puzzleScreenFinder = find.byType(PuzzleScreen);
final submitButton = find.widgetWithText(FilledButton, Strings.submit);

Future<void> tapAndSettle(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// The puzzle the player is on.
Puzzle currentPuzzle(Game game) {
  final scenario = game.bundle.scenario;
  final node = scenario.nodes[game.session.state.game!.state.nodeId];
  return scenario.puzzles[(node! as PuzzleNode).puzzle]!;
}

/// Puts an answer together by taps and typing, and does not submit it.
Future<void> enterAnswer(
  WidgetTester tester,
  Game game,
  Puzzle puzzle, {
  required bool right,
  Set<String>? correct,
}) async {
  final bundle = game.bundle;
  switch (puzzle) {
    case CodePuzzle():
      await tester.enterText(
        find.byType(TextField),
        right ? puzzle.solutions.first : '0000',
      );
      await tester.pumpAndSettle();
    case OrderPuzzle():
      // The authored order, which the player starts with, is the wrong one.
      if (!right) return;
      final order = [for (final item in puzzle.items) item.id];
      for (final (to, id) in puzzle.solution.indexed) {
        final label = bundle.text(
          puzzle.items.firstWhere((i) => i.id == id).labelKey,
        );
        while (order.indexOf(id) > to) {
          await tapAndSettle(tester, find.byTooltip(Strings.moveItemUp(label)));
          final from = order.indexOf(id);
          order
            ..removeAt(from)
            ..insert(from - 1, id);
        }
      }
    case ContradictionPuzzle():
      final state = game.session.state.game!.state;
      final id = right
          ? puzzle.solution
          : bundle.engine
                .availableEvidence(state)
                .firstWhere((e) => e != puzzle.solution);
      await tapAndSettle(
        tester,
        find.widgetWithText(
          EvidenceCard,
          bundle.text(bundle.scenario.evidence[id]!.titleKey),
        ),
      );
    case ImageComparePuzzle():
      final region = puzzle.regions.firstWhere(
        (r) => (r.id == puzzle.solution) == right,
      );
      await tapAndSettle(
        tester,
        find.widgetWithText(ChoiceTile, bundle.text(region.labelKey)),
      );
    case AccusationPuzzle():
      for (final field in puzzle.fields) {
        final good = correct?.contains(field.id) ?? right;
        final option = field.options.firstWhere(
          (o) => (o.id == field.solution) == good,
        );
        await tapAndSettle(
          tester,
          find.widgetWithText(ChoiceTile, bundle.text(option.labelKey)),
        );
      }
  }
}

/// Every hint of the open puzzle, the last one after confirming.
Future<void> takeAllHints(WidgetTester tester, Puzzle puzzle) async {
  for (var i = 1; i <= puzzle.hints.length; i++) {
    await tapAndSettle(
      tester,
      find.text(Strings.showHint(i, puzzle.hints.length)),
    );
    if (i == puzzle.hints.length) {
      await tapAndSettle(tester, find.text(Strings.showLastHint));
    }
  }
}

/// From the puzzle screen: a wrong answer, then the right one, then back to
/// the chat. An accusation is reviewed once and then filed, right for the
/// fields in [correct] (null: all). [seen] is called on each state.
Future<void> solvePuzzle(
  WidgetTester tester,
  Game game, {
  Set<String>? correct,
  VoidCallback? seen,
}) async {
  final puzzle = currentPuzzle(game);
  int length() => game.session.state.game!.history.length;
  seen?.call();
  if (puzzle is AccusationPuzzle) {
    await enterAnswer(tester, game, puzzle, right: true, correct: correct);
    final before = length();
    await tapAndSettle(tester, submitButton);
    seen?.call();
    await tapAndSettle(tester, find.text(Strings.reviewReport));
    expect(length(), before);
    await tapAndSettle(tester, submitButton);
    await tapAndSettle(tester, find.text(Strings.fileReport));
    expect(find.text(Strings.reportFiled), findsOneWidget);
  } else {
    await enterAnswer(tester, game, puzzle, right: false);
    await tapAndSettle(tester, submitButton);
    expect(find.text(Strings.wrongAnswer), findsOneWidget);
    seen?.call();
    await enterAnswer(tester, game, puzzle, right: true);
    await tapAndSettle(tester, submitButton);
    expect(find.text(Strings.solved), findsOneWidget);
  }
  expect(game.session.state.game!.state.solvedPuzzles, contains(puzzle.id));
  seen?.call();
  await tapAndSettle(tester, find.text(Strings.backToChat));
  expect(puzzleScreenFinder, findsNothing);
}

/// Restored in the middle of the puzzle [id].
Playthrough atPuzzleId(CaseBundle bundle, String id) => playUntil(
  Playthrough.start(bundle.engine),
  (g) => switch (g.engine.scenario.nodes[g.state.nodeId]) {
    PuzzleNode(:final puzzle) => puzzle == id,
    _ => false,
  },
);

/// Saves [saved], opens the app and then its waiting puzzle.
Future<void> openPuzzleOf(
  WidgetTester tester,
  Game game,
  Playthrough saved,
) async {
  await game.save(saved);
  await game.openCase(tester);
  await tapAndSettle(tester, find.text(Strings.openPuzzle));
  expect(game.session.state, isA<SessionPlaying>());
  expect(puzzleScreenFinder, findsOneWidget);
}

/// A small invented case around one code puzzle, with [lines] messages before
/// it.
CaseBundle tinyCase({
  List<String> solutions = const ['1297'],
  bool normalizeDigits = true,
  int lines = 1,
  String Function(int)? line,
}) {
  final json = {
    'schema_version': '0.1.0',
    'case': {
      'id': 'tiny',
      'version': '0.1.0',
      'engine': {'min': '0.1.0', 'max_exclusive': '0.2.0'},
      'title_key': 'title',
      'summary_key': 'summary',
      'theme': 'night_ink',
      'estimated_minutes': 1,
      'default_locale': 'fa',
      'locales': ['fa'],
      'access': {'type': 'free'},
      'start_chapter': 'ch',
      'start_node': 'm0',
    },
    'characters': [
      {'id': 'me', 'name_key': 'me', 'role_key': 'me', 'is_player': true},
      {'id': 'other', 'name_key': 'other', 'role_key': 'other'},
    ],
    'assets': <Object>[],
    'flags': <Object>[],
    'evidence': [
      {'id': 'ev', 'kind': 'message', 'title_key': 'me', 'body_key': 'me'},
    ],
    'timeline': [
      {'id': 'tl', 'order': 1, 'time_key': 'me', 'text_key': 'me'},
    ],
    'chapters': [
      {'id': 'ch', 'title_key': 'title', 'goal_key': 'summary'},
    ],
    'threads': [
      {
        'id': 'th',
        'title_key': 'other',
        'characters': ['other'],
        'initially_unlocked': true,
      },
    ],
    'nodes': [
      for (var i = 0; i < lines; i++)
        {
          'id': 'm$i',
          'type': 'message',
          'thread': 'th',
          'from': 'other',
          'text_key': 'm$i',
          'next': i + 1 < lines ? 'm${i + 1}' : 'puz',
        },
      {'id': 'puz', 'type': 'puzzle', 'puzzle': 'code', 'next': 'after'},
      {
        'id': 'after',
        'type': 'message',
        'thread': 'th',
        'from': 'other',
        'text_key': 'after',
        'next': 'end',
      },
      {'id': 'end', 'type': 'ending', 'ending': 'done'},
    ],
    'puzzles': [
      {
        'id': 'code',
        'type': 'code',
        'prompt_key': 'prompt',
        'hints': ['hint', 'hint', 'hint'],
        'solutions': solutions,
        'normalize_digits': normalizeDigits,
      },
    ],
    'endings': [
      {'id': 'done', 'kind': 'full', 'title_key': 'title', 'text_key': 'title'},
    ],
  };
  return CaseBundle.parse(
    caseJson: jsonEncode(json),
    localeJson: jsonEncode({
      'title': 'نمونه',
      'summary': 'خلاصه',
      'me': 'شما',
      'other': 'دوست',
      'prompt': 'رمز چیست؟',
      'hint': 'راهنما',
      'after': 'باز شد.',
      for (var i = 0; i < lines; i++) 'm$i': line?.call(i) ?? 'پیام $i',
    }),
  );
}
