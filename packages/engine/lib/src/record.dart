/// The local player's profile, finished runs and personal record (ADR 0003).
/// Pure: ids and times are made by the caller and passed in as text.
library;

import 'playthrough.dart';
import 'scenario.dart';
import 'score.dart';
import 'version.dart';

/// A nickname is at most this many user-visible characters.
const maxNicknameLength = 24;

/// Bounds what a few visible characters can carry, such as stacked marks.
const _maxNicknameRunes = 200;

/// Why a finished run does not count in the player's own record.
enum NotCounted {
  /// The run has no id: it began before runs had one. It is not recorded.
  noRunId,

  /// The profile was deleted while this run existed. It is not recorded.
  profileDeleted,

  /// Some of it was played on another case or engine version.
  versionsChanged,

  /// The case gives no score.
  noRubric,

  /// Playing the journal again does not lead to the state.
  journalDoesNotReplay,
}

class SectionResult {
  const SectionResult(this.id, this.points, this.max);

  factory SectionResult._fromJson(Object? json) {
    final map = _as<Map<String, Object?>>(json);
    final points = _as<int>(map['points']);
    final max = _as<int>(map['max']);
    if (map.length != 3 ||
        max < 1 ||
        max > scoreTotal ||
        points < 0 ||
        points > max) {
      throw const FormatException('not a section of a result');
    }
    return SectionResult(_as<String>(map['id']), points, max);
  }
  final String id;
  final int points;
  final int max;

  Map<String, Object> toJson() => {'id': id, 'points': points, 'max': max};
}

/// One finished run. Never changed once recorded.
class RunResult {
  const RunResult({
    required this.runId,
    required this.playerId,
    required this.caseId,
    required this.caseVersion,
    required this.rubricVersion,
    required this.rubricSha256,
    required this.engineVersion,
    required this.endingId,
    required this.sections,
    required this.total,
    required this.notCounted,
    required this.finishedAt,
    this.hintPoints = 0,
  });

  /// Throws [FormatException], also for fields that contradict each other:
  /// such a result was not made by [resultOf].
  factory RunResult.fromJson(Object? json) {
    final map = _as<Map<String, Object?>>(json);
    final status = _as<String>(map['status']);
    final reason = map['reason'] == null
        ? null
        : NotCounted.values.asNameMap()[map['reason']] ??
              (throw const FormatException('unknown reason'));
    final total = _as<int?>(map['total']);
    final hintPoints = _as<int>(map['hint_points']);
    final rubricVersion = _as<int?>(map['rubric_version']);
    final rubricSha256 = _as<String?>(map['rubric_sha256']);
    final sections = [
      for (final section in _as<List<Object?>>(map['sections']))
        SectionResult._fromJson(section),
    ];
    // Whether it counts or not.
    if (rubricVersion != null && rubricVersion < 1 ||
        rubricSha256 != null && !_sha256Form.hasMatch(rubricSha256)) {
      throw const FormatException('not a rubric');
    }
    final hasRubric = rubricVersion != null && rubricSha256 != null;
    final consistent = switch (reason) {
      // A score: sections, less the hints, that make up the total.
      null =>
        hasRubric &&
            sections.isNotEmpty &&
            {for (final s in sections) s.id}.length == sections.length &&
            hintPoints >= 0 &&
            hintPoints <= scoreTotal &&
            _less(sections.fold(0, (sum, s) => sum + s.points), hintPoints) ==
                total &&
            sections.fold(0, (sum, s) => sum + s.max) == scoreTotal,
      // No score. Only a case without a rubric gives none.
      NotCounted.noRubric ||
      NotCounted.versionsChanged ||
      NotCounted.journalDoesNotReplay =>
        total == null &&
            hintPoints == 0 &&
            sections.isEmpty &&
            (rubricVersion == null) == (rubricSha256 == null) &&
            hasRubric == (reason != NotCounted.noRubric),
      // Such runs are never recorded.
      NotCounted.noRunId || NotCounted.profileDeleted => false,
    };
    if (map.length != 14 ||
        status != (reason == null ? 'counted' : 'not_counted') ||
        !consistent) {
      throw const FormatException('not a result');
    }
    return RunResult(
      runId: _as<String>(map['run_id']),
      playerId: _as<String>(map['player_id']),
      caseId: _as<String>(map['case_id']),
      caseVersion: _as<String>(map['case_version']),
      rubricVersion: rubricVersion,
      rubricSha256: rubricSha256,
      engineVersion: _as<String>(map['engine_version']),
      endingId: _as<String>(map['ending_id']),
      sections: List.unmodifiable(sections),
      total: total,
      hintPoints: hintPoints,
      notCounted: reason,
      finishedAt: _as<String>(map['finished_at']),
    );
  }

  final String runId;
  final String playerId;
  final String caseId;
  final String caseVersion;

  /// Null if the case had no rubric.
  final int? rubricVersion;
  final String? rubricSha256;
  final String engineVersion;
  final String endingId;

