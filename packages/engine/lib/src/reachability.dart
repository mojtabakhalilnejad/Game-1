/// Whether an ending can still be reached from a state. Pure and
/// deterministic. Save restoring asks this after a version change, because a
/// state that fits a package can still be one it cannot be finished from.
///
/// The search tries everything that can change later play: every open option,
/// each puzzle's right answer and one report per outcome. Wrong answers and
/// hints change nothing a condition can read, but use up actions, so a route
/// never gains from them. A route must fit in [maxHistorySteps].
library;

import 'dart:convert';

import 'actions.dart';
import 'engine.dart';
import 'limits.dart';
import 'scenario.dart';
import 'state.dart';

/// Different states one search may visit before it gives up.
const maxSearchStates = 20000;

enum EndingSearch {
  reachable,
  unreachable,

  /// No ending within the actions the playthrough has left, and the search
  /// stopped at that limit, so a longer route may exist.
  historyFull,

  /// Gave up at [maxSearchStates]; nothing is known.
  tooLarge,
}

/// [from] fits the package of [engine] and is not changed.
EndingSearch searchEnding(Engine engine, GameState from) {
  final nodes = engine.scenario.nodes;
  if (nodes[from.nodeId] is EndingNode) return EndingSearch.reachable;
  final key = _StateKey(engine.scenario);
  final seen = {key.of(from)};
  // Breadth first, so that a loop that only counts cannot hide a short route.
  // Every accepted action adds one to the action count, so it also visits
  // states in order of that count: of the states that share a key, the first
  // seen has the most actions left, and can do all that the others can. So
  // leaving the count out of the key cannot lose a route that fits.
  final queue = [from];
  var cut = false;
  for (var i = 0; i < queue.length; i++) {
    // Playthrough.apply refuses from here on.
    if (queue[i].actionCount >= maxHistorySteps) {
      cut = true;
      continue;
    }
    for (final action in _actions(engine, queue[i])) {
      final result = engine.reduce(queue[i], action);
      if (result.rejection != null) continue;
      final next = result.state;
      if (nodes[next.nodeId] is EndingNode) return EndingSearch.reachable;
      if (!seen.add(key.of(next))) continue;
      if (seen.length > maxSearchStates) return EndingSearch.tooLarge;
      queue.add(next);
    }
  }
  return cut ? EndingSearch.historyFull : EndingSearch.unreachable;
}

List<GameAction> _actions(Engine engine, GameState state) {
  final scenario = engine.scenario;
  return switch (scenario.nodes[state.nodeId]!) {
    MessageNode() || CallNode() => const [Continue()],
    ChoiceNode() => [
      for (final option in engine.availableOptions(state))
        ChooseOption(option.id),
    ],
    PuzzleNode(:final puzzle) => switch (scenario.puzzles[puzzle]!) {
      CodePuzzle(:final solutions) => [SubmitCode(solutions.first)],
      OrderPuzzle(:final solution) => [SubmitOrder(solution)],
      ContradictionPuzzle(:final solution) => [SubmitEvidence(solution)],
      ImageComparePuzzle(:final solution) => [SubmitRegion(solution)],
      // For each outcome, only what it requires is right. This reaches every
      // outcome any report can reach, without trying every combination.
      AccusationPuzzle(:final fields, :final outcomes) => [
        for (final outcome in outcomes)
          SubmitAccusation({
            for (final field in fields)
              field.id: outcome.requiresCorrect.contains(field.id)
                  ? field.solution
                  : field.options
                            .where((o) => o.id != field.solution)
                            .firstOrNull
                            ?.id ??
                        field.solution,
          }),
      ],
    },
    BranchNode() || EndingNode() => const [],
  };
}

/// The part of a state that can change later play. Timeline, chapter, hints
/// and the action count cannot.
class _StateKey {
  _StateKey(Scenario scenario) {
    void read(Condition? condition) {
      switch (condition) {
        case AllOf(:final conditions) || AnyOf(:final conditions):
          conditions.forEach(read);
        case Not(condition: final inner):
          read(inner);
        case FlagIs(:final flag, :final value):
          final values = _compared.putIfAbsent(flag, () => []);
          if (value is int) values.add(value);
        case HasEvidence(:final evidence):
          _evidence.add(evidence);
        case Visited(:final node):
          _visited.add(node);
        case PuzzleIsSolved() || ScoreCondition() || null:
          break;
      }
    }

    void write(List<Effect> effects) {
      for (final effect in effects) {
        if (effect case AddToFlag(:final flag, :final by)) {
          if (by > 0) _raised.add(flag);
          if (by < 0) _lowered.add(flag);
        }
      }
    }

    for (final node in scenario.nodes.values) {
      write(node.effects);
      if (node is ChoiceNode) {
        for (final option in node.options) {
          read(option.when);
          write(option.effects);
        }
      } else if (node is BranchNode) {
        for (final branch in node.cases) {
          read(branch.when);
        }
      }
    }
    for (final puzzle in scenario.puzzles.values) {
      write(puzzle.onSolve);
      // What a puzzle needs before it opens.
      if (puzzle case ImageComparePuzzle(:final evidence)) {
        _evidence.addAll(evidence);
      } else if (puzzle case ContradictionPuzzle(:final solution)) {
        _evidence.add(solution);
      }
    }
  }

  /// Flags that conditions read, with the numbers they are compared with.
  final Map<String, List<int>> _compared = {};
  final Set<String> _raised = {};
  final Set<String> _lowered = {};
  final Set<String> _evidence = {};
  final Set<String> _visited = {};

  /// A counter that only rises is the same, to every condition, anywhere above
  /// the largest number it is compared with; and one that only falls, anywhere
  /// below the smallest. So counting loops end.
  Object _flag(String id, Object value) {
    final compared = _compared[id]!;
    if (value is! int || compared.isEmpty) return value;
    final low = compared.reduce((a, b) => a < b ? a : b);
    final high = compared.reduce((a, b) => a > b ? a : b);
    if (!_lowered.contains(id) && value > high) return high + 1;
    if (!_raised.contains(id) && value < low) return low - 1;
    return value;
  }

  String of(GameState state) => jsonEncode([
    state.nodeId,
    [
      for (final MapEntry(key: id, :value) in state.flags.entries)
        if (_compared.containsKey(id)) _flag(id, value),
    ],
    state.evidence.where(_evidence.contains).toList()..sort(),
    state.visited.where(_visited.contains).toList()..sort(),
    state.solvedPuzzles.toList()..sort(),
    state.usedOptions.toList()..sort(),
    state.unlockedThreads.toList()..sort(),
  ]);
}
