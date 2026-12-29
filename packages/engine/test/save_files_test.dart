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

  Future<void> _change(
    Future<void> Function() run, [
    Future<void> Function()? half,
  ]) async {
    if (dead) throw Killed();
    if (changes++ == killAt) {
      dead = true;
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
  late final first = engine.start().state;
  late final second = accept(engine, first, const Continue()).state;
  late final third = accept(engine, second, const Continue()).state;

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

  Future<void> expectSaved(SaveFiles store, Scenario s, GameState state) async {
    final result = await store.save(s, state);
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
  /// and hands each resulting directory to [check].
  Future<int> killEverywhere(
    String from,
    Future<void> Function(SaveFiles store) action,
    Future<void> Function(String root) check,
  ) async {
    var kills = 0;
    for (final partial in partials) {
      for (var at = 0; ; at++) {
        final root = temp.createTempSync('kill').path;
        for (final MapEntry(key: name, value: bytes) in snapshot(
          from,
        ).entries) {
          File('$root$name')
            ..createSync(recursive: true)
            ..writeAsBytesSync(bytes);
        }
        final files = KillingFileSystem(at, partial: partial);
        try {
          await action(SaveFiles(root, files: files));
        } on Killed {
          // The process is gone; only the directory is left.
        }
        await check(root);
        Directory(root).deleteSync(recursive: true);
        if (!files.dead) break;
        kills++;
      }
    }
    return kills;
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
    expect((result.state, result.source), (second, SaveSource.main));
  });

  test('case 1 survives a kill at every step of every save', () async {
    final case1 = Engine(
      parseScenario(
        File('$repositoryRoot/$caseDirectory/case.json').readAsStringSync(),
      ),
    );
    final s = case1.scenario;
    // The longest of the shortest routes, asking one hint at each puzzle.
    final route = routesToEndings(case1).values
        .reduce((a, b) => a.length >= b.length ? a : b);
    final actions = <GameAction>[];
    final states = [case1.start().state];
    void act(GameAction action) {
      actions.add(action);
      states.add(accept(case1, states.last, action).state);
    }

    for (final action in route) {
      if (s.nodes[states.last.nodeId] is PuzzleNode) act(const RequestHint());
      act(action);
    }
    expect(s.nodes[states.last.nodeId], isA<EndingNode>());

    final real = '${temp.path}/real';
    var kills = 0;
    for (var i = 0; i < states.length; i++) {
      final previous = i == 0 ? null : states[i - 1];
      kills += await killEverywhere(
        real,
        (store) async => expectSaved(store, s, states[i]),
        (root) async {
          final store = SaveFiles(root);
          final result = await store.load(s);
          var at = i - 1;
          if (result is Loaded) {
            expect(result.mainRefused, isNull);
            expect(result.state, anyOf(states[i], previous));
            if (result.state == states[i]) at = i;
          } else {
            expect(result, isA<NoSave>());
            expect(previous, isNull);
          }
          // Play on from what survived, saving over the leftovers.
          var state = at < 0 ? case1.start().state : (result as Loaded).state;
          for (final action in actions.skip(at < 0 ? 0 : at)) {
            state = accept(case1, state, action).state;
          }
          expect(state, states.last);
          await expectSaved(store, s, states[i]);
          expect((await loaded(store, s)).state, states[i]);
        },
      );
      await expectSaved(SaveFiles(real), s, states[i]);
    }
    expect(kills, greaterThan(states.length * partials.length * 2));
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
      expect((result.state, result.source), (first, SaveSource.backup));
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
          expect(result.state, anyOf(first, third));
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
        expect((await loaded(SaveFiles(root))).state, anyOf(second, third));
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
        newer.start().state,
      );
      await expectBlocked(SaveProblem.differentMajorVersion);
    });

    test('a failed migration leaves the file untouched', () async {
      await expectSaved(SaveFiles(temp.path), scenario, first);
      final before = snapshot(temp.path);
      final store = SaveFiles(
        temp.path,
        codec: SaveCodec(
          formatMigrations: [(envelope) => throw StateError('no')],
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
      expect((await loaded(store)).state, first);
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
        expect(result.state, second);
      } else {
        expect(result, isA<NoSave>());
      }
    });
  });

  test('a leftover temporary file is ignored', () async {
    final store = SaveFiles(temp.path);
    await expectSaved(store, scenario, first);
    File(path('save.tmp')).writeAsStringSync('x' * 10000);
    expect((await loaded(store)).state, first);
    await expectSaved(store, scenario, second);
    expect((await loaded(store)).state, second);
  });

  test('saves made without waiting run in order', () async {
    final store = SaveFiles(temp.path);
    final states = [first];
    for (final action in toReport) {
      states.add(accept(engine, states.last, action).state);
    }
    final results = [for (final s in states) store.save(scenario, s)];
    final last = store.load(scenario);
    expect(await Future.wait(results), everyElement(isA<SaveDone>()));
    expect((await last as Loaded).state, states.last);
    backup().copySync(main().path);
    expect((await loaded(store)).state, states[states.length - 2]);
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
    expect((await loaded(full)).state, first);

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
    final other = engineFor(package).start().state;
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
