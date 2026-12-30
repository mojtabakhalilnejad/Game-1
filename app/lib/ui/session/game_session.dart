/// One case being played: loads, applies actions and saves.
library;

import 'dart:async';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter/foundation.dart';

import '../../access/case_access.dart';
import 'case_bundle.dart';
import 'player_profile.dart';
import 'projection.dart';
import 'record_standing.dart';

sealed class SessionState {
  const SessionState();

  /// Null when there is nothing to show.
  Playthrough? get game => null;

  /// Why the newest progress is not on disk, or null. Play goes on; offer
  /// [GameSession.retry].
  SaveProblem? get unsaved => null;
}

final class SessionLoading extends SessionState {
  const SessionLoading();
}

/// The saves cannot be used and were left as they are. Offer
/// [GameSession.retry] and [GameSession.startOver].
final class SessionRefused extends SessionState {
  const SessionRefused(this.problem);
  final SaveProblem problem;
}

final class SessionPlaying extends SessionState {
  const SessionPlaying(this.game, {this.unsaved});
  @override
  final Playthrough game;
  @override
  final SaveProblem? unsaved;

  /// Pass to [GameSession.apply] with an action chosen on this state.
  int get step => game.state.actionCount;
}

final class SessionEnded extends SessionState {
  const SessionEnded(this.game, this.endingId, {this.unsaved});
  @override
  final Playthrough game;
  final String endingId;
  @override
  final SaveProblem? unsaved;
}

/// No more actions fit. With a [game] its history can be read; without one (an
/// updated case refused the save) it cannot. Offer [GameSession.startOver].
final class SessionHistoryFull extends SessionState {
  const SessionHistoryFull({this.game, this.unsaved});
  @override
  final Playthrough? game;
  @override
  final SaveProblem? unsaved;
}

/// The report card of a finished game, once it has been worked out.
class Report {
  const Report(this.score);

  /// Null if it could not be worked out.
  final ScoreResult? score;
}

/// Listen for changes of [state] and [threads].
///
/// Each accepted action is written at once, without blocking the next frame on
/// disk. Pausing the app needs no handling: the write goes on, and if Android
/// kills the process first, the previous save is still whole.
class GameSession extends ChangeNotifier {
  /// Use one [SaveFiles] for the whole app: it keeps reads and writes in order.
  /// Without a [profile] finished runs are not recorded; without [access]
  /// nothing is locked.
  GameSession(this.bundle, this.saves, {this.profile, this.access}) {
    profile?.attach(this);
    access?.addListener(_onAccess);
  }

  final CaseBundle bundle;
  final SaveFiles saves;
  final PlayerProfile? profile;
  final CaseAccess? access;

  /// A locked case is neither loaded nor started (ADR 0004).
  bool get isLocked => switch (access?.stateOf(bundle.scenario.info.id)) {
    null || CaseOpen() => false,
    _ => true,
  };

  /// [open] was asked for while locked.
  bool _waiting = false;

  void _onAccess() {
    if (_waiting && !isLocked) unawaited(open());
  }

  SessionState _state = const SessionLoading();
  SessionState get state => _state;

  /// The newest save was unreadable and the one before it was loaded.
  bool get recoveredFromBackup => _recovered;
  bool _recovered = false;

  /// Unsubmitted puzzle answers, by puzzle id, so that leaving a puzzle does
  /// not lose them. In memory only.
  final Map<String, Object> drafts = {};

  // Read marks live in memory only. What was restored counts as read.
  final Map<String, int> _seen = {};
  int _seenThrough = -1;

  /// Changes when the playthrough is replaced, to drop late save results.
  int _generation = 0;

  /// Saves asked for; only the newest one's result is shown.
  int _saveCount = 0;
  Future<void> _saving = Future.value();
  bool _disposed = false;

  /// Completes when every save and recording asked for so far is done.
  Future<void> get saved => _saving;

  /// The chat threads of the current playthrough. Worked out once per change.
  List<ThreadView> get threads => _threads ??= _project();
  List<ThreadView>? _threads;

  List<ThreadView> _project() {
    final game = _state.game;
    return game == null
        ? const []
        : projectThreads(
            bundle.scenario,
            game,
            seen: _seen,
            seenThrough: _seenThrough,
          );
  }

  /// The report card of the finished [game]. It is worked out once, on the
  /// worker the saves use, because it replays the whole history. Null until it
  /// is there.
  ValueListenable<Report?> report(Playthrough game) {
    if (_report case (final of, final report) when identical(of, game)) {
      return report;
    }
    final report = ValueNotifier<Report?>(null);
    _report = (game, report);
    _scoreApart(saves.worker, game).then(
      (score) => report.value = Report(score),
      onError: (Object error, StackTrace stack) {
        FlutterError.reportError(
          FlutterErrorDetails(exception: error, stack: stack, silent: true),
        );
        // Ask again next time.
        if (identical(_report?.$2, report)) _report = null;
        report.value = const Report(null);
      },
    );
    return report;
  }

  (Playthrough, ValueNotifier<Report?>)? _report;

