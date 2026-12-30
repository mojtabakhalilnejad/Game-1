/// What hints cost in the report card (`scoring.hint_cost`), on the neutral
/// fixture.
library;

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'save_support.dart';
import 'support.dart';

/// Full marks for the right code and the right report. No criterion asks about
/// the other puzzles.
Map<String, Object?> charged([int points = 2, int max = 10]) {
  final package = basicPackage();
  ((package['case']! as Map)['engine'] as Map)['min'] = '0.1.2';
  package['scoring'] = {
    'version': 1,
    'hint_cost': {'points': points, 'max': max},
    'sections': [
      {
        'id': 'sc_all',
        'title_key': 't.all',
        'criteria': [
          {
            'id': 'cr_code',
            'points': 60,
            'when': {'puzzle_solved': 'pz_code'},
          },
          {
            'id': 'cr_report',
            'points': 40,
            'when': {
              'report_correct': ['f_one', 'f_two'],
            },
          },
        ],
      },
    ],
  };
  return package;
}

const right = SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'});
const wrong = SubmitAccusation({'f_one': 'op_b', 'f_two': 'op_a'});

/// The fixture played to an ending, with [code], [order] and [accusation] hints
/// on those puzzles.
List<GameAction> route({
  int code = 0,
  int order = 0,
  int accusation = 0,
  GameAction report = right,
}) => [
  ...toHub,
  const ChooseOption('opt_code'),
  for (var i = 0; i < code; i++) const RequestHint(),
  const SubmitCode('42'),
  const ChooseOption('opt_order'),
  for (var i = 0; i < order; i++) const RequestHint(),
  solveOrder.last,
  ...solveContra,
  ...solveImage,
  const ChooseOption('opt_done'),
  for (var i = 0; i < accusation; i++) const RequestHint(),
  report,
];

Scored scoredOf(Playthrough game) => scoreOf(game) as Scored;

(int, int, int) figures(Engine engine, List<GameAction> actions) {
  final score = scoredOf(played(engine, actions));
  return (score.hintsUsed, score.hintPoints, score.total);
}

