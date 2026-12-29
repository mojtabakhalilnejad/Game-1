/// The worker isolate of the file store: the caller stays free, a failed
/// worker is a refusal, and calls stay in order.
library;

import 'dart:async';
import 'dart:io';
import 'dart:isolate';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:test/test.dart';

import 'support.dart';

/// Fails on the worker in one of the ways it can.
enum Failure {
  throws,

  /// The isolate ends without a result, as when the system kills it.
  dies,
}

Never fail_(Failure failure) => switch (failure) {
  Failure.throws => throw StateError('boom'),
  Failure.dies => Isolate.exit(),
};

class FailingCodec extends SaveCodec {
  const FailingCodec(this.failure, {this.onEncode = false, this.onLength});
  final Failure failure;
  final bool onEncode;

  /// Restoring fails for bytes of this length, or for all if null.
  final int? onLength;

  @override
  List<int> encode(Playthrough playthrough) =>
      onEncode ? fail_(failure) : super.encode(playthrough);

  @override
  RestoreResult restore(List<int> bytes, Scenario scenario) =>
      !onEncode && (onLength == null || onLength == bytes.length)
      ? fail_(failure)
      : super.restore(bytes, scenario);
}

/// Holds what cannot be sent to another isolate.
class UnsendableCodec extends SaveCodec {
  UnsendableCodec(this.port);
  final ReceivePort port;
}

