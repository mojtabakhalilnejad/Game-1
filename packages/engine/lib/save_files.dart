/// Saves on disk: one directory per case, written so that a kill at any point
/// leaves the previous or the new save readable.
///
/// The only library of this package that uses `dart:io` and isolates.
///
/// Files are read and written on the calling isolate, without blocking it.
/// Encoding and verifying a playthrough takes long enough to drop frames, so
/// [SaveCodec] runs on a short-lived worker isolate.
///
/// ```
/// <root>/<case id>/save.json          the newest save
///                  save.backup.json   the one before it
///                  save.tmp           a write in progress; never read
///                  save.kept-N.json   refused or replaced by starting over
/// <root>/profile.json, results.json   the local profile, written the same way
/// <root>/unlocks.json                 opened cases, written the same way
/// ```
///
/// Data is flushed to disk before it is renamed into place. Dart cannot flush a
/// directory, so after a power cut (not a mere kill) the last renames may be
/// missing, which normally means an older save.
library;

import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';

import 'detective_engine.dart';
import 'src/loader.dart' show idPattern;
import 'src/save.dart' show readSigned, signJson;

part 'src/profile_files.dart';
part 'src/unlock_files.dart';

/// The file operations the store uses, so that tests can interrupt them.
/// Failures are [FileSystemException]s.
class SaveFileSystem {
  const SaveFileSystem();

  /// Null if there is no such file. Reads no more than one byte over
  /// [maxSaveBytes], enough for the codec to refuse a huge file.
  Future<List<int>?> read(String path) async {
    if (!await File(path).exists()) return null;
    // Copying byte by byte into a plain list would hold up the caller.
    final bytes = BytesBuilder(copy: false);
    await File(path).openRead(0, maxSaveBytes + 1).forEach(bytes.add);
    return bytes.takeBytes();
  }

  Future<bool> exists(String path) => File(path).exists();

  Future<void> createDirectory(String path) =>
      Directory(path).create(recursive: true);

  /// Replaces the content of [path] and waits for it to reach the disk.
  Future<void> writeFlushed(String path, List<int> bytes) async {
    final file = await File(path).open(mode: FileMode.write);
    try {
      await file.writeFrom(bytes);
      await file.flush();
    } finally {
      await file.close();
    }
  }

  /// Atomically replaces [to], which is in the same directory.
  Future<void> rename(String from, String to) => File(from).rename(to);

  Future<void> delete(String path) => File(path).delete();

  /// The paths of what is in the directory [path]; none if it is not one.
  Future<List<String>> list(String path) async {
    if (!await Directory(path).exists()) return const [];
    return [await for (final entry in Directory(path).list()) entry.path];
  }
}

/// Runs one encoding or checking job of [SaveFiles] and gives its result.
typedef SaveWorker = Future<R> Function<R>(R Function() job);

enum SaveSource { main, backup }

sealed class LoadResult {
  const LoadResult();
}

/// Nothing has been saved, or the player started over.
final class NoSave extends LoadResult {
  const NoSave();
}

final class Loaded extends LoadResult {
  const Loaded(this.playthrough, this.source, {this.mainRefused});
  final Playthrough playthrough;
  GameState get state => playthrough.state;
  final SaveSource source;

  /// Why the newest save was passed over. Null if it was used, or if an
  /// interrupted write left none.
  final RestoreRefused? mainRefused;
}

/// There are saves and none can be used. They stay where they are, and
/// [SaveFiles.save] refuses to write until [SaveFiles.startOver].
final class LoadRefused extends LoadResult {
  const LoadRefused({this.main, this.backup});
  final RestoreRefused? main;
  final RestoreRefused? backup;

  /// What to tell the player.
  SaveProblem get problem => (main ?? backup)!.problem;
}

sealed class SaveResult {
  const SaveResult();
}

final class SaveDone extends SaveResult {
  const SaveDone();
}

/// Nothing usable was overwritten.
final class SaveRefused extends SaveResult {
  const SaveRefused(this.problem, this.detail);
  final SaveProblem problem;
  final String detail;
}

/// The saves under one directory. Calls run one at a time, in the order made;
/// use a single instance per directory.
///
/// [codec] is copied to the worker isolate for every use. So it, and the
/// functions of its migrations, must hold only what can be sent between
/// isolates, and changes they make to anything outside are not seen here. A
/// worker that fails gives a refusal: [SaveProblem.writeFailed] for the save
/// being made, [SaveProblem.readFailed] for a file being checked.
///
/// A loaded playthrough holds an equal copy of the [Scenario] given to [load],
/// not that instance.
class SaveFiles {
  SaveFiles(
    this.root, {
    this.codec = const SaveCodec(),
    this.files = const SaveFileSystem(),
    this.worker = Isolate.run,
  });

