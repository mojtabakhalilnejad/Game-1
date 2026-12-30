/// The save envelope: encoding, strict decoding, format and case migrations,
/// and the check of a restored state against its package.
///
/// A save is one JSON object in exactly the form [SaveCodec.encode] writes:
/// `save_version`, `engine_version`, `case_id`, `case_version`, `run_id`
/// (null for a run that began before format 2), `state`, `journal` (see
/// `playthrough.dart`) and, last, `crc32` of the object without it. State and journal are one file, so they cannot drift apart. Every format version must keep
/// `save_version` and that checksum rule, so an old engine can tell a newer
/// save from a broken one.
///
/// A save written by another case or engine version is not replayed, so it is
/// also searched for a way to an ending before it is accepted.
///
/// The CRC32 detects accidents such as a cut or flipped file. It is not a
/// signature: anyone can edit a save and compute a new one.
library;

import 'dart:convert';

import 'engine.dart';
import 'integrity.dart';
import 'limits.dart';
import 'playthrough.dart';
import 'reachability.dart';
import 'scenario.dart';
import 'state.dart';
import 'version.dart';

/// A larger save is refused before it is parsed.
const maxSaveBytes = 8 * 1024 * 1024;

/// Changes a save of format N into format N+1. The argument is the envelope
/// without its checksum; `save_version` is set by the codec. Must be pure.
typedef SaveMigration = Map<String, Object?> Function(
  Map<String, Object?> envelope,
);

/// One step per old format: the first turns version 1 into 2, and so on.
/// Append only.
const List<SaveMigration> saveMigrations = [_addRunId];

/// A run that began under format 1 has no id and is never given one.
Map<String, Object?> _addRunId(Map<String, Object?> envelope) => {
  ...envelope,
  'run_id': null,
};

/// The longest run id a save may hold.
const maxRunIdLength = 64;

/// The object [body] in the one form this package writes: followed by the CRC32
/// of everything before it.
List<int> signJson(Map<String, Object?> body) =>
    utf8.encode(jsonEncode({...body, 'crc32': _checksum(body)}));

/// The body of [bytes] written by [signJson], or null if they are not.
Map<String, Object?>? readSigned(List<int> bytes) {
  try {
    final text = utf8.decode(bytes);
    final body = jsonDecode(text);
    // Refuses reformatted text and repeated keys.
    if (body is! Map<String, Object?> || jsonEncode(body) != text) return null;
    final checksum = body.remove('crc32');
    return checksum == _checksum(body) ? body : null;
  } catch (_) {
    return null;
  }
}

/// Carries a state over a package change: to a newer version whose saves would
/// otherwise be refused or stuck, or back to an older package.
///
/// It runs on every save of [fromMajor] older than [toVersion], and on every
/// save the package cannot load. So it must leave a state that needs no change
/// as playable as it was.
class CaseMigration {
  const CaseMigration({
    required this.caseId,
    required this.fromMajor,
    required this.toVersion,
    required this.migrate,
  });
  final String caseId;

  /// Applies to saves of this major version of the case.
  final int fromMajor;

  /// The case version whose saves [migrate] produces.
  final String toVersion;

  /// Takes and returns [GameState.toJson] data. Must be pure.
  final Map<String, Object?> Function(Map<String, Object?> state) migrate;
}

/// Why a save could not be read or written.
enum SaveProblem {
  /// Empty, cut short, changed or not a save at all.
  corrupt,

  /// Written by a newer save format than this engine reads.
  newerSaveFormat,
  formatMigrationFailed,

  /// Written by a newer engine than this one.
  newerEngine,

  /// A save of another case.
  otherCase,

  /// The installed package is older than the one that wrote the save.
  packageOlderThanSave,
  differentMajorVersion,
  caseMigrationFailed,

  /// Names something the package does not have.
  unknownId,

  /// Readable, but not a state play can be in with this package.
  invalidState,

  /// After a version change: no ending can be reached from the state.
  noEndingReachable,

  /// After a version change: the search for an ending gave up, so it is not
  /// known whether the case can be finished.
  endingSearchTooLarge,

