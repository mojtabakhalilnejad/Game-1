import 'dart:convert';

/// Everything a playthrough has done. Immutable, comparable, plain JSON.
///
/// This is not yet a save file: save version and engine version come with the
/// save task.
class GameState {
  GameState({
    required this.caseId,
    required this.caseVersion,
    required this.nodeId,
    required this.chapterId,
    required Map<String, Object> flags,
    required Iterable<String> evidence,
    required Iterable<String> timeline,
    required Iterable<String> unlockedThreads,
    required Iterable<String> visited,
    required Iterable<String> usedOptions,
    required Iterable<String> solvedPuzzles,
    required Map<String, int> hintsUsed,
    required this.actionCount,
  }) : flags = Map.unmodifiable({
         for (final key in flags.keys.toList()..sort()) key: flags[key]!,
       }),
       evidence = List.unmodifiable(evidence),
       timeline = List.unmodifiable(timeline),
       unlockedThreads = List.unmodifiable(unlockedThreads),
       visited = List.unmodifiable(visited),
       usedOptions = List.unmodifiable(usedOptions),
       solvedPuzzles = List.unmodifiable(solvedPuzzles),
       hintsUsed = Map.unmodifiable({
         for (final key in hintsUsed.keys.toList()..sort())
           key: hintsUsed[key]!,
       });

  /// Reads [toJson] output. Throws [FormatException] on any other shape.
  factory GameState.fromJson(Object? json) {
    T read<T>(Object? value) => value is T
        ? value
        : throw FormatException('expected $T in a game state');
    final map = read<Map<String, Object?>>(json);
    List<String> strings(String key) => [
      for (final item in read<List<Object?>>(map[key])) read<String>(item),
    ];
    final state = GameState(
      caseId: read(map['case_id']),
      caseVersion: read(map['case_version']),
      nodeId: read(map['node']),
      chapterId: read(map['chapter']),
      flags: {
        for (final entry in read<Map<String, Object?>>(map['flags']).entries)
          entry.key: switch (entry.value) {
            final bool value => value,
            final int value => value,
            _ => throw const FormatException('flag is not bool or int'),
          },
      },
      evidence: strings('evidence'),
      timeline: strings('timeline'),
      unlockedThreads: strings('threads'),
      visited: strings('visited'),
      usedOptions: strings('used_options'),
      solvedPuzzles: strings('solved_puzzles'),
      hintsUsed: {
        for (final entry in read<Map<String, Object?>>(map['hints']).entries)
          entry.key: switch (entry.value) {
            final int count when count > 0 => count,
            _ => throw const FormatException('hint count is not positive'),
          },
      },
      actionCount: read(map['actions']),
    );
    if (map.length != state.toJson().length) {
      throw const FormatException('unknown field in a game state');
    }
    return state;
  }

  final String caseId;
  final String caseVersion;

  /// The node the player is on.
  final String nodeId;
  final String chapterId;

  /// Sorted by id; values are `bool` or `int`.
  final Map<String, Object> flags;

  /// In the order collected.
  final List<String> evidence;
  final List<String> timeline;
  final List<String> unlockedThreads;
  final List<String> visited;

  /// Chosen `once` options, as `nodeId/optionId`.
  final List<String> usedOptions;
  final List<String> solvedPuzzles;

  /// Puzzle id to the number of hints revealed; puzzles with none are absent.
  /// Sorted by id.
  final Map<String, int> hintsUsed;

  /// Accepted actions so far.
  final int actionCount;

  Map<String, Object> toJson() => {
    'case_id': caseId,
    'case_version': caseVersion,
    'node': nodeId,
    'chapter': chapterId,
    'flags': flags,
    'evidence': evidence,
    'timeline': timeline,
    'threads': unlockedThreads,
    'visited': visited,
    'used_options': usedOptions,
    'solved_puzzles': solvedPuzzles,
    'hints': hintsUsed,
    'actions': actionCount,
  };

  @override
  bool operator ==(Object other) =>
      other is GameState && jsonEncode(toJson()) == jsonEncode(other.toJson());

  @override
  int get hashCode => jsonEncode(toJson()).hashCode;

  @override
  String toString() => jsonEncode(toJson());
}
