// The local profile and results on disk (ADR 0003), next to the saves.
part of '../save_files.dart';

/// The version of the profile file's own format.
const _profileFormat = 1;

/// One step per old format of the results file, the first from 1 to 2. Each
/// takes and returns the file's body; `format` is set by the reader. Pure.
/// Append only.
const List<Map<String, Object?> Function(Map<String, Object?>)>
_resultMigrations = [_addHintPoints];

const _resultFormat = 2;

/// Format 1 is from before hints could cost points.
Map<String, Object?> _addHintPoints(Map<String, Object?> body) => {
  ...body,
  'results': [
    for (final row in body['results']! as List<Object?>)
      if (row case final Map<String, Object?> fields
          when !fields.containsKey('hint_points'))
        {...fields, 'hint_points': 0}
      else
        throw const FormatException('not a result of format 1'),
  ],
};

/// What a profile screen shows.
class ProfileView {
  const ProfileView({
    this.nickname,
    this.createdAt,
    this.results = const [],
    this.closedRuns = const {},
    this.profileLost = false,
    this.resultsLost = false,
    this.problem,
  });

  final String? nickname;

  /// Null before anything has been stored.
  final String? createdAt;

  /// Oldest first. For figures pass them to [PersonalRecord].
  final List<RunResult> results;
  final Set<String> closedRuns;

  /// The profile file could not be read and had no good backup: the nickname
  /// is gone. The bad file is kept.
  final bool profileLost;

  /// Earlier results are lost. The bad file is kept.
  final bool resultsLost;

  /// Set if the files exist but cannot be read now ([SaveProblem.readFailed])
  /// or are a newer app's ([SaveProblem.newerSaveFormat]). Everything else is
  /// then empty, and nothing is written.
  final SaveProblem? problem;

  /// Why [run] will not count, or null if, as far as can be told before its
  /// ending, it will.
  NotCounted? whyNotCounted(Playthrough run) {
    final id = run.runId;
    if (id == null) return NotCounted.noRunId;
    if (closedRuns.contains(id)) return NotCounted.profileDeleted;
    if (run.hasReplayBase) return NotCounted.versionsChanged;
    if (run.engine.scenario.scoring == null) return NotCounted.noRubric;
    return null;
  }
}

enum NicknameResult {
  saved,

  /// Too long, or has a character that is not allowed. Nothing changed.
  invalid,

  /// The file could not be written or read. Nothing changed.
  failed,
}

/// The profile and results under [SaveFiles.root]. Use one instance. Calls run
/// one at a time, in the order made, and never throw for a failing disk.
///
/// ```
/// <root>/profile.json, profile.backup.json
///        results.json, results.backup.json   only ever appended to
/// ```
class ProfileFiles {
  ProfileFiles(this.saves, {required this.newId, required this.now});

  /// Its file system and worker are used, and its saves are looked through
  /// when the profile is deleted.
  final SaveFiles saves;

  /// A new random id (UUID v4). The engine has no randomness of its own.
  final String Function() newId;

  /// The phone's time, for display.
  final String Function() now;

  SaveFileSystem get _files => saves.files;
  late final _profilePaths = _Paths.named(saves.root, 'profile');
  late final _resultPaths = _Paths.named(saves.root, 'results');

  Future<void> _queue = Future.value();

  /// Closed runs of every profile read or written here. If both copies are
  /// then lost, runs held only in memory stay closed.
  final Set<String> _closed = {};

  Future<T> _inTurn<T>(Future<T> Function() task) {
    final result = _queue.then((_) => task());
    _queue = result.then<void>((_) {}, onError: (Object _) {});
    return result;
  }

  Future<ProfileView> read() => _inTurn(() async {
    try {
      final profile = await _profile();
      if (profile.problem case final problem?) {
        return ProfileView(problem: problem);
      }
      final results = await _results(profile.value?.playerId);
      if (results.problem case final problem?) {
        return ProfileView(problem: problem);
      }
      final value = profile.value;
      return ProfileView(
        nickname: value?.nickname,
        createdAt: value?.createdAt,
        closedRuns: value?.closedRuns ?? const {},
        profileLost: value?.lost ?? false,
        results: List.unmodifiable(results.rows),
        resultsLost: results.lost,
      );
    } on FileSystemException {
      return const ProfileView(problem: SaveProblem.readFailed);
    }
  });