  /// After a version change: no ending can be reached in the actions the
  /// playthrough has left before [maxHistorySteps].
  historyFull,

  /// The journal cannot be read, or does not lead to the saved state.
  invalidHistory,

  /// The file system failed. Only `save_files.dart` reports these two.
  readFailed,
  writeFailed,
}

sealed class RestoreResult {
  const RestoreResult();
}

final class Restored extends RestoreResult {
  const Restored(this.playthrough);

  /// Fits the package, and carries the package's case version.
  final Playthrough playthrough;

  GameState get state => playthrough.state;
}

final class RestoreRefused extends RestoreResult {
  const RestoreRefused(this.problem, this.detail);
  final SaveProblem problem;

  /// For logs, not for the player.
  final String detail;

  @override
  String toString() => 'RestoreRefused(${problem.name}): $detail';
}

/// Turns playthroughs into save bytes and back. Pure.
class SaveCodec {
  const SaveCodec({
    this.formatMigrations = saveMigrations,
    this.caseMigrations = const [],
  });
  final List<SaveMigration> formatMigrations;
  final List<CaseMigration> caseMigrations;

  /// The format this codec writes.
  int get saveVersion => 1 + formatMigrations.length;

  List<int> encode(Playthrough playthrough) {
    final state = playthrough.state;
    final body = <String, Object?>{
      'save_version': saveVersion,
      'engine_version': engineVersion,
      'case_id': state.caseId,
      'case_version': state.caseVersion,
      // Absent from format 1, which only tests still write.
      if (saveVersion > 1) 'run_id': playthrough.runId,
      'state': state.toJson(),
      'journal': playthrough.journalJson(),
    };
    return signJson(body);
  }

  /// The run id of a save of any format, also of one the package refuses. Null
  /// if it has none or the bytes are damaged.
  static String? runIdOf(List<int> bytes) {
    final id = bytes.length > maxSaveBytes
        ? null
        : readSigned(bytes)?['run_id'];
    return id is String ? id : null;
  }

  /// Never throws, whatever [bytes] holds.
  RestoreResult restore(List<int> bytes, Scenario scenario) {
    try {
      if (bytes.length > maxSaveBytes) {
        _refuse(SaveProblem.corrupt, '${bytes.length} bytes is too large');
      }
      return Restored(_playthrough(bytes, scenario));
    } on _Refusal catch (refusal) {
      return RestoreRefused(refusal.problem, refusal.detail);
    } catch (error) {
      // Also covers input too deeply nested or otherwise unencodable.
      return RestoreRefused(SaveProblem.corrupt, '$error');
    }
  }

  Playthrough _playthrough(List<int> bytes, Scenario scenario) {
    final body = _envelope(bytes);
    // Read before migrations, which may change the state's version.
    final sameVersions =
        body['case_version'] == scenario.info.version &&
        body['engine_version'] == engineVersion;
    final upgraded = body['case_version'] != scenario.info.version;
    final state = _checked(
      _stateJson(body, scenario),
      scenario,
      upgraded: upgraded,
    );
    final engine = Engine(scenario);
    final runId = body['run_id'];
    if (runId != null &&
        (runId is! String || runId.isEmpty || runId.length > maxRunIdLength)) {
      _refuse(SaveProblem.corrupt, 'run id');
    }
    final Playthrough playthrough;
    try {
      playthrough = Playthrough.restore(
        engine,
        state,
        body['journal'],
        replay: sameVersions,
        runId: runId as String?,
      );
    } on FormatException catch (error) {
      _refuse(SaveProblem.invalidHistory, error.message);
    }
    if (!sameVersions) _requireFinishable(engine, state);
    return playthrough;
  }

  /// Fitting the package is not enough: an update can leave a state from which
  /// every way is blocked.
  void _requireFinishable(Engine engine, GameState state) {
    switch (searchEnding(engine, state)) {
      case EndingSearch.reachable:
        return;
      case EndingSearch.unreachable:
        _refuse(SaveProblem.noEndingReachable, "stuck at '${state.nodeId}'");
      case EndingSearch.historyFull:
        _refuse(
          SaveProblem.historyFull,
          'no ending within ${maxHistorySteps - state.actionCount} actions '
          "from '${state.nodeId}'",
        );
      case EndingSearch.tooLarge:
        _refuse(
          SaveProblem.endingSearchTooLarge,
          'over $maxSearchStates states from ${state.nodeId}',
        );
    }
  }

