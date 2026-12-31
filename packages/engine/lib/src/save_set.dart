/// The save set of one case version: saves written by the real engine and
/// codec, kept so that every later package can be tried against them. Pure;
/// `bin/save_set.dart` writes the file.
///
/// The set is found by a breadth first search over play, with the answers of
/// `searchEnding`: every open option, each puzzle's right answer and one report
/// per outcome. A save is kept when it adds something: a node rested on or
/// passed, an option taken, an ending; and for each puzzle one after a wrong
/// answer, one with every hint and one solved.
///
/// It samples routes. It does not hold every combination of flags, evidence and
/// visited nodes that play can reach.
library;

import 'dart:convert';

import 'actions.dart';
import 'engine.dart';
import 'events.dart';
import 'playthrough.dart';
import 'reachability.dart';
import 'save.dart';
import 'scenario.dart';

/// The run id of every kept save.
const saveSetRunId = 'save-set';

/// Different states the search may see before it gives up.
const maxSaveSetStates = 100000;

class SaveSet {
  SaveSet._(this.saves, this.missing, this.impossible, this.states);

  /// Name to save bytes, sorted by name.
  final Map<String, List<int>> saves;

  /// What the case declares and no kept save covers. A set with any must not be
  /// used.
  final List<String> missing;

  /// Puzzles that no reachable state can answer wrongly, so that the set holds
  /// no save after a wrong answer for them.
  final List<String> impossible;

  /// Different states the search saw.
  final int states;

  /// The file content: one line for each save, `name`, a tab and the save.
  List<int> toLines() => [
    for (final MapEntry(key: name, value: bytes) in saves.entries) ...[
      ...utf8.encode('$name\t'),
      ...bytes,
      10,
    ],
  ];
}

/// Reads [SaveSet.toLines] output as name to save bytes. Throws
/// [FormatException] on anything else.
Map<String, List<int>> readSaveLines(List<int> bytes) {
  final lines = utf8.decode(bytes).split('\n');
  if (lines.removeLast().isNotEmpty || lines.isEmpty) {
    throw const FormatException('not a save set');
  }
  final saves = <String, List<int>>{};
  for (final line in lines) {
    final tab = line.indexOf('\t');
    if (tab < 1 || saves.containsKey(line.substring(0, tab))) {
      throw const FormatException('not a save set');
    }
    saves[line.substring(0, tab)] = utf8.encode(line.substring(tab + 1));
  }
  return saves;
}

