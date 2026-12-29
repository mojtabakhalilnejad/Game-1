/// Plays case 1 from disk. Nothing about the story is written here: actions,
/// answers and endings all come from the package.
library;

import 'dart:collection';
import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

const caseDirectory = 'scenarios/nilan-folio';

/// Every action worth trying: all open options, the right answer to a puzzle
/// and every possible report.
List<GameAction> actionsFrom(Engine engine, GameState state) {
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

/// The evidence and nodes that some condition asks about.
(Set<String>, Set<String>) observed(Scenario scenario) {
  final evidence = <String>{};
  final nodes = <String>{};
  void look(Condition? c) {
    switch (c) {
      case AllOf(:final conditions) || AnyOf(:final conditions):
        conditions.forEach(look);
      case Not(:final condition):
        look(condition);
      case HasEvidence(evidence: final id):
        evidence.add(id);
      case Visited(:final node):
        nodes.add(node);
      case FlagIs() || PuzzleIsSolved() || null:
        break;
    }
  }

  for (final node in scenario.nodes.values) {
    if (node is ChoiceNode) {
      for (final option in node.options) {
        look(option.when);
      }
    } else if (node is BranchNode) {
      for (final c in node.cases) {
        look(c.when);
      }
    }
  }
  return (evidence, nodes);
}

/// Breadth-first search over all play; the shortest route to each ending.
Map<String, List<GameAction>> routesToEndings(Engine engine) {
  final (evidence, visited) = observed(engine.scenario);
  // Only what can change later behaviour, or there are too many states.
  String key(GameState s) => jsonEncode([
    s.nodeId,
    s.flags,
    s.evidence.where(evidence.contains).toList()..sort(),
    s.visited.where(visited.contains).toList()..sort(),
    s.solvedPuzzles.toList()..sort(),
    s.usedOptions.toList()..sort(),
    s.unlockedThreads.toList()..sort(),
  ]);

  final start = engine.start().state;
  final seen = {key(start)};
  final queue = Queue.of([(start, const <GameAction>[])]);
  final routes = <String, List<GameAction>>{};
  while (queue.isNotEmpty) {
    final (state, path) = queue.removeFirst();
    final node = engine.scenario.nodes[state.nodeId]!;
    if (node is EndingNode) {
      routes.putIfAbsent(node.ending, () => path);
      continue;
    }
    final actions = actionsFrom(engine, state);
    expect(actions, isNotEmpty, reason: 'dead end at ${state.nodeId}');
    for (final action in actions) {
      final next = accept(engine, state, action).state;
      if (seen.add(key(next))) queue.add((next, [...path, action]));
      expect(seen.length, lessThan(50000), reason: 'state space exploded');
    }
  }
  return routes;
}

void main() {
  final json = File('$repositoryRoot/$caseDirectory/case.json')
      .readAsStringSync();
  final engine = Engine(parseScenario(json));
  late final Map<String, List<GameAction>> routes;
  setUpAll(() => routes = routesToEndings(engine));

  test('every ending in the package can be reached', () {
    expect(engine.scenario.endings, hasLength(3));
    expect(routes.keys.toSet(), engine.scenario.endings.keys.toSet());
  });

  test('the validator reaches the same endings', () {
    final run = Process.runSync('python3', [
      'tools/validator/validate.py',
      caseDirectory,
      '--json',
    ], workingDirectory: repositoryRoot);
    expect(run.exitCode, 0, reason: '${run.stdout}${run.stderr}');
    final report = jsonDecode(run.stdout as String) as Map<String, Object?>;
    final summary = report['summary']! as Map<String, Object?>;
    expect(
      (summary['endings_reached']! as List<Object?>).toSet(),
      routes.keys.toSet(),
    );
  });

  test('each ending replays from JSON to identical states and events', () {
    for (final MapEntry(key: ending, value: route) in routes.entries) {
      final recorded = jsonEncode([for (final a in route) a.toJson()]);
      var first = engine.start();
      var second = Engine(parseScenario(json)).start();
      for (final item in jsonDecode(recorded) as List<Object?>) {
        final action = GameAction.fromJson(item);
        final restored = GameState.fromJson(
          jsonDecode(jsonEncode(second.state.toJson())),
        );
        first = accept(engine, first.state, action);
        second = accept(engine, restored, action);
        expect(second.state, first.state);
        expect('${second.events}', '${first.events}');
      }
      expect(first.events.whereType<EndingReached>().single.endingId, ending);
      expect(first.state.actionCount, route.length);
    }
  });

  test('asking for every hint does not change the endings', () {
    for (final MapEntry(key: ending, value: route) in routes.entries) {
      var plain = engine.start();
      var helped = engine.start();
      var asked = 0;
      for (final action in route) {
        final node = engine.scenario.nodes[helped.state.nodeId]!;
        if (node is PuzzleNode) {
          final hints = engine.scenario.puzzles[node.puzzle]!.hints;
          for (var i = 0; i < hints.length; i++) {
            helped = accept(engine, helped.state, const RequestHint());
            asked++;
          }
          expect(engine.revealedHints(helped.state, node.puzzle), hints);
          expect(
            engine.reduce(helped.state, const RequestHint()).rejection,
            Rejection.noMoreHints,
          );
        }
        plain = accept(engine, plain.state, action);
        helped = accept(engine, helped.state, action);
        expect('${helped.events}', '${plain.events}');
        expect(helped.state.toJson(), {
          ...plain.state.toJson(),
          'hints': helped.state.hintsUsed,
          'actions': plain.state.actionCount + asked,
        });
      }
      expect(asked, greaterThan(0));
      expect(helped.events.whereType<EndingReached>().single.endingId, ending);
    }
  });
}