void main() {
  late Directory temp;
  setUp(() => temp = Directory.systemTemp.createTempSync('worker'));
  tearDown(() => temp.deleteSync(recursive: true));

  final engine = engineFor(basicPackage());
  final scenario = engine.scenario;
  late final first = Playthrough.start(engine);
  late final second = advance(first, const Continue());
  late final third = advance(second, const Continue());

  Map<String, List<int>> snapshot() => {
    for (final file in temp.listSync(recursive: true).whereType<File>())
      file.path: file.readAsBytesSync(),
  };

  /// As many actions as a playthrough can hold: a wrong answer repeated.
  Playthrough full() {
    final toCode = [...toHub, const ChooseOption('opt_code')];
    final game = advance(toCode.fold(first, advance), const SubmitCode('41'));
    final steps = game.journalJson()['steps']! as List<Object?>;
    return Playthrough.restore(
      engine,
      GameState.fromJson({...game.state.toJson(), 'actions': maxHistorySteps}),
      {
        'steps': [
          ...steps,
          for (var i = game.state.actionCount; i < maxHistorySteps; i++)
            steps.last,
        ],
      },
      replay: true,
    );
  }

  /// Runs [work] beside a periodic timer; returns the longest time the timer
  /// could not fire.
  Future<Duration> longestStall(Future<void> Function() work) async {
    final clock = Stopwatch()..start();
    var last = Duration.zero;
    var worst = Duration.zero;
    void tick() {
      final now = clock.elapsed;
      if (now - last > worst) worst = now - last;
      last = now;
    }

    final timer = Timer.periodic(
      const Duration(milliseconds: 1),
      (_) => tick(),
    );
    try {
      await work();
      tick();
    } finally {
      timer.cancel();
    }
    return worst;
  }

  test('a full-history save and load leave the caller free', () async {
    final game = full();
    // What the caller would be held up for if it did the work itself, on this
    // machine, now. The faster of two runs, so that the bound is not generous.
    var direct = const Duration(days: 1);
    for (var i = 0; i < 2; i++) {
      final clock = Stopwatch()..start();
      const codec = SaveCodec();
      expect(codec.restore(codec.encode(game), scenario), isA<Restored>());
      if (clock.elapsed < direct) direct = clock.elapsed;
    }

    // A busy machine can stall any process, so one quiet attempt is enough.
    // Work left on the caller would stall every attempt.
    Future<void> expectFree(Future<void> Function(int attempt) work) async {
      final stalls = <Duration>[];
      for (var attempt = 0; attempt < 5; attempt++) {
        stalls.add(await longestStall(() => work(attempt)));
        if (stalls.last < direct ~/ 2) return;
      }
      fail('stalled $stalls; the work itself takes $direct');
    }

    await expectFree((attempt) async {
      final store = SaveFiles('${temp.path}/$attempt');
      expect(await store.save(scenario, game), isA<SaveDone>());
    });
    await expectFree((_) async {
      final result = await SaveFiles('${temp.path}/0').load(scenario);
      expect((result as Loaded).state, game.state);
    });
  }, timeout: const Timeout(Duration(minutes: 3)));

  test('a loaded playthrough can be played on and saved', () async {
    await SaveFiles(temp.path).save(scenario, first);
    final store = SaveFiles(temp.path);
    final loaded = (await store.load(scenario) as Loaded).playthrough;
    final next = advance(loaded, const Continue());
    expect(await store.save(scenario, next), isA<SaveDone>());
    expect(
      File('${temp.path}/fx_case/save.json').readAsBytesSync(),
      const SaveCodec().encode(second),
    );
  });

  for (final failure in Failure.values) {
    group('a worker that ${failure.name}', () {
      setUp(() async {
        final store = SaveFiles(temp.path);
        await store.save(scenario, first);
        await store.save(scenario, second);
      });

      test('while encoding refuses the save, and the queue goes on', () async {
        final before = snapshot();
        final store = SaveFiles(
          temp.path,
          codec: FailingCodec(failure, onEncode: true),
        );
        final refused = store.save(scenario, third);
        final loaded = store.load(scenario);
        final result = await refused as SaveRefused;
        expect(result.problem, SaveProblem.writeFailed);
        expect(result.detail, contains('worker failed'));
        expect((await loaded as Loaded).state, second.state);
        expect(snapshot(), before);
      });

      test('while verifying refuses the load and the save', () async {
        final before = snapshot();
        final store = SaveFiles(temp.path, codec: FailingCodec(failure));
        final load = await store.load(scenario) as LoadRefused;
        expect(load.problem, SaveProblem.readFailed);
        final save = await store.save(scenario, third) as SaveRefused;
        expect(save.problem, SaveProblem.writeFailed);
        expect(snapshot(), before);
      });

      test('on a file only refuses to write over it', () async {
        final before = snapshot();
        // Verifies the new bytes, but not the file holding the second step.
        final store = SaveFiles(
          temp.path,
          codec: FailingCodec(
            failure,
            onLength: const SaveCodec().encode(second).length,
          ),
        );
        final save = await store.save(scenario, third) as SaveRefused;
        expect(save.problem, SaveProblem.readFailed);
        // The backup is older, so it is not loaded in the newest one's place.
        final load = await store.load(scenario) as LoadRefused;
        expect(load.main!.problem, SaveProblem.readFailed);
        expect(load.backup, isNull);
        expect(snapshot(), before);
      });
    });
  }

  test('a given worker runs every encoding and check', () async {
    var jobs = 0;
    Future<R> here<R>(R Function() job) async {
      jobs++;
      return job();
    }

    await SaveFiles(temp.path, worker: here).save(scenario, first);
    expect(jobs, 1);
    final loaded = await SaveFiles(temp.path, worker: here).load(scenario);
    expect(jobs, 2);
    // Nothing was copied to another isolate.
    expect((loaded as Loaded).playthrough.engine.scenario, same(scenario));
  });

  test('a codec that cannot be sent is a refusal', () async {
    final port = ReceivePort();
    addTearDown(port.close);
    final store = SaveFiles(temp.path, codec: UnsendableCodec(port));
    final save = await store.save(scenario, first) as SaveRefused;
    expect(save.problem, SaveProblem.writeFailed);
    expect(snapshot(), isEmpty);
  });

  test('save, load and startOver made without waiting stay in order', () async {
    final store = SaveFiles(temp.path);
    final calls = <Future<Object>>[
      store.save(scenario, first),
      store.load(scenario),
      store.save(scenario, second),
      store.startOver(scenario.info.id),
      store.load(scenario),
      store.save(scenario, third),
      store.load(scenario),
    ];
    final finished = <int>[];
    for (final (i, call) in calls.indexed) {
      unawaited(call.then((_) => finished.add(i)));
    }
    final results = await Future.wait(calls);
    expect(finished, [0, 1, 2, 3, 4, 5, 6]);
    expect(
      [results[0], results[2], results[3], results[5]],
      [for (var i = 0; i < 4; i++) isA<SaveDone>()],
    );
    expect((results[1] as Loaded).state, first.state);
    expect(results[4], isA<NoSave>());
    expect((results[6] as Loaded).state, third.state);
  });
}
