/// Compares what the engine does by itself with the validator's export
/// (`tools/validator/parity.py`, described in docs/testing/parity.md).
library;

import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/src/conditions.dart';
import 'package:test/test.dart';

import 'support.dart';

/// Runs the parity script and decodes what it prints.
Object? runParity(List<String> arguments) {
  final run = Process.runSync(
    'python3',
    ['tools/validator/parity.py', ...arguments],
    workingDirectory: repositoryRoot,
    stdoutEncoding: utf8,
  );
  expect(run.exitCode, 0, reason: '${run.stderr}');
  return jsonDecode(run.stdout as String);
}

/// The validator's findings about play, and the refusal each stands for.
const refusalCodes = {
  'THREAD_LOCKED': Rejection.threadLocked,
  'PUZZLE_EVIDENCE_MISSING': Rejection.puzzleEvidenceMissing,
  'ACCUSATION_REENTRY': Rejection.accusationAlreadySubmitted,
  'FLAG_OUT_OF_RANGE': Rejection.flagOutOfRange,
  'AUTOMATIC_CHAIN_TOO_LONG': Rejection.automaticChainTooLong,
};

/// JSON with the keys of every object sorted.
String canonical(Object? value) => jsonEncode(switch (value) {
  final Map<String, Object?> map => {
    for (final key in map.keys.toList()..sort())
      key: jsonDecode(canonical(map[key])),
  },
  final List<Object?> list => [for (final v in list) jsonDecode(canonical(v))],
  _ => value,
});

/// For each flag a condition compares, the value above which all behave alike:
/// one more than the largest it is compared with, if it never goes down.
(Set<String>, Map<String, int>) comparedFlags(Scenario scenario) {
  final compared = <String>{};
  final largest = <String, int>{};
  final shrinking = <String>{};
  void look(Condition? c) {
    switch (c) {
      case AllOf(:final conditions) || AnyOf(:final conditions):
        conditions.forEach(look);
      case Not(:final condition):
        look(condition);
      case FlagIs(:final flag, :final value):
        compared.add(flag);
        if (value is int && value + 1 > (largest[flag] ?? value)) {
          largest[flag] = value + 1;
        }
      case HasEvidence() ||
          PuzzleIsSolved() ||
          Visited() ||
          ScoreCondition() ||
          null:
        break;
    }
  }

  void effects(List<Effect> list) {
    for (final e in list) {
      if (e is AddToFlag && e.by < 0) shrinking.add(e.flag);
    }
  }

  for (final node in scenario.nodes.values) {
    effects(node.effects);
    if (node is ChoiceNode) {
      for (final option in node.options) {
        effects(option.effects);
        look(option.when);
      }
    } else if (node is BranchNode) {
      for (final c in node.cases) {
        look(c.when);
      }
    }
  }
  for (final puzzle in scenario.puzzles.values) {
    effects(puzzle.onSolve);
  }
  for (final section in scenario.scoring?.sections ?? const <ScoreSection>[]) {
    for (final criterion in section.criteria) {
      look(criterion.when);
    }
  }
  largest.removeWhere((flag, _) => shrinking.contains(flag));
  return (compared, largest);
}

/// The one line form of a state, written as the export writes it.
class Projection {
  Projection(this.scenario, this.flags, this.ceilings);

  final Scenario scenario;
  final List<String> flags;
  final Map<String, int> ceilings;

  late final _evidence = _bits(scenario.evidence.keys);
  late final _nodes = _bits(scenario.nodes.keys);
  late final _puzzles = _bits(scenario.puzzles.keys);
  late final _threads = _bits(scenario.threads.keys);
  late final _options = _bits([
    for (final node in scenario.nodes.values.whereType<ChoiceNode>())
      for (final option in node.options) '${node.id}/${option.id}',
  ]);

  static Map<String, BigInt> _bits(Iterable<String> ids) => {
    for (final (i, id) in ids.indexed) id: BigInt.one << i,
  };

  static String _mask(Map<String, BigInt> bits, List<String> members) => members
      .fold(BigInt.zero, (mask, id) => mask | bits[id]!)
      .toRadixString(16);

  String call(GameState s) {
    String flag(String id) {
      final value = s.flags[id]!;
      if (value is bool) return value ? '1' : '0';
      final ceiling = ceilings[id];
      final number = value as int;
      return '${ceiling != null && number > ceiling ? ceiling : number}';
    }

    return [
      s.nodeId,
      flags.map(flag).join(','),
      _mask(_evidence, s.evidence),
      _mask(_nodes, s.visited),
      _mask(_puzzles, s.solvedPuzzles),
      _mask(_options, s.usedOptions),
      _mask(_threads, s.unlockedThreads),
    ].join('|');
  }
}

