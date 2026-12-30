/// The file store: kills at every step of a write, damaged files and
/// concurrent calls.
library;

import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:test/test.dart';

import 'case1_support.dart';
import 'support.dart';

class Killed implements Exception {}

/// Dies at change number [killAt] (counted from 0) and does nothing after it.
/// A killed write leaves [partial] of its bytes behind.
class KillingFileSystem extends SaveFileSystem {
  KillingFileSystem(this.killAt, {this.partial = 0});
  final int killAt;
  final double partial;
  int changes = 0;
  bool dead = false;

  /// Whether it died in a write, the one change [partial] makes a difference to.
  bool diedWriting = false;

  Future<void> _change(
    Future<void> Function() run, [
    Future<void> Function()? half,
  ]) async {
    if (dead) throw Killed();
    if (changes++ == killAt) {
      dead = true;
      diedWriting = half != null;
      await half?.call();
      throw Killed();
    }
    await run();
  }

  @override
  Future<void> createDirectory(String path) =>
      _change(() => super.createDirectory(path));

  @override
  Future<void> writeFlushed(String path, List<int> bytes) => _change(
    () => super.writeFlushed(path, bytes),
    () => super.writeFlushed(
      path,
      bytes.sublist(0, (bytes.length * partial).floor()),
    ),
  );

  @override
  Future<void> rename(String from, String to) =>
      _change(() => super.rename(from, to));

  @override
  Future<void> delete(String path) => _change(() => super.delete(path));
}

class FailingFileSystem extends SaveFileSystem {
  const FailingFileSystem({this.reads = false, this.writes = false});
  final bool reads;
  final bool writes;

  @override
  Future<List<int>?> read(String path) =>
      reads ? throw const FileSystemException('read') : super.read(path);

  @override
  Future<void> writeFlushed(String path, List<int> bytes) => writes
      ? throw const FileSystemException('disk full')
      : super.writeFlushed(path, bytes);
}

/// How much of the temporary file a killed write may leave.
const partials = [0.0, 0.5, 0.999, 1.0];