  /// The envelope of [bytes] in the current format, without its checksum.
  Map<String, Object?> _envelope(List<int> bytes) {
    final text = utf8.decode(bytes);
    var body = _object(jsonDecode(text), SaveProblem.corrupt, 'envelope');
    // Refuses reformatted text and repeated keys.
    if (jsonEncode(body) != text) {
      _refuse(SaveProblem.corrupt, 'not in the written form');
    }
    final checksum = body.remove('crc32');
    if (checksum != _checksum(body)) {
      _refuse(SaveProblem.corrupt, 'checksum does not match');
    }
    final version = body['save_version'];
    if (version is! int || version < 1) {
      _refuse(SaveProblem.corrupt, 'no save version');
    }
    if (version > saveVersion) {
      _refuse(SaveProblem.newerSaveFormat, 'save version $version');
    }
    for (var from = version; from < saveVersion; from++) {
      try {
        body = formatMigrations[from - 1](body);
        body['save_version'] = from + 1;
      } catch (error) {
        _refuse(SaveProblem.formatMigrationFailed, 'from $from: $error');
      }
    }

    final fields = {
      'save_version',
      'engine_version',
      'case_id',
      'case_version',
      if (saveVersion > 1) 'run_id',
      'state',
      'journal',
    };
    if (body.length != fields.length || !fields.every(body.containsKey)) {
      _refuse(SaveProblem.corrupt, 'wrong envelope fields');
    }
    return body;
  }

  /// The state data of [body], brought to a version [scenario] accepts.
  Map<String, Object?> _stateJson(
    Map<String, Object?> body,
    Scenario scenario,
  ) {
    final state = _object(body['state'], SaveProblem.corrupt, 'state');
    final engine = body['engine_version'];
    if (engine is! String ||
        !isVersion(engine) ||
        body['case_id'] != state['case_id'] ||
        body['case_version'] != state['case_version']) {
      _refuse(SaveProblem.corrupt, 'envelope and state disagree');
    }
    if (compareVersions(engine, engineVersion) > 0) {
      _refuse(SaveProblem.newerEngine, 'save $engine, engine $engineVersion');
    }
    if (state['case_id'] != scenario.info.id) {
      _refuse(SaveProblem.otherCase, '${state['case_id']}');
    }
    return _migrateCase(state, scenario.info);
  }

  /// Applies case migrations until the package accepts the version and no
  /// step is newer than it. A step either raises the major, ends at a version
  /// the package loads from one it does not, or goes up within those, so this
  /// cannot loop.
  Map<String, Object?> _migrateCase(Map<String, Object?> state, CaseInfo info) {
    var current = state;
    while (true) {
      final version = current['case_version'];
      if (version is! String || !isVersion(version)) {
        _refuse(SaveProblem.corrupt, 'case version $version');
      }
      final loads = _loads(info.version, version);
      final steps = caseMigrations.where(
        (m) =>
            m.caseId == info.id &&
            m.fromMajor == _major(version) &&
            (loads
                ? _loads(info.version, m.toVersion) &&
                      compareVersions(m.toVersion, version) > 0
                : _loads(info.version, m.toVersion) ||
                      _major(m.toVersion) > m.fromMajor),
      );
      // The nearest first, so that no step is skipped.
      final step = steps.isEmpty
          ? null
          : steps.reduce(
              (a, b) => compareVersions(a.toVersion, b.toVersion) <= 0 ? a : b,
            );
      if (step == null) {
        if (loads) return current;
        _refuse(
          _major(version) == _major(info.version)
              ? SaveProblem.packageOlderThanSave
              : SaveProblem.differentMajorVersion,
          'save $version, package ${info.version}',
        );
      }
      try {
        current = step.migrate(current);
        current['case_version'] = step.toVersion;
      } catch (error) {
        _refuse(SaveProblem.caseMigrationFailed, 'from $version: $error');
      }
    }
  }
}