/// Every action the validator models from [state]: the open options, the right
/// answer to a puzzle and every possible report.
List<GameAction> modelledActions(Engine engine, GameState state) {
  final scenario = engine.scenario;
  switch (scenario.nodes[state.nodeId]!) {
    case MessageNode() || CallNode():
      return const [Continue()];
    case ChoiceNode():
      return [
        for (final o in engine.availableOptions(state)) ChooseOption(o.id),
      ];
    case PuzzleNode(puzzle: final id):
      return switch (scenario.puzzles[id]!) {
        CodePuzzle(:final solutions) => [SubmitCode(solutions.first)],
        OrderPuzzle(:final solution) => [SubmitOrder(solution)],
        ContradictionPuzzle(:final solution) => [SubmitEvidence(solution)],
        ImageComparePuzzle(:final solution) => [SubmitRegion(solution)],
        AccusationPuzzle(:final fields) => [
          for (final answers in fields.fold(
            [<String, String>{}],
            (partial, field) => [
              for (final a in partial)
                for (final o in field.options) {...a, field.id: o.id},
            ],
          ))
            SubmitAccusation(answers),
        ],
      };
    case BranchNode() || EndingNode():
      return const [];
  }
}

/// What the validator leaves out because it cannot change play: an option that
/// is not offered is refused, a wrong answer changes nothing, and the evidence
/// offered is what has been collected.
void checkUnmodelled(Engine engine, GameState state, String Function() at) {
  final node = engine.scenario.nodes[state.nodeId]!;
  if (node is ChoiceNode) {
    final open = {for (final o in engine.availableOptions(state)) o.id};
    for (final option in node.options.where((o) => !open.contains(o.id))) {
      expect(
        engine.reduce(state, ChooseOption(option.id)).rejection,
        Rejection.optionNotAvailable,
        reason: at(),
      );
    }
  }
  if (node is! PuzzleNode) return;
  final GameAction? wrong;
  switch (engine.scenario.puzzles[node.puzzle]!) {
    case CodePuzzle(:final solutions):
      wrong = SubmitCode('${solutions.first} x');
    case OrderPuzzle(:final solution):
      wrong = SubmitOrder([...solution.skip(1), solution.first]);
    case final ContradictionPuzzle p:
      final offered = engine.availableEvidence(state);
      expect(
        offered,
        p.candidates.where(state.evidence.contains).toList(),
        reason: at(),
      );
      final other = offered.where((e) => e != p.solution).firstOrNull;
      wrong = other == null ? null : SubmitEvidence(other);
    case final ImageComparePuzzle p:
      wrong = SubmitRegion(p.regions.firstWhere((r) => r.id != p.solution).id);
    case AccusationPuzzle():
      wrong = null;
  }
  if (wrong == null) return;
  final result = engine.reduce(state, wrong);
  expect(result.rejection, isNull, reason: at());
  expect(result.state.toJson(), {
    ...state.toJson(),
    'actions': state.actionCount + 1,
  }, reason: at());
}

/// Counts of one comparison.
class Compared {
  int states = 0;
  int transitions = 0;
  final refusals = <String>[];
  Set<String> endings = {};
  int deadEnds = 0;
  int softlocks = 0;

  /// Whether some state a score can be decided on meets every criterion for a
  /// player with no wrong answers who, if a report is still to be submitted,
  /// gets all of it right.
  bool fullMarks = false;

  /// Whether endings were reached with and without a report.
  bool reportedEnding = false;
  bool unreportedEnding = false;
}

bool _meetsAll(
  Scenario scenario,
  GameState state, {
  required bool reportAhead,
}) => scenario.scoring!.sections
    .expand((s) => s.criteria)
    .every(
      (c) => conditionHolds(
        c.when,
        flags: state.flags,
        evidence: state.evidence,
        solvedPuzzles: state.solvedPuzzles,
        visited: state.visited,
        score: (s) => switch (s) {
          WrongAnswersAtMost(:final puzzle) => state.solvedPuzzles.contains(
            puzzle,
          ),
          ReportCorrect() => reportAhead,
        },
      ),
    );

