// Which locked cases this phone has opened, next to the saves (ADR 0004).
part of '../save_files.dart';

/// The version of the unlock file's own format.
const _unlockFormat = 1;

/// The ways a case can be opened. A new one needs a new [_unlockFormat], or an
/// app without it would take the file for damaged.
const _unlockMethods = {'rewarded_ad'};

/// A file with any other entry is damaged as a whole. A repeated key never
/// gets this far: [readSigned] refuses it.
bool _isUnlock(MapEntry<String, Object?> entry) =>
    idPattern.hasMatch(entry.key) && _unlockMethods.contains(entry.value);

/// What [UnlockFiles.read] found.
class UnlockView {
  const UnlockView({this.unlocked = const {}, this.problem, this.lost = false});

  /// Case id to how it was opened. Nothing else is kept: no time, no id of a
  /// person, device or ad.
  final Map<String, String> unlocked;

  /// Set if the files exist but cannot be read now ([SaveProblem.readFailed])
  /// or are a newer app's ([SaveProblem.newerSaveFormat]). [unlocked] is then
  /// empty and nothing is written.
  final SaveProblem? problem;

  /// There were files and none could be read. They are kept at the next write.
  final bool lost;
}

/// The unlocks under [SaveFiles.root]. Use one instance. Calls run one at a
/// time, in the order made, and never throw for a failing disk.
///
/// ```
/// <root>/unlocks.json, unlocks.backup.json
/// ```
///
/// Deleting the profile does not touch them.
class UnlockFiles {
  UnlockFiles(this.saves);

  /// Its file system and directory are used.
  final SaveFiles saves;

  SaveFileSystem get _files => saves.files;
  late final _paths = _Paths.named(saves.root, 'unlocks');

  Future<void> _queue = Future.value();

  Future<T> _inTurn<T>(Future<T> Function() task) {
    final result = _queue.then((_) => task());
    _queue = result.then<void>((_) {}, onError: (Object _) {});
    return result;
  }

  Future<UnlockView> read() => _inTurn(() async => (await _load()).view);

  /// Records that [caseId] is open. True if it is stored, also if it already
  /// was. False if it could not be written; calling again is safe.
  Future<bool> unlock(String caseId, {required String how}) =>
      _inTurn(() async {
        if (!idPattern.hasMatch(caseId)) {
          throw ArgumentError.value(caseId, 'caseId', 'not a case id');
        }
        if (!_unlockMethods.contains(how)) {
          throw ArgumentError.value(how, 'how', 'not an unlock method');
        }
        final (:view, :main, :backup) = await _load();
        if (view.problem != null) return false;
        if (main?.value?.containsKey(caseId) ?? false) return true;
        final bytes = signJson({
          'format': _unlockFormat,
          'unlocked': {...view.unlocked, caseId: view.unlocked[caseId] ?? how},
        });
        if (bytes.length > maxSaveBytes) return false;
        try {
          await _files.createDirectory(saves.root);
          await _replace(
            _files,
            _paths,
            bytes,
            mainRefused: main == null ? null : main.value == null,
            backupRefused: backup != null && backup.value == null,
          );
          return true;
        } on FileSystemException {
          return false;
        }
      });

  Future<
    ({
      UnlockView view,
      _Stored<Map<String, String>>? main,
      _Stored<Map<String, String>>? backup,
    })
  >
  _load() async {
    final main = await _readFile(_paths.main);
    final backup = await _readFile(_paths.backup);
    final problem = main?.problem ?? backup?.problem;
    final value = main?.value ?? backup?.value;
    return (
      view: UnlockView(
        unlocked: problem != null || value == null
            ? const {}
            : Map.unmodifiable(value),
        problem: problem,
        lost: problem == null && value == null && (main ?? backup) != null,
      ),
      main: main,
      backup: backup,
    );
  }

  /// Null if there is no file. Neither value nor problem means a damaged one.
  Future<_Stored<Map<String, String>>?> _readFile(String path) async {
    final List<int>? bytes;
    try {
      bytes = await _files.read(path);
    } on FileSystemException {
      return (value: null, problem: SaveProblem.readFailed);
    }
    if (bytes == null) return null;
    final body = bytes.length > maxSaveBytes ? null : readSigned(bytes);
    final format = body?['format'];
    if (format is int && format > _unlockFormat) {
      return (value: null, problem: SaveProblem.newerSaveFormat);
    }
    if (body
        case {
          'format': _unlockFormat,
          'unlocked': final Map<String, Object?> unlocked,
        }
        when format is int &&
            body.length == 2 &&
            unlocked.entries.every(_isUnlock)) {
      return (value: unlocked.cast<String, String>(), problem: null);
    }
    return (value: null, problem: null);
  }
}
