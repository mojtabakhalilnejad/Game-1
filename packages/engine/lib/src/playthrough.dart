/// A playthrough with its ordered history. Pure.
///
/// The state alone cannot give back the chat, calls and choices in order: it
/// lists each visited node once and no chosen option. So every accepted action
/// is kept with what it showed (ids and text keys, never story text).
library;

import 'dart:convert';

import 'actions.dart';
import 'engine.dart';
import 'events.dart';
import 'limits.dart';
import 'scenario.dart';
import 'state.dart';

/// One entry of the history: the opening, or an accepted action.
class HistoryStep {
  HistoryStep._(
    this.action,
    this.nodeId,
    this.choiceTextKey,
    Iterable<GameEvent> events,
  ) : events = List.unmodifiable(events);

  factory HistoryStep._fromJson(Object? json) {
    final map = _read<Map<String, Object?>>(json);
    final step = HistoryStep._(
      map.containsKey('action') ? GameAction.fromJson(map['action']) : null,
      _read<String?>(map['node']),
      _read<String?>(map['text_key']),
      [
        for (final event in _read<List<Object?>>(map['events']))
          GameEvent.fromJson(event),
      ],
    );
    if ((step.action == null) != (step.nodeId == null) ||
        jsonEncode(step.toJson()) != jsonEncode(map)) {
      throw const FormatException('not a history step');
    }
    return step;
  }

  /// Null for the opening, which is the first step.
  final GameAction? action;

  /// The node the action was taken on. Null for the opening.
  final String? nodeId;

  /// The text key of the chosen option, if [action] is a [ChooseOption].
  final String? choiceTextKey;

  /// What the step showed, in order.
  final List<GameEvent> events;

  Map<String, Object> toJson() => {
    'node': ?nodeId,
    'action': ?action?.toJson(),
    'text_key': ?choiceTextKey,
    'events': [for (final event in events) event.toJson()],
  };

  @override
  String toString() => jsonEncode(toJson());
}

/// An engine, a state and the history that led to it. Immutable.
class Playthrough {
  Playthrough._(
    this.engine,
    this.state,
    Iterable<HistoryStep> history,
    this._base,
    this.runId,
  ) : history = List.unmodifiable(history);

  /// A new playthrough. Its history holds the opening. The engine has no
  /// randomness, so the caller makes the [runId].
  Playthrough.start(Engine engine, {String? runId})
    : this._(engine, engine.start().state, [_opening(engine)], null, runId);

  /// Reads [journalJson] output that belongs to [state], which must already fit
  /// the package.
  ///
  /// With [replay], for a journal written by this case and engine version,
  /// playing it again must show the same and end in exactly [state]. Without,
  /// after an update, the history is kept as it was written, and later replays
  /// start from [state]. Nothing is presented again either way.
  ///
  /// Throws [FormatException] if the journal cannot be used.
  factory Playthrough.restore(
    Engine engine,
    GameState state,
    Object? journalJson, {
    required bool replay,
    String? runId,
  }) {
    final map = _read<Map<String, Object?>>(journalJson);
    final list = _read<List<Object?>>(map['steps']);
    if (list.length > maxHistorySteps + 1) {
      throw const FormatException('history is too long');
    }
    final steps = [for (final step in list) HistoryStep._fromJson(step)];
    if (steps.length != state.actionCount + 1 ||
        steps.first.action != null ||
        steps.skip(1).any((step) => step.action == null)) {
      throw const FormatException('history does not match the action count');
    }

    ({int steps, GameState state})? base;
    if (map.containsKey('base')) {
      final from = _read<Map<String, Object?>>(map['base']);
      base = (
        steps: _read<int>(from['steps']),
        state: GameState.fromJson(from['state']),
      );
      if (from.length != 2 ||
          base.steps < 1 ||
          base.steps > steps.length ||
          base.state.actionCount != base.steps - 1) {
        throw const FormatException('not a replay base');
      }
    }
    if (map.length != (base == null ? 1 : 2)) {
      throw const FormatException('unknown field in a journal');
    }

    if (!replay) {
      return Playthrough._(engine, state, steps, (
        steps: steps.length,
        state: state,
      ), runId);
    }
    var current = base?.state ?? engine.start().state;
    if (base == null && '${steps.first}' != '${_opening(engine)}') {
      throw const FormatException('history has another opening');
    }
    for (var i = base?.steps ?? 1; i < steps.length; i++) {
      final action = steps[i].action!;
      final result = engine.reduce(current, action);
      if (result.rejection != null ||
          '${_step(engine, current, action, result)}' != '${steps[i]}') {
        throw FormatException('step $i does not replay');
      }
      current = result.state;
    }
    if (current != state) {
      throw const FormatException('history does not lead to the state');
    }
    return Playthrough._(engine, state, steps, base, runId);
  }

  final Engine engine;
  final GameState state;

  /// Names this run from start to ending; it is kept in the save envelope, not
  /// in [state]. Null for a run that began without one.
  final String? runId;

  /// The opening and then every accepted action, oldest first.
  final List<HistoryStep> history;

  /// The first `steps` of [history] were played on another version and are not
  /// replayed; [state] after them was this.
  final ({int steps, GameState state})? _base;

  /// Whether part of [history] was played on another case or engine version,
  /// so it cannot be replayed from the start.
  bool get hasReplayBase => _base != null;

  /// The accepted actions, oldest first.
  List<GameAction> get journal => [
    for (final step in history.skip(1)) step.action!,
  ];

  /// Applies [action]. If it is refused, `playthrough` is this one and nothing
  /// is recorded.
  ({Playthrough playthrough, StepResult result}) apply(GameAction action) {
    if (history.length > maxHistorySteps) {
      return (
        playthrough: this,
        result: StepResult.refused(state, Rejection.historyFull),
      );
    }
    final result = engine.reduce(state, action);
    if (result.rejection != null) return (playthrough: this, result: result);
    // A copy, so that the caller cannot change the record afterwards.
    final step = _step(
      engine,
      state,
      GameAction.fromJson(action.toJson()),
      result,
    );
    return (
      playthrough: Playthrough._(
        engine,
        result.state,
        [...history, step],
        _base,
        runId,
      ),
      result: result,
    );
  }

  /// The history in the plain form a save holds.
  Map<String, Object> journalJson() => {
    if (_base case final base?)
      'base': {'steps': base.steps, 'state': base.state.toJson()},
    'steps': [for (final step in history) step.toJson()],
  };

  static HistoryStep _opening(Engine engine) =>
      HistoryStep._(null, null, null, engine.start().events);

  /// [result] is the accepted result of [action] on [before].
  static HistoryStep _step(
    Engine engine,
    GameState before,
    GameAction action,
    StepResult result,
  ) => HistoryStep._(action, before.nodeId, switch ((
    engine.scenario.nodes[before.nodeId],
    action,
  )) {
    (final ChoiceNode node, ChooseOption(:final optionId)) =>
      node.options.firstWhere((o) => o.id == optionId).textKey,
    _ => null,
  }, result.events);
}

T _read<T>(Object? value) =>
    value is T ? value : throw FormatException('expected $T in a journal');