  /// An empty [text] removes the nickname. [length] counts the user-visible
  /// characters, which needs more than the Dart core library.
  Future<NicknameResult> setNickname(
    String text,
    int Function(String) length,
  ) => _inTurn(() async {
    final nickname = cleanNickname(text, length);
    if (nickname == null) return NicknameResult.invalid;
    try {
      final profile = await _profile();
      if (profile.problem != null) return NicknameResult.failed;
      final value = profile.value ?? _newProfile();
      await _write(
        _profilePaths,
        value.withNickname(nickname.isEmpty ? null : nickname).toJson(),
        profile.main,
        profile.backup,
      );
      return NicknameResult.saved;
    } on FileSystemException {
      return NicknameResult.failed;
    }
  });

  /// Records [run] if it rests on an ending and has not been recorded. Call
  /// when the ending is reached and whenever a finished save is opened. False
  /// if it should have been written and could not be.
  Future<bool> record(Playthrough run) => _inTurn(() async {
    final id = run.runId;
    if (id == null ||
        run.engine.scenario.nodes[run.state.nodeId] is! EndingNode) {
      return true;
    }
    try {
      final profile = await _profile(holding: [id]);
      if (profile.problem != null) return false;
      final value = profile.value ?? _newProfile();
      if (value.closedRuns.contains(id)) return true;
      final results = await _results(value.playerId);
      if (results.problem != null) return false;
      if (results.rows.any((r) => r.runId == id)) return true;
      final RunResult? result;
      try {
        result = await _resultApart(saves.worker, run, value.playerId, now());
      } catch (_) {
        return false;
      }
      if (result == null) return true;
      // The profile first: a result belongs to a stored player id.
      if (profile.main?.value == null) {
        await _write(
          _profilePaths,
          value.toJson(),
          profile.main,
          profile.backup,
        );
      }
      await _write(
        _resultPaths,
        {
          'format': _resultFormat,
          'earlier_lost': results.lost,
          'results': [
            for (final row in results.rows) row.toJson(),
            result.toJson(),
          ],
        },
        results.main,
        results.backup,
      );
      return true;
    } on FileSystemException {
      return false;
    }
  });

  /// Removes the profile, the results and the nickname, and makes a new player
  /// id. Saves stay; their runs, and [openRuns] (started runs held in memory),
  /// are never recorded again. False if it could not be done; calling again is
  /// safe. Also false, with nothing changed, if the list of closed runs would
  /// make the profile larger than [maxSaveBytes].
  Future<bool> delete({Iterable<String> openRuns = const []}) =>
      _inTurn(() async {
        try {
          final open = openRuns.toList();
          // Read only, no repair: the new profile replaces all there is, and
          // nothing may change before its size is known.
          final old = await _storedProfile();
          if (old.problem != null) return false;
          // Should this fail, a later recovery still closes them.
          if (old.value == null) _closed.addAll(open);
          final results = await _results(null);
          if (results.problem != null) return false;
          final saved = await saves.runIds();
          if (saved == null) return false;
          final next = _Profile(
            playerId: newId(),
            createdAt: now(),
            closedRuns: {
              ...?old.value?.closedRuns,
              ..._closed,
              ...saved,
              ...open,
              for (final row in results.rows) row.runId,
            },
          );
          final bytes = _sign(next.toJson());
          // Neither copy could be read again.
          if (bytes.length > maxSaveBytes) return false;
          await _files.createDirectory(saves.root);
          // Kept copies are never read, but hold the old identity. Without a
          // profile file they may be the only sign that one was lost, so then
          // they stay until the new one is written.
          final marked = old.main != null || old.backup != null;
          Future<void> deleteKept() async {
            await _deleteKept(_profilePaths);
            await _deleteKept(_resultPaths);
          }

          if (marked) await deleteKept();
          await _delete(_resultPaths.temporary);
          // The new profile first: from here on the old results belong to
          // nobody, so a kill cannot bring them back.
          await _files.writeFlushed(_profilePaths.temporary, bytes);
          await _files.rename(_profilePaths.temporary, _profilePaths.main);
          _closed.addAll(next.closedRuns);
          // The backup gets a copy, so recovery cannot find the old identity.
          await _files.writeFlushed(_profilePaths.temporary, bytes);
          await _files.rename(_profilePaths.temporary, _profilePaths.backup);
          for (final path in [_resultPaths.backup, _resultPaths.main]) {
            await _delete(path);
          }
          if (!marked) await deleteKept();
          return true;
        } on FileSystemException {
          return false;
        }
      });

  _Profile _newProfile() => _Profile(playerId: newId(), createdAt: now());

