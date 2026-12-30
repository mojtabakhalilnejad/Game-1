/// The first save migration (format 1 to 2) together with the personal record
/// and its deletion (ADR 0003), through the app's own classes on the real disk
/// and worker. Every `restart` is made of new objects, as after the app was
/// closed or killed.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
// Only to write a file as the 0.5.0 app did.
import 'package:detective_engine/src/save.dart' show signJson;
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/player_profile.dart';
import 'package:game_app/ui/session/record_standing.dart';

import 'case_support.dart';

/// Saves of case 1 written by the 0.5.0 app, which wrote format 1.
const fixtures = '../packages/engine/test/fixtures/saves/case1_0.5.0';

/// Added up by hand from the rubric and the state the route ends in: a new run
/// taking the first open option finds all clues and side talks (25), gives no
/// wrong answer (25), names the right person (25) with the right proof and
/// motive (25). `nextAction` takes one hint at each of the five puzzles, which
/// is the cap of 10 points.
const playedSections = [25, 25, 25, 25];
const playedTotal = 90;

typedef App = ({GameSession session, PlayerProfile profile});

/// Calls [after] with the disk as it is after every step of a write, also with
/// a file only half written.
class ObservedFileSystem extends SaveFileSystem {
  ObservedFileSystem(this.after);
  final void Function() after;

  @override
  Future<void> writeFlushed(String path, List<int> bytes) async {
    await super.writeFlushed(path, bytes.sublist(0, bytes.length ~/ 2));
    after();
    await super.writeFlushed(path, bytes);
    after();
  }

  @override
  Future<void> rename(String from, String to) async {
    await super.rename(from, to);
    after();
  }

  @override
  Future<void> delete(String path) async {
    await super.delete(path);
    after();
  }
}

