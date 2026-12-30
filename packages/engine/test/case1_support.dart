/// Searching case 1 from disk. Nothing about the story is written here.
library;

import 'dart:collection';
import 'dart:convert';

import 'package:detective_engine/detective_engine.dart';
import 'package:test/test.dart';

import 'support.dart';

const caseDirectory = 'scenarios/nilan-folio';

/// Case 1 played to the ending with the longest shortest route, asking one hint
/// at each puzzle: the playthrough after the opening and after every action.
List<Playthrough> case1Steps(Engine engine) {
  final route = routesToEndings(engine).values
      .reduce((a, b) => a.length >= b.length ? a : b);
  final steps = [Playthrough.start(engine)];
  for (final action in route) {
    if (engine.scenario.nodes[steps.last.state.nodeId] is PuzzleNode) {
      steps.add(advance(steps.last, const RequestHint()));
    }
    steps.add(advance(steps.last, action));
  }
  return steps;
}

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
      case FlagIs() || PuzzleIsSolved() || ScoreCondition() || null:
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
/// Whether the nodes in [track] were visited keeps states apart too, and
/// [atEnd] sees every such state that rests on an ending.
Map<String, List<GameAction>> routesToEndings(
  Engine engine, {
  Set<String> track = const {},
  void Function(String ending, GameState state)? atEnd,
}) {
  final (evidence, visited) = observed(engine.scenario);
  visited.addAll(track);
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
      atEnd?.call(node.ending, state);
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