void main() {
  final engine = engineFor(charged());

  test('no hints keep full marks', () {
    expect(figures(engine, route()), (0, 0, 100));
  });

  test('one hint takes its points', () {
    expect(figures(engine, route(code: 1)), (1, 2, 98));
    // The sections themselves are not changed.
    final score = scoredOf(played(engine, route(code: 1)));
    expect(
      (score.sections.single.points, score.sections.single.max),
      (100, 100),
    );
  });

  test(
    'hints of every puzzle count, also the accusation before the report',
    () {
      // pz_order is in no criterion.
      expect(figures(engine, route(order: 2)), (2, 4, 96));
      expect(figures(engine, route(accusation: 1)), (1, 2, 98));
      expect(figures(engine, route(code: 1, order: 1, accusation: 1)), (
        3,
        6,
        94,
      ));
    },
  );

  test('the cost stops at max', () {
    expect(figures(engine, route(code: 3, order: 2)), (5, 10, 90));
    expect(figures(engine, route(code: 3, order: 3, accusation: 3)), (
      9,
      10,
      90,
    ));
  });

  test('the last charged hint takes what is left under max', () {
    final odd = engineFor(charged(3, 10));
    expect(figures(odd, route(code: 3)), (3, 9, 91));
    expect(figures(odd, route(code: 3, order: 1)), (4, 10, 90));
    expect(figures(odd, route(code: 3, order: 2)), (5, 10, 90));
  });

  test('the total never goes below 0', () {
    final dear = engineFor(charged(70, 100));
    expect(figures(dear, route(code: 1, report: wrong)), (1, 70, 0));
  });

  test('hints after the report cost nothing', () {
    final package = charged();
    (package['puzzles']! as List<Object?>).add({
      ...entry(package, 'puzzles', 'pz_code'),
      'id': 'pz_late',
    });
    (package['nodes']! as List<Object?>).add(<String, Object?>{
      'id': 'n_late',
      'type': 'puzzle',
      'puzzle': 'pz_late',
      'next': 'n_end_good',
    });
    final outcomes =
        entry(package, 'puzzles', 'pz_report')['outcomes']! as List;
    (outcomes.first as Map)['next'] = 'n_late';
    final late = engineFor(package);
    var game = played(late, route(code: 1));
    expect(nextHintCost(late.scenario, game.state), 0);
    game = [
      const RequestHint(),
      const RequestHint(),
      const SubmitCode('42'),
    ].fold(game, advance);
    expect((scoredOf(game).hintsUsed, scoredOf(game).total), (1, 98));
  });

  test('without a report, hints up to the ending count', () {
    final package = charged();
    final options = entry(package, 'nodes', 'n_hub')['options']! as List;
    (options.last as Map)['next'] = 'n_end_good';
    final direct = engineFor(package);
    // The accusation is left out of the way to the ending.
    final actions = route(code: 2)..removeLast();
    expect(figures(direct, actions), (2, 4, 56));
  });

  test('the next hint: its points, what is left under max, then nothing', () {
    final odd = engineFor(charged(3, 10));
    var game = played(odd, [...toHub, const ChooseOption('opt_code')]);
    final seen = <int>[];
    for (var i = 0; i < 3; i++) {
      seen.add(nextHintCost(odd.scenario, game.state));
      game = advance(game, const RequestHint());
    }
    game = [
      const SubmitCode('42'),
      const ChooseOption('opt_order'),
    ].fold(game, advance);
    for (var i = 0; i < 2; i++) {
      seen.add(nextHintCost(odd.scenario, game.state));
      game = advance(game, const RequestHint());
    }
    expect(seen, [3, 3, 3, 1, 0]);
  });

  test('a rubric without hint_cost charges nothing, as before', () {
    final package = charged();
    (package['scoring']! as Map).remove('hint_cost');
    ((package['case']! as Map)['engine'] as Map)['min'] = '0.1.1';
    final free = engineFor(package);
    expect(free.scenario.scoring!.hintCost, isNull);
    expect(figures(free, route(code: 3, order: 3)), (6, 0, 100));
    expect(nextHintCost(free.scenario, free.start().state), 0);
    expect(
      nextHintCost(
        engineFor(basicPackage()).scenario,
        engineFor(basicPackage()).start().state,
      ),
      0,
    );
  });

  test('the loader reads it and needs an engine that charges', () {
    final cost = engine.scenario.scoring!.hintCost!;
    expect((cost.points, cost.max), (2, 10));
    final old = charged();
    ((old['case']! as Map)['engine'] as Map)['min'] = '0.1.1';
    expect(
      () => scenarioFromMap(old),
      throwsA(
        isA<ScenarioException>().having(
          (e) => e.message,
          'message',
          contains('0.1.2'),
        ),
      ),
    );
    // An engine of before hint costs refuses the package by its range.
    expect(
      () => scenarioFromMap(charged(), engine: '0.1.1'),
      throwsA(isA<ScenarioException>()),
    );
  });

  test('a reload keeps the same total', () {
    final game = played(engine, route(code: 2, accusation: 1));
    final again = (codec.restore(
      codec.encode(game),
      engine.scenario,
    ) as Restored).playthrough;
    expect(
      (scoredOf(again).total, scoredOf(again).hintsUsed),
      (scoredOf(game).total, 3),
    );
  });

  test('a lowered hint count in a save does not change the score', () {
    final game = played(engine, route(code: 2));
    for (final hints in [
      <String, int>{},
      {'pz_code': 1},
    ]) {
      final bytes = edited(game, (state) => state['hints'] = hints);
      expectRefused(
        codec.restore(bytes, engine.scenario),
        SaveProblem.invalidHistory,
      );
    }
    // Restored without a replay, the journal still decides.
    final state = GameState.fromJson({
      ...game.state.toJson(),
      'hints': <String, int>{},
    });
    final forged = Playthrough.restore(
      engine,
      state,
      game.journalJson(),
      replay: false,
    );
    expect((scoreOf(forged) as NotScored).reason, NoScore.versionsChanged);
  });
}
