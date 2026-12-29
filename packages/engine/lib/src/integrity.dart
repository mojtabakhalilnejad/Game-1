/// The one check that a [GameState] belongs to a package and can be played.
/// The engine runs it before using a state, and save restoring can reuse it.
library;

import 'limits.dart';
import 'scenario.dart';
import 'state.dart';

enum StateProblem {
  otherCase,
  otherVersion,

  /// Names something the package does not have.
  unknownId,

  /// Repeated entries, a wrong flag, or a place play cannot be in.
  invalid,
}

/// Null if [state] fits [scenario]. Linear in the size of the state. It does
/// not prove that a route of play leads to the state.
({StateProblem problem, String detail})? checkState(
  GameState state,
  Scenario scenario,
) {
  ({StateProblem problem, String detail}) unknown(String detail) =>
      (problem: StateProblem.unknownId, detail: detail);
  ({StateProblem problem, String detail}) invalid(String detail) =>
      (problem: StateProblem.invalid, detail: detail);

  if (state.caseId != scenario.info.id) {
    return (problem: StateProblem.otherCase, detail: state.caseId);
  }
  if (state.caseVersion != scenario.info.version) {
    return (problem: StateProblem.otherVersion, detail: state.caseVersion);
  }

  final node = scenario.nodes[state.nodeId];
  if (node == null) return unknown("node '${state.nodeId}'");
  if (node is BranchNode) return invalid("resting on branch '${node.id}'");
  if (!scenario.chapters.containsKey(state.chapterId)) {
    return unknown("chapter '${state.chapterId}'");
  }

  for (final (name, ids, pool) in <(String, List<String>, Map<String, Object>)>[
    ('evidence', state.evidence, scenario.evidence),
    ('timeline', state.timeline, scenario.timeline),
    ('threads', state.unlockedThreads, scenario.threads),
    ('visited', state.visited, scenario.nodes),
    ('solved_puzzles', state.solvedPuzzles, scenario.puzzles),
  ]) {
    final seen = <String>{};
    for (final id in ids) {
      if (!pool.containsKey(id)) return unknown("'$id' in $name");
      if (!seen.add(id)) return invalid("'$id' repeated in $name");
    }
  }

  final used = <String>{};
  for (final entry in state.usedOptions) {
    final parts = entry.split('/');
    final owner = parts.length == 2 ? scenario.nodes[parts[0]] : null;
    final option = owner is ChoiceNode
        ? owner.options.where((o) => o.id == parts[1]).firstOrNull
        : null;
    if (option == null) return unknown("option '$entry'");
    if (!option.once) return invalid("option '$entry' is never used up");
    if (!used.add(entry)) return invalid("'$entry' repeated in used_options");
  }

  for (final id in state.flags.keys) {
    if (!scenario.flags.containsKey(id)) return unknown("flag '$id'");
  }
  for (final MapEntry(key: id, value: initial) in scenario.flags.entries) {
    final value = state.flags[id];
    if (value.runtimeType != initial.runtimeType ||
        (value is int && !isSafeInteger(value))) {
      return invalid("flag '$id' is missing, mistyped or out of range");
    }
  }

  for (final MapEntry(key: id, value: count) in state.hintsUsed.entries) {
    final puzzle = scenario.puzzles[id];
    if (puzzle == null) return unknown("puzzle '$id' in hints");
    if (count < 1 || count > puzzle.hints.length) {
      return invalid("$count hints used of puzzle '$id'");
    }
  }

  if (state.actionCount < 0 || !isSafeInteger(state.actionCount)) {
    return invalid('action count ${state.actionCount}');
  }
  return null;
}
