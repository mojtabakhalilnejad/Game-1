/// What a player can do. The set is closed.
sealed class GameAction {
  const GameAction();

  /// Reads [toJson] output. Throws [FormatException] on any other shape.
  factory GameAction.fromJson(Object? json) {
    T read<T>(Object? value) =>
        value is T ? value : throw FormatException('expected $T in an action');
    final map = read<Map<String, Object?>>(json);
    final action = switch (map['type']) {
      'continue' => const Continue(),
      'hint' => const RequestHint(),
      'choose' => ChooseOption(read(map['option'])),
      'code' => SubmitCode(read(map['text'])),
      'order' => SubmitOrder(
        List.unmodifiable([
          for (final item in read<List<Object?>>(map['items']))
            read<String>(item),
        ]),
      ),
      'evidence' => SubmitEvidence(read(map['evidence'])),
      'region' => SubmitRegion(read(map['region'])),
      'accusation' => SubmitAccusation(
        Map.unmodifiable({
          for (final e in read<Map<String, Object?>>(map['answers']).entries)
            e.key: read<String>(e.value),
        }),
      ),
      final type => throw FormatException("unknown action type '$type'"),
    };
    if (map.length != action.toJson().length) {
      throw const FormatException('unknown field in an action');
    }
    return action;
  }

  Map<String, Object> toJson();
}

/// Moves past a message or a call.
final class Continue extends GameAction {
  const Continue();

  @override
  Map<String, Object> toJson() => {'type': 'continue'};
}

final class ChooseOption extends GameAction {
  const ChooseOption(this.optionId);
  final String optionId;

  @override
  Map<String, Object> toJson() => {'type': 'choose', 'option': optionId};
}

/// Asks for the next hint of the puzzle the player is on.
final class RequestHint extends GameAction {
  const RequestHint();

  @override
  Map<String, Object> toJson() => {'type': 'hint'};
}

/// Answers a `code` puzzle.
final class SubmitCode extends GameAction {
  const SubmitCode(this.text);
  final String text;

  @override
  Map<String, Object> toJson() => {'type': 'code', 'text': text};
}

/// Answers an `order` puzzle with every item id.
final class SubmitOrder extends GameAction {
  const SubmitOrder(this.itemIds);
  final List<String> itemIds;

  @override
  Map<String, Object> toJson() => {'type': 'order', 'items': itemIds};
}

/// Answers a `contradiction` puzzle.
final class SubmitEvidence extends GameAction {
  const SubmitEvidence(this.evidenceId);
  final String evidenceId;

  @override
  Map<String, Object> toJson() => {'type': 'evidence', 'evidence': evidenceId};
}

/// Answers an `image_compare` puzzle.
final class SubmitRegion extends GameAction {
  const SubmitRegion(this.regionId);
  final String regionId;

  @override
  Map<String, Object> toJson() => {'type': 'region', 'region': regionId};
}

/// Files the report: one option id per field id. Possible once.
final class SubmitAccusation extends GameAction {
  const SubmitAccusation(this.answers);
  final Map<String, String> answers;

  @override
  Map<String, Object> toJson() => {'type': 'accusation', 'answers': answers};
}