  /// Empty, and [total] null, if no score could be given.
  final List<SectionResult> sections;
  final int? total;

  /// What hints took off the sections to give [total].
  final int hintPoints;

  /// Null if the run counts.
  final NotCounted? notCounted;
  bool get counted => notCounted == null;

  /// The phone's clock, for display only; it orders nothing.
  final String finishedAt;

  Map<String, Object?> toJson() => {
    'run_id': runId,
    'player_id': playerId,
    'case_id': caseId,
    'case_version': caseVersion,
    'rubric_version': rubricVersion,
    'rubric_sha256': rubricSha256,
    'engine_version': engineVersion,
    'ending_id': endingId,
    'sections': [for (final section in sections) section.toJson()],
    'total': total,
    'hint_points': hintPoints,
    'status': counted ? 'counted' : 'not_counted',
    'reason': notCounted?.name,
    'finished_at': finishedAt,
  };
}

/// The result of [playthrough], or null if it has no run id or has not reached
/// an ending. Replays the whole history, so run it off the UI isolate.
RunResult? resultOf(
  Playthrough playthrough, {
  required String playerId,
  required String finishedAt,
}) {
  final runId = playthrough.runId;
  final scenario = playthrough.engine.scenario;
  final node = scenario.nodes[playthrough.state.nodeId];
  if (runId == null || node is! EndingNode) return null;
  final score = scoreOf(playthrough);
  final scored = score is Scored ? score : null;
  return RunResult(
    runId: runId,
    playerId: playerId,
    caseId: playthrough.state.caseId,
    caseVersion: playthrough.state.caseVersion,
    rubricVersion: scenario.scoring?.version,
    rubricSha256: scenario.scoring?.sha256,
    engineVersion: engineVersion,
    endingId: node.ending,
    sections: List.unmodifiable([
      for (final s in scored?.sections ?? const <SectionScore>[])
        SectionResult(s.id, s.points, s.max),
    ]),
    total: scored?.total,
    hintPoints: scored?.hintPoints ?? 0,
    notCounted: switch (score) {
      Scored() => null,
      NotScored(:final reason) => switch (reason) {
        NoScore.noRubric => NotCounted.noRubric,
        NoScore.versionsChanged => NotCounted.versionsChanged,
        // notFinished cannot happen: the state rests on an ending.
        NoScore.journalDoesNotReplay ||
        NoScore.notFinished => NotCounted.journalDoesNotReplay,
      },
    },
    finishedAt: finishedAt,
  );
}

/// Best per case, total and average.
class PersonalRecord {
  /// [results] in the order they were recorded, which decides a tie.
  /// [rubrics] is the current rubric hash of each case that has one.
  PersonalRecord(Iterable<RunResult> results, this.rubrics)
    : history = List.unmodifiable(results) {
    final best = <String, RunResult>{};
    for (final result in history) {
      if (!result.counted || !isCurrent(result)) continue;
      final held = best[result.caseId];
      if (held == null || result.total! > held.total!) {
        best[result.caseId] = result;
      }
    }
    this.best = Map.unmodifiable(best);
  }

  /// An average is shown from this many cases on.
  static const casesForAverage = 3;

  /// Every result, oldest first.
  final List<RunResult> history;
  final Map<String, String> rubrics;

  /// By case id.
  late final Map<String, RunResult> best;

  /// Whether [result] was scored by the rubric its case has now.
  bool isCurrent(RunResult result) =>
      result.rubricSha256 != null &&
      rubrics[result.caseId] == result.rubricSha256;

  /// The sum of the best of each case.
  int get total => best.values.fold(0, (sum, r) => sum + r.total!);

  /// The mean of the bests, or null below [casesForAverage] cases.
  double? get average =>
      best.length < casesForAverage ? null : total / best.length;
}

/// [text] trimmed, or empty for no nickname. Null if it cannot be one: it has a
/// control, line break or text direction character, or is too long. [length]
/// counts user-visible characters.
String? cleanNickname(String text, int Function(String) length) {
  final trimmed = text.trim();
  for (final c in trimmed.runes) {
    if (c < 0x20 ||
        (c >= 0x7f && c <= 0x9f) ||
        c == 0x061c ||
        c == 0x200e ||
        c == 0x200f ||
        (c >= 0x2028 && c <= 0x202e) ||
        (c >= 0x2066 && c <= 0x2069) ||
        (c >= 0xd800 && c <= 0xdfff)) {
      return null;
    }
  }
  // Only joiners and other invisible characters.
  if (trimmed.runes.every(
    (c) => (c >= 0x200b && c <= 0x200d) || (c >= 0x2060 && c <= 0x2064),
  )) {
    return '';
  }
  return trimmed.runes.length > _maxNicknameRunes ||
          length(trimmed) > maxNicknameLength
      ? null
      : trimmed;
}

int _less(int points, int cost) => points > cost ? points - cost : 0;

final _sha256Form = RegExp(r'^[0-9a-f]{64}$');

T _as<T>(Object? value) =>
    value is T ? value : throw FormatException('expected $T in a record');