/// Explores [engine] on its own and requires the same states, actions,
/// transitions, refusals, endings, dead ends and softlocks as [export].
Compared compareWith(
  Engine Function() load,
  Scenario scenario,
  Map<String, Object?> export, {
  String context = '',
}) {
  final result = Compared();
  expect(export['complete'], isTrue, reason: context);
  final actions = [
    for (final a in export['actions']! as List<Object?>) canonical(a),
  ];
  final states = (export['states']! as List<Object?>).cast<String>();
  final rows = export['transitions']! as List<Object?>;
  final expected = <String, Set<String>>{
    for (final (i, row) in rows.indexed)
      states[i]: {
        for (final pair in (row! as List<Object?>).cast<List<Object?>>())
          '${actions[pair[0]! as int]} -> '
              '${pair[1] is int ? states[pair[1]! as int] : 'refused ${pair[1]}'}',
      },
  };
  expect(expected.length, states.length, reason: 'repeated state $context');

  final start = export['start']! as Map<String, Object?>;
  final Engine engine;
  try {
    engine = load();
  } on ScenarioException catch (e) {
    expect(e.error, ScenarioError.cannotStart, reason: '$e $context');
    expect(start['refused'], e.message, reason: context);
    result.refusals.add(e.message);
    return result;
  }
  expect(start['refused'], isNull, reason: context);

  final (compared, largest) = comparedFlags(scenario);
  final tracked = (export['flags']! as List<Object?>).cast<String>();
  expect(tracked.toSet().containsAll(compared), isTrue, reason: context);
  final ceilings = (export['ceilings']! as Map<String, Object?>)
      .cast<String, int>();
  for (final MapEntry(key: flag, value: ceiling) in ceilings.entries) {
    expect(ceiling, largest[flag], reason: 'ceiling of $flag $context');
  }
  final key = Projection(scenario, tracked, ceilings);

  final first = engine.start().state;
  expect(key(first), states.first, reason: 'start $context');
  final graph = <String, Set<String>>{key(first): {}};
  final queue = [first];
  final endings = <String, String>{};
  for (var i = 0; i < queue.length; i++) {
    final state = queue[i];
    final from = key(state);
    String at() => 'at $from $context';
    final node = scenario.nodes[state.nodeId]!;
    final reported = state.solvedPuzzles.any(
      (id) => scenario.puzzles[id] is AccusationPuzzle,
    );
    if (node is EndingNode) {
      reported ? result.reportedEnding = true : result.unreportedEnding = true;
    }
    if (scenario.scoring != null) {
      final reportAhead =
          !reported &&
          node is PuzzleNode &&
          scenario.puzzles[node.puzzle] is AccusationPuzzle;
      if ((reportAhead || (node is EndingNode && !reported)) &&
          _meetsAll(scenario, state, reportAhead: reportAhead)) {
        result.fullMarks = true;
      }
    }
    if (node is EndingNode) {
      endings[from] = node.ending;
    } else {
      checkUnmodelled(engine, state, at);
    }
    for (final action in modelledActions(engine, state)) {
      final step = engine.reduce(state, action);
      final label = canonical(action.toJson());
      if (step.rejection case final rejection?) {
        graph[from]!.add('$label -> refused ${rejection.name}');
        result.refusals.add(rejection.name);
        continue;
      }
      final to = key(step.state);
      graph[from]!.add('$label -> $to');
      if (!graph.containsKey(to)) {
        graph[to] = {};
        queue.add(step.state);
      }
    }
    expect(expected.containsKey(from), isTrue, reason: 'unknown state ${at()}');
    expect(graph[from], expected[from], reason: at());
    expect(queue.length, lessThanOrEqualTo(states.length), reason: context);
  }
  expect(graph.keys.toSet(), states.toSet(), reason: context);

  // Dead ends and softlocks, from the engine's own transitions.
  final before = <String, List<String>>{};
  final stuck = <String>{};
  for (final MapEntry(key: from, value: out) in graph.entries) {
    var moved = false;
    for (final line in out) {
      final to = line.substring(line.indexOf(' -> ') + 4);
      if (to.startsWith('refused ')) continue;
      moved = true;
      before.putIfAbsent(to, () => []).add(from);
    }
    if (!moved && !endings.containsKey(from)) stuck.add(from);
  }
  final alive = {...endings.keys, ...stuck};
  final open = alive.toList();
  while (open.isNotEmpty) {
    for (final from in before[open.removeLast()] ?? const <String>[]) {
      if (alive.add(from)) open.add(from);
    }
  }
  Set<String> listed(String name) => {
    for (final i in export[name]! as List<Object?>) states[i! as int],
  };
  final trapped = graph.keys.toSet().difference(alive);
  expect(stuck, listed('dead_ends'), reason: context);
  expect(trapped, listed('softlocks'), reason: context);
  expect(
    endings.values.toSet(),
    (export['endings']! as List<Object?>).toSet(),
    reason: context,
  );

  result
    ..states = graph.length
    ..transitions = graph.values.fold(0, (sum, out) => sum + out.length)
    ..endings = endings.values.toSet()
    ..deadEnds = stuck.length
    ..softlocks = trapped.length;
  return result;
}
