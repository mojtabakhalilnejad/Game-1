/// The report card of a finished playthrough, by the rubric of its case. Pure:
/// no clock or randomness, and nothing is stored, so a save needs no change.
///
/// The stored state is not trusted: the journal is played again from the start,
/// and every criterion is judged on the state just before the accusation was
/// submitted, so nothing learned after it can score. Without an accusation, on
/// the state at the ending.
library;

import 'actions.dart';
import 'conditions.dart';
import 'events.dart';
import 'playthrough.dart';
import 'scenario.dart';
import 'state.dart';
import 'version.dart';

sealed class ScoreResult {
  const ScoreResult();
}

final class Scored extends ScoreResult {
  Scored._({
    required this.sections,
    required this.caseVersion,
    required this.engineVersion,
    required this.rubricVersion,
  });
  final List<SectionScore> sections;
  final String caseVersion;
  final String engineVersion;
  final int rubricVersion;

  /// Out of [scoreTotal].
  int get total => sections.fold(0, (sum, s) => sum + s.points);
}

enum NoScore {
  /// The case gives no score.
  noRubric,

  /// The playthrough does not rest on an ending.
  notFinished,

  /// Some of it was played on another case or engine version.
  versionsChanged,

  /// Playing the journal again does not lead to the state.
  journalDoesNotReplay,
}

final class NotScored extends ScoreResult {
  const NotScored(this.reason);
  final NoScore reason;
}

class SectionScore {
  SectionScore._(this.id, this.titleKey, this.criteria);
  final String id;
  final String titleKey;
  final List<CriterionScore> criteria;

  int get points => criteria.fold(0, (sum, c) => sum + (c.met ? c.points : 0));
  int get max => criteria.fold(0, (sum, c) => sum + c.points);
}

class CriterionScore {
  CriterionScore._(ScoreCriterion criterion, this.met)
    : id = criterion.id,
      points = criterion.points,
      metKey = criterion.metKey,
      missedKey = criterion.missedKey;
  final String id;

  /// What it is worth, whether met or not.
  final int points;
  final bool met;
  final String? metKey;
  final String? missedKey;
}

/// Never throws for a playthrough of a loaded package.
ScoreResult scoreOf(Playthrough playthrough) {
  final engine = playthrough.engine;
  final scenario = engine.scenario;
  final scoring = scenario.scoring;
  if (scoring == null) return const NotScored(NoScore.noRubric);
  if (playthrough.hasReplayBase) {
    return const NotScored(NoScore.versionsChanged);
  }

  var state = engine.start().state;
  final wrong = <String, int>{};
  // What is judged, if a report was submitted.
  GameState? beforeReport;
  var wrongBeforeReport = const <String, int>{};
  var right = const <String>{};
  for (final action in playthrough.journal) {
    final result = engine.reduce(state, action);
    if (result.rejection != null) {
      return const NotScored(NoScore.journalDoesNotReplay);
    }
    for (final event in result.events) {
      if (event case AnswerIncorrect(:final puzzleId)) {
        wrong[puzzleId] = (wrong[puzzleId] ?? 0) + 1;
      }
    }
    if (action is SubmitAccusation) {
      // Accepted, so the player was on the accusation.
      final node = scenario.nodes[state.nodeId]! as PuzzleNode;
      final puzzle = scenario.puzzles[node.puzzle]! as AccusationPuzzle;
      beforeReport = state;
      wrongBeforeReport = Map.of(wrong);
      right = {
        for (final field in puzzle.fields)
          if (action.answers[field.id] == field.solution) field.id,
      };
    }
    state = result.state;
  }
  if (state != playthrough.state) {
    return const NotScored(NoScore.journalDoesNotReplay);
  }
  if (scenario.nodes[state.nodeId] is! EndingNode) {
    return const NotScored(NoScore.notFinished);
  }

  final judged = beforeReport ?? state;
  final counted = beforeReport == null ? wrong : wrongBeforeReport;
  bool met(Condition condition) => conditionHolds(
    condition,
    flags: judged.flags,
    evidence: judged.evidence,
    solvedPuzzles: judged.solvedPuzzles,
    visited: judged.visited,
    score: (c) => switch (c) {
      WrongAnswersAtMost(:final puzzle, :final count) =>
        judged.solvedPuzzles.contains(puzzle) &&
            (counted[puzzle] ?? 0) <= count,
      ReportCorrect(:final fields) => fields.every(right.contains),
    },
  );

  return Scored._(
    sections: List.unmodifiable([
      for (final section in scoring.sections)
        SectionScore._(
          section.id,
          section.titleKey,
          List.unmodifiable([
            for (final criterion in section.criteria)
              CriterionScore._(criterion, met(criterion.when)),
          ]),
        ),
    ]),
    caseVersion: scenario.info.version,
    engineVersion: engineVersion,
    rubricVersion: scoring.version,
  );
}
