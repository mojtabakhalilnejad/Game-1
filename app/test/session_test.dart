import 'dart:async';
import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:game_app/ui/session/game_session.dart';
import 'package:game_app/ui/session/projection.dart';

import 'case_support.dart';
import 'play_support.dart' show MemoryFileSystem;

/// Each write waits until the test says whether it worked.
class GatedFileSystem extends MemoryFileSystem {
  final List<Completer<bool>> writes = [];

  @override
  Future<void> writeFlushed(String path, List<int> bytes) async {
    final write = Completer<bool>();
    writes.add(write);
    if (!await write.future) {
      throw FileSystemException('full (test)', path);
    }
    await super.writeFlushed(path, bytes);
  }
}

void main() {
  final bundle = caseBundle();
  late Directory root;

  setUp(() => root = tempDirectory());
  tearDown(() => root.deleteSync(recursive: true));

  String path(String name) => '${root.path}/${bundle.scenario.info.id}/$name';

  Future<GameSession> openSession([SaveFiles? files]) async {
    final session = GameSession(bundle, files ?? SaveFiles(root.path));
    await session.open();
    return session;
  }

  Playthrough start() => Playthrough.start(bundle.engine);

  SessionPlaying playing(GameSession s) => s.state as SessionPlaying;

  StepResult? next(GameSession s) =>
      s.apply(nextAction(s.state.game!), step: playing(s).step);

  test('starts a case and writes nothing until an action', () async {
    final session = GameSession(bundle, SaveFiles(root.path));
    expect(session.state, isA<SessionLoading>());
    await session.open();
    expect(playing(session).step, 0);
    expect(root.listSync(), isEmpty);
  });

  test(
    'reopening after every action of a full playthrough is the same',
    () async {
      var session = await openSession();
      var actions = 0;
      while (session.state is SessionPlaying) {
        expect(next(session)!.rejection, isNull);
        actions++;
        await session.saved;
        expect(session.state.unsaved, isNull);

        final reopened = await openSession();
        expect(reopened.state.runtimeType, session.state.runtimeType);
        expect(reopened.state.game!.state, session.state.game!.state);
        expect('${reopened.threads}', '${session.threads}');
        final a = interactionOf(session.state.game!);
        final b = interactionOf(reopened.state.game!);
        expect(b.runtimeType, a.runtimeType);
        session = reopened;
      }
      expect(actions, greaterThan(50));
      expect(session.state, isA<SessionEnded>());
      expect(
        bundle.scenario.endings,
        contains((session.state as SessionEnded).endingId),
      );
    },
  );

  test('a second tap on the same step does nothing', () async {
    final session = await openSession();
    final step = playing(session).step;
    final first = session.apply(const Continue(), step: step);
    final second = session.apply(const Continue(), step: step);
    expect(first!.rejection, isNull);
    expect(second, isNull);
    expect(playing(session).step, 1);
    await session.saved;
    expect((await openSession()).state.game!.history, hasLength(2));
  });

  test('a refused action changes and saves nothing', () async {
    final session = await openSession();
    final result = session.apply(const RequestHint(), step: 0);
    expect(result!.rejection, Rejection.wrongAction);
    await session.saved;
    expect(session.state.game!.history, hasLength(1));
    expect(root.listSync(), isEmpty);
  });

  test('saves keep their order when actions come faster than writes', () async {
    final session = await openSession();
    for (var i = 0; i < 3; i++) {
      next(session);
    }
    await session.saved;
    expect((await openSession()).state.game!.state, session.state.game!.state);
  });

  test(
    'a corrupt save is refused, kept and replaced only on request',
    () async {
      File(path('save.json'))
        ..createSync(recursive: true)
        ..writeAsStringSync('not a save');
      final session = await openSession();
      expect((session.state as SessionRefused).problem, SaveProblem.corrupt);
      expect(session.apply(const Continue(), step: 0), isNull);
      await session.retry();
      expect(session.state, isA<SessionRefused>());
      expect(File(path('save.json')).readAsStringSync(), 'not a save');

      expect(await session.startOver(), isTrue);
      expect(playing(session).step, 0);
      expect(File(path('save.kept-1.json')).readAsStringSync(), 'not a save');
    },
  );

  test('a bad newest save falls back to the backup and says so', () async {
    final first = await openSession();
    next(first);
    next(first);
    await first.saved;
    File(path('save.json')).writeAsStringSync('cut');
    final session = await openSession();
    expect(session.recoveredFromBackup, isTrue);
    expect(playing(session).step, 1);
  });

  test('a failed write is reported, play goes on and retry writes', () async {
    final files = FailingFileSystem()..failing = true;
    final session = await openSession(SaveFiles(root.path, files: files));
    next(session);
    await session.saved;
    expect(session.state.unsaved, SaveProblem.writeFailed);
    next(session);
    expect(playing(session).step, 2);
    await session.saved;
    await session.retry();
    expect(session.state.unsaved, SaveProblem.writeFailed);

    files.failing = false;
    await session.retry();
    expect(session.state.unsaved, isNull);
    expect((await openSession()).state.game!.state, session.state.game!.state);
  });

  test('the next successful action also clears a failed write', () async {
    final files = FailingFileSystem()..failing = true;
    final session = await openSession(SaveFiles(root.path, files: files));
    next(session);
    await session.saved;
    files.failing = false;
    next(session);
    await session.saved;
    expect(session.state.unsaved, isNull);
  });

  group('only the newest save decides the shown status', () {
    late GatedFileSystem files;
    late GameSession session;

    setUp(() async {
      files = GatedFileSystem();
      session = await openSession(SaveFiles('root', files: files));
    });

    Future<void> finish({required bool ok}) async {
      // The worker encodes before the write is asked for.
      while (files.writes.isEmpty) {
        await Future<void>.delayed(const Duration(milliseconds: 1));
      }
      files.writes.removeAt(0).complete(ok);
      await pumpEventQueue();
    }

    test('an older failure, then a newer success', () async {
      next(session);
      next(session);
      await pumpEventQueue();
      await finish(ok: false);
      expect(session.state.unsaved, isNull);
      await finish(ok: true);
      expect(session.state.unsaved, isNull);
    });

    test('an older success, then a newer failure', () async {
      next(session);
      await pumpEventQueue();
      await finish(ok: false);
      expect(session.state.unsaved, SaveProblem.writeFailed);

      next(session);
      next(session);
      await pumpEventQueue();
      await finish(ok: true);
      // The newer progress is still not on disk.
      expect(session.state.unsaved, SaveProblem.writeFailed);
      await finish(ok: false);
      expect(session.state.unsaved, SaveProblem.writeFailed);
    });
  });

  test('start over keeps the old progress', () async {
    final session = await openSession();
    next(session);
    await session.saved;
    expect(await session.startOver(), isTrue);
    expect(playing(session).step, 0);
    expect(File(path('save.kept-1.json')).existsSync(), isTrue);
    expect((await openSession()).state.game!.history, hasLength(1));
  });

  test('a failed start over keeps the progress', () async {
    final files = FailingFileSystem();
    final session = await openSession(SaveFiles(root.path, files: files));
    next(session);
    await session.saved;
    files.failing = true;
    expect(await session.startOver(), isFalse);
    expect(playing(session).step, 1);
    expect(session.state.unsaved, SaveProblem.writeFailed);
    expect((await openSession()).state.game!.state, session.state.game!.state);
  });

  test('a listener that applies again does not reorder saves', () async {
    final session = await openSession();
    var again = true;
    session.addListener(() {
      if (again) {
        again = false;
        next(session);
      }
    });
    next(session);
    await session.saved;
    expect(playing(session).step, 2);
    expect((await openSession()).state.game!.state, session.state.game!.state);
  });

  test('the last action that fits leads to history full', () async {
    final files = SaveFiles(root.path);
    await files.save(
      bundle.scenario,
      fillHistory(start(), maxHistorySteps - 1),
    );
    final session = await openSession(files);
    final result = session.apply(
      const SubmitCode('0'),
      step: playing(session).step,
    );
    expect(result!.rejection, isNull);
    expect(session.state, isA<SessionHistoryFull>());
    expect(session.apply(const SubmitCode('0'), step: maxHistorySteps), isNull);
    await session.saved;

    final reopened = await openSession();
    expect(reopened.state, isA<SessionHistoryFull>());
    expect(reopened.state.game!.history, hasLength(maxHistorySteps + 1));
    expect(reopened.threads, isNotEmpty);
    expect(await reopened.startOver(), isTrue);
    expect(reopened.state, isA<SessionPlaying>());
  });

  test('a full save refused after an update is history full too', () async {
    await SaveFiles(root.path)
        .save(bundle.scenario, fillHistory(start(), maxHistorySteps));
    final newer = caseBundle(
      caseJson().replaceFirst('"version": "0.1.0"', '"version": "0.1.1"'),
    );
    expect(newer.scenario.info.version, '0.1.1');
    final before = File(path('save.json')).readAsBytesSync();
    final session = GameSession(newer, SaveFiles(root.path));
    await session.open();
    expect(session.state, isA<SessionHistoryFull>());
    expect(session.state.game, isNull);
    expect(File(path('save.json')).readAsBytesSync(), before);
  });

  test('disposing while a save is in flight is safe', () async {
    final session = await openSession();
    next(session);
    session.dispose();
    await session.saved;
    expect((await openSession()).state.game!.history, hasLength(2));
  });
}