SaveSet buildSaveSet(Scenario scenario, {int maxStates = maxSaveSetStates}) {
  final engine = Engine(scenario);
  const codec = SaveCodec();

  final kept = <String, List<int>>{};
  final rested = <String>{};
  final visited = <String>{};
  final taken = <String>{};
  final ended = <String>{};

  void keep(String name, Playthrough game) {
    kept[name] = codec.encode(game);
    rested.add(game.state.nodeId);
    visited.addAll(game.state.visited);
    for (final step in game.history) {
      if (step.action case ChooseOption(:final optionId)) {
        taken.add('${step.nodeId}/$optionId');
      }
    }
    if (scenario.nodes[game.state.nodeId] case EndingNode(:final ending)) {
      ended.add(ending);
    }
  }

  /// Keeps [game] if it shows something no kept save does.
  void offer(Playthrough game) {
    final state = game.state;
    final last = game.history.last;
    final option = switch (last.action) {
      ChooseOption(:final optionId) => '${last.nodeId}/$optionId',
      _ => null,
    };
    final passed = state.visited.where((id) => !visited.contains(id));
    final name = !rested.contains(state.nodeId)
        ? 'node:${state.nodeId}'
        : option != null && !taken.contains(option)
        ? 'option:$option'
        : passed.isNotEmpty
        ? 'through:${passed.first}'
        : null;
    if (name != null) keep(name, game);
  }

  final answered = <String>{};
  final opened = <String, Playthrough>{};

  /// The saves of one puzzle, starting on [game] that rests on it.
  void puzzleSaves(String id, Playthrough game) {
    var current = game;
    final hinted = <String>[];
    while (true) {
      final turn = current.apply(const RequestHint());
      if (turn.result.rejection != null) break;
      current = turn.playthrough;
      hinted.add(id);
    }
    if (hinted.isNotEmpty) keep('puzzle:$id:hints', current);
    final right = searchActions(engine, current.state).first;
    final solved = current.apply(right);
    if (solved.result.rejection == null) {
      keep('puzzle:$id:solved', solved.playthrough);
    }
  }

  // Wrong answers depend on which candidates were collected.
  final key = StateKey(
    scenario,
    alsoEvidence: [
      for (final puzzle in scenario.puzzles.values)
        if (puzzle is ContradictionPuzzle) ...puzzle.candidates,
    ],
  );
  final start = Playthrough.start(engine, runId: saveSetRunId);
  keep('start', start);
  final seen = {key.of(start.state)};
  final queue = [start];
  var cut = false;
  for (var i = 0; i < queue.length && !cut; i++) {
    final game = queue[i];
    if (scenario.nodes[game.state.nodeId] case PuzzleNode(puzzle: final id)) {
      opened.putIfAbsent(id, () => game);
      if (!answered.contains(id)) {
        for (final answer in _wrongAnswers(engine, game, id)) {
          final turn = game.apply(answer);
          if (!turn.result.events.any((e) => e is AnswerIncorrect)) continue;
          answered.add(id);
          keep('puzzle:$id:wrong', turn.playthrough);
          puzzleSaves(id, turn.playthrough);
          break;
        }
      }
    }
    for (final action in searchActions(engine, game.state)) {
      final turn = game.apply(action);
      if (turn.result.rejection != null) continue;
      final next = turn.playthrough;
      // Before states are merged: the same state can take another option.
      offer(next);
      if (!seen.add(key.of(next.state))) continue;
      if (seen.length > maxStates) {
        cut = true;
        break;
      }
      queue.add(next);
    }
  }

  final impossible = <String>[];
  for (final MapEntry(key: id, value: game) in opened.entries) {
    if (answered.contains(id)) continue;
    impossible.add('puzzle $id: no wrong answer');
    puzzleSaves(id, game);
  }

  final missing = <String>[
    if (cut) 'the search stopped at $maxStates states',
    for (final node in scenario.nodes.values) ...[
      // Play never rests on a branch, and passes a solved puzzle.
      if (node is! BranchNode &&
          node is! PuzzleNode &&
          !rested.contains(node.id))
        'no save rests on node ${node.id}',
      if (!visited.contains(node.id)) 'no save passes node ${node.id}',
      if (node is ChoiceNode)
        for (final option in node.options)
          if (!taken.contains('${node.id}/${option.id}'))
            'no save takes option ${node.id}/${option.id}',
    ],
    for (final puzzle in scenario.puzzles.keys) ...[
      if (!kept.containsKey('puzzle:$puzzle:hints'))
        'no save with the hints of puzzle $puzzle',
      if (!kept.containsKey('puzzle:$puzzle:solved'))
        'no save that solved puzzle $puzzle',
    ],
    for (final ending in scenario.endings.keys)
      if (!ended.contains(ending)) 'no save at ending $ending',
  ];

  return SaveSet._(
    {for (final name in kept.keys.toList()..sort()) name: kept[name]!},
    missing,
    impossible,
    seen.length,
  );
}

/// Answers of the right shape for puzzle [id], some of them wrong if any can
/// be. A report has no wrong answer: it is accepted whatever it says.
Iterable<GameAction> _wrongAnswers(
  Engine engine,
  Playthrough game,
  String id,
) => switch (engine.scenario.puzzles[id]!) {
  CodePuzzle(:final solutions) => [
    for (var i = 1; i <= solutions.length + 1; i++) SubmitCode('x' * i),
  ],
  OrderPuzzle(:final solution) => [
    SubmitOrder(solution.reversed.toList()),
    for (var i = 1; i < solution.length; i++)
      SubmitOrder([...solution.skip(i), ...solution.take(i)]),
  ],
  ContradictionPuzzle() => [
    for (final evidence in engine.availableEvidence(game.state))
      SubmitEvidence(evidence),
  ],
  ImageComparePuzzle(:final regions) => [
    for (final region in regions) SubmitRegion(region.id),
  ],
  AccusationPuzzle() => const [],
};
