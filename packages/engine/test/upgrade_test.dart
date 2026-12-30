/// Restoring across versions: a save must still be able to reach an ending,
/// and engine versions are checked.
library;

import 'dart:io';

import 'package:detective_engine/detective_engine.dart';
import 'package:detective_engine/save_files.dart';
import 'package:detective_engine/src/reachability.dart';
import 'package:test/test.dart';

import 'save_support.dart';
import 'support.dart';

typedef Package = Map<String, Object?>;

/// Version 1.1.0 of the fixture, in which `n_call` collects `ev_three`.
/// [needing] puzzles then require it, which earlier saves do not have.
Scenario update([void Function(Package)? edit]) => versioned('1.1.0', (p) {
  (entry(p, 'nodes', 'n_call')['effects']! as List<Object?>).add({
    'add_evidence': 'ev_three',
  });
  edit?.call(p);
});

void needImage(Package p) {
  // Whatever an image comparison shows must have a picture.
  entry(p, 'evidence', 'ev_three')['asset'] = 'as_one';
  (entry(p, 'puzzles', 'pz_image')['evidence']! as List<Object?>).add(
    'ev_three',
  );
}

void needContra(Package p) =>
    entry(p, 'puzzles', 'pz_contra')['solution'] = 'ev_three';

void hideOptions(Package p) {
  for (final option
      in entry(p, 'nodes', 'n_hub')['options']! as List<Object?>) {
    (option! as Package)['when'] = {'has_evidence': 'ev_three'};
  }
}

/// Collects `ev_three`, which repairs the states [update] blocks.
CaseMigration repair({String to = '1.1.0', int from = 1}) => CaseMigration(
  caseId: 'fx_case',
  fromMajor: from,
  toVersion: to,
  migrate: (s) => {
    ...s,
    'evidence': {...s['evidence']! as List<Object?>, 'ev_three'}.toList(),
  },
);

/// A package in which only a counter reaching [target] leads to the end. With
/// [wide], a second counter must reach it too, so there are many states within
/// few actions.
Scenario counting(
  int target, {
  int by = 1,
  bool blocked = false,
  bool wide = false,
}) => versioned('1.1.0', (p) {
  if (wide) {
    (p['flags']! as List<Object?>).add({'id': 'fx_second', 'initial': 0});
  }
  entry(p, 'nodes', 'n_hub')['options'] = [
    {
      'id': 'opt_count',
      'text_key': 't.opt',
      'next': 'n_hub',
      'effects': [
        {'add_to_flag': 'fx_count', 'by': by},
      ],
    },
    if (wide)
      {
        'id': 'opt_second',
        'text_key': 't.opt',
        'next': 'n_hub',
        'effects': [
          {'add_to_flag': 'fx_second', 'by': 1},
        ],
      },
    {
      'id': 'opt_done',
      'text_key': 't.opt',
      'next': 'n_end_good',
      'when': {
        'all': [
          {'flag': 'fx_count', 'op': 'gte', 'value': target},
          if (wide) {'flag': 'fx_second', 'op': 'gte', 'value': target},
          if (blocked) {'has_evidence': 'ev_three'},
        ],
      },
    },
  ];
});