  /// A directory of the app's own.
  final String root;
  final SaveCodec codec;
  final SaveFileSystem files;

  /// Leave this as [Isolate.run] in an app. It is there for tests whose clock
  /// is faked, such as widget tests, where an isolate's answer never arrives:
  /// those pass one that runs the job on the spot.
  final SaveWorker worker;

  Future<void> _queue = Future.value();

  /// The last few contents found good, so that a save does not replay the
  /// journals of the files already there again. Compared byte for byte.
  final List<({Scenario scenario, List<int> bytes, Restored result})> _good =
      [];

  Restored? _knownGood(List<int> bytes, Scenario scenario) {
    for (final good in _good) {
      if (identical(good.scenario, scenario) && _same(good.bytes, bytes)) {
        return good.result;
      }
    }
    return null;
  }

  void _remember(List<int> bytes, Scenario scenario, RestoreResult result) {
    if (result is! Restored) return;
    _good.add((scenario: scenario, bytes: bytes, result: result));
    if (_good.length > 3) _good.removeAt(0);
  }

  Future<T> _inTurn<T>(Future<T> Function() task) {
    final result = _queue.then((_) => task());
    _queue = result.then<void>((_) {}, onError: (Object _) {});
    return result;
  }

  /// Changes nothing on disk.
  Future<LoadResult> load(Scenario scenario) => _inTurn(() async {
    final paths = _Paths(root, scenario.info.id);
    final main = await _inspect(paths.main, scenario);
    if (main?.result case Restored(:final playthrough)) {
      return Loaded(playthrough, SaveSource.main);
    }
    final mainRefused = main?.result as RestoreRefused?;
    // The newest save may be fine: do not go back to an older one. The same if
    // a newer app wrote it: going on from the backup would set it aside.
    if ((main?.unchecked ?? false) || _fromNewerApp(mainRefused)) {
      return LoadRefused(main: mainRefused);
    }
    final backup = await _inspect(paths.backup, scenario);
    return switch (backup?.result) {
      Restored(:final playthrough) => Loaded(
        playthrough,
        SaveSource.backup,
        mainRefused: mainRefused,
      ),
      final RestoreRefused refused => LoadRefused(
        main: mainRefused,
        backup: refused,
      ),
      null =>
        mainRefused == null ? const NoSave() : LoadRefused(main: mainRefused),
    };
  });

  /// Makes [playthrough] the newest save; the one it replaces becomes the
  /// backup. Call after every accepted action.
  Future<SaveResult> save(Scenario scenario, Playthrough playthrough) =>
      _inTurn(() async {
        final paths = _Paths(root, scenario.info.id);
        final List<int> bytes;
        final RestoreResult result;
        try {
          (:bytes, :result) = await _encodeApart(
            worker,
            codec,
            scenario,
            playthrough,
          );
        } catch (error) {
          return SaveRefused(SaveProblem.writeFailed, _workerFailed(error));
        }
        // Never write a file that could not be loaded again.
        if (result case final RestoreRefused refused) {
          return SaveRefused(refused.problem, refused.detail);
        }
        _remember(bytes, scenario, result);
        try {
          await files.createDirectory(paths.directory);
          final main = await _inspect(paths.main, scenario);
          final backup = await _inspect(paths.backup, scenario);
          final found = [?main?.result, ?backup?.result];
          final refused = found.whereType<RestoreRefused>().toList();
          final unread = refused
              .where(
                (r) => r.problem == SaveProblem.readFailed || _fromNewerApp(r),
              )
              .firstOrNull;
          if (unread != null ||
              (found.isNotEmpty && refused.length == found.length)) {
            final reason = unread ?? refused.first;
            return SaveRefused(reason.problem, reason.detail);
          }
          if (_same(main?.bytes, bytes)) return const SaveDone();

          await _replace(
            files,
            paths,
            bytes,
            mainRefused: main == null ? null : main.result is RestoreRefused,
            backupRefused: backup?.result is RestoreRefused,
          );
          return const SaveDone();
        } on FileSystemException catch (error) {
          return SaveRefused(SaveProblem.writeFailed, '$error');
        }
      });

  /// Sets every save of the case aside, so that [load] finds none. Nothing is
  /// deleted but an unfinished write.
  Future<SaveResult> startOver(String caseId) => _inTurn(() async {
    final paths = _Paths(root, caseId);
    try {
      if (await files.exists(paths.temporary)) {
        await files.delete(paths.temporary);
      }
      // Backup first: a kill in between must not bring back older progress.
      for (final path in [paths.backup, paths.main]) {
        if (await files.exists(path)) await _keep(files, paths, path);
      }
      return const SaveDone();
    } on FileSystemException catch (error) {
      return SaveRefused(SaveProblem.writeFailed, '$error');
    }
  });

