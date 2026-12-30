/// The score rules, on the neutral fixture. Case 1's own scores are in
/// `case1_story_test.dart`.
library;

import 'dart:isolate';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'save_support.dart';
import 'support.dart';

Map<String, Object?> criterion(String id, int points, Object when) => {
  'id': id,
  'points': points,
  'when': when,
};

const solvedCode = {'puzzle_solved': 'pz_code'};
const fewWrong = {
  'wrong_answers_at_most': {'puzzle': 'pz_code', 'count': 1},
};

/// `cr_late` asks for what only the accusation and its ending give.
Map<String, Object?> scored() {
  final package = basicPackage();
  ((package['case']! as Map)['engine'] as Map)['min'] = '0.1.1';
  (entry(package, 'puzzles', 'pz_report')['on_solve']! as List<Object?>).add({
    'add_to_flag': 'fx_count',
    'by': 10,
  });
  entry(package, 'nodes', 'n_end_good')['effects'] = [
    {'add_evidence': 'ev_three'},
  ];
  package['scoring'] = {
    'version': 3,
    'sections': [
      {
        'id': 'sc_work',
        'title_key': 't.work',
        'criteria': [
          {...criterion('cr_code', 40, solvedCode), 'met_key': 't.met'},
          criterion('cr_bonus', 10, fewWrong),
        ],
      },
      {
        'id': 'sc_end',
        'title_key': 't.end',
        'criteria': [
          criterion('cr_report', 20, {
            'report_correct': ['f_one'],
          }),
          criterion('cr_late', 30, {
            'any': [
              {'has_evidence': 'ev_three'},
              {'flag': 'fx_count', 'op': 'gte', 'value': 10},
            ],
          }),
        ],
      },
    ],
  };
  return package;
}

const report = SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'});

/// The fixture played to its good ending, [before] the right code.
List<GameAction> route([List<GameAction> before = const []]) => [
  ...toHub,
  const ChooseOption('opt_code'),
  ...before,
  const SubmitCode('42'),
  ...solveOrder,
  ...solveContra,
  ...solveImage,
  const ChooseOption('opt_done'),
  report,
];

Scored scoredOf(Playthrough game) {
  final result = scoreOf(game);
  expect(result, isA<Scored>(), reason: '$game');
  return result as Scored;
}

/// Criterion id to whether it is met.
Map<String, bool> met(Playthrough game) => {
  for (final section in scoredOf(game).sections)
    for (final c in section.criteria) c.id: c.met,
};

void expectNoScore(Playthrough game, NoScore reason) {
  final result = scoreOf(game);
  expect(result, isA<NotScored>());
  expect((result as NotScored).reason, reason);
}

/// A top level function, so that the closure sent holds only [game].
Future<int> totalElsewhere(Playthrough game) =>
    Isolate.run(() => (scoreOf(game) as Scored).total);

void main() {
  final engine = engineFor(scored());

  test('points add up, and nothing after the report counts', () {
    final game = played(engine, route());
    expect(game.state.evidence, contains('ev_three'));
    expect(game.state.flags['fx_count'], greaterThanOrEqualTo(10));
    final score = scoredOf(game);
    expect(score.total, 70);
    expect(
      [for (final s in score.sections) (s.id, s.titleKey, s.points, s.max)],
      [('sc_work', 't.work', 50, 50), ('sc_end', 't.end', 20, 50)],
    );
    expect(score.sections.first.criteria.first.metKey, 't.met');
    expect(score.sections.first.criteria.first.missedKey, isNull);
    expect(met(game)['cr_late'], isFalse);
    expect(
      (score.caseVersion, score.engineVersion, score.rubricVersion),
      ('1.0.0', engineVersion, 3),
    );
  });

  test('one wrong answer keeps the bonus and two lose it', () {
    const wrong = SubmitCode('41');
    expect(met(played(engine, route([wrong])))['cr_bonus'], isTrue);
    final two = met(played(engine, route([wrong, wrong])));
    expect((two['cr_bonus'], two['cr_code']), (false, true));
  });

  test('hints and refused input change nothing', () {
    var game = played(engine, [...toHub, const ChooseOption('opt_code')]);
    for (var i = 0; i < 3; i++) {
      game = advance(game, const RequestHint());
      // Too long to be a code, and not an answer to this puzzle at all.
      for (final refused in [SubmitCode('4' * 300), const Continue()]) {
        expect(game.apply(refused).result.rejection, isNotNull);
      }
    }
    game = route().skip(toHub.length + 1).fold(game, advance);
    expect(scoredOf(game).total, 70);
  });

  test('a puzzle never solved earns no bonus', () {
    final package = scored();
    final options = entry(package, 'nodes', 'n_hub')['options']! as List;
    (options.last as Map).remove('when');
    final game = played(engineFor(package), [
      ...toHub,
      const ChooseOption('opt_done'),
      report,
    ]);
    expect((met(game)['cr_code'], met(game)['cr_bonus']), (false, false));
    expect(met(game)['cr_report'], isTrue);
  });

  test('without an accusation, the ending itself is judged', () {
    final package = scored();
    void drop(String collection, Set<String> ids) =>
        (package[collection]! as List<Object?>).removeWhere(
          (item) => ids.contains((item! as Map<String, Object?>)['id']),
        );
    drop('nodes', {'n_branch', 'n_report', 'n_end_bad'});
    drop('puzzles', {'pz_report'});
    drop('endings', {'end_bad'});
    final options = entry(package, 'nodes', 'n_hub')['options']! as List;
    (options.last as Map)['next'] = 'n_end_good';
    final sections = (package['scoring']! as Map)['sections'] as List;
    final criteria = (sections[1] as Map)['criteria'] as List;
    criteria[0] = criterion('cr_report', 20, {'visited': 'n_end_good'});
    final game = played(
      engineFor(package),
      route().sublist(0, route().length - 1),
    );
    expect(scoredOf(game).total, 100);
  });

  test('the same history gives the same score, also on an isolate', () async {
    final game = played(engine, route([const SubmitCode('41')]));
    final loaded = codec.restore(codec.encode(game), engine.scenario);
    final again = (loaded as Restored).playthrough;
    expect(met(again), met(game));
    expect(scoredOf(again).total, scoredOf(game).total);
    expect(await totalElsewhere(game), scoredOf(game).total);
  });

  group('not scored:', () {
    test('no rubric', () {
      expectNoScore(
        played(engineFor(basicPackage()), route()),
        NoScore.noRubric,
      );
    });

    test('not finished', () {
      expectNoScore(Playthrough.start(engine), NoScore.notFinished);
    });

    test('a journal that no longer replays', () {
      // A package changed without a new version, after the play.
      final parsed = scenarioFromMap(scored());
      final puzzles = Map.of(parsed.puzzles);
      final changing = Scenario(
        info: parsed.info,
        characters: parsed.characters,
        assets: parsed.assets,
        flags: parsed.flags,
        evidence: parsed.evidence,
        timeline: parsed.timeline,
        chapters: parsed.chapters,
        threads: parsed.threads,
        nodes: parsed.nodes,
        puzzles: puzzles,
        endings: parsed.endings,
        scoring: parsed.scoring,
      );
      final game = played(Engine(changing), route());
      final old = puzzles['pz_code']! as CodePuzzle;
      puzzles['pz_code'] = CodePuzzle(
        old.id,
        old.promptKey,
        old.hints,
        old.onSolve,
        solutions: const ['43'],
        normalizeDigits: true,
      );
      expectNoScore(game, NoScore.journalDoesNotReplay);
    });
  });
}
