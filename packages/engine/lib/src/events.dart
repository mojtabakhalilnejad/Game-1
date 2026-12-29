/// What the UI should present after an action. The set is closed.
sealed class GameEvent {
  const GameEvent();

  Map<String, Object> toJson();

  @override
  String toString() => '${toJson()}';
}

final class MessageShown extends GameEvent {
  const MessageShown({
    required this.nodeId,
    required this.threadId,
    required this.from,
    required this.textKey,
    this.assetId,
  });
  final String nodeId;
  final String threadId;
  final String from;
  final String textKey;
  final String? assetId;

  @override
  Map<String, Object> toJson() => {
    'type': 'message',
    'node': nodeId,
    'thread': threadId,
    'from': from,
    'text_key': textKey,
    'asset': ?assetId,
  };
}

final class CallReceived extends GameEvent {
  const CallReceived({
    required this.nodeId,
    required this.from,
    required this.transcriptKey,
    this.assetId,
  });
  final String nodeId;
  final String from;
  final String transcriptKey;
  final String? assetId;

  @override
  Map<String, Object> toJson() => {
    'type': 'call',
    'node': nodeId,
    'from': from,
    'transcript_key': transcriptKey,
    'asset': ?assetId,
  };
}

final class ChoiceOffered extends GameEvent {
  ChoiceOffered(this.nodeId, this.threadId, Iterable<String> optionIds)
    : optionIds = List.unmodifiable(optionIds);
  final String nodeId;
  final String threadId;

  /// Only the options the player can choose now.
  final List<String> optionIds;

  @override
  Map<String, Object> toJson() => {
    'type': 'choice',
    'node': nodeId,
    'thread': threadId,
    'options': optionIds,
  };
}

final class PuzzleOpened extends GameEvent {
  const PuzzleOpened(this.nodeId, this.puzzleId);
  final String nodeId;
  final String puzzleId;

  @override
  Map<String, Object> toJson() => {
    'type': 'puzzle',
    'node': nodeId,
    'puzzle': puzzleId,
  };
}

/// The hint the player just asked for.
final class HintRevealed extends GameEvent {
  const HintRevealed(this.puzzleId, this.number, this.textKey);
  final String puzzleId;

  /// Counts from 1.
  final int number;
  final String textKey;

  @override
  Map<String, Object> toJson() => {
    'type': 'hint',
    'puzzle': puzzleId,
    'number': number,
    'text_key': textKey,
  };
}

/// A wrong answer; the player may try again.
final class AnswerIncorrect extends GameEvent {
  const AnswerIncorrect(this.puzzleId);
  final String puzzleId;

  @override
  Map<String, Object> toJson() => {
    'type': 'answer_incorrect',
    'puzzle': puzzleId,
  };
}

/// A right answer, or a submitted accusation whatever its content.
final class PuzzleSolved extends GameEvent {
  const PuzzleSolved(this.puzzleId);
  final String puzzleId;

  @override
  Map<String, Object> toJson() => {'type': 'puzzle_solved', 'puzzle': puzzleId};
}

final class EvidenceAdded extends GameEvent {
  const EvidenceAdded(this.evidenceId);
  final String evidenceId;

  @override
  Map<String, Object> toJson() => {
    'type': 'evidence_added',
    'evidence': evidenceId,
  };
}

final class TimelineRevealed extends GameEvent {
  const TimelineRevealed(this.entryId);
  final String entryId;

  @override
  Map<String, Object> toJson() => {
    'type': 'timeline_revealed',
    'entry': entryId,
  };
}

final class ThreadUnlocked extends GameEvent {
  const ThreadUnlocked(this.threadId);
  final String threadId;

  @override
  Map<String, Object> toJson() => {
    'type': 'thread_unlocked',
    'thread': threadId,
  };
}

final class ChapterEntered extends GameEvent {
  const ChapterEntered(this.chapterId);
  final String chapterId;

  @override
  Map<String, Object> toJson() => {'type': 'chapter', 'chapter': chapterId};
}

final class EndingReached extends GameEvent {
  const EndingReached(this.nodeId, this.endingId);
  final String nodeId;
  final String endingId;

  @override
  Map<String, Object> toJson() => {
    'type': 'ending',
    'node': nodeId,
    'ending': endingId,
  };
}