  void markRead(String threadId) {
    final game = _state.game;
    if (game == null) return;
    final latest = game.history.length - 1;
    if (_seen[threadId] == latest) return;
    _seen[threadId] = latest;
    _notify();
  }

  /// Loads the save, or starts the case if there is none.
  Future<void> open() async {
    // It stays [SessionLoading] until the case is open.
    _waiting = isLocked;
    if (_waiting) return;
    final generation = ++_generation;
    _show(const SessionLoading());
    final result = await saves.load(bundle.scenario);
    if (generation != _generation) return;
    _seen.clear();
    drafts.clear();
    _recovered = false;
    switch (result) {
      case NoSave():
        _seenThrough = -1;
        _showGame(_newRun());
      case Loaded(:final playthrough, :final mainRefused):
        _seenThrough = playthrough.history.length - 1;
        _recovered = mainRefused != null;
        // Again, in case the app was killed before the result was written.
        // Before the listeners run, so that they can wait for [saved].
        _record(playthrough);
        _showGame(playthrough);
      case LoadRefused(problem: SaveProblem.historyFull):
        _show(const SessionHistoryFull());
      case LoadRefused(:final problem):
        _show(SessionRefused(problem));
    }
  }

  Playthrough _newRun() => Playthrough.start(bundle.engine, runId: randomId());

  /// Applies [action], chosen when the playthrough was at [step]. Returns null
  /// and does nothing if that is no longer so (a second tap) or if not playing.
  /// Otherwise returns the engine's result: live events, or why it was refused.
  StepResult? apply(GameAction action, {required int step}) {
    final current = _state;
    if (current is! SessionPlaying || current.step != step) return null;
    final (:playthrough, :result) = current.game.apply(action);
    if (result.rejection == null) {
      // Queued before listeners run, so one that applies again saves later.
      _save(playthrough);
      _record(playthrough);
      _showGame(playthrough, unsaved: current.unsaved);
    }
    return result;
  }

  /// After a refusal, loads again; after a failed write, writes again.
  Future<void> retry() async {
    final current = _state;
    if (current is SessionLoading) return;
    final game = current.game;
    if (game == null) return open();
    if (current.unsaved != null) _save(game);
    _record(game);
    await _saving;
  }

  /// Only when the player asks. The old save files are kept. False if they
  /// could not be set aside; the state is then as before.
  Future<bool> startOver() async {
    final before = _state;
    if (before is SessionLoading || isLocked) return false;
    final generation = ++_generation;
    _show(const SessionLoading());
    final result = await saves.startOver(bundle.scenario.info.id);
    if (generation != _generation) return false;
    if (result case SaveRefused(:final problem)) {
      final game = before.game;
      game == null ? _show(before) : _showGame(game, unsaved: problem);
      return false;
    }
    _seen.clear();
    drafts.clear();
    _seenThrough = -1;
    _recovered = false;
    _showGame(_newRun());
    return true;
  }

  void _save(Playthrough game) {
    final generation = _generation;
    final number = ++_saveCount;
    _saving = saves.save(bundle.scenario, game).then((result) {
      final latest = _state.game;
      if (generation != _generation || number != _saveCount || latest == null) {
        return;
      }
      final problem = result is SaveRefused ? result.problem : null;
      if (problem != _state.unsaved) _showGame(latest, unsaved: problem);
    });
  }

  /// After the saves asked for. It does nothing before the ending or twice for
  /// one run, and a failure is made good when the save is next opened.
  void _record(Playthrough game) {
    final profile = this.profile;
    if (profile == null ||
        bundle.scenario.nodes[game.state.nodeId] is! EndingNode) {
      return;
    }
    _saving = _saving.then((_) async {
      try {
        await profile.files.record(game);
      } catch (error, stack) {
        // [saved] must still complete: deletion and the report card wait.
        FlutterError.reportError(
          FlutterErrorDetails(exception: error, stack: stack, silent: true),
        );
      }
    });
  }

  /// Where the finished [game] stands in the personal record, once it has been
  /// written. Null without a profile.
  Future<RecordStanding?> standing(Playthrough game) async {
    final profile = this.profile;
    if (profile == null) return null;
    await saved;
    return standingOf(await profile.read(), game);
  }

  void _showGame(Playthrough game, {SaveProblem? unsaved}) {
    final node = bundle.scenario.nodes[game.state.nodeId];
    _show(switch (node) {
      EndingNode(:final ending) => SessionEnded(game, ending, unsaved: unsaved),
      _ when game.history.length > maxHistorySteps => SessionHistoryFull(
        game: game,
        unsaved: unsaved,
      ),
      _ => SessionPlaying(game, unsaved: unsaved),
    });
  }

  void _show(SessionState state) {
    _state = state;
    _notify();
  }

  void _notify() {
    _threads = null;
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    profile?.detach(this);
    access?.removeListener(_onAccess);
    super.dispose();
  }
}

// Top level, so that what is sent to the worker holds the playthrough only.
Future<ScoreResult> _scoreApart(SaveWorker worker, Playthrough game) =>
    worker(() => scoreOf(game));