  /// The profile files as they are. Writes nothing.
  Future<
    ({
      _Profile? value,
      SaveProblem? problem,
      _Stored<_Profile>? main,
      _Stored<_Profile>? backup,
    })
  >
  _storedProfile() async {
    final main = await _read(
      _profilePaths.main,
      _Profile.fromJson,
      _profileFormat,
    );
    final backup = await _read(
      _profilePaths.backup,
      _Profile.fromJson,
      _profileFormat,
    );
    return (
      value: main?.value ?? backup?.value,
      problem: main?.problem ?? backup?.problem,
      main: main,
      backup: backup,
    );
  }

  /// The profile in use: the file, else its backup, else one recovered from
  /// what is left. A null value is a new player. Writes: it also finishes a
  /// deletion that was cut short.
  ///
  /// A recovered profile has lost its closed runs, so it closes every run that
  /// cannot be shown to be new: those in the saves, those of [holding] (in
  /// memory) and those seen closed before, except the ones in the results. It
  /// is written at once, so that runs started later count. If it would be too
  /// large to read again, nothing is written and this throws.
  Future<
    ({
      _Profile? value,
      SaveProblem? problem,
      _Stored<_Profile>? main,
      _Stored<_Profile>? backup,
    })
  >
  _profile({Iterable<String> holding = const []}) async {
    var (:value, :problem, :main, :backup) = await _storedProfile();
    var stored = (main: main, backup: backup);
    if (problem == null) {
      // Only on the word of a good main file is anything removed.
      if (main?.value case final current?) {
        await _finishDeletion(current, backup);
      }
      if (value == null) {
        final results = await _results(null);
        problem = results.problem;
        if (problem == null &&
            (main != null ||
                backup != null ||
                results.main != null ||
                results.backup != null ||
                await _hasKept(_profilePaths) ||
                await _hasKept(_resultPaths))) {
          final saved = await saves.runIds();
          if (saved == null) {
            problem = SaveProblem.readFailed;
          } else {
            final recovered = _Profile(
              playerId: results.rows.isEmpty
                  ? newId()
                  : results.rows.last.playerId,
              createdAt: now(),
              closedRuns: {...saved, ..._closed, ...holding}
                ..removeAll([for (final row in results.rows) row.runId]),
              lost: true,
            );
            await _write(_profilePaths, recovered.toJson(), main, backup);
            value = recovered;
            // Bad files have been moved aside.
            stored = (main: (value: recovered, problem: null), backup: null);
          }
        }
      }
    }
    _closed.addAll(value?.closedRuns ?? const {});
    return (
      value: value,
      problem: problem,
      main: stored.main,
      backup: stored.backup,
    );
  }

  /// The results of [playerId], or of everyone if it is null.
  Future<
    ({
      List<RunResult> rows,
      bool lost,
      SaveProblem? problem,
      _Stored<_Results>? main,
      _Stored<_Results>? backup,
    })
  >
  _results(String? playerId) async {
    final main = await _readResults(_resultPaths.main);
    final backup = await _readResults(_resultPaths.backup);
    final value = main?.value ?? backup?.value;
    final ids = <String>{};
    return (
      rows: [
        for (final row in value?.rows ?? const <RunResult>[])
          if ((playerId == null || row.playerId == playerId) &&
              ids.add(row.runId))
            row,
      ],
      lost:
          value?.earlierLost ??
          (main != null || backup != null || await _hasKept(_resultPaths)),
      problem: main?.problem ?? backup?.problem,
      main: main,
      backup: backup,
    );
  }

  /// What a deletion cut short leaves: a backup of the old profile, or none of
  /// the new one, and the old results. Tried again next time if it fails.
  Future<void> _finishDeletion(
    _Profile current,
    _Stored<_Profile>? backup,
  ) async {
    try {
      final old = backup?.value;
      if (old != null && old.playerId != current.playerId ||
          backup == null && current.closedRuns.isNotEmpty) {
        await _files.writeFlushed(
          _profilePaths.temporary,
          _sign(current.toJson()),
        );
        await _files.rename(_profilePaths.temporary, _profilePaths.backup);
      }
      for (final path in [_resultPaths.backup, _resultPaths.main]) {
        final rows = (await _readResults(path))?.value?.rows;
        if (rows != null && rows.every((r) => r.playerId != current.playerId)) {
          await _delete(path);
        }
      }
    } on FileSystemException {
      // Foreign rows are ignored whether or not they are removed.
    }
  }

  Future<_Stored<_Results>?> _readResults(String path) => _read(
    path,
    _Results.fromJson,
    _resultFormat,
    migrations: _resultMigrations,
  );

