/// The save envelope: encoding, strict decoding, format and case migrations,
/// and the check of a restored state against its package.
///
/// A save is one JSON object in exactly the form [SaveCodec.encode] writes:
/// `save_version`, `engine_version`, `case_id`, `case_version`, `state` and,
/// last, `crc32` of the object without it. Every format version must keep
/// `save_version` and that checksum rule, so an old engine can tell a newer
/// save from a broken one.
///
/// The CRC32 detects accidents such as a cut or flipped file. It is not a
/// signature: anyone can edit a save and compute a new one.
library;

import 'dart:convert';

import 'scenario.dart';
import 'state.dart';
import 'version.dart';

/// Changes a save of format N into format N+1. The argument is the envelope
/// without its checksum; `save_version` is set by the codec. Must be pure.
typedef SaveMigration = Map<String, Object?> Function(
  Map<String, Object?> envelope,
);

/// One step per old format: the first turns version 1 into 2, and so on.
/// Append only. Empty while version 1 is the only format there has been.
const List<SaveMigration> saveMigrations = [];

/// Carries a state over a package change that would otherwise be refused: a
/// different major version, or a package older than the save.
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

  /// The file system failed. Only `save_files.dart` reports these two.
  readFailed,
  writeFailed,
}

sealed class RestoreResult {
  const RestoreResult();
}

final class Restored extends RestoreResult {
  const Restored(this.state);

  /// Fits the package, and carries the package's case version.
  final GameState state;
}

final class RestoreRefused extends RestoreResult {
  const RestoreRefused(this.problem, this.detail);
  final SaveProblem problem;

  /// For logs, not for the player.
  final String detail;

  @override
  String toString() => 'RestoreRefused(${problem.name}): $detail';
}

/// Turns states into save bytes and back. Pure.
class SaveCodec {
  const SaveCodec({
    this.formatMigrations = saveMigrations,
    this.caseMigrations = const [],
  });
  final List<SaveMigration> formatMigrations;
  final List<CaseMigration> caseMigrations;

  /// The format this codec writes.
  int get saveVersion => 1 + formatMigrations.length;

  List<int> encode(GameState state) {
    final body = <String, Object?>{
      'save_version': saveVersion,
      'engine_version': engineVersion,
      'case_id': state.caseId,
      'case_version': state.caseVersion,
      'state': state.toJson(),
    };
    return utf8.encode(jsonEncode({...body, 'crc32': _checksum(body)}));
  }

  /// Never throws, whatever [bytes] holds.
  RestoreResult restore(List<int> bytes, Scenario scenario) {
    try {
      return Restored(_checked(_stateJson(bytes, scenario), scenario));
    } on _Refusal catch (refusal) {
      return RestoreRefused(refusal.problem, refusal.detail);
    } catch (error) {
      // Also covers input too deeply nested or otherwise unencodable.
      return RestoreRefused(SaveProblem.corrupt, '$error');
    }
  }

  /// The state data of [bytes], brought to a version [scenario] accepts.
  Map<String, Object?> _stateJson(List<int> bytes, Scenario scenario) {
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

    const fields = {
      'save_version',
      'engine_version',
      'case_id',
      'case_version',
      'state',
    };
    if (body.length != fields.length || !fields.every(body.containsKey)) {
      _refuse(SaveProblem.corrupt, 'wrong envelope fields');
    }
    final state = _object(body['state'], SaveProblem.corrupt, 'state');
    if (body['engine_version'] is! String ||
        body['case_id'] != state['case_id'] ||
        body['case_version'] != state['case_version']) {
      _refuse(SaveProblem.corrupt, 'envelope and state disagree');
    }
    if (state['case_id'] != scenario.info.id) {
      _refuse(SaveProblem.otherCase, '${state['case_id']}');
    }
    return _migrateCase(state, scenario.info);
  }