void main() {
  final bundle = caseBundle();
  final scenario = bundle.scenario;
  final caseId = scenario.info.id;
  late Directory root;
  late List<Object> errors;
  FlutterExceptionHandler? previousHandler;
  App? running;

  setUp(() {
    root = tempDirectory();
    errors = [];
    previousHandler = FlutterError.onError;
    FlutterError.onError = (details) => errors.add(details.exception);
  });
  tearDown(() {
    running?.session.dispose();
    running = null;
    FlutterError.onError = previousHandler;
    root.deleteSync(recursive: true);
    expect(errors, isEmpty);
  });

  File file(String name, [Directory? at]) => File('${(at ?? root).path}/$name');
  File save([Directory? at]) => file('$caseId/save.json', at);
  File backup([Directory? at]) => file('$caseId/save.backup.json', at);
  List<int> fixture(String name) =>
      File('$fixtures/$name.json').readAsBytesSync();
  Map<String, Object?> jsonOf(List<int> bytes) =>
      jsonDecode(utf8.decode(bytes)) as Map<String, Object?>;

  /// Every save file of the case, kept ones included.
  Map<String, List<int>> saveFiles() => {
    for (final f in Directory('${root.path}/$caseId').listSync().cast<File>())
      f.path: f.readAsBytesSync(),
  };

  /// The app started on what is on disk.
  Future<App> restart({Directory? at, SaveFileSystem? files}) async {
    running?.session.dispose();
    final saves = SaveFiles(
      (at ?? root).path,
      files: files ?? const SaveFileSystem(),
    );
    final profile = PlayerProfile(saves);
    final session = GameSession(bundle, saves, profile: profile);
    running = (session: session, profile: profile);
    await session.open();
    await session.saved;
    return running!;
  }

  Playthrough gameOf(App app) => app.session.state.game!;

  Future<void> step(GameSession session) async {
    final state = session.state as SessionPlaying;
    final result = session.apply(nextAction(state.game), step: state.step);
    expect(result!.rejection, isNull);
    await session.saved;
    expect(session.state.unsaved, isNull);
  }

  Future<void> finish(GameSession session) async {
    while (session.state is SessionPlaying) {
      await step(session);
    }
    expect(session.state, isA<SessionEnded>());
  }

  Future<Scored> report(GameSession session) async {
    final listenable = session.report(session.state.game!);
    final done = Completer<Report>();
    void check() {
      final value = listenable.value;
      if (value != null && !done.isCompleted) done.complete(value);
    }

    listenable.addListener(check);
    check();
    final score = (await done.future).score;
    listenable.removeListener(check);
    return score! as Scored;
  }

  void expectScore(Scored score) {
    expect([for (final s in score.sections) s.points], playedSections);
    expect(score.hintsUsed, 5);
    expect(score.hintPoints, 10);
    expect(score.total, playedTotal);
  }

  /// A save of an older case version is finished without a score.
  Future<void> expectNoScore(GameSession session) async {
    final listenable = session.report(session.state.game!);
    final done = Completer<Report>();
    void check() {
      final value = listenable.value;
      if (value != null && !done.isCompleted) done.complete(value);
    }

    listenable.addListener(check);
    check();
    final score = (await done.future).score;
    listenable.removeListener(check);
    expect(
      score,
      isA<NotScored>().having(
        (s) => s.reason,
        'reason',
        NoScore.versionsChanged,
      ),
    );
  }

  /// The state of an old save as it is restored: on the installed version.
  Map<String, Object?> restoredState(List<int> old) => {
    ...jsonOf(old)['state']! as Map<String, Object?>,
    'case_version': scenario.info.version,
  };

  Future<NotCounted> reasonShown(GameSession session) async {
    final standing = await session.standing(session.state.game!);
    return (standing! as DoesNotCount).reason;
  }

  /// The mid-game save of 0.5.0, and as its backup the save of one action
  /// before, in the same format. Returns (main, backup).
  (List<int>, List<int>) putMidGameOnDisk() {
    final main = fixture('mid_game');
    final restored = const SaveCodec().restore(main, scenario) as Restored;
    const oldFormat = SaveCodec(formatMigrations: []);
    Playthrough replay(Iterable<GameAction> actions) => actions.fold(
      Playthrough.start(bundle.engine),
      (game, action) => game.apply(action).playthrough,
    );
    final journal = restored.playthrough.journal.toList();
    // The replay, under the old versions, writes what the old app wrote, so
    // the backup is faithful.
    List<int> asOld(Playthrough game) {
      final body = jsonOf(oldFormat.encode(game))..remove('crc32');
      final old = jsonOf(main);
      body['case_version'] = old['case_version'];
      body['engine_version'] = old['engine_version'];
      (body['state']! as Map<String, Object?>)['case_version'] =
          old['case_version'];
      return signJson(body);
    }

    expect(asOld(replay(journal)), main);
    final before = asOld(replay(journal.take(journal.length - 1)));
    expect(jsonOf(before)['save_version'], 1);
    save()
      ..createSync(recursive: true)
      ..writeAsBytesSync(main);
    backup().writeAsBytesSync(before);
    return (main, before);
  }

  test('a 0.5.0 run is migrated, finished, started over, recorded once and '
      'stays deleted', () async {
    final (old, oldBackup) = putMidGameOnDisk();

    // 1. Opens where it was, and opening writes nothing.
    var app = await restart();
    expect(app.session.state, isA<SessionPlaying>());
    expect(app.session.recoveredFromBackup, isFalse);
    expect(gameOf(app).state.toJson(), restoredState(old));
    expect(gameOf(app).runId, isNull);
    expect(save().readAsBytesSync(), old);
    expect(backup().readAsBytesSync(), oldBackup);

    await step(app.session);
    expect(backup().readAsBytesSync(), old);
    expect(jsonOf(save().readAsBytesSync())['save_version'], 2);
    expect(jsonOf(save().readAsBytesSync())['run_id'], isNull);

    app = await restart();
    await finish(app.session);
    await expectNoScore(app.session);
    expect(await reasonShown(app.session), NotCounted.noRunId);
    expect((await app.profile.read()).results, isEmpty);
    expect(jsonOf(save().readAsBytesSync())['save_version'], 2);

    app = await restart();
    expect(app.session.state, isA<SessionEnded>());
    await expectNoScore(app.session);
    expect(await reasonShown(app.session), NotCounted.noRunId);
    expect((await app.profile.read()).results, isEmpty);

    // 2. A new run has an id and is recorded once.
    expect(await app.session.startOver(), isTrue);
    final id = gameOf(app).runId!;
    await step(app.session);
    app = await restart();
    expect(gameOf(app).runId, id);
    await finish(app.session);
    final score = await report(app.session);
    expectScore(score);
    expect(await app.session.standing(gameOf(app)), isA<NewBest>());
    var view = await app.profile.read();
    expect(view.results.single.runId, id);
    expect(view.results.single.counted, isTrue);
    expect(app.profile.record(view).best[caseId]!.total, score.total);
    final recorded = file('results.json').readAsBytesSync();

    app = await restart();
    view = await app.profile.read();
    expect(view.results.single.runId, id);
    expect(file('results.json').readAsBytesSync(), recorded);

    // 3. Deleting with that finished save.
    await app.profile.setNickname('name');
    var saves = saveFiles();
    expect(await app.profile.delete(), isTrue);
    expect(saveFiles(), saves);
    app = await restart();
    expect(app.session.state, isA<SessionEnded>());
    view = await app.profile.read();
    expect(view.nickname, isNull);
    expect(view.results, isEmpty);
    expect(app.profile.record(view).best, isEmpty);
    expect(await reasonShown(app.session), NotCounted.profileDeleted);
    expectScore(await report(app.session));

    // Deleting with another run in progress.
    expect(await app.session.startOver(), isTrue);
    final open = gameOf(app).runId!;
    expect(open, isNot(id));
    for (var i = 0; i < 3; i++) {
      await step(app.session);
    }
    saves = saveFiles();
    expect(await app.profile.delete(), isTrue);
    expect(saveFiles(), saves);
    expect((await app.profile.read()).closedRuns, containsAll([id, open]));

    app = await restart();
    expect(gameOf(app).runId, open);
    await finish(app.session);
    expect(await reasonShown(app.session), NotCounted.profileDeleted);
    expect((await app.profile.read()).results, isEmpty);
    app = await restart();
    expect((await app.profile.read()).results, isEmpty);

    // The next new run counts.
    expect(await app.session.startOver(), isTrue);
    final next = gameOf(app).runId!;
    await finish(app.session);
    app = await restart();
    view = await app.profile.read();
    expect(view.results.single.runId, next);
    expect(app.profile.record(view).best[caseId]!.total, playedTotal);
  });

  test(
    'a run finished in 0.5.0 opens at its ending and records nothing',
    () async {
      final old = fixture('end');
      save()
        ..createSync(recursive: true)
        ..writeAsBytesSync(old);

      for (var start = 0; start < 2; start++) {
        final app = await restart();
        final ended = app.session.state as SessionEnded;
        final node = scenario.nodes[(jsonOf(old)['state']! as Map)['node']];
        expect(ended.endingId, (node! as EndingNode).ending);
        expect(ended.unsaved, isNull);
        expect(app.session.recoveredFromBackup, isFalse);
        expect(ended.game.state.toJson(), restoredState(old));
        await expectNoScore(app.session);
        expect(await reasonShown(app.session), NotCounted.noRunId);
        expect((await app.profile.read()).results, isEmpty);
        expect(save().readAsBytesSync(), old);
        expect(file('results.json').existsSync(), isFalse);
        expect(file('profile.json').existsSync(), isFalse);
      }
    },
  );

  test('a kill at any step of the first migrated write leaves the game '
      'readable', () async {
    final (old, _) = putMidGameOnDisk();
    final disks = <Directory>[];
    addTearDown(() {
      for (final disk in disks) {
        disk.deleteSync(recursive: true);
      }
    });
    final observed = ObservedFileSystem(() {
      final disk = tempDirectory();
      disks.add(disk);
      Directory('${disk.path}/$caseId').createSync();
      for (final f in Directory('${root.path}/$caseId').listSync()) {
        (f as File).copySync('${disk.path}/$caseId/${f.uri.pathSegments.last}');
      }
    });

    final app = await restart(files: observed);
    final actions = gameOf(app).state.actionCount;
    await step(app.session);
    // Half and whole temporary file, and the two renames.
    expect(disks, hasLength(4));

    for (final disk in disks) {
      // The old save is still there, or the new one has replaced it whole.
      expect([
        for (final f in [save(disk), backup(disk)])
          if (f.existsSync()) f.readAsBytesSync(),
      ], contains(equals(old)));
      final after = await restart(at: disk);
      expect(after.session.state, isA<SessionPlaying>());
      expect(gameOf(after).state.actionCount, anyOf(actions, actions + 1));
      await finish(after.session);
      await expectNoScore(after.session);
      expect((await after.profile.read()).results, isEmpty);
    }
  });

  test(
    'a kill right after the first migrated write keeps the action',
    () async {
      putMidGameOnDisk();
      var app = await restart();
      await step(app.session);
      final state = gameOf(app).state.toJson();
      app = await restart();
      expect(gameOf(app).state.toJson(), state);
      expect(gameOf(app).runId, isNull);
      expect(app.session.recoveredFromBackup, isFalse);
      await finish(app.session);
      await expectNoScore(app.session);
    },
  );

  test(
    'a kill at any step of the last write of a new run records it once',
    () async {
      final disks = <Directory>[];
      addTearDown(() {
        for (final disk in disks) {
          disk.deleteSync(recursive: true);
        }
      });
      void copy(Directory from, Directory to) {
        for (final entry in from.listSync()) {
          final name = entry.path.substring(from.path.length + 1);
          if (entry is Directory) {
            copy(entry, Directory('${to.path}/$name')..createSync());
          } else {
            (entry as File).copySync('${to.path}/$name');
          }
        }
      }

      var watching = false;
      final observed = ObservedFileSystem(() {
        if (!watching) return;
        final disk = tempDirectory();
        disks.add(disk);
        copy(root, disk);
      });
      var app = await restart(files: observed);
      final id = gameOf(app).runId!;
      while (nextAction(gameOf(app)) is! SubmitAccusation) {
        await step(app.session);
      }
      watching = true;
      await step(app.session);
      await finish(app.session);
      watching = false;
      // The save and the results, each in several steps.
      expect(disks.length, greaterThan(4));

      for (final disk in disks) {
        app = await restart(at: disk);
        expect(gameOf(app).runId, id);
        await finish(app.session);
        expectScore(await report(app.session));
        app = await restart(at: disk);
        final result = (await app.profile.read()).results.single;
        expect((result.runId, result.total, result.hintPoints), (id, 90, 10));
      }
    },
  );

  for (final (name, damage) in <(String, void Function(File))>[
    ('damaged', (f) => f.writeAsStringSync('junk')),
    (
      'cut short',
      (f) => f.writeAsBytesSync(f.readAsBytesSync().sublist(0, 99)),
    ),
    ('missing', (f) => f.deleteSync()),
  ]) {
    test('with the newest save $name the old backup continues', () async {
      final (old, _) = putMidGameOnDisk();
      var app = await restart();
      await step(app.session);
      damage(save());

      app = await restart();
      expect(app.session.state, isA<SessionPlaying>());
      // A missing file is an interrupted write, not a refused one.
      expect(app.session.recoveredFromBackup, name != 'missing');
      expect(gameOf(app).state.toJson(), restoredState(old));
      expect(gameOf(app).runId, isNull);
      await step(app.session);
      expect(backup().readAsBytesSync(), old);
      await finish(app.session);
      await expectNoScore(app.session);
      app = await restart();
      expect(app.session.state, isA<SessionEnded>());
      expect((await app.profile.read()).results, isEmpty);
    });
  }
}