void main() {
  late Directory temp;
  setUp(() => temp = Directory.systemTemp.createTempSync('saves'));
  tearDown(() => temp.deleteSync(recursive: true));

  final engine = engineFor(basicPackage());
  final scenario = engine.scenario;
  late final first = Playthrough.start(engine);
  late final second = advance(first, const Continue());
  late final third = advance(second, const Continue());

  String path(String name, [String? root]) =>
      '${root ?? temp.path}/fx_case/$name';
  File main() => File(path('save.json'));
  File backup() => File(path('save.backup.json'));

  Map<String, List<int>> snapshot(String root) => {
    if (Directory(root).existsSync())
      for (final file in Directory(
        root,
      ).listSync(recursive: true).whereType<File>())
        file.path.substring(root.length): file.readAsBytesSync(),
  };

  Future<void> expectSaved(
    SaveFiles store,
    Scenario s,
    Playthrough playthrough,
  ) async {
    final result = await store.save(s, playthrough);
    expect(
      result,
      isA<SaveDone>(),
      reason: result is SaveRefused ? result.detail : null,
    );
  }

  Future<Loaded> loaded(SaveFiles store, [Scenario? s]) async {
    final result = await store.load(s ?? scenario);
    expect(result, isA<Loaded>());
    return result as Loaded;
  }

  /// Runs [action] on a copy of [from] once for every point it can be killed,
  /// and hands each resulting directory to [check]. A write is killed with each
  /// of [partials]; the other points leave one directory, so are run once.
  Future<int> killEverywhere(
    String from,
    Future<void> Function(SaveFiles store) action,
    Future<void> Function(String root) check,
  ) async {
    var kills = 0;
    var at = 0;
    var next = 0; // index into partials
    while (true) {
      final root = temp.createTempSync('kill').path;
      for (final MapEntry(key: name, value: bytes) in snapshot(from).entries) {
        File('$root$name')
          ..createSync(recursive: true)
          ..writeAsBytesSync(bytes);
      }
      final files = KillingFileSystem(at, partial: partials[next]);
      try {
        await action(SaveFiles(root, files: files));
      } on Killed {
        // The process is gone; only the directory is left.
      }
      await check(root);
      Directory(root).deleteSync(recursive: true);
      if (!files.dead) return kills;
      kills++;
      if (files.diedWriting && next + 1 < partials.length) {
        next++;
      } else {
        next = 0;
        at++;
      }
    }
  }

  test('nothing saved', () async {
    expect(await SaveFiles(temp.path).load(scenario), isA<NoSave>());
  });

  test('save, load and keep the previous save as backup', () async {
    final store = SaveFiles(temp.path);
    await expectSaved(store, scenario, first);
    expect(backup().existsSync(), isFalse);
    await expectSaved(store, scenario, second);
    expect(main().readAsBytesSync(), const SaveCodec().encode(second));
    expect(backup().readAsBytesSync(), const SaveCodec().encode(first));
    // Saving the same state again must not push the previous one out.
    await expectSaved(store, scenario, second);
    expect(backup().readAsBytesSync(), const SaveCodec().encode(first));
    final result = await loaded(store);
    expect((result.state, result.source), (second.state, SaveSource.main));
  });

  /// Saves every step of [steps] in turn, killing each save at every point.
  /// After each, state and history are those of the previous or the new step,
  /// and playing on from there ends the same.
  Future<void> expectSurvivesKills(List<Playthrough> steps) async {
    final s = steps.first.engine.scenario;
    final real = '${temp.path}/real';
    var kills = 0;
    for (var i = 0; i < steps.length; i++) {
      kills += await killEverywhere(
        real,
        (store) async => expectSaved(store, s, steps[i]),
        (root) async {
          final store = SaveFiles(root);
          final result = await store.load(s);
          var survived = Playthrough.start(steps.first.engine);
          if (result is Loaded) {
            expect(result.mainRefused, isNull);
            final at = result.playthrough.history.length - 1;
            expect(at, anyOf(i, i - 1));
            expect(result.state, steps[at].state);
            expect(historyOf(result.playthrough), historyOf(steps[at]));
            survived = result.playthrough;
          } else {
            expect(result, isA<NoSave>());
            expect(i, 0);
          }
          // Play on from what survived, saving over the leftovers.
          for (final action in steps.last.journal.skip(
            survived.journal.length,
          )) {
            survived = advance(survived, action);
          }
          expect(survived.state, steps.last.state);
          expect(historyOf(survived), historyOf(steps.last));
          await expectSaved(store, s, steps[i]);
          expect((await loaded(store, s)).state, steps[i].state);
        },
      );
      await expectSaved(SaveFiles(real), s, steps[i]);
    }
    // Every save dies at least in each partial write and in the final rename.
    expect(kills, greaterThan(steps.length * partials.length));
    Directory(real).deleteSync(recursive: true);
  }

  test('interleaved threads, repeated visits, wrong answers and hints '
      'survive a kill at every step of every save', () async {
    final interleaved = engineFor(interleavedPackage());
    final steps = [Playthrough.start(interleaved)];
    for (final action in interleavedRoute) {
      steps.add(advance(steps.last, action));
    }
    await expectSurvivesKills(steps);
  }, timeout: const Timeout(Duration(minutes: 5)));

  test('case 1 survives a kill at every step of every save', () async {
    final case1 = Engine(
      parseScenario(
        File('$repositoryRoot/$caseDirectory/case.json').readAsStringSync(),
      ),
    );
    await expectSurvivesKills(case1Steps(case1));
  }, timeout: const Timeout(Duration(minutes: 5)));

  group('a damaged main file', () {
    setUp(() async {
      final store = SaveFiles(temp.path);
      await expectSaved(store, scenario, first);
      await expectSaved(store, scenario, second);
      main().writeAsStringSync('{"half');
    });

    test('loads the backup, says so and changes nothing', () async {
      final before = snapshot(temp.path);
      final result = await loaded(SaveFiles(temp.path));
      expect((result.state, result.source), (first.state, SaveSource.backup));
      expect(result.mainRefused!.problem, SaveProblem.corrupt);
      expect(snapshot(temp.path), before);
    });

    test('is moved aside by the next save, not made the backup', () async {
      await expectSaved(SaveFiles(temp.path), scenario, third);
      expect(File(path('save.kept-1.json')).readAsStringSync(), '{"half');
      expect(backup().readAsBytesSync(), const SaveCodec().encode(first));
      expect(main().readAsBytesSync(), const SaveCodec().encode(third));
    });

    test('survives a kill at every step of that save', () async {
      final kills = await killEverywhere(
        temp.path,
        (store) async => expectSaved(store, scenario, third),
        (root) async {
          final result = await loaded(SaveFiles(root));
          expect(result.state, anyOf(first.state, third.state));
        },
      );
      expect(kills, greaterThan(0));
    });
  });

  test('a damaged backup is moved aside, also under kills', () async {
    final store = SaveFiles(temp.path);
    await expectSaved(store, scenario, first);
    await expectSaved(store, scenario, second);
    backup().writeAsStringSync('junk');
    await killEverywhere(
      temp.path,
      (store) async => expectSaved(store, scenario, third),
      (root) async {
        expect(
          (await loaded(SaveFiles(root))).state,
          anyOf(second.state, third.state),
        );
      },
    );
    await expectSaved(store, scenario, third);
    expect(File(path('save.kept-1.json')).readAsStringSync(), 'junk');
    expect(backup().readAsBytesSync(), const SaveCodec().encode(second));
  });

  group('no usable save', () {
    Future<void> expectBlocked(SaveProblem problem) async {
      final store = SaveFiles(temp.path);
      final before = snapshot(temp.path);
      final result = await store.load(scenario);
      expect((result as LoadRefused).problem, problem);
      final write = await store.save(scenario, third);
      expect((write as SaveRefused).problem, problem);
      expect(snapshot(temp.path), before);
    }

    setUp(() => Directory('${temp.path}/fx_case').createSync());

    test('both copies bad', () async {
      main().writeAsStringSync('');
      backup().writeAsStringSync('junk');
      await expectBlocked(SaveProblem.corrupt);
    });

    test('only a bad main', () async {
      main().writeAsStringSync('junk');
      await expectBlocked(SaveProblem.corrupt);
    });

    test('only a bad backup', () async {
      backup().writeAsStringSync('junk');
      await expectBlocked(SaveProblem.corrupt);
    });

    test('a save from a newer major is kept', () async {
      final package = basicPackage();
      (package['case']! as Map<String, Object?>)['version'] = '2.0.0';
      final newer = engineFor(package);
      await expectSaved(
        SaveFiles(temp.path),
        newer.scenario,
        Playthrough.start(newer),
      );
      await expectBlocked(SaveProblem.differentMajorVersion);
    });

    test('a failed migration leaves the file untouched', () async {
      await expectSaved(SaveFiles(temp.path), scenario, first);
      final before = snapshot(temp.path);
      final store = SaveFiles(
        temp.path,
        codec: SaveCodec(
          formatMigrations: [
            ...saveMigrations,
            (envelope) => throw StateError('no'),
          ],
        ),
      );
      final result = await store.load(scenario);
      expect(
        (result as LoadRefused).problem,
        SaveProblem.formatMigrationFailed,
      );
      expect(await store.save(scenario, second), isA<SaveRefused>());
      expect(snapshot(temp.path), before);
    });

    test('startOver keeps the files and allows saving again', () async {
      main().writeAsStringSync('junk one');
      backup().writeAsStringSync('junk two');
      File(path('save.tmp')).writeAsStringSync('half');
      final store = SaveFiles(temp.path);
      expect(await store.startOver('fx_case'), isA<SaveDone>());
      expect(await store.load(scenario), isA<NoSave>());
      expect(File(path('save.kept-1.json')).readAsStringSync(), 'junk two');
      expect(File(path('save.kept-2.json')).readAsStringSync(), 'junk one');
      expect(File(path('save.tmp')).existsSync(), isFalse);
      await expectSaved(store, scenario, first);
      expect((await loaded(store)).state, first.state);
    });
  });

  test('a killed startOver never brings back older progress', () async {
    final store = SaveFiles(temp.path);
    await expectSaved(store, scenario, first);
    await expectSaved(store, scenario, second);
    await killEverywhere(temp.path, (s) => s.startOver('fx_case'), (
      root,
    ) async {
      final result = await SaveFiles(root).load(scenario);
      if (result is Loaded) {
        expect(result.state, second.state);
      } else {
        expect(result, isA<NoSave>());
      }
    });
  });

  test('a huge file is read only in part and refused', () async {
    Directory('${temp.path}/fx_case').createSync();
    main().openSync(mode: FileMode.write)
      ..truncateSync(maxSaveBytes * 4)
      ..closeSync();
    expect(
      await const SaveFileSystem().read(main().path),
      hasLength(maxSaveBytes + 1),
    );
    final result = await SaveFiles(temp.path).load(scenario);
    expect((result as LoadRefused).problem, SaveProblem.corrupt);
  });

  test('a leftover temporary file is ignored', () async {
    final store = SaveFiles(temp.path);
    await expectSaved(store, scenario, first);
    File(path('save.tmp')).writeAsStringSync('x' * 10000);
    expect((await loaded(store)).state, first.state);
    await expectSaved(store, scenario, second);
    expect((await loaded(store)).state, second.state);
  });

  test('saves made without waiting run in order', () async {
    final store = SaveFiles(temp.path);
    final steps = [first];
    for (final action in toReport) {
      steps.add(advance(steps.last, action));
    }
    final results = [for (final s in steps) store.save(scenario, s)];
    final last = store.load(scenario);
    expect(await Future.wait(results), everyElement(isA<SaveDone>()));
    expect((await last as Loaded).state, steps.last.state);
    backup().copySync(main().path);
    expect((await loaded(store)).state, steps[steps.length - 2].state);
  });

  test('file system failures are typed and lose nothing', () async {
    await expectSaved(SaveFiles(temp.path), scenario, first);
    final before = snapshot(temp.path);

    final full = SaveFiles(
      temp.path,
      files: const FailingFileSystem(writes: true),
    );
    final write = await full.save(scenario, second);
    expect((write as SaveRefused).problem, SaveProblem.writeFailed);
    // The queue goes on after a failure.
    expect((await loaded(full)).state, first.state);

    final unreadable = SaveFiles(
      temp.path,
      files: const FailingFileSystem(reads: true),
    );
    final load = await unreadable.load(scenario);
    expect((load as LoadRefused).problem, SaveProblem.readFailed);
    final blocked = await unreadable.save(scenario, second);
    expect((blocked as SaveRefused).problem, SaveProblem.readFailed);
    expect(snapshot(temp.path), before);
  });

  test('a state that could not be loaded again is not written', () async {
    final package = basicPackage();
    (package['case']! as Map<String, Object?>)['id'] = 'fx_two';
    final other = Playthrough.start(engineFor(package));
    final result = await SaveFiles(temp.path).save(scenario, other);
    expect((result as SaveRefused).problem, SaveProblem.otherCase);
    expect(snapshot(temp.path), isEmpty);
  });

  test('a case id cannot leave the root', () async {
    final store = SaveFiles('${temp.path}/root');
    for (final id in ['..', '../x', 'a/b', r'a\b', '', 'A', '/etc']) {
      await expectLater(store.startOver(id), throwsArgumentError);
    }
    expect(temp.listSync(), isEmpty);
  });
}
