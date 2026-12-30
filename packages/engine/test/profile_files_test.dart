/// The profile and results on disk: kills at every step, damaged files, failed
/// writes, deletion, and saves from before format 2.
library;

import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:test/test.dart';

import 'case1_support.dart';
import 'save_files_test.dart' show FailingFileSystem, Killed, KillingFileSystem;
import 'save_support.dart';
import 'support.dart';

void main() {
  late Directory temp;
  setUp(() => temp = Directory.systemTemp.createTempSync('profile'));
  tearDown(() => temp.deleteSync(recursive: true));

  final source = File('$repositoryRoot/$caseDirectory/case.json')
      .readAsStringSync();
  final engine = Engine(parseScenario(source));
  final scenario = engine.scenario;
  final caseId = scenario.info.id;
  late final route = routesToEndings(engine).values.first;

  /// A run of [actions] actions; all of the route if not given.
  Playthrough run(String? id, [int? actions]) => route
      .take(actions ?? route.length)
      .fold(Playthrough.start(engine, runId: id), advance);
  late final one = run('run-1');
  late final two = run('run-2');

  var ids = 0;
  var clock = '2026-01-02T00:00:00Z';
  ProfileFiles profile([String? root, SaveFileSystem? files]) => ProfileFiles(
    SaveFiles(
      root ?? temp.path,
      files: files ?? const SaveFileSystem(),
      worker: <R>(R Function() job) async => job(),
    ),
    newId: () => 'player-${++ids}',
    now: () => clock,
  );

  File file(String name) => File('${temp.path}/$name');
  Map<String, List<int>> snapshot([String? root]) => {
    for (final f in Directory(
      root ?? temp.path,
    ).listSync(recursive: true).whereType<File>())
      f.path.substring((root ?? temp.path).length): f.readAsBytesSync(),
  };
  List<String> runIds(ProfileView view) => [
    for (final r in view.results) r.runId,
  ];
  int length(String s) => s.runes.length;

  /// Kills [action] at every change it makes, on a copy of the directory.
  Future<void> killEverywhere(
    Future<Object?> Function(ProfileFiles p) action,
    Future<void> Function(String root) check,
  ) async {
    final before = snapshot();
    for (var at = 0; ; at++) {
      var died = false;
      for (final partial in [0.0, 0.5, 1.0]) {
        final copy = Directory.systemTemp.createTempSync('kill');
        for (final MapEntry(:key, :value) in before.entries) {
          File('${copy.path}$key')
            ..createSync(recursive: true)
            ..writeAsBytesSync(value);
        }
        final killing = KillingFileSystem(at, partial: partial);
        try {
          await action(profile(copy.path, killing));
        } on Killed {
          // The process is gone; only the directory is left.
        }
        died = killing.dead;
        await check(copy.path);
        copy.deleteSync(recursive: true);
      }
      if (!died) return;
    }
  }

  test('a new player has nothing, and reading writes nothing', () async {
    final view = await profile().read();
    expect(view.nickname, isNull);
    expect(view.createdAt, isNull);
    expect(view.results, isEmpty);
    expect(
      (view.profileLost, view.resultsLost, view.problem),
      (false, false, null),
    );
    expect(temp.listSync(), isEmpty);
  });

  test('records a finished run once, with everything the ADR lists', () async {
    final store = profile();
    expect(await store.record(one), isTrue);
    final before = snapshot();
    expect(await profile().record(one), isTrue);
    expect(snapshot(), before);
    final r = (await profile().read()).results.single;
    final score = scoreOf(one) as Scored;
    expect(r.toJson(), {
      'run_id': 'run-1',
      'player_id': r.playerId,
      'case_id': caseId,
      'case_version': scenario.info.version,
      'rubric_version': scenario.scoring!.version,
      'rubric_sha256': scenario.scoring!.sha256,
      'engine_version': engineVersion,
      'ending_id': (scenario.nodes[one.state.nodeId]! as EndingNode).ending,
      'sections': [
        for (final s in score.sections)
          {'id': s.id, 'points': s.points, 'max': s.max},
      ],
      'total': score.total,
      'hint_points': score.hintPoints,
      'status': 'counted',
      'reason': null,
      'finished_at': clock,
    });
    expect((await profile().read()).createdAt, clock);
  });

  test('the same run id is never recorded twice', () async {
    final store = profile();
    final both = [store.record(one), store.record(run('run-1'))];
    expect(await Future.wait(both), [true, true]);
    expect(runIds(await store.read()), ['run-1']);
  });

  test('an unfinished run or one without an id is not recorded', () async {
    final store = profile();
    await store.record(run('run-1', 3));
    await store.record(run(null));
    expect(temp.listSync(), isEmpty);
    final view = await store.read();
    expect(view.whyNotCounted(run(null, 3)), NotCounted.noRunId);
    expect(view.whyNotCounted(run('run-1', 3)), isNull);
  });

  test('a later clock reading changes no order', () async {
    final store = profile();
    await store.record(one);
    clock = '2000-01-01T00:00:00Z';
    await store.record(two);
    clock = '2026-01-02T00:00:00Z';
    final view = await store.read();
    expect(runIds(view), ['run-1', 'run-2']);
    final record = PersonalRecord(view.results, {
      caseId: scenario.scoring!.sha256,
    });
    expect(record.best[caseId]!.runId, 'run-1');
  });

  group('saves from before format 2', () {
    final fixtures = Directory('test/fixtures/saves')
        .listSync(recursive: true)
        .whereType<File>()
        .where((f) => f.path.contains('case1_'))
        .toList();

    test('there are some, written by the format 1 app', () {
      expect(
        fixtures.where((f) => f.path.contains('case1_0.5.0')),
        hasLength(2),
      );
      for (final f in fixtures) {
        expect(bodyOf(f.readAsBytesSync())['save_version'], 1);
      }
    });

    test('the mid game one stays playable, has no id and is not counted', () {
      final old = File('test/fixtures/saves/case1_0.5.0/mid_game.json')
          .readAsBytesSync();
      final loaded = codec.restore(old, scenario) as Restored;
      expect(loaded.playthrough.runId, isNull);
      // Carried over to the case of now, with nothing else changed.
      expect(loaded.state.toJson(), {
        ...bodyOf(old)['state']! as Map<String, Object?>,
        'case_version': scenario.info.version,
      });
      expect(
        const ProfileView().whyNotCounted(loaded.playthrough),
        NotCounted.noRunId,
      );
      final written = bodyOf(codec.encode(loaded.playthrough));
      expect(written['save_version'], 2);
      expect(written['run_id'], isNull);
    });

    test('saving over one keeps it as the backup', () async {
      final old = File('test/fixtures/saves/case1_0.5.0/mid_game.json')
          .readAsBytesSync();
      file('$caseId/save.json')
        ..createSync(recursive: true)
        ..writeAsBytesSync(old);
      final saves = SaveFiles(temp.path);
      final loaded = await saves.load(scenario) as Loaded;
      final next = loaded.playthrough.apply(const Continue());
      final game = next.result.rejection == null
          ? next.playthrough
          : loaded.playthrough;
      expect(await saves.save(scenario, game), isA<SaveDone>());
      expect((await saves.load(scenario) as Loaded).playthrough.runId, isNull);
      if (next.result.rejection == null) {
        expect(file('$caseId/save.backup.json').readAsBytesSync(), old);
      }
    });

    test('the finished one records nothing', () async {
      final old = File('test/fixtures/saves/case1_0.5.0/end.json')
          .readAsBytesSync();
      final loaded = codec.restore(old, scenario) as Restored;
      expect(scenario.nodes[loaded.state.nodeId], isA<EndingNode>());
      await profile().record(loaded.playthrough);
      expect(temp.listSync(), isEmpty);
    });
  });

  group('results of format 1, written by engine 0.1.1', () {
    const old = 'test/fixtures/records/case1_0.5.0';
    List<int> fixture(String name) => File('$old/$name').readAsBytesSync();
    List<Map<String, Object?>> rows(List<int> bytes) =>
        (bodyOf(bytes)['results']! as List).cast<Map<String, Object?>>();

    void put() {
      file('profile.json').writeAsBytesSync(fixture('profile.json'));
      file('results.json').writeAsBytesSync(fixture('results.json'));
    }

    test('are read with the same totals, and nothing is written', () async {
      expect(bodyOf(fixture('results.json'))['format'], 1);
      put();
      final before = snapshot();
      final view = await profile().read();
      expect(view.resultsLost, isFalse);
      expect(
        [for (final r in view.results) (r.total, r.hintPoints, r.caseVersion)],
        [(null, 0, '0.5.0'), (75, 0, '0.5.0')],
      );
      expect(
        [for (final r in view.results) r.toJson()],
        [
          for (final r in rows(fixture('results.json')))
            {...r, 'hint_points': 0},
        ],
      );
      expect(snapshot(), before);
    });

    test('become format 2 with the next result, the old file kept', () async {
      put();
      await profile().record(two);
      final written = bodyOf(file('results.json').readAsBytesSync());
      expect(written['format'], 2);
      expect(rows(file('results.json').readAsBytesSync()).take(2), [
        for (final r in rows(fixture('results.json'))) {...r, 'hint_points': 0},
      ]);
      expect(
        file('results.backup.json').readAsBytesSync(),
        fixture('results.json'),
      );
      // The profile has its own format, which has not changed.
      expect(bodyOf(file('profile.json').readAsBytesSync())['format'], 1);
      expect(runIds(await profile().read()), [
        'fixture-run-2',
        'fixture-run-1',
        'run-2',
      ]);
    });

    test('a row that already has the new field is damage', () async {
      final body = bodyOf(fixture('results.json'));
      (body['results']! as List)
              .cast<Map<String, Object?>>()
              .first['hint_points'] =
          0;
      file('results.json').writeAsBytesSync(sign(body));
      expect((await profile().read()).resultsLost, isTrue);
    });

    test('a finished 0.5.0 run is not scored by the rubric of now, and its '
        'record stays', () async {
      put();
      final restored = codec.restore(fixture('end_save.json'), scenario);
      final game = (restored as Restored).playthrough;
      expect(game.runId, 'fixture-run-1');
      expect(scenario.info.version, isNot('0.5.0'));
      expect((scoreOf(game) as NotScored).reason, NoScore.versionsChanged);
      final before = snapshot();
      expect(await profile().record(game), isTrue);
      expect(snapshot(), before);
      final record = PersonalRecord((await profile().read()).results, {
        caseId: scenario.scoring!.sha256,
      });
      final kept = record.history.last;
      expect(
        (kept.total, kept.caseVersion, kept.rubricVersion),
        (75, '0.5.0', 1),
      );
      expect(record.isCurrent(kept), isFalse);
      expect(record.best, isEmpty);
    });
  });

  group('an update in the middle of a run', () {
    Future<void> expectNotCounted(Restored restored) async {
      var game = restored.playthrough;
      expect(game.runId, 'run-1');
      expect(
        const ProfileView().whyNotCounted(game),
        NotCounted.versionsChanged,
      );
      for (final action in route.skip(game.journal.length)) {
        game = advance(game, action);
      }
      final store = profile();
      await store.record(game);
      final r = (await store.read()).results.single;
      expect(r.notCounted, NotCounted.versionsChanged);
      expect(r.total, isNull);
      expect(r.sections, isEmpty);
    }

    test('of the engine', () async {
      final body = bodyOf(codec.encode(run('run-1', 10)))
        ..['engine_version'] = '0.1.0';
      await expectNotCounted(codec.restore(sign(body), scenario) as Restored);
    });

    test('of the case', () async {
      final version = scenario.info.version;
      final [major, minor, patch] = version.split('.').map(int.parse).toList();
      final newer = parseScenario(
        source.replaceFirst(
          '"version": "$version"',
          '"version": "$major.$minor.${patch + 1}"',
        ),
      );
      await expectNotCounted(
        codec.restore(codec.encode(run('run-1', 10)), newer) as Restored,
      );
    });
  });

  group('a kill at every step', () {
    test('of the first recording', () async {
      await killEverywhere((p) => p.record(one), (root) async {
        final view = await profile(root).read();
        expect(view.problem, isNull);
        expect((view.profileLost, view.resultsLost), (false, false));
        // Opening the finished save again records it, once.
        await profile(root).record(one);
        await profile(root).record(one);
        expect(runIds(await profile(root).read()), ['run-1']);
      });
    });

    test('of a later recording', () async {
      await profile().record(one);
      await profile().record(two);
      await killEverywhere((p) => p.record(run('run-3')), (root) async {
        final view = await profile(root).read();
        expect((view.profileLost, view.resultsLost), (false, false));
        expect(runIds(view).take(2), ['run-1', 'run-2']);
        await profile(root).record(run('run-3'));
        expect(runIds(await profile(root).read()), ['run-1', 'run-2', 'run-3']);
      });
    });

    test('of a new nickname', () async {
      await profile().setNickname('old', length);
      await profile().setNickname('older', length);
      await killEverywhere((p) => p.setNickname('new', length), (root) async {
        final view = await profile(root).read();
        expect(view.nickname, anyOf('older', 'new'));
        expect(view.profileLost, isFalse);
      });
    });

    test('of a deletion', () async {
      final saves = SaveFiles(temp.path);
      await saves.save(scenario, one);
      final store = profile();
      await store.setNickname('name', length);
      await store.record(one);
      await store.record(two);
      // With a backup of both.
      await store.setNickname('other', length);
      final oldId = (await store.read()).results.first.playerId;
      await killEverywhere((p) => p.delete(), (root) async {
        final view = await profile(root).read();
        expect((view.profileLost, view.resultsLost), (false, false));
        if (view.nickname != null) {
          // Nothing happened yet.
          expect(view.nickname, 'other');
          expect(runIds(view), ['run-1', 'run-2']);
          return;
        }
        expect(view.results, isEmpty);
        await profile(root).record(one);
        expect((await profile(root).read()).results, isEmpty);
        // Nothing of the old identity can be recovered.
        for (final MapEntry(:key, :value) in snapshot(root).entries) {
          if (key.startsWith('/$caseId/')) continue;
          expect(String.fromCharCodes(value), isNot(contains(oldId)));
        }
        // Nor after the profile file is damaged.
        File('$root/profile.json').writeAsStringSync('junk');
        final damaged = await profile(root).read();
        expect(damaged.nickname, isNull);
        expect(damaged.results, isEmpty);
        await profile(root).record(one);
        expect((await profile(root).read()).results, isEmpty);
      });
    });
  });

  group('deleting the profile', () {
    test('keeps saves, and their runs are never recorded again', () async {
      final saves = SaveFiles(temp.path);
      await saves.save(scenario, one);
      final store = profile();
      await store.setNickname('name', length);
      await store.record(one);
      final oldId = (await store.read()).results.single.playerId;
      final saved = file('$caseId/save.json').readAsBytesSync();

      expect(await store.delete(), isTrue);
      expect(file('$caseId/save.json').readAsBytesSync(), saved);
      final reopened = await saves.load(scenario) as Loaded;
      await profile().record(reopened.playthrough);
      final view = await profile().read();
      expect(view.nickname, isNull);
      expect(view.results, isEmpty);
      expect(
        view.whyNotCounted(reopened.playthrough),
        NotCounted.profileDeleted,
      );
      // The report card of the run is still there.
      expect(scoreOf(reopened.playthrough), isA<Scored>());

      await profile().record(two);
      expect((await profile().read()).results.single.playerId, isNot(oldId));
    });

    test('closes a run in progress, saved or only in memory', () async {
      final saves = SaveFiles(temp.path);
      await saves.save(scenario, run('run-1', 5));
      expect(await profile().delete(openRuns: ['run-2']), isTrue);
      await profile().record(one);
      await profile().record(two);
      await profile().record(run('run-3'));
      expect(runIds(await profile().read()), ['run-3']);
    });

    test('twice keeps the runs closed the first time', () async {
      expect(await profile().delete(openRuns: ['run-1']), isTrue);
      expect(await profile().delete(), isTrue);
      await profile().record(one);
      expect((await profile().read()).results, isEmpty);
    });

    test('fails whole if a save cannot be read', () async {
      await SaveFiles(temp.path).save(scenario, one);
      await profile().record(one);
      final before = snapshot();
      final blind = _NoSaveReads(caseId);
      expect(await profile(null, blind).delete(), isFalse);
      expect(snapshot(), before);
    });
  });

  group('a full disk', () {
    const full = FailingFileSystem(writes: true);

    test('records nothing, says so, and works later', () async {
      await profile().record(one);
      final before = snapshot();
      expect(await profile(null, full).record(two), isFalse);
      expect(
        await profile(null, full).setNickname('name', length),
        NicknameResult.failed,
      );
      expect(await profile(null, full).delete(), isFalse);
      expect(snapshot(), before);
      expect(await profile().record(two), isTrue);
      expect(runIds(await profile().read()), ['run-1', 'run-2']);
    });
  });

  group('damaged files', () {
    Future<void> twoOfEach() async {
      final store = profile();
      await store.setNickname('first', length);
      await store.setNickname('second', length);
      await store.record(one);
      await store.record(two);
    }

    test('a bad main file gives way to the backup and is kept', () async {
      await twoOfEach();
      file('profile.json').writeAsStringSync('junk p');
      file('results.json').writeAsStringSync('junk r');
      final store = profile();
      var view = await store.read();
      expect(view.nickname, 'first');
      expect(runIds(view), ['run-1']);
      expect((view.profileLost, view.resultsLost), (false, false));
      // The finished save of the second run brings it back.
      await store.record(two);
      await store.setNickname('third', length);
      view = await store.read();
      expect(view.nickname, 'third');
      expect(runIds(view), ['run-1', 'run-2']);
      expect(file('profile.kept-1.json').readAsStringSync(), 'junk p');
      expect(file('results.kept-1.json').readAsStringSync(), 'junk r');
    });

    test('a profile with no good copy is recovered from the results', () async {
      await twoOfEach();
      final id = (await profile().read()).results.first.playerId;
      file('profile.json').writeAsStringSync('junk');
      file('profile.backup.json').writeAsStringSync('junk');
      final store = profile();
      final view = await store.read();
      expect((view.profileLost, view.nickname), (true, null));
      expect(runIds(view), ['run-1', 'run-2']);
      // Written at once, with the bad files set aside.
      expect(file('profile.kept-1.json').readAsStringSync(), 'junk');
      expect(
        bodyOf(file('profile.json').readAsBytesSync())['closed_runs'],
        isEmpty,
      );
      await store.record(run('run-3'));
      final after = await profile().read();
      expect(after.profileLost, isTrue);
      expect(after.results.map((r) => r.playerId).toSet(), {id});
    });

    test('results with no good copy are said to be lost, and kept', () async {
      await twoOfEach();
      file('results.json').writeAsStringSync('junk a');
      file('results.backup.json').writeAsStringSync('junk b');
      final store = profile();
      var view = await store.read();
      expect(view.resultsLost, isTrue);
      expect(view.results, isEmpty);
      expect(view.nickname, 'second');
      await store.record(two);
      view = await profile().read();
      expect(view.resultsLost, isTrue);
      expect(runIds(view), ['run-2']);
      expect(
        {
          file('results.kept-1.json').readAsStringSync(),
          file('results.kept-2.json').readAsStringSync(),
        },
        {'junk a', 'junk b'},
      );
    });

    test(
      'a kill while replacing bad results still says they are lost',
      () async {
        await profile().record(one);
        file('results.json').writeAsStringSync('junk');
        await killEverywhere((p) => p.record(two), (root) async {
          expect((await profile(root).read()).resultsLost, isTrue);
        });
      },
    );

    test('all four bad is never a silent new player', () async {
      await twoOfEach();
      for (final name in ['profile', 'results']) {
        file('$name.json').writeAsStringSync('');
        file('$name.backup.json').writeAsStringSync('{}');
      }
      final view = await profile().read();
      expect((view.profileLost, view.resultsLost), (true, true));
    });

    test('a newer file is neither read over nor written', () async {
      for (final (name, format) in [('profile.json', 2), ('results.json', 3)]) {
        await twoOfEach();
        file(name).writeAsBytesSync(sign({'format': format, 'more': true}));
        final before = snapshot();
        final store = profile();
        expect((await store.read()).problem, SaveProblem.newerSaveFormat);
        expect(await store.record(run('run-9')), isFalse);
        expect(await store.delete(), isFalse);
        expect(snapshot(), before, reason: name);
        for (final f in temp.listSync()) {
          f.deleteSync(recursive: true);
        }
      }
    });

    test('a read failure is not damage', () async {
      await twoOfEach();
      final before = snapshot();
      final store = profile(null, const FailingFileSystem(reads: true));
      expect((await store.read()).problem, SaveProblem.readFailed);
      expect(await store.record(run('run-9')), isFalse);
      expect(await store.setNickname('name', length), NicknameResult.failed);
      expect(snapshot(), before);
    });
  });

  test(
    'an invalid nickname changes nothing, an empty one removes it',
    () async {
      final store = profile();
      expect(await store.setNickname('name', length), NicknameResult.saved);
      expect(await store.setNickname('a\nb', length), NicknameResult.invalid);
      expect((await store.read()).nickname, 'name');
      expect(await store.setNickname(' ', length), NicknameResult.saved);
      expect((await store.read()).nickname, isNull);
    },
  );

  group('both profile copies lost', () {
    void damage([String? root]) {
      for (final name in ['profile.json', 'profile.backup.json']) {
        File('${root ?? temp.path}/$name').writeAsStringSync('junk');
      }
    }

    /// A finished save of run-1, recorded and then deleted.
    Future<void> deleted() async {
      await SaveFiles(temp.path).save(scenario, one);
      await profile().record(one);
      expect(await profile().delete(), isTrue);
    }

    test('after a deletion, an old save records nothing', () async {
      await deleted();
      damage();
      final old = await SaveFiles(temp.path).load(scenario) as Loaded;
      expect(await profile().record(old.playthrough), isTrue);
      final view = await profile().read();
      expect(view.profileLost, isTrue);
      expect(view.results, isEmpty);
      expect(view.closedRuns, {'run-1'});
      await profile().record(two);
      expect(runIds(await profile().read()), ['run-2']);
    });

    test('runs held in memory stay closed', () async {
      final store = profile();
      expect(await store.delete(openRuns: ['run-1']), isTrue);
      damage();
      await store.read();
      await store.record(one);
      expect((await store.read()).results, isEmpty);
    });

    test('a run that brings the loss to light is closed', () async {
      await profile().setNickname('name', length);
      damage();
      await profile().record(one);
      final view = await profile().read();
      expect(view.results, isEmpty);
      expect(view.closedRuns, {'run-1'});
    });

    test('runs in the readable results are not closed', () async {
      final saves = SaveFiles(temp.path);
      await saves.save(scenario, one);
      await profile().record(one);
      damage();
      final view = await profile().read();
      expect(runIds(view), ['run-1']);
      expect(view.closedRuns, isEmpty);
    });

    test('nothing is written while a save cannot be read', () async {
      await deleted();
      damage();
      final before = snapshot();
      final blind = profile(null, _NoSaveReads(caseId));
      expect((await blind.read()).problem, SaveProblem.readFailed);
      expect(await blind.record(two), isFalse);
      expect(await blind.setNickname('name', length), NicknameResult.failed);
      expect(await blind.delete(), isFalse);
      expect(snapshot(), before);
    });

    /// run-1 and run-2 recorded, run-1 also saved, then both copies damaged.
    Future<String> recordedThenDamaged() async {
      await SaveFiles(temp.path).save(scenario, one);
      final store = profile();
      await store.setNickname('name', length);
      await store.record(one);
      await store.record(two);
      final id = (await store.read()).results.first.playerId;
      damage();
      return id;
    }

    Future<void> expectOldOrDeleted(String root, String oldId) async {
      final view = await profile(root).read();
      expect(view.problem, isNull);
      if (view.results.isNotEmpty) {
        // Nothing happened yet: lost, with the results still there.
        expect(view.profileLost, isTrue);
        expect(runIds(view), ['run-1', 'run-2']);
        return;
      }
      await profile(root).record(one);
      expect((await profile(root).read()).results, isEmpty);
      for (final MapEntry(:key, :value) in snapshot(root).entries) {
        if (key.startsWith('/$caseId/')) continue;
        expect(
          String.fromCharCodes(value),
          isNot(contains(oldId)),
          reason: key,
        );
      }
      damage(root);
      await profile(root).record(one);
      expect((await profile(root).read()).results, isEmpty);
    }

    test('a kill during a deletion', () async {
      final oldId = await recordedThenDamaged();
      file('profile.kept-1.json').writeAsStringSync('junk');
      await killEverywhere(
        (p) => p.delete(),
        (root) => expectOldOrDeleted(root, oldId),
      );
    });

    test('a kill during a deletion with only kept files left', () async {
      await SaveFiles(temp.path).save(scenario, one);
      file('profile.kept-1.json').writeAsStringSync('junk');
      await killEverywhere((p) => p.delete(), (root) async {
        await profile(root).record(one);
        expect((await profile(root).read()).results, isEmpty);
      });
    });

    test('a failed deletion keeps the runs in memory closed', () async {
      await recordedThenDamaged();
      final disk = _Full();
      final again = profile(null, disk);
      expect(await again.delete(openRuns: ['run-3']), isFalse);
      // The same instance, once the disk takes writes again.
      disk.full = false;
      await again.read();
      await again.record(run('run-3'));
      expect(runIds(await again.read()), ['run-1', 'run-2']);
    });

    test('a kill during recovery is safe', () async {
      await deleted();
      damage();
      await killEverywhere((p) => p.read(), (root) async {
        await profile(root).record(one);
        final view = await profile(root).read();
        expect(view.profileLost, isTrue);
        expect(view.results, isEmpty);
        await profile(root).record(two);
        expect(runIds(await profile(root).read()), ['run-2']);
      });
    });
  });

  test('a contradictory result damages its file, not the backup', () async {
    await profile().record(one);
    await profile().record(two);
    final body = bodyOf(file('results.json').readAsBytesSync());
    ((body['results']! as List).last as Map)['total'] = 0;
    final bad = sign(body);
    file('results.json').writeAsBytesSync(bad);
    final view = await profile().read();
    expect(runIds(view), ['run-1']);
    expect(view.resultsLost, isFalse);
    await profile().record(two);
    expect(runIds(await profile().read()), ['run-1', 'run-2']);
    expect(file('results.kept-1.json').readAsBytesSync(), bad);
  });

  test(
    'a deletion that would make too large a profile changes nothing',
    () async {
      final saves = SaveFiles(temp.path);
      await saves.save(scenario, one);
      final store = profile();
      await store.setNickname('name', length);
      await store.record(one);
      await store.setNickname('other', length);
      // A profile a little under the limit, in both copies.
      final body = bodyOf(file('profile.json').readAsBytesSync());
      body['closed_runs'] = [''];
      body['closed_runs'] = ['x' * (maxSaveBytes - 100 - sign(body).length)];
      for (final name in ['profile.json', 'profile.backup.json']) {
        file(name).writeAsBytesSync(sign(body));
      }
      file('results.kept-1.json').writeAsStringSync('old');
      expect((await store.read()).nickname, 'other');
      final before = snapshot();
      expect(await store.delete(openRuns: ['y' * 200]), isFalse);
      expect(snapshot(), before);
      // One that fits still works.
      expect(await store.delete(), isTrue);
      expect((await store.read()).results, isEmpty);
    },
  );

  group('nothing changes when the profile would be too large', () {
    // Two of these do not fit in one profile.
    final half = maxSaveBytes * 6 ~/ 10;

    void savedRun(String caseId, String id) => file('$caseId/save.json')
      ..createSync(recursive: true)
      ..writeAsBytesSync(sign({'run_id': id}));

    /// Records run-1 and gives its id in the results a great length.
    Future<void> longResult() async {
      await profile().record(one);
      final body = bodyOf(file('results.json').readAsBytesSync());
      ((body['results']! as List).single as Map)['run_id'] = 'r' * half;
      file('results.json').writeAsBytesSync(sign(body));
    }

    test('deleting with both copies damaged', () async {
      await longResult();
      savedRun('other_case', 's' * half);
      file('profile.json').writeAsStringSync('junk');
      file('profile.backup.json').writeAsStringSync('junk');
      file('results.kept-1.json').writeAsStringSync('old');
      final before = snapshot();
      expect(await profile().delete(), isFalse);
      expect(snapshot(), before);
    });

    test('deleting after a deletion was cut short', () async {
      await profile().record(one);
      final oldProfile = file('profile.json').readAsBytesSync();
      final oldResults = file('results.json').readAsBytesSync();
      expect(await profile().delete(), isTrue);
      // As a kill right after the new main file would leave it.
      file('profile.backup.json').writeAsBytesSync(oldProfile);
      file('results.json').writeAsBytesSync(oldResults);
      file('results.backup.json').writeAsBytesSync(oldResults);
      final before = snapshot();
      expect(await profile().delete(openRuns: ['y' * maxSaveBytes]), isFalse);
      expect(snapshot(), before);
    });

    test('recovering a lost profile', () async {
      savedRun('a_case', 's' * half);
      savedRun('b_case', 't' * half);
      file('profile.json').writeAsStringSync('junk');
      file('profile.backup.json').writeAsStringSync('junk');
      final before = snapshot();
      final store = profile();
      expect((await store.read()).problem, SaveProblem.readFailed);
      expect(await store.record(one), isFalse);
      expect(await store.setNickname('name', length), NicknameResult.failed);
      expect(await store.delete(), isFalse);
      expect(snapshot(), before);
    });
  });

  test('a save from a newer app is not passed over for the backup', () async {
    final saves = SaveFiles(temp.path);
    await saves.save(scenario, run('run-1', 1));
    await saves.save(scenario, run('run-1', 2));
    final main = file('$caseId/save.json');
    main.writeAsBytesSync(
      sign(bodyOf(main.readAsBytesSync())..['save_version'] = 3),
    );
    final before = snapshot();
    final load = await saves.load(scenario);
    expect((load as LoadRefused).problem, SaveProblem.newerSaveFormat);
    final write = await saves.save(scenario, run('run-1', 3));
    expect((write as SaveRefused).problem, SaveProblem.newerSaveFormat);
    expect(snapshot(), before);
  });
}

class _Full extends SaveFileSystem {
  bool full = true;

  @override
  Future<void> writeFlushed(String path, List<int> bytes) => full
      ? throw const FileSystemException('disk full')
      : super.writeFlushed(path, bytes);
}

class _NoSaveReads extends SaveFileSystem {
  const _NoSaveReads(this.caseId);
  final String caseId;

  @override
  Future<List<int>?> read(String path) => path.contains('/$caseId/')
      ? throw const FileSystemException('read')
      : super.read(path);
}