void main() {
  final engine = engineFor(basicPackage());
  late final atImage = played(engine, const [
    ...toHub,
    ChooseOption('opt_image'),
  ]);
  late final atHub = played(engine, toHub);

  group('a save that an update leaves without an ending is refused', () {
    void refused(Playthrough save, Scenario newer) {
      // The package itself can be finished.
      final fresh = Engine(newer);
      expect(searchEnding(fresh, fresh.start().state), EndingSearch.reachable);
      expectRefused(
        codec.restore(codec.encode(save), newer),
        SaveProblem.noEndingReachable,
      );
    }

    test('resting on a puzzle that now needs evidence', () {
      expect(atImage.state.evidence, isNot(contains('ev_three')));
      refused(atImage, update(needImage));
    });

    test('resting on a contradiction', () {
      refused(
        played(engine, const [...toHub, ChooseOption('opt_contra')]),
        update(needContra),
      );
    });

    test('resting on a choice whose options are all hidden', () {
      refused(atHub, update(hideOptions));
    });

    test('some steps before the block', () {
      refused(
        played(engine, const [Continue(), Continue()]),
        update(needImage),
      );
      refused(
        played(engine, const [...toHub, ChooseOption('opt_code')]),
        update(needImage),
      );
    });

    test('also across an engine version alone', () {
      final body = bodyOf(codec.encode(atHub))..['engine_version'] = '0.0.1';
      final package = basicPackage();
      hideOptions(package);
      final same = scenarioFromMap(package);
      expectRefused(
        codec.restore(sign(body), same),
        SaveProblem.noEndingReachable,
      );
    });
  });

  test('a save before the change still loads, untouched by the search', () {
    final newer = update(needImage);
    final before = Playthrough.start(engine);
    final loaded = codec.restore(codec.encode(before), newer) as Restored;
    expect(loaded.state.toJson(), {
      ...before.state.toJson(),
      'case_version': '1.1.0',
    });
    expect(historyOf(loaded.playthrough), historyOf(before));
  });

  group('a registered migration repairs it', () {
    final newer = update(needImage);
    final migrating = SaveCodec(caseMigrations: [repair()]);

    test('within the same major, keeping the history', () {
      final loaded =
          migrating.restore(codec.encode(atImage), newer) as Restored;
      expect(loaded.state.evidence, contains('ev_three'));
      expect(loaded.state.caseVersion, '1.1.0');
      expect(historyOf(loaded.playthrough), historyOf(atImage));
      final game = advance(loaded.playthrough, const SubmitRegion('rg_c'));
      expect(
        restored(migrating.restore(migrating.encode(game), newer)),
        game.state,
      );
    });

    test('once, and new flags still get their initial values', () {
      var runs = 0;
      final counted = SaveCodec(
        caseMigrations: [
          CaseMigration(
            caseId: 'fx_case',
            fromMajor: 1,
            toVersion: '1.1.0',
            migrate: (s) {
              runs++;
              return repair().migrate(s);
            },
          ),
        ],
      );
      final flagged = update((p) {
        needImage(p);
        (p['flags']! as List<Object?>).add({'id': 'fx_new', 'initial': 7});
      });
      final loaded =
          counted.restore(codec.encode(atImage), flagged) as Restored;
      expect(loaded.state.flags['fx_new'], 7);
      restored(counted.restore(counted.encode(loaded.playthrough), flagged));
      expect(runs, 1);
    });

    test('nearest first, when there are several', () {
      final order = <String>[];
      CaseMigration step(String to) => CaseMigration(
        caseId: 'fx_case',
        fromMajor: 1,
        toVersion: to,
        migrate: (s) {
          order.add(to);
          return s;
        },
      );
      final steps = SaveCodec(
        caseMigrations: [step('1.3.0'), step('1.1.0'), step('1.2.0')],
      );
      restored(steps.restore(codec.encode(atHub), versioned('1.2.5')));
      expect(order, ['1.1.0', '1.2.0']);
    });
  });

  group('counters', () {
    late final start = codec.encode(atHub);

    test('a reachable count is found', () {
      restored(codec.restore(start, counting(50)));
    });

    test('a loop that can never finish ends', () {
      // Above the target every value of the rising counter is the same.
      expectRefused(
        codec.restore(start, counting(50, blocked: true)),
        SaveProblem.noEndingReachable,
      );
    });

    test(
      'a counter moved both ways without limit ends at the action limit',
      () {
        // It falls in the loop and rises elsewhere, so no values can be merged.
        expectRefused(
          codec.restore(start, counting(50, by: -1)),
          SaveProblem.historyFull,
        );
      },
    );

    test('a count too long to fit in the history is refused', () {
      expectRefused(
        codec.restore(start, counting(maxHistorySteps)),
        SaveProblem.historyFull,
      );
    });

    test('a search over the cap is refused', () {
      expectRefused(
        codec.restore(start, counting(200, wide: true)),
        SaveProblem.endingSearchTooLarge,
      );
    });
  });

  group('engine version', () {
    List<int> from(Object? version) =>
        sign(bodyOf(codec.encode(atHub))..['engine_version'] = version);

    test('malformed is corrupt', () {
      for (final version in ['', 'x', '1.0', '1.0.0-a', '0.1.0\n', 1, null]) {
        expectRefused(
          codec.restore(from(version), engine.scenario),
          SaveProblem.corrupt,
          '$version',
        );
      }
    });

    test('newer than this engine is refused', () {
      for (final version in ['999.0.0', '0.1.2', '0.2.0']) {
        expectRefused(
          codec.restore(from(version), engine.scenario),
          SaveProblem.newerEngine,
          version,
        );
      }
    });

    test('older loads and is written with this version', () {
      final loaded = codec.restore(from('0.0.9'), engine.scenario) as Restored;
      expect(loaded.state, atHub.state);
      expect(
        bodyOf(codec.encode(loaded.playthrough))['engine_version'],
        engineVersion,
      );
    });
  });

  group('the action limit', () {
    // Rests on the code puzzle, then answers wrongly until the limit.
    const toCode = <GameAction>[...toHub, ChooseOption('opt_code')];
    // The shortest way from there to an ending.
    const route = <GameAction>[
      SubmitCode('42'),
      ...solveOrder,
      ...solveContra,
      ...solveImage,
      ChooseOption('opt_done'),
      SubmitAccusation({'f_one': 'op_a', 'f_two': 'op_b'}),
    ];
    final newer = versioned('1.1.0');
    late final long = () {
      final game = advance(played(engine, toCode), const SubmitCode('41'));
      final steps = game.journalJson()['steps']! as List<Object?>;
      return [
        ...steps,
        for (var i = game.state.actionCount; i < maxHistorySteps; i++)
          steps.last,
      ];
    }();
    // The playthrough after [actions] accepted actions.
    Playthrough at(int actions) => Playthrough.restore(
      engine,
      GameState.fromJson({
        ...played(engine, toCode).state.toJson(),
        'actions': actions,
      }),
      {'steps': long.sublist(0, actions + 1)},
      replay: true,
    );
    final last = maxHistorySteps - route.length;

    test('a route that ends on the last action or earlier is accepted', () {
      for (final count in [last - 1, last]) {
        final loaded = codec.restore(codec.encode(at(count)), newer);
        expect(restored(loaded).actionCount, count);
        // The player can in fact take it.
        final end = route.fold((loaded as Restored).playthrough, advance);
        expect(end.state.actionCount, count + route.length);
        expect(end.state.nodeId, 'n_end_good');
      }
    });

    test('a route that does not fit is refused', () {
      expect(route.length, greaterThan(2));
      for (final count in [last + 1, maxHistorySteps - 1, maxHistorySteps]) {
        expectRefused(
          codec.restore(codec.encode(at(count)), newer),
          SaveProblem.historyFull,
          '$count',
        );
      }
    });

    test('a refusal leaves the save and backup untouched', () async {
      final temp = Directory.systemTemp.createTempSync('limit');
      addTearDown(() => temp.deleteSync(recursive: true));
      final old = SaveFiles(temp.path);
      for (final count in [maxHistorySteps - 1, maxHistorySteps]) {
        expect(await old.save(engine.scenario, at(count)), isA<SaveDone>());
      }
      Map<String, List<int>> snapshot() => {
        for (final file in temp.listSync(recursive: true).whereType<File>())
          file.path: file.readAsBytesSync(),
      };
      final before = snapshot();
      expect(before, hasLength(2));

      final store = SaveFiles(temp.path);
      final load = await store.load(newer) as LoadRefused;
      expect(load.main!.problem, SaveProblem.historyFull);
      expect(load.backup!.problem, SaveProblem.historyFull);
      final write = await store.save(newer, Playthrough.start(Engine(newer)));
      expect((write as SaveRefused).problem, SaveProblem.historyFull);
      expect(snapshot(), before);
    });

    test('at the limit the same version still loads, and refuses to go on', () {
      final loaded = codec.restore(
        codec.encode(at(maxHistorySteps)),
        engine.scenario,
      ) as Restored;
      expect(loaded.playthrough.history, hasLength(maxHistorySteps + 1));
      expect(
        loaded.playthrough.apply(route.first).result.rejection,
        Rejection.historyFull,
      );
    });
  });

  test('a refused save stays on disk with its backup', () async {
    final temp = Directory.systemTemp.createTempSync('upgrade');
    addTearDown(() => temp.deleteSync(recursive: true));
    final old = SaveFiles(temp.path);
    final opened = advance(atImage, const RequestHint());
    for (final step in [atImage, opened]) {
      expect(await old.save(engine.scenario, step), isA<SaveDone>());
    }
    Map<String, List<int>> snapshot() => {
      for (final file in temp.listSync(recursive: true).whereType<File>())
        file.path: file.readAsBytesSync(),
    };
    final before = snapshot();
    expect(before, hasLength(2));

    final newer = update(needImage);
    final store = SaveFiles(temp.path);
    final load = await store.load(newer) as LoadRefused;
    expect(load.main!.problem, SaveProblem.noEndingReachable);
    expect(load.backup!.problem, SaveProblem.noEndingReachable);
    final write = await store.save(newer, Playthrough.start(Engine(newer)));
    expect((write as SaveRefused).problem, SaveProblem.noEndingReachable);
    expect(snapshot(), before);

    final repaired = SaveFiles(
      temp.path,
      codec: SaveCodec(caseMigrations: [repair()]),
    );
    expect(await repaired.load(newer), isA<Loaded>());
  });
}
