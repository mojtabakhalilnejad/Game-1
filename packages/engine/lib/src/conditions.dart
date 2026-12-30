/// The one meaning of a condition, for play and for scoring. Not exported.
library;

import 'scenario.dart';

/// Whether [condition] holds. [score] answers the conditions only a score may
/// use; play passes none, as the loader keeps them out of everything it reads.
bool conditionHolds(
  Condition condition, {
  required Map<String, Object> flags,
  required List<String> evidence,
  required List<String> solvedPuzzles,
  required List<String> visited,
  bool Function(ScoreCondition)? score,
}) {
  bool holds(Condition c) => switch (c) {
    AllOf(:final conditions) => conditions.every(holds),
    AnyOf(:final conditions) => conditions.any(holds),
    Not(condition: final inner) => !holds(inner),
    FlagIs(:final flag, :final op, :final value) => switch (op) {
      FlagOp.eq => flags[flag] == value,
      FlagOp.gte => (flags[flag]! as int) >= (value as int),
      FlagOp.lte => (flags[flag]! as int) <= (value as int),
    },
    HasEvidence(evidence: final id) => evidence.contains(id),
    PuzzleIsSolved(:final puzzle) => solvedPuzzles.contains(puzzle),
    Visited(:final node) => visited.contains(node),
    ScoreCondition() => score!(c),
  };
  return holds(condition);
}