  /// Null if there is no file. Neither value nor problem means a damaged one.
  /// An older [current] format is migrated, a newer one left alone.
  Future<_Stored<T>?> _read<T>(
    String path,
    T Function(Map<String, Object?>) parse,
    int current, {
    List<Map<String, Object?> Function(Map<String, Object?>)> migrations =
        const [],
  }) async {
    final List<int>? bytes;
    try {
      bytes = await _files.read(path);
    } on FileSystemException {
      return (value: null, problem: SaveProblem.readFailed);
    }
    if (bytes == null) return null;
    final body = bytes.length > maxSaveBytes ? null : readSigned(bytes);
    final format = body?['format'];
    if (format is int && format > current) {
      return (value: null, problem: SaveProblem.newerSaveFormat);
    }
    if (body == null || format is! int || format < 1) {
      return (value: null, problem: null);
    }
    try {
      var migrated = body;
      for (var from = format; from < current; from++) {
        migrated = migrations[from - 1](migrated);
      }
      return (value: parse(migrated), problem: null);
    } on Object {
      // A migration of a body of the wrong shape may throw more than a
      // FormatException.
      return (value: null, problem: null);
    }
  }

  List<int> _sign(Map<String, Object?> body) => signJson(body);

  Future<void> _write<T>(
    _Paths paths,
    Map<String, Object?> body,
    _Stored<T>? main,
    _Stored<T>? backup,
  ) async {
    final bytes = _sign(body);
    // Never write a file that could not be read again.
    if (bytes.length > maxSaveBytes) {
      throw FileSystemException('too large', paths.main);
    }
    await _files.createDirectory(saves.root);
    await _replace(
      _files,
      paths,
      bytes,
      mainRefused: main == null ? null : main.value == null,
      backupRefused: backup != null && backup.value == null,
    );
  }

  Future<void> _delete(String path) async {
    if (await _files.exists(path)) await _files.delete(path);
  }

  Future<List<String>> _kept(_Paths paths) async {
    final prefix = '${paths.name}.kept-';
    return [
      for (final path in await _files.list(saves.root))
        if (path.split(RegExp(r'[/\\]')).last.startsWith(prefix)) path,
    ];
  }

  Future<bool> _hasKept(_Paths paths) async => (await _kept(paths)).isNotEmpty;

  Future<void> _deleteKept(_Paths paths) async {
    for (final path in await _kept(paths)) {
      await _files.delete(path);
    }
  }
}

typedef _Stored<T> = ({T? value, SaveProblem? problem});

class _Profile {
  const _Profile({
    required this.playerId,
    required this.createdAt,
    this.nickname,
    this.closedRuns = const {},
    this.lost = false,
  });

  factory _Profile.fromJson(Map<String, Object?> json) {
    if (json
        case {
          'player_id': final String playerId,
          'created_at': final String createdAt,
          'nickname': final String? nickname,
          'closed_runs': final List<Object?> closed,
          'profile_lost': final bool lost,
        }
        when json.length == 6 && closed.every((id) => id is String)) {
      return _Profile(
        playerId: playerId,
        createdAt: createdAt,
        nickname: nickname,
        closedRuns: Set.unmodifiable(closed.cast<String>()),
        lost: lost,
      );
    }
    throw const FormatException('not a profile');
  }

  final String playerId;
  final String createdAt;
  final String? nickname;
  final Set<String> closedRuns;
  final bool lost;

  _Profile withNickname(String? nickname) => _Profile(
    playerId: playerId,
    createdAt: createdAt,
    nickname: nickname,
    closedRuns: closedRuns,
    lost: lost,
  );

  Map<String, Object?> toJson() => {
    'format': _profileFormat,
    'player_id': playerId,
    'created_at': createdAt,
    'nickname': nickname,
    'closed_runs': closedRuns.toList(),
    'profile_lost': lost,
  };
}

class _Results {
  const _Results(this.rows, this.earlierLost);

  factory _Results.fromJson(Map<String, Object?> json) {
    if (json
        case {
          'earlier_lost': final bool lost,
          'results': final List<Object?> rows,
        }
        when json.length == 3) {
      return _Results([for (final row in rows) RunResult.fromJson(row)], lost);
    }
    throw const FormatException('not a results file');
  }

  final List<RunResult> rows;
  final bool earlierLost;
}

// Top level, so that what is sent to the worker holds its arguments only.
Future<RunResult?> _resultApart(
  SaveWorker worker,
  Playthrough run,
  String playerId,
  String finishedAt,
) => worker(() => resultOf(run, playerId: playerId, finishedAt: finishedAt));
