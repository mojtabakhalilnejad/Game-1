/// What the UI should present after an action. The set is closed.
sealed class GameEvent {
  const GameEvent();

  /// Reads [toJson] output, for a saved history. Throws [FormatException] on
  /// any other shape.
  factory GameEvent.fromJson(Object? json) {
    T read<T>(Object? value) =>
        value is T ? value : throw FormatException('expected $T in an event');
    final map = read<Map<String, Object?>>(json);
    String text(String key) => read<String>(map[key]);
    final event = switch (map['type']) {
      'message' => MessageShown(
        nodeId: text('node'),
        threadId: text('thread'),
        from: text('from'),
        textKey: text('text_key'),
        assetId: read<String?>(map['asset']),
      ),
      'call' => CallReceived(
        nodeId: text('node'),
        from: text('from'),
        transcriptKey: text('transcript_key'),
        assetId: read<String?>(map['asset']),
      ),
      'choice' => ChoiceOffered(text('node'), text('thread'), [
        for (final id in read<List<Object?>>(map['options'])) read<String>(id),
      ]),
      'puzzle' => PuzzleOpened(text('node'), text('puzzle')),
      'hint' => HintRevealed(
        text('puzzle'),
        read(map['number']),
        text('text_key'),
      ),
      'answer_incorrect' => AnswerIncorrect(text('puzzle')),
      'puzzle_solved' => PuzzleSolved(text('puzzle')),
      'evidence_added' => EvidenceAdded(text('evidence')),
      'timeline_revealed' => TimelineRevealed(text('entry')),
      'thread_unlocked' => ThreadUnlocked(text('thread')),
      'chapter' => ChapterEntered(text('chapter')),
      'ending' => EndingReached(text('node'), text('ending')),
      final type => throw FormatException("unknown event type '$type'"),
    };
    if (map.length != event.toJson().length) {
      throw const FormatException('unknown field in an event');
    }
    return event;
  }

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