  /// Whether the case has a save: the newest, the backup or one set aside,
  /// usable or not. Null if that cannot be told.
  Future<bool?> hasSave(String caseId) => _inTurn(() async {
    final name = RegExp(r'[/\\]save(\.backup|\.kept-[0-9]+)?\.json$');
    try {
      final paths = _Paths(root, caseId);
      return (await files.list(paths.directory)).any(name.hasMatch);
    } on FileSystemException {
      return null;
    }
  });

  /// The run ids of every save file of every case, kept ones included. Null if
  /// something could not be read.
  Future<Set<String>?> runIds() => _inTurn(() async {
    try {
      final ids = <String>{};
      for (final directory in await files.list(root)) {
        for (final path in await files.list(directory)) {
          if (!path.endsWith('.json')) continue;
          final bytes = await files.read(path);
          if (bytes != null) ids.add(SaveCodec.runIdOf(bytes) ?? '');
        }
      }
      return ids..remove('');
    } on FileSystemException {
      return null;
    }
  });

  /// Null if there is no file. `unchecked` if the worker failed, so nothing
  /// is known about the content.
  Future<({List<int>? bytes, RestoreResult result, bool unchecked})?> _inspect(
    String path,
    Scenario scenario,
  ) async {
    ({List<int>? bytes, RestoreResult result, bool unchecked}) unread(
      String detail, {
      bool unchecked = false,
    }) => (
      bytes: null,
      result: RestoreRefused(SaveProblem.readFailed, detail),
      unchecked: unchecked,
    );
    final List<int>? bytes;
    try {
      bytes = await files.read(path);
    } on FileSystemException catch (error) {
      return unread('$error');
    }
    if (bytes == null) return null;
    var result = _knownGood(bytes, scenario) as RestoreResult?;
    if (result == null) {
      try {
        result = await _restoreApart(worker, codec, scenario, bytes);
      } catch (error) {
        return unread(_workerFailed(error), unchecked: true);
      }
      _remember(bytes, scenario, result);
    }
    return (bytes: bytes, result: result, unchecked: false);
  }
}

bool _fromNewerApp(RestoreRefused? refused) =>
    refused?.problem == SaveProblem.newerSaveFormat ||
    refused?.problem == SaveProblem.newerEngine;

/// The one way a file with a backup is replaced. [mainRefused] is null if there
/// is no main file. A refused file is moved aside, never replaced; so it never
/// becomes the backup either.
Future<void> _replace(
  SaveFileSystem files,
  _Paths paths,
  List<int> bytes, {
  required bool? mainRefused,
  required bool backupRefused,
}) async {
  await files.writeFlushed(paths.temporary, bytes);
  if (backupRefused) await _keep(files, paths, paths.backup);
  if (mainRefused == true) {
    await _keep(files, paths, paths.main);
  } else if (mainRefused == false) {
    await files.rename(paths.main, paths.backup);
  }
  await files.rename(paths.temporary, paths.main);
}

/// Renames [path] to the first free `<name>.kept-N.json`.
Future<void> _keep(SaveFileSystem files, _Paths paths, String path) async {
  var n = 1;
  while (await files.exists(paths.kept(n))) {
    n++;
  }
  await files.rename(path, paths.kept(n));
}

// The workers are top-level functions so that the closures sent to the other
// isolate hold their parameters and nothing else.

Future<({List<int> bytes, RestoreResult result})> _encodeApart(
  SaveWorker worker,
  SaveCodec codec,
  Scenario scenario,
  Playthrough playthrough,
) => worker(() {
  final bytes = codec.encode(playthrough);
  return (bytes: bytes, result: codec.restore(bytes, scenario));
});

Future<RestoreResult> _restoreApart(
  SaveWorker worker,
  SaveCodec codec,
  Scenario scenario,
  List<int> bytes,
) => worker(() => codec.restore(bytes, scenario));

String _workerFailed(Object error) => 'the save worker failed: $error';

bool _same(List<int>? a, List<int> b) {
  if (a == null || a.length != b.length) return false;
  for (var i = 0; i < b.length; i++) {
    if (a[i] != b[i]) return false;
  }
  return true;
}

class _Paths {
  _Paths(String root, String caseId)
    : directory = '$root/$caseId',
      name = 'save' {
    // The loader's id format; keeps the id from leaving the root.
    if (!idPattern.hasMatch(caseId)) {
      throw ArgumentError.value(caseId, 'caseId', 'not a case id');
    }
  }

  /// The files called [name] directly in [directory].
  _Paths.named(this.directory, this.name);

  final String directory;
  final String name;

  String get main => '$directory/$name.json';
  String get backup => '$directory/$name.backup.json';
  String get temporary => '$directory/$name.tmp';
  String kept(int n) => '$directory/$name.kept-$n.json';
}