  /// Applies case migrations until the package accepts the version. Each step
  /// must end there or at a higher major, so this cannot loop.
  Map<String, Object?> _migrateCase(Map<String, Object?> state, CaseInfo info) {
    var current = state;
    while (true) {
      final version = current['case_version'];
      if (version is! String || !isVersion(version)) {
        _refuse(SaveProblem.corrupt, 'case version $version');
      }
      if (_loads(info.version, version)) return current;
      final step = caseMigrations
          .where(
            (m) =>
                m.caseId == info.id &&
                m.fromMajor == _major(version) &&
                (_loads(info.version, m.toVersion) ||
                    _major(m.toVersion) > m.fromMajor),
          )
          .firstOrNull;
      if (step == null) {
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
/// new flags at their initial values and new initially unlocked threads.
GameState _checked(Map<String, Object?> json, Scenario scenario) {
  final upgraded = json['case_version'] != scenario.info.version;
  final GameState read;
  try {
    read = GameState.fromJson(json);
  } on FormatException catch (error) {
    _refuse(SaveProblem.invalidState, error.message);
  }

  void known(List<String> ids, Map<String, Object?> pool, String name) {
    if (ids.toSet().length != ids.length) {
      _refuse(SaveProblem.invalidState, 'repeated entry in $name');
    }
    for (final id in ids) {
      if (!pool.containsKey(id)) {
        _refuse(SaveProblem.unknownId, "'$id' in $name");
      }
    }
  }

  known(read.evidence, scenario.evidence, 'evidence');
  known(read.timeline, scenario.timeline, 'timeline');
  known(read.unlockedThreads, scenario.threads, 'threads');
  known(read.visited, scenario.nodes, 'visited');
  known(read.solvedPuzzles, scenario.puzzles, 'solved_puzzles');
  known(read.hintsUsed.keys.toList(), scenario.puzzles, 'hints');
  known(read.flags.keys.toList(), scenario.flags, 'flags');
  known([read.chapterId], scenario.chapters, 'chapter');
  known([read.nodeId], scenario.nodes, 'node');

  for (final MapEntry(key: id, value: initial) in scenario.flags.entries) {
    final value = read.flags[id];
    if (value == null ? !upgraded : value.runtimeType != initial.runtimeType) {
      _refuse(SaveProblem.invalidState, "flag '$id' is missing or mistyped");
    }
  }
  final threads = read.unlockedThreads.toList();
  for (final thread in scenario.threads.values) {
    if (thread.initiallyUnlocked && !threads.contains(thread.id)) {
      if (!upgraded) {
        _refuse(SaveProblem.invalidState, "thread '${thread.id}' is locked");
      }
      threads.add(thread.id);
    }
  }

  final visited = read.visited.toSet();
  if (read.usedOptions.toSet().length != read.usedOptions.length) {
    _refuse(SaveProblem.invalidState, 'repeated entry in used_options');
  }
  for (final used in read.usedOptions) {
    final parts = used.split('/');
    final node = parts.length == 2 ? scenario.nodes[parts[0]] : null;
    final option = node is ChoiceNode
        ? node.options.where((o) => o.id == parts[1]).firstOrNull
        : null;
    if (option == null) _refuse(SaveProblem.unknownId, "option '$used'");
    if (!option.once || !visited.contains(parts[0])) {
      _refuse(SaveProblem.invalidState, "option '$used' cannot be used up");
    }
  }

  // Puzzles are solved and hinted only while the player is on their node.
  final opened = {
    for (final id in visited)
      if (scenario.nodes[id] case PuzzleNode(:final puzzle)) puzzle,
  };
  for (final puzzle in [...read.solvedPuzzles, ...read.hintsUsed.keys]) {
    if (!opened.contains(puzzle)) {
      _refuse(SaveProblem.invalidState, "puzzle '$puzzle' was never opened");
    }
  }
  for (final MapEntry(key: id, value: count) in read.hintsUsed.entries) {
    if (count > scenario.puzzles[id]!.hints.length) {
      _refuse(SaveProblem.invalidState, "too many hints for '$id'");
    }
  }

  final resting = switch (scenario.nodes[read.nodeId]!) {
    MessageNode(:final thread) ||
    ChoiceNode(:final thread) => threads.contains(thread),
    PuzzleNode(:final puzzle) => !read.solvedPuzzles.contains(puzzle),
    CallNode() || EndingNode() => true,
    BranchNode() => false,
  };
  if (!resting || !visited.contains(read.nodeId)) {
    _refuse(SaveProblem.invalidState, "cannot rest on '${read.nodeId}'");
  }
  if (read.actionCount < 0) {
    _refuse(SaveProblem.invalidState, 'negative action count');
  }

  return GameState.fromJson({
    ...read.toJson(),
    'case_version': scenario.info.version,
    'flags': {...scenario.flags, ...read.flags},
    'threads': threads,
  });
}

Map<String, Object?> _object(Object? value, SaveProblem problem, String name) =>
    value is Map<String, Object?>
    ? value
    : _refuse(problem, '$name is not an object');

String _checksum(Map<String, Object?> body) =>
    crc32(utf8.encode(jsonEncode(body))).toRadixString(16).padLeft(8, '0');

/// CRC-32 as used by zip and PNG.
int crc32(List<int> bytes) {
  var crc = 0xffffffff;
  for (final byte in bytes) {
    crc ^= byte;
    for (var bit = 0; bit < 8; bit++) {
      crc = (crc >> 1) ^ (0xedb88320 & -(crc & 1));
    }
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