/// A package loads saves of its own major version that are not newer.
bool _loads(String package, String saved) =>
    _major(package) == _major(saved) && compareVersions(package, saved) >= 0;

int _major(String version) => int.parse(version.split('.').first);

/// Checks [json] against the package and fills in what a newer package added:
/// new flags at their initial values and new initially unlocked threads. What
/// [checkState] does not cover is whether the state has a possible history.
GameState _checked(
  Map<String, Object?> json,
  Scenario scenario, {
  required bool upgraded,
}) {
  final GameState saved;
  try {
    saved = GameState.fromJson(json);
  } on FormatException catch (error) {
    _refuse(SaveProblem.invalidState, error.message);
  }

  final added = [
    for (final thread in scenario.threads.values)
      if (thread.initiallyUnlocked &&
          !saved.unlockedThreads.contains(thread.id))
        thread.id,
  ];
  if (!upgraded && added.isNotEmpty) {
    _refuse(SaveProblem.invalidState, "thread '${added.first}' is locked");
  }
  final state = !upgraded
      ? saved
      : GameState.fromJson({
          ...saved.toJson(),
          'case_version': scenario.info.version,
          'flags': {...scenario.flags, ...saved.flags},
          'threads': [...saved.unlockedThreads, ...added],
        });
  if (checkState(state, scenario) case final found?) {
    _refuse(switch (found.problem) {
      StateProblem.otherCase => SaveProblem.otherCase,
      StateProblem.unknownId => SaveProblem.unknownId,
      StateProblem.otherVersion ||
      StateProblem.invalid => SaveProblem.invalidState,
    }, found.detail);
  }
  _checkHistory(state, scenario);
  return state;
}

/// [state] has passed [checkState].
void _checkHistory(GameState state, Scenario scenario) {
  final visited = state.visited.toSet();
  for (final used in state.usedOptions) {
    if (!visited.contains(used.split('/').first)) {
      _refuse(SaveProblem.invalidState, "option '$used' was never offered");
    }
  }

  // Puzzles are solved and hinted only while the player is on their node.
  final opened = {
    for (final id in visited)
      if (scenario.nodes[id] case PuzzleNode(:final puzzle)) puzzle,
  };
  for (final puzzle in [...state.solvedPuzzles, ...state.hintsUsed.keys]) {
    if (!opened.contains(puzzle)) {
      _refuse(SaveProblem.invalidState, "puzzle '$puzzle' was never opened");
    }
  }

  final open = switch (scenario.nodes[state.nodeId]!) {
    MessageNode(:final thread) ||
    ChoiceNode(:final thread) => state.unlockedThreads.contains(thread),
    PuzzleNode(:final puzzle) => !state.solvedPuzzles.contains(puzzle),
    CallNode() || EndingNode() => true,
    BranchNode() => false,
  };
  if (!open || !visited.contains(state.nodeId)) {
    _refuse(SaveProblem.invalidState, "cannot rest on '${state.nodeId}'");
  }
}

Map<String, Object?> _object(Object? value, SaveProblem problem, String name) =>
    value is Map<String, Object?>
    ? value
    : _refuse(problem, '$name is not an object');

String _checksum(Map<String, Object?> body) =>
    crc32(utf8.encode(jsonEncode(body))).toRadixString(16).padLeft(8, '0');

final _crcTable = List<int>.generate(256, (byte) {
  var crc = byte;
  for (var bit = 0; bit < 8; bit++) {
    crc = (crc >> 1) ^ (0xedb88320 & -(crc & 1));
  }
  return crc;
});

/// CRC-32 as used by zip and PNG.
int crc32(List<int> bytes) {
  var crc = 0xffffffff;
  for (final byte in bytes) {
    crc = (crc >> 8) ^ _crcTable[(crc ^ byte) & 0xff];
  }
  return crc ^ 0xffffffff;
}

Never _refuse(SaveProblem problem, String detail) =>
    throw _Refusal(problem, detail);

class _Refusal implements Exception {
  const _Refusal(this.problem, this.detail);
  final SaveProblem problem;
  final String detail;
}
